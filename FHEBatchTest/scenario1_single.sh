#!/usr/bin/env bash
set -Eeuo pipefail
# Scenario 1: one image, from encryption through encrypted inference to decryption.
# Usage:    ./scenario1_single.sh [Handgun/2001_0.png | path to an image]
# Options:  DEMO_PAUSE=1 waits for Enter between scenes. DEMO_DELAY=<seconds>. FINAL_RUN_ROOT=<folder>.
#           DEMO_TUNED=0 uses the default OpenMP threads instead of 16 pinned threads.
# Takes about 9 minutes (measured: 518 s of inference with 16 pinned threads).

source "$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)/scenario_common.sh"

IMAGE_ARG="${1:-Handgun/2001_0.png}"
if [[ -f "$IMAGE_ARG" ]]; then IMAGE="$(realpath "$IMAGE_ARG")"; else IMAGE="$DATASET/$IMAGE_ARG"; fi
[[ -f "$IMAGE" ]] || die "image not found: $IMAGE"
TRUE_CLASS="$(basename -- "$(dirname -- "$IMAGE")")"
check_environment 20

new_run scenario1_single
mkdir -p "$RUN/data"
clear 2>/dev/null || true
capture_console "$RUN/console.log"

bold "DEMO: Handgun/Knife classification on fully encrypted data (CKKS, OpenFHE 1.6.0, ResNet-20)"
show_machine
echo "  Logs of this run: $RUN"
write_info "$RUN" "title=Scenario 1: single encrypted image" "started=$(date '+%Y-%m-%d %H:%M:%S')" \
    "commit=$(git -C "$BACKEND" rev-parse --short HEAD 2>/dev/null)" "openfhe=OpenFHE 1.6.0, CKKS, ring 2^16, ResNet-20, 21 bootstraps, 19 ReLU of degree 59"
pause

scene 1 "Input image"
echo "  Image:      ${IMAGE#"$DATASET/"}"
echo "  True label: $TRUE_CLASS"
echo "  Format:     $(file -b "$IMAGE")"
pause

scene 2 "The client encrypts the image"
show_security_split
start=$(date +%s.%N)
(cd "$CLIENT_DIR"; ./FHEClient encrypt "$KEYSET" "$IMAGE" "$RUN/data/input.bin") > "$RUN/client_encrypt.log" 2>&1
end=$(date +%s.%N)
stamp "Encrypted in $(elapsed_between "$start" "$end") s"
echo "  Ciphertext size: $(du -h "$RUN/data/input.bin" | cut -f1). A sample of the encrypted data:"
tail -c 32 "$RUN/data/input.bin" | xxd | sed 's/^/    /'
pause

scene 3 "The server computes directly on the ciphertext and never sees the image"
note "ResNet-20: 19 ReLU layers (polynomial approximation) and 21 bootstraps to refresh the noise budget."
note "Each line below is one encrypted operation that has just finished."
if [[ "${DEMO_TUNED:-1}" == "1" ]]; then
    export OMP_NUM_THREADS=16 OMP_PROC_BIND=close OMP_PLACES=cores
    THREADS_NOTE="16 pinned OpenMP threads"
else
    THREADS_NOTE="default OpenMP threads"
fi
note "Threads: $THREADS_NOTE"
export FHE_PROFILE=1 FHE_PROFILE_DIR="$RUN/benchmark" FHE_TRACE=1
write_environment "$RUN/environment.txt"
start_collector "$RUN" 5
stamp "Inference started"
flush_console
start=$(date +%s.%N)
(cd "$SERVER_DIR"; FHE_BINARY_WEIGHTS=1 ./FHEServer infer "$KEYSET" "$RUN/data/input.bin" "$RUN/data/result.bin" 1) 2>&1 \
    | tee "$RUN/server_full.log" \
    | python3 "$TOOLS" filter --mode single --console "$RUN/console.log" --resources "$RUN/resources.csv" 9>&- >&3 \
    || die "the server stopped with an error. See $RUN/server_full.log"
end=$(date +%s.%N)
stop_collector
INFER_SECONDS="$(elapsed_between "$start" "$end")"
stamp "Inference finished in $INFER_SECONDS s"
echo "  The result is still a ciphertext: $(du -h "$RUN/data/result.bin" | cut -f1)"
pause

scene 4 "The client decrypts the result"
DECRYPTED="$(cd "$CLIENT_DIR"; ./FHEClient decrypt "$KEYSET" "$RUN/data/result.bin" 2>&1)"
echo "$DECRYPTED" > "$RUN/client_decrypt.log"
HANDGUN="$(awk -F': ' '/^Handgun:/ {print $2; exit}' <<< "$DECRYPTED")"
KNIFE="$(awk -F': ' '/^Knife:/ {print $2; exit}' <<< "$DECRYPTED")"
PREDICTION="$(awk -F': ' '/^Prediction:/ {print $2; exit}' <<< "$DECRYPTED")"
echo "  Handgun score: $HANDGUN"
echo "  Knife score:   $KNIFE"
echo "  Prediction:    $PREDICTION"
echo
if [[ "$PREDICTION" == "$TRUE_CLASS" ]]; then bold "  CORRECT: predicted $PREDICTION, true label $TRUE_CLASS"; else bold "  WRONG: predicted $PREDICTION, true label $TRUE_CLASS"; fi
pause

grep '\[trace' "$RUN/server_full.log" > "$RUN/steps.log" || true
{
    echo "image,true_class,handgun_logit,knife_logit,prediction,correct,inference_seconds,status"
    relative="${IMAGE#"$DATASET/"}"
    echo "$relative,$TRUE_CLASS,$HANDGUN,$KNIFE,$PREDICTION,$([[ "$PREDICTION" == "$TRUE_CLASS" ]] && echo 1 || echo 0),$INFER_SECONDS,ok"
} > "$RUN/results.csv"
write_info "$RUN" "finished=$(date '+%Y-%m-%d %H:%M:%S')" "configuration=1 image, $THREADS_NOTE" \
    "inference_seconds=$INFER_SECONDS" "seconds_per_image=$INFER_SECONDS"
python3 "$TOOLS" summary --run "$RUN"

scene 5 "Summary"
echo "  Inference time for one image: $INFER_SECONDS s"
awk -F, 'NR>1 && $6>0 {sum+=$3; n++; if ($3>peak) peak=$3; if ($6>rss) rss=$6} END {if (n) printf "  CPU: mean %.0f%%, peak %d%%.  Server memory: peak %.1f GiB\n", sum/n, peak, rss}' "$RUN/resources.csv"
echo "  Full validation set (190 images, measured): 174/190 = 91.58% correct, 105.4 s per image at 16 images at once"
echo "  All logs: $RUN"
finish_console
