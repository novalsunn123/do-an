#!/usr/bin/env bash
set -Eeuo pipefail
# Scenario 3: the whole validation set, with every log kept for benchmarking.
# Usage:    ./scenario3_full190.sh                   start a new run
#           ./scenario3_full190.sh --resume <run>    continue a run that stopped
# Options:  FINAL_RUN_ROOT=<folder>. FHE_VAL_LIMIT=<n> runs only n images per class (for a test).
# Takes about 5 h 45 min and about 28 GB of free RAM. Run it inside tmux, or with nohup.

source "$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)/scenario_common.sh"

RESUME=""
if [[ "${1:-}" == "--resume" ]]; then
    RESUME="$(realpath "${2:?Usage: $0 --resume <run folder>}")"
    [[ -f "$RESUME/staged/run.conf" ]] || die "not a scenario 3 run: $RESUME"
fi

export FHE_SERVER_BUILD="$BUILD" FHE_IMAGE_PARALLEL=16 FHE_WORKER_PIN=1 FHE_TRACE=1
bash "$SCRIPT_DIR/run_full_val_staged.sh" --check 16 "$KEYSET" > /dev/null || die "the preflight check failed"
if pgrep -x FHEServer >/dev/null; then die "another inference is already running"; fi

if [[ -n "$RESUME" ]]; then
    RUN="$RESUME"
    ln -sfn "$(basename "$RUN")" "$FINAL_RUN_ROOT/latest"
else
    new_run scenario3_full190
    write_info "$RUN" "title=Scenario 3: full validation set" "started=$(date '+%Y-%m-%d %H:%M:%S')" \
        "commit=$(git -C "$BACKEND" rev-parse --short HEAD 2>/dev/null)" "openfhe=OpenFHE 1.6.0, CKKS, ring 2^16, ResNet-20, 21 bootstraps, 19 ReLU of degree 59" \
        "configuration=16 images at once, each pinned to its own 2 CPUs"
fi
write_environment "$RUN/environment.txt"
TOTAL="$(find "$DATASET/Handgun" "$DATASET/Knife" -maxdepth 1 -type f | wc -l)"
if [[ -n "${FHE_VAL_LIMIT:-}" ]]; then TOTAL=$((2 * FHE_VAL_LIMIT)); fi

echo "Scenario 3: full validation set ($TOTAL images)" | tee -a "$RUN/console.log"
echo "All logs: $RUN" | tee -a "$RUN/console.log"
# Each start writes to its own part folder, so a resumed run keeps both time series.
# view_log.sh reads the links while the run is going.
PART="collector_$(date +%H%M%S)"
python3 "$TOOLS" collect --directory "$RUN/$PART" --interval 10 &
COLLECTOR_PID=$!
for file in resources threads cpu_cores; do ln -sfn "$PART/$file.csv" "$RUN/$file.csv"; done
trap 'kill "$COLLECTOR_PID" 2>/dev/null || true' EXIT

status=0
if [[ -n "$RESUME" ]]; then
    bash "$SCRIPT_DIR/run_full_val_staged.sh" --resume "$RUN/staged" 2>&1 \
        | tee -a "$RUN/runner_full.log" \
        | python3 "$TOOLS" filter --mode full --console "$RUN/console.log" --results "$RUN/staged/results.csv" --total "$TOTAL" || status=$?
else
    FHE_RUN_DIR="$RUN/staged" bash "$SCRIPT_DIR/run_full_val_staged.sh" 16 "$KEYSET" 2>&1 \
        | tee -a "$RUN/runner_full.log" \
        | python3 "$TOOLS" filter --mode full --console "$RUN/console.log" --results "$RUN/staged/results.csv" --total "$TOTAL" || status=$?
fi
kill "$COLLECTOR_PID" 2>/dev/null || true
wait "$COLLECTOR_PID" 2>/dev/null || true
(( status == 0 )) || die "the run stopped with status $status. Continue with: bash $0 --resume $RUN"

# One time series per file, even if the run was resumed.
for file in resources threads cpu_cores; do
    first=1
    for part in "$RUN"/collector_*/"$file".csv; do
        if (( first )); then cat "$part"; first=0; else tail -n +2 "$part"; fi
    done > "$RUN/$file.merged.csv"
    mv -f "$RUN/$file.merged.csv" "$RUN/$file.csv"
done

cp "$RUN/staged/results.csv" "$RUN/results.csv"
cp "$RUN/staged/summary.txt" "$RUN/results_summary.txt"
ln -sfn staged/benchmark "$RUN/benchmark"
grep -h '\[trace' "$RUN"/staged/logs/*server*.log > "$RUN/steps.log" || true

# Image numbers restart in every batch, so each batch log is split with its own list of images.
inputs=()
mkdir -p "$RUN/staged/image_lists"
for log in "$RUN"/staged/logs/*server*.log; do
    batch="$(basename "$log")"; batch="${batch#batch-}"; batch="${batch%%-server*}"
    python3 - "$RUN/staged/results.csv" "$batch" > "$RUN/staged/image_lists/$batch.txt" <<'PYTHON'
import csv, sys
for row in csv.DictReader(open(sys.argv[1], newline="")):
    if row["batch_id"] == sys.argv[2]:
        print(row["image"])
PYTHON
    inputs+=("$log:$RUN/staged/image_lists/$batch.txt")
done
python3 "$TOOLS" split --output "$RUN/images" "${inputs[@]}"

seconds="$(awk -F': *' '/Avg amortized/ {gsub(/s/,"",$2); print $2}' "$RUN/staged/summary.txt")"
if [[ -f "$RUN/staged/benchmark/benchmark_summary.md" ]]; then
    seconds="$(awk -F'|' '/Inference per image/ {gsub(/[ s]/,"",$3); print $3}' "$RUN/staged/benchmark/benchmark_summary.md")"
fi
write_info "$RUN" "finished=$(date '+%Y-%m-%d %H:%M:%S')" "seconds_per_image=$seconds"
python3 "$TOOLS" summary --run "$RUN"
echo "Summary: $RUN/SUMMARY.md" | tee -a "$RUN/console.log"
