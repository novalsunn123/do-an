#!/usr/bin/env bash
set -Eeuo pipefail
# Runs 10 images through infer_batch with all of them at once (FHE_IMAGE_PARALLEL=10) and samples
# CPU, memory and swap every 5 s with vmstat/free. The first four images are the ones already run
# by run_parallel_check.sh, so their md5 is compared with that sequential result.
# Usage: ./run_ten_parallel.sh <parallel_check_dir> [workers]
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
WORKSPACE="$(cd -- "$SCRIPT_DIR/.." && pwd -P)"
BACKEND="${FHE_BATCH_BACKEND_ROOT:-$WORKSPACE/FHEBackend-batch-limit}"
DATASET="$WORKSPACE/LowMemoryFHEWeaponResNet20_v1/training/data/val"
BUILD="${FHE_SERVER_BUILD:-build-opt}"; KEYSET="${FHE_SWEEP_KEYSET:-1}"
SRC="$(cd -- "$1" && pwd -P)"; WORKERS="${2:-10}"
OUT="$SRC/ten_images_workers_$WORKERS"
if pgrep -f '(^|/)FHEServer (infer|infer_batch) ' >/dev/null; then echo "Another inference is running" >&2; exit 1; fi
exec 9>"$SCRIPT_DIR/batch_test.lock"; flock -n 9 || { echo "lock held" >&2; exit 1; }
mkdir -p "$OUT/inputs" "$OUT/results"

# 01-04 reuse the earlier encrypted inputs; 05-10 are new.
for n in 01 02 03 04; do cp "$SRC/inputs/$n.bin" "$OUT/inputs/$n.bin"; done
extra=("Handgun/2003_0.png" "Handgun/2004_0.png" "Handgun/2005_0.png" "Knife/4081_0.png" "Knife/4082_0.png" "Knife/4083_0.png")
i=4
for rel in "${extra[@]}"; do
    i=$((i+1)); printf -v nm '%02d' "$i"
    (cd "$BACKEND/FHEClient/build"; ./FHEClient encrypt "$KEYSET" "$DATASET/$rel" "$OUT/inputs/$nm.bin") > "$OUT/inputs/$nm.log" 2>&1
    echo "encrypted $rel as $nm"
done
: > "$OUT/manifest.tsv"
for ((k=1;k<=10;k++)); do printf -v nm '%02d' "$k"; printf '%s\t%s\n' "$OUT/inputs/$nm.bin" "$OUT/results/$nm.bin" >> "$OUT/manifest.tsv"; done

vmstat -t 5 > "$OUT/vmstat.log" 2>&1 &
VM=$!
( while true; do { date +%T; free -m | sed -n '1,3p'; } >> "$OUT/free.log"; sleep 5; done ) &
FR=$!
trap 'kill $VM $FR 2>/dev/null || true' EXIT

export FHE_PROFILE=1 FHE_PROFILE_DIR="$OUT/benchmark" FHE_IMAGE_PARALLEL="$WORKERS"; unset FHE_INNER_THREADS
echo "[$(date +%T)] running 10 images, workers=$WORKERS"
s=$(date +%s.%N)
(cd "$BACKEND/FHEServer/$BUILD"; FHE_BINARY_WEIGHTS=1 ./FHEServer infer_batch "$KEYSET" "$OUT/manifest.tsv" "$OUT/checkpoints" "$OUT/metrics.tsv" 1) 2>&1 | tee "$OUT/server.log"
e=$(date +%s.%N)
awk -v a="$s" -v b="$e" -v w="$WORKERS" 'BEGIN{printf "ten_images_workers_%s wall_seconds %.1f\n", w, b-a}' | tee -a "$SRC/info.txt"

for k in 01 02 03 04; do
    a=$(md5sum "$SRC/sequential/results/$k.bin" | cut -d' ' -f1)
    b=$(md5sum "$OUT/results/$k.bin" | cut -d' ' -f1)
    if [[ "$a" == "$b" ]]; then echo "image $k: identical to sequential"; else echo "image $k: DIFFERENT"; fi
done | tee "$OUT/md5-comparison.txt"
echo "[$(date +%T)] TEN_DONE"
