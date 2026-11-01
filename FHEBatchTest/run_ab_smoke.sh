#!/usr/bin/env bash
set -Eeuo pipefail

# Compare two FHEServer builds on the same encrypted inputs.
#
# Usage:
#   ./run_ab_smoke.sh <baseline-server-root> <candidate-server-root> <output-dir> [images-per-class] [keyset]
#
# A server root is a FHEServer directory with build/FHEServer, build/packed-weights.bin,
# keys_exp<keyset>/ and weights/. Both builds receive the same ciphertext files, so logit
# differences come from the code rather than from encryption randomness.
#
# FHE_AB_NOISE_CHECK=1 also runs the baseline build on a second encryption of the same images.
# That gives a reference for how much logits move from encryption randomness alone.
#
# Results land in <output-dir>/{baseline,candidate,baseline_reencrypted}, each in the format
# aggregate_benchmark.py reads. The candidate summary is compared against the baseline.

usage() { echo "Usage: $0 <baseline-server-root> <candidate-server-root> <output-dir> [images-per-class] [keyset]" >&2; exit 2; }
die() { echo "Error: $*" >&2; exit 1; }

(( $# >= 3 && $# <= 5 )) || usage
BASELINE_ROOT="$(cd -- "$1" && pwd -P)"
CANDIDATE_ROOT="$(cd -- "$2" && pwd -P)"
OUTPUT_DIR="$3"
IMAGES_PER_CLASS="${4:-1}"
KEYSET="${5:-1}"

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
WORKSPACE="$(cd -- "$SCRIPT_DIR/.." && pwd -P)"
CLIENT_ROOT="$WORKSPACE/FHEBackend-batch-limit/FHEClient"
DATASET="$WORKSPACE/LowMemoryFHEWeaponResNet20_v1/training/data/val"
METRICS_HEADER='image,true_class,handgun_logit,knife_logit,prediction,correct,batch_id,encrypt_seconds,batch_inference_seconds,amortized_inference_seconds,decrypt_seconds,circuit_seconds,layer1_seconds,layer2_seconds,layer3_seconds,final_seconds,status'

[[ "$IMAGES_PER_CLASS" =~ ^[1-9][0-9]*$ ]] || die "images-per-class must be a positive integer"
[[ "$KEYSET" =~ ^[1-4]$ ]] || die "keyset must be 1, 2, 3, or 4"
[[ -x "$CLIENT_ROOT/build/FHEClient" ]] || die "Missing FHEClient binary in $CLIENT_ROOT/build"
for root in "$BASELINE_ROOT" "$CANDIDATE_ROOT"; do
    [[ -x "$root/build/FHEServer" ]] || die "Missing FHEServer binary in $root/build"
    [[ -s "$root/build/packed-weights.bin" ]] || die "Missing packed weights in $root/build"
    [[ -s "$root/keys_exp$KEYSET/crypto-context.txt" ]] || die "Missing keyset in $root/keys_exp$KEYSET"
    [[ ! -e "$root/keys_exp$KEYSET/secret-key.txt" ]] || die "Security error: $root/keys_exp$KEYSET contains secret-key.txt"
done
[[ ! -e "$OUTPUT_DIR" ]] || die "Output directory already exists: $OUTPUT_DIR"
mkdir -p "$OUTPUT_DIR"
OUTPUT_DIR="$(cd -- "$OUTPUT_DIR" && pwd -P)"

IMAGES_TSV="$OUTPUT_DIR/images.tsv"
: > "$IMAGES_TSV"
for class_name in Handgun Knife; do
    while IFS= read -r -d '' image; do
        printf '%s\t%s\t%s\n' "${image#"$DATASET/"}" "$class_name" "$image" >> "$IMAGES_TSV"
    done < <(find "$DATASET/$class_name" -maxdepth 1 -type f \
        \( -iname '*.png' -o -iname '*.jpg' -o -iname '*.jpeg' \) -print0 \
        | sort -z | head -z -n "$IMAGES_PER_CLASS")
done
[[ -s "$IMAGES_TSV" ]] || die "No validation images found in $DATASET"

# encrypt_images <directory>: writes <directory>/<n>.bin and <directory>/encrypt_seconds.tsv.
encrypt_images() {
    local directory="$1" index=0 relative class_name image started ended
    mkdir -p "$directory"
    : > "$directory/encrypt_seconds.tsv"
    while IFS=$'\t' read -r relative class_name image; do
        index=$((index + 1))
        started="$(date +%s%N)"
        (cd "$CLIENT_ROOT/build" && ./FHEClient encrypt "$KEYSET" "$image" "$directory/$index.bin") \
            > "$directory/$index.encrypt.log" 2>&1
        ended="$(date +%s%N)"
        awk -v start="$started" -v end="$ended" -v id="$index" \
            'BEGIN {printf "%d\t%.3f\n", id, (end-start)/1000000000}' >> "$directory/encrypt_seconds.tsv"
    done < "$IMAGES_TSV"
}

# run_build <label> <server-root> <cipher-directory>
run_build() {
    local label="$1" root="$2" ciphers="$3"
    local run_dir="$OUTPUT_DIR/$label" batch_id="ab-1" index=0
    local manifest="$run_dir/server-jobs.tsv" metrics="$run_dir/server-metrics.tsv"
    local started ended batch_seconds image_count amortized
    mkdir -p "$run_dir/results" "$run_dir/checkpoints" "$run_dir/logs" "$run_dir/benchmark/batch-$batch_id"
    : > "$manifest"
    image_count="$(awk 'END {print NR}' "$IMAGES_TSV")"
    for ((index=1; index<=image_count; index++)); do
        printf '%s/%d.bin\t%s/results/%d.bin\n' "$ciphers" "$index" "$run_dir" "$index" >> "$manifest"
    done

    echo "===== $label: $root ====="
    started="$(date +%s%N)"
    (cd "$root/build" && FHE_BINARY_WEIGHTS=1 FHE_PROFILE=1 \
        FHE_PROFILE_DIR="$run_dir/benchmark/batch-$batch_id" \
        FHE_BENCHMARK_COMMIT="$(git -C "$root" rev-parse HEAD 2>/dev/null || true)" \
        FHE_BENCHMARK_BRANCH="$(git -C "$root" rev-parse --abbrev-ref HEAD 2>/dev/null || true)" \
        ./FHEServer infer_batch "$KEYSET" "$manifest" "$run_dir/checkpoints" "$metrics" 1) \
        > "$run_dir/logs/server.log" 2>&1 || {
            tail -20 "$run_dir/logs/server.log" >&2
            die "FHEServer failed for $label"
        }
    ended="$(date +%s%N)"
    batch_seconds="$(awk -v start="$started" -v end="$ended" 'BEGIN {printf "%.3f", (end-start)/1000000000}')"
    amortized="$(awk -v total="$batch_seconds" -v count="$image_count" 'BEGIN {printf "%.3f", total/count}')"

    local csv="$run_dir/results.csv" relative class_name image output decrypt_status
    local handgun knife prediction correct status encrypt_seconds metric_line
    local circuit layer1 layer2 layer3 final decrypt_started decrypt_ended decrypt_seconds
    echo "$METRICS_HEADER" > "$csv"
    index=0
    while IFS=$'\t' read -r relative class_name image; do
        index=$((index + 1))
        decrypt_started="$(date +%s%N)"
        set +e
        output="$(cd "$CLIENT_ROOT/build" && ./FHEClient decrypt "$KEYSET" "$run_dir/results/$index.bin" 2>&1)"
        decrypt_status=$?
        set -e
        decrypt_ended="$(date +%s%N)"
        decrypt_seconds="$(awk -v start="$decrypt_started" -v end="$decrypt_ended" 'BEGIN {printf "%.3f", (end-start)/1000000000}')"
        printf '%s\n' "$output" > "$run_dir/logs/decrypt-$index.log"

        handgun=""; knife=""; prediction="DECRYPT_ERROR"; correct=""; status="decrypt_error"
        if (( decrypt_status == 0 )); then
            handgun="$(awk -F': ' '/^Handgun:/ {print $2; exit}' <<< "$output")"
            knife="$(awk -F': ' '/^Knife:/ {print $2; exit}' <<< "$output")"
            prediction="$(awk -F': ' '/^Prediction:/ {print $2; exit}' <<< "$output")"
            if [[ -n "$handgun" && -n "$knife" && ( "$prediction" == Handgun || "$prediction" == Knife ) ]]; then
                status="ok"; correct=0
                if [[ "$prediction" == "$class_name" ]]; then correct=1; fi
            else
                prediction="DECRYPT_ERROR"
            fi
        fi

        encrypt_seconds="$(awk -F'\t' -v id="$index" '$1==id {print $2}' "$ciphers/encrypt_seconds.tsv")"
        metric_line="$(awk -F'\t' -v wanted="$index" 'NR>1 && $1==wanted {print; exit}' "$metrics")"
        IFS=$'\t' read -r _ _ _ circuit layer1 layer2 layer3 final <<< "$metric_line"
        printf '%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s\n' \
            "$relative" "$class_name" "$handgun" "$knife" "$prediction" "$correct" "$batch_id" \
            "$encrypt_seconds" "$batch_seconds" "$amortized" "$decrypt_seconds" \
            "$circuit" "$layer1" "$layer2" "$layer3" "$final" "$status" >> "$csv"
        echo "[$label] $relative: $prediction (handgun=$handgun knife=$knife, expected $class_name)"
    done < "$IMAGES_TSV"
}

encrypt_images "$OUTPUT_DIR/ciphertexts"
run_build baseline "$BASELINE_ROOT" "$OUTPUT_DIR/ciphertexts"
run_build candidate "$CANDIDATE_ROOT" "$OUTPUT_DIR/ciphertexts"
if [[ "${FHE_AB_NOISE_CHECK:-0}" == "1" ]]; then
    encrypt_images "$OUTPUT_DIR/ciphertexts_reencrypted"
    run_build baseline_reencrypted "$BASELINE_ROOT" "$OUTPUT_DIR/ciphertexts_reencrypted"
    python3 "$SCRIPT_DIR/aggregate_benchmark.py" "$OUTPUT_DIR/baseline_reencrypted" \
        --baseline "$OUTPUT_DIR/baseline"
fi
python3 "$SCRIPT_DIR/aggregate_benchmark.py" "$OUTPUT_DIR/baseline"
python3 "$SCRIPT_DIR/aggregate_benchmark.py" "$OUTPUT_DIR/candidate" --baseline "$OUTPUT_DIR/baseline"
echo "Comparison: $OUTPUT_DIR/candidate/benchmark/benchmark_summary.md"
