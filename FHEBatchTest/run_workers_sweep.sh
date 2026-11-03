#!/usr/bin/env bash
set -Eeuo pipefail
# Re-runs only the parallel part of a finished run_parallel_check.sh result with other worker
# counts, reusing its encrypted inputs and comparing md5 against its sequential results.
# Usage: ./run_workers_sweep.sh <parallel_check_dir> <workers> [<workers> ...]
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
WORKSPACE="$(cd -- "$SCRIPT_DIR/.." && pwd -P)"
BACKEND="${FHE_BATCH_BACKEND_ROOT:-$WORKSPACE/FHEBackend-batch-limit}"
BUILD="${FHE_SERVER_BUILD:-build-opt}"; KEYSET="${FHE_SWEEP_KEYSET:-1}"
SRC="$(cd -- "$1" && pwd -P)"; shift
[[ $# -ge 1 ]] || { echo "need at least one worker count" >&2; exit 1; }
if pgrep -f '(^|/)FHEServer (infer|infer_batch) ' >/dev/null; then echo "Another inference is running" >&2; exit 1; fi
exec 9>"$SCRIPT_DIR/batch_test.lock"; flock -n 9 || { echo "lock held" >&2; exit 1; }
n=$(ls "$SRC/inputs"/*.bin | wc -l)
for w in "$@"; do
    dir="$SRC/workers_$w"
    mkdir -p "$dir/results"; : > "$dir/manifest.tsv"
    for ((i=1;i<=n;i++)); do
        printf -v nm '%02d' "$i"
        printf '%s\t%s\n' "$SRC/inputs/$nm.bin" "$dir/results/$nm.bin" >> "$dir/manifest.tsv"
    done
    export FHE_PROFILE=1 FHE_PROFILE_DIR="$dir/benchmark" FHE_IMAGE_PARALLEL="$w"; unset FHE_INNER_THREADS
    echo "[$(date +%T)] running workers=$w on $n images"
    s=$(date +%s.%N)
    (cd "$BACKEND/FHEServer/$BUILD"; FHE_BINARY_WEIGHTS=1 ./FHEServer infer_batch "$KEYSET" "$dir/manifest.tsv" "$dir/checkpoints" "$dir/metrics.tsv" 1) 2>&1 | tee "$dir/server.log"
    e=$(date +%s.%N)
    awk -v a="$s" -v b="$e" -v w="$w" 'BEGIN{printf "workers_%s wall_seconds %.1f\n", w, b-a}' | tee -a "$SRC/info.txt"
    for ((i=1;i<=n;i++)); do
        printf -v nm '%02d' "$i"
        a=$(md5sum "$SRC/sequential/results/$nm.bin" | cut -d' ' -f1)
        b=$(md5sum "$dir/results/$nm.bin" | cut -d' ' -f1)
        if [[ "$a" == "$b" ]]; then echo "workers=$w image $nm: identical"; else echo "workers=$w image $nm: DIFFERENT"; fi
    done | tee "$dir/md5-comparison.txt"
done
echo "[$(date +%T)] SWEEP_DONE"
