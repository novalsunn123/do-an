#!/usr/bin/env bash
set -Eeuo pipefail

# Runs a fixed list of validation images through infer_batch and writes their decrypted logits, so
# server-side settings can be compared on the same ciphertexts. Inputs are encrypted once per list.
#
# Usage: ./run_image_list.sh <label> <workers> <list-file> [server_build]
#   list-file  one path per line, relative to the validation directory (Handgun/2001_0.png)
# Other settings come from the environment (FHE_RELU_SCALES, FHE_WORKER_PIN, FHE_INNER_THREADS).

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
WORKSPACE="$(cd -- "$SCRIPT_DIR/.." && pwd -P)"
BACKEND="${FHE_BATCH_BACKEND_ROOT:-$WORKSPACE/FHEBackend-batch-limit}"
DATASET="$WORKSPACE/LowMemoryFHEWeaponResNet20_v1/training/data/val"
LABEL="$1"; WORKERS="$2"; LIST="$(realpath "$3")"; BUILD="${4:-build-opt}"; KEYSET="${FHE_SWEEP_KEYSET:-1}"
ROOT="$SCRIPT_DIR/results/image_lists/$(basename "$LIST" .txt)"
OUT="$ROOT/$LABEL"

die() { echo "Error: $*" >&2; exit 1; }
[[ ! -e "$OUT" ]] || die "$OUT already exists"
if pgrep -x FHEServer >/dev/null; then die "another inference is running"; fi
exec 9>"$SCRIPT_DIR/batch_test.lock"; flock -n 9 || die "batch_test.lock is held"
mkdir -p "$OUT/results" "$ROOT/inputs"

mapfile -t IMAGES < "$LIST"
index=0
: > "$OUT/manifest.tsv"
for relative in "${IMAGES[@]}"; do
    index=$((index+1)); printf -v name '%02d' "$index"
    if [[ ! -s "$ROOT/inputs/$name.bin" ]]; then
        (cd "$BACKEND/FHEClient/build"; ./FHEClient encrypt "$KEYSET" "$DATASET/$relative" "$ROOT/inputs/$name.bin") >/dev/null
    fi
    printf '%s\t%s\n' "$ROOT/inputs/$name.bin" "$OUT/results/$name.bin" >> "$OUT/manifest.tsv"
done

export FHE_PROFILE=1 FHE_PROFILE_DIR="$OUT/benchmark" FHE_IMAGE_PARALLEL="$WORKERS"
env | grep -E '^(FHE_|OMP_|GOMP_)' | sort > "$OUT/environment.txt"
echo "[$(date +%T)] START $LABEL: ${#IMAGES[@]} images, $WORKERS workers"
start="$(date +%s.%N)"
(cd "$BACKEND/FHEServer/$BUILD"; FHE_BINARY_WEIGHTS=1 ./FHEServer infer_batch "$KEYSET" \
    "$OUT/manifest.tsv" "$OUT/checkpoints" "$OUT/metrics.tsv" 1) 2>&1 | tee "$OUT/server.log"
end="$(date +%s.%N)"
rm -rf "$OUT/checkpoints"
awk -v a="$start" -v b="$end" -v n="${#IMAGES[@]}" 'BEGIN {printf "wall_seconds %.1f  per_image %.1f\n", b-a, (b-a)/n}' | tee "$OUT/time.txt"

echo "image,true_class,handgun_logit,knife_logit,prediction" > "$OUT/logits.csv"
index=0
for relative in "${IMAGES[@]}"; do
    index=$((index+1)); printf -v name '%02d' "$index"
    output="$(cd "$BACKEND/FHEClient/build"; ./FHEClient decrypt "$KEYSET" "$OUT/results/$name.bin" 2>&1)"
    handgun="$(awk -F': ' '/^Handgun:/ {print $2; exit}' <<< "$output")"
    knife="$(awk -F': ' '/^Knife:/ {print $2; exit}' <<< "$output")"
    prediction="$(awk -F': ' '/^Prediction:/ {print $2; exit}' <<< "$output")"
    echo "$relative,${relative%%/*},$handgun,$knife,$prediction" >> "$OUT/logits.csv"
done
grep -E "^\[stage|Peak" "$OUT/server.log" | tail -n 8 || true
grep -E "Peak" "$OUT/benchmark/fhe-benchmark.md" || true
echo "[$(date +%T)] END $LABEL"
