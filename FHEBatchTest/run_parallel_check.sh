#!/usr/bin/env bash
set -Eeuo pipefail

# Runs the SAME encrypted images through infer_batch twice, once sequentially and once with
# several images at a time, and compares the md5 of every encrypted result. The two must be
# identical, because each image performs the same operations in the same order.
#
# Usage: ./run_parallel_check.sh [images_per_class] [image_workers] [inner_threads]
#   images_per_class  images taken from each of Handgun and Knife (default 2, so 4 images)
#   image_workers     images processed at once in the parallel run (default 2)
#   inner_threads     OpenMP threads per image in the parallel run (default: all threads / workers)
#
# Optional environment: FHE_SERVER_BUILD (default build-opt), FHE_SWEEP_KEYSET (default 1),
#                       FHE_OMP_THREADS (OMP_NUM_THREADS for both runs).
# Needs about 20 GB of free RAM plus roughly 2 GB per extra image worker. Takes about
# (2 x images x 13 minutes) / speed-up, so 4 images is roughly 1.5 to 2 hours.

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
WORKSPACE="$(cd -- "$SCRIPT_DIR/.." && pwd -P)"
BACKEND="${FHE_BATCH_BACKEND_ROOT:-$WORKSPACE/FHEBackend-batch-limit}"
DATASET="$WORKSPACE/LowMemoryFHEWeaponResNet20_v1/training/data/val"
PER_CLASS="${1:-2}"; WORKERS="${2:-2}"; INNER="${3:-}"
KEYSET="${FHE_SWEEP_KEYSET:-1}"; BUILD="${FHE_SERVER_BUILD:-build-opt}"
SERVER_ROOT="$BACKEND/FHEServer"; CLIENT_ROOT="$BACKEND/FHEClient"
OUT="$SCRIPT_DIR/results/parallel_check_$(date +%Y%m%d_%H%M%S)"

die() { echo "Error: $*" >&2; exit 1; }
[[ "$PER_CLASS" =~ ^[1-9][0-9]*$ && "$WORKERS" =~ ^[1-9][0-9]*$ ]] || die "arguments must be positive integers"
[[ -x "$SERVER_ROOT/$BUILD/FHEServer" && -x "$CLIENT_ROOT/build/FHEClient" ]] || die "Missing FHEServer/FHEClient binary"
if pgrep -f '(^|/)FHEServer (infer|infer_batch) ' >/dev/null; then die "Another FHEServer inference is running"; fi
(( $(awk '/MemAvailable:/ {print $2}' /proc/meminfo) >= 18*1024*1024 )) || die "At least 18 GiB available RAM is required"
exec 9>"$SCRIPT_DIR/batch_test.lock"; flock -n 9 || die "Another FHEBatchTest process holds batch_test.lock"
mkdir -p "$OUT/inputs"

images=()
for class_name in Handgun Knife; do
    while IFS= read -r -d '' image; do images+=("$image"); done < <(
        find "$DATASET/$class_name" -maxdepth 1 -type f \( -iname '*.png' -o -iname '*.jpg' -o -iname '*.jpeg' \) \
            -print0 | sort -z | head -z -n "$PER_CLASS")
done
echo "Images: ${#images[@]}  workers: $WORKERS  server build: $BUILD" | tee "$OUT/info.txt"

index=0
for image in "${images[@]}"; do
    index=$((index+1)); printf -v name '%02d' "$index"
    (cd "$CLIENT_ROOT/build"; ./FHEClient encrypt "$KEYSET" "$image" "$OUT/inputs/$name.bin") > "$OUT/inputs/$name.log" 2>&1
    echo "encrypted $image" >> "$OUT/info.txt"
done

run_batch() {  # run_batch <label> <workers> <inner>
    local label="$1" workers="$2" inner="$3" dir="$OUT/$1"
    mkdir -p "$dir/results"; : > "$dir/manifest.tsv"
    for ((i=1; i<=${#images[@]}; i++)); do
        printf -v name '%02d' "$i"
        printf '%s\t%s\n' "$OUT/inputs/$name.bin" "$dir/results/$name.bin" >> "$dir/manifest.tsv"
    done
    [[ -z "${FHE_OMP_THREADS:-}" ]] || export OMP_NUM_THREADS="$FHE_OMP_THREADS"
    export FHE_PROFILE=1 FHE_PROFILE_DIR="$dir/benchmark" FHE_IMAGE_PARALLEL="$workers"
    if [[ -n "$inner" ]]; then export FHE_INNER_THREADS="$inner"; else unset FHE_INNER_THREADS; fi
    echo "[$(date +%T)] running '$label' (image workers: $workers)"
    local start end; start="$(date +%s.%N)"
    (cd "$SERVER_ROOT/$BUILD"; FHE_BINARY_WEIGHTS=1 ./FHEServer infer_batch "$KEYSET" \
        "$dir/manifest.tsv" "$dir/checkpoints" "$dir/metrics.tsv" 1) 2>&1 | tee "$dir/server.log"
    end="$(date +%s.%N)"
    awk -v a="$start" -v b="$end" -v l="$label" 'BEGIN {printf "%s wall_seconds %.1f\n", l, b-a}' | tee -a "$OUT/info.txt"
}

run_batch sequential 1 ""
run_batch parallel "$WORKERS" "$INNER"

echo; echo "== md5 comparison (sequential vs parallel) =="
status=0
for ((i=1; i<=${#images[@]}; i++)); do
    printf -v name '%02d' "$i"
    a="$(md5sum "$OUT/sequential/results/$name.bin" | cut -d' ' -f1)"
    b="$(md5sum "$OUT/parallel/results/$name.bin" | cut -d' ' -f1)"
    if [[ "$a" == "$b" ]]; then echo "image $name: identical ($a)"; else echo "image $name: DIFFERENT $a $b"; status=1; fi
done | tee "$OUT/md5-comparison.txt"
grep -q DIFFERENT "$OUT/md5-comparison.txt" && status=1 || true

echo; echo "== timings =="
cat "$OUT/info.txt" | grep wall_seconds
for label in sequential parallel; do
    echo "-- CPU and memory, $label run --"
    python3 "$SCRIPT_DIR/summarize_timeline.py" "$OUT/$label" || true
done
echo "Results: $OUT"
exit "$status"
