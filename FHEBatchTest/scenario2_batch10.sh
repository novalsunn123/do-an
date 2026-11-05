#!/usr/bin/env bash
set -Eeuo pipefail
# Scenario 2: 10 images in one batch, processed in parallel on ciphertexts.
# Usage:    ./scenario2_batch10.sh
# Options:  DEMO_PAUSE=1 waits for Enter between scenes. DEMO_DELAY=<seconds>. FINAL_RUN_ROOT=<folder>.
# Takes about 19 minutes (measured: 1093 s of inference for the batch).
# The 10 images are fixed: 5 Handgun and 5 Knife, all classified correctly in the 190-image run.

source "$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)/scenario_common.sh"

IMAGES=(Handgun/2001_0.png Handgun/2003_0.png Handgun/2004_0.png Handgun/2005_0.png Handgun/2006_0.png
        Knife/4079_0.png Knife/4080_0.png Knife/4081_0.png Knife/4082_0.png Knife/4083_0.png)
check_environment 24

new_run scenario2_batch10
mkdir -p "$RUN/data/inputs" "$RUN/data/results"
printf '%s\n' "${IMAGES[@]}" > "$RUN/images.txt"
clear 2>/dev/null || true
capture_console "$RUN/console.log"

bold "DEMO: 10 images in one batch, processed in parallel on encrypted data (CKKS, OpenFHE 1.6.0, ResNet-20)"
show_machine
echo "  Logs of this run: $RUN"
write_info "$RUN" "title=Scenario 2: 10 encrypted images in parallel" "started=$(date '+%Y-%m-%d %H:%M:%S')" \
    "commit=$(git -C "$BACKEND" rev-parse --short HEAD 2>/dev/null)" "openfhe=OpenFHE 1.6.0, CKKS, ring 2^16, ResNet-20, 21 bootstraps, 19 ReLU of degree 59"
pause

scene 1 "The 10 images"
for relative in "${IMAGES[@]}"; do [[ -f "$DATASET/$relative" ]] || die "image not found: $relative"; echo "  $relative"; done
pause

scene 2 "The client encrypts the 10 images"
show_security_split
: > "$RUN/manifest.tsv"
: > "$RUN/client_encrypt.log"
index=0
for relative in "${IMAGES[@]}"; do
    index=$((index+1)); printf -v name '%02d' "$index"
    start=$(date +%s.%N)
    (cd "$CLIENT_DIR"; ./FHEClient encrypt "$KEYSET" "$DATASET/$relative" "$RUN/data/inputs/$name.bin") >> "$RUN/client_encrypt.log" 2>&1
    end=$(date +%s.%N)
    printf '  [%2s/10] %-22s encrypted in %s s (%s)\n' "$index" "$relative" "$(elapsed_between "$start" "$end")" "$(du -h "$RUN/data/inputs/$name.bin" | cut -f1)"
    printf '%s\t%s\n' "$RUN/data/inputs/$name.bin" "$RUN/data/results/$name.bin" >> "$RUN/manifest.tsv"
done
pause

scene 3 "The server processes 10 encrypted images at once"
note "Evaluation keys are loaded once per stage, then all 10 images run in parallel and share them."
export FHE_IMAGE_PARALLEL=10 FHE_PROFILE=1 FHE_PROFILE_DIR="$RUN/benchmark" FHE_TRACE=1
unset FHE_INNER_THREADS
write_environment "$RUN/environment.txt"
start_collector "$RUN" 5
stamp "Inference started"
flush_console
LIVE=(); if [[ -t 3 ]]; then LIVE=(--live); fi
start=$(date +%s.%N)
(cd "$SERVER_DIR"; FHE_BINARY_WEIGHTS=1 ./FHEServer infer_batch "$KEYSET" "$RUN/manifest.tsv" "$RUN/data/checkpoints" "$RUN/metrics.tsv" 1) 2>&1 \
    | tee "$RUN/server_full.log" \
    | python3 "$TOOLS" filter --mode batch "${LIVE[@]}" --console "$RUN/console.log" --resources "$RUN/resources.csv" --images "$RUN/images.txt" 9>&- >&3 \
    || die "the server stopped with an error. See $RUN/server_full.log"
end=$(date +%s.%N)
stop_collector
BATCH_SECONDS="$(elapsed_between "$start" "$end")"
PER_IMAGE="$(awk -v s="$BATCH_SECONDS" 'BEGIN {printf "%.1f", s/10}')"
stamp "Batch finished in $BATCH_SECONDS s ($PER_IMAGE s per image)"
pause

scene 4 "The client decrypts the 10 results"
echo "image,true_class,handgun_logit,knife_logit,prediction,correct,inference_seconds,status" > "$RUN/results.csv"
: > "$RUN/client_decrypt.log"
correct=0
printf '  %-22s %-9s %-11s %10s %10s  %s\n' "Image" "True" "Prediction" "Handgun" "Knife" "Result"
index=0
for relative in "${IMAGES[@]}"; do
    index=$((index+1)); printf -v name '%02d' "$index"
    truth="${relative%%/*}"
    status=ok
    output="$(cd "$CLIENT_DIR"; ./FHEClient decrypt "$KEYSET" "$RUN/data/results/$name.bin" 2>&1)" || status=decrypt_error
    printf '%s\n%s\n' "== $relative" "$output" >> "$RUN/client_decrypt.log"
    prediction="$(awk -F': ' '/^Prediction:/ {print $2; exit}' <<< "$output")"
    handgun="$(awk -F': ' '/^Handgun:/ {print $2; exit}' <<< "$output")"
    knife="$(awk -F': ' '/^Knife:/ {print $2; exit}' <<< "$output")"
    if [[ "$prediction" == "$truth" ]]; then verdict="CORRECT"; good=1; correct=$((correct+1)); else verdict="WRONG"; good=0; fi
    printf '  %-22s %-9s %-11s %10s %10s  %s\n' "$relative" "$truth" "${prediction:-?}" "${handgun:-?}" "${knife:-?}" "$verdict"
    echo "$relative,$truth,$handgun,$knife,$prediction,$good,$PER_IMAGE,$status" >> "$RUN/results.csv"
done
echo; bold "  Correct: $correct/10"
pause

grep '\[trace' "$RUN/server_full.log" > "$RUN/steps.log" || true
python3 "$TOOLS" split --output "$RUN/images" "$RUN/server_full.log:$RUN/images.txt"
write_info "$RUN" "finished=$(date '+%Y-%m-%d %H:%M:%S')" "configuration=10 images at once, not pinned to cores" \
    "inference_seconds=$BATCH_SECONDS" "seconds_per_image=$PER_IMAGE"
python3 "$TOOLS" summary --run "$RUN"

scene 5 "Summary"
echo "  Batch inference: $BATCH_SECONDS s, $PER_IMAGE s per image"
echo "  For comparison, one image on its own takes about 518 s (measured once)"
awk -F, 'NR>1 && $6>0 {sum+=$3; n++; if ($3>peak) peak=$3; if ($6>rss) rss=$6; if ($5>swap) swap=$5} END {if (n) printf "  CPU: mean %.0f%%, peak %d%%.  Server memory: peak %.1f GiB.  Machine swap: peak %d MiB\n", sum/n, peak, rss, swap}' "$RUN/resources.csv"
echo "  Full validation set (190 images, measured): 174/190 = 91.58% correct, 105.4 s per image at 16 images at once"
echo "  All logs: $RUN"
finish_console
