#!/usr/bin/env bash
set -Eeuo pipefail

# Times one encrypted image with different OpenMP thread counts and pinning, one run after another.
# The thread setting must not change the result, so the script also compares the md5 of every
# output with the first run and flags any difference.
#
# Usage:
#   ./run_thread_sweep.sh                       # default list of configurations
#   FHE_SWEEP_CONFIGS="default 16 12:pin" ./run_thread_sweep.sh
#
# Configuration syntax: default | <threads> | <threads>:pin (close, cores) | <threads>:spread
#
# Optional environment:
#   FHE_SWEEP_INPUT=<file>     Encrypted input (default: /home/ubuntu/HE/single-run/input.bin)
#   FHE_SWEEP_OUT=<dir>        Output directory (default: ./results/thread_sweep_<time>)
#   FHE_SWEEP_REPEATS=<n>      Runs per configuration (default 1)
#   FHE_SWEEP_KEYSET=<1-4>     Key set (default 1)
#   FHE_SERVER_BUILD=<dir>     Build directory under FHEServer/ (default build-opt)
#   FHE_SWEEP_PROFILE=1        Also write the full profile and CPU timeline for every run. This adds a
#                              little overhead, so leave it off for the timing comparison.

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
WORKSPACE="$(cd -- "$SCRIPT_DIR/.." && pwd -P)"
SERVER_ROOT="${FHE_BATCH_BACKEND_ROOT:-$WORKSPACE/FHEBackend-batch-limit}/FHEServer"
BUILD="${FHE_SERVER_BUILD:-build-opt}"
INPUT="${FHE_SWEEP_INPUT:-/home/ubuntu/HE/single-run/input.bin}"
KEYSET="${FHE_SWEEP_KEYSET:-1}"
REPEATS="${FHE_SWEEP_REPEATS:-1}"
CONFIGS="${FHE_SWEEP_CONFIGS:-default 32 24 16 12 16:pin 12:pin}"
OUT="${FHE_SWEEP_OUT:-$SCRIPT_DIR/results/thread_sweep_$(date +%Y%m%d_%H%M%S)}"

die() { echo "Error: $*" >&2; exit 1; }
[[ -x "$SERVER_ROOT/$BUILD/FHEServer" ]] || die "Missing $SERVER_ROOT/$BUILD/FHEServer"
[[ -s "$INPUT" ]] || die "Missing encrypted input: $INPUT"
[[ "$REPEATS" =~ ^[1-9][0-9]*$ ]] || die "FHE_SWEEP_REPEATS must be a positive integer"
if pgrep -f '(^|/)FHEServer (infer|infer_batch) ' >/dev/null; then die "Another FHEServer inference is running"; fi
command -v /usr/bin/time >/dev/null || die "/usr/bin/time is required"

mkdir -p "$OUT"
exec 9>"$SCRIPT_DIR/batch_test.lock"
flock -n 9 || die "Another FHEBatchTest process holds batch_test.lock"

{
    echo "date: $(date --iso-8601=seconds)"; echo "server: $SERVER_ROOT/$BUILD/FHEServer"
    echo "commit: $(git -C "$WORKSPACE" rev-parse HEAD 2>/dev/null || echo unknown)"
    echo "input: $INPUT  keyset: $KEYSET  repeats: $REPEATS  configs: $CONFIGS"
    ldd "$SERVER_ROOT/$BUILD/FHEServer" | grep -Ei 'openfhe|tcmalloc|gomp' || true
    lscpu; free -m
} > "$OUT/system-info.txt" 2>&1

SUMMARY="$OUT/summary.csv"
echo "config,run,omp_threads,omp_bind,omp_places,wall_seconds,cpu_percent,max_rss_mb,voluntary_switches,involuntary_switches,output_md5,same_output_as_first,exit_code" > "$SUMMARY"
first_md5=""
for config in $CONFIGS; do
    threads="${config%%:*}"; mode=""; [[ "$config" == *:* ]] && mode="${config#*:}"
    for ((run=1; run<=REPEATS; run++)); do
        label="${config//:/-}-run$run"
        unset OMP_NUM_THREADS OMP_PROC_BIND OMP_PLACES
        [[ "$threads" == default ]] || export OMP_NUM_THREADS="$threads"
        case "$mode" in
            pin) export OMP_PROC_BIND=close OMP_PLACES=cores ;;
            spread) export OMP_PROC_BIND=spread OMP_PLACES=cores ;;
            "") ;;
            *) die "Unknown mode in configuration '$config'" ;;
        esac
        if [[ "${FHE_SWEEP_PROFILE:-0}" == "1" ]]; then
            export FHE_PROFILE=1 FHE_PROFILE_DIR="$OUT/profile-$label"
        else
            unset FHE_PROFILE FHE_PROFILE_DIR
        fi
        command -v vmstat >/dev/null && { vmstat -t 5 > "$OUT/vmstat-$label.log" 2>&1 & vm=$!; } || vm=""
        echo "[$(date +%T)] $label: OMP_NUM_THREADS=${OMP_NUM_THREADS:-unset} OMP_PROC_BIND=${OMP_PROC_BIND:-unset}"
        start="$(date +%s.%N)"; set +e
        (cd "$SERVER_ROOT/$BUILD"; FHE_BINARY_WEIGHTS=1 /usr/bin/time -v ./FHEServer infer "$KEYSET" \
            "$INPUT" "$OUT/output-$label.bin" 1) > "$OUT/server-$label.log" 2> "$OUT/time-$label.txt"
        code=$?; set -e
        end="$(date +%s.%N)"
        [[ -z "$vm" ]] || kill "$vm" 2>/dev/null || true
        wall="$(awk -v a="$start" -v b="$end" 'BEGIN {printf "%.1f", b-a}')"
        cpu="$(awk -F': ' '/Percent of CPU/ {gsub(/%/,"",$2); print $2}' "$OUT/time-$label.txt")"
        rss="$(awk -F': ' '/Maximum resident set size/ {printf "%.0f", $2/1024}' "$OUT/time-$label.txt")"
        vol="$(awk -F': ' '/Voluntary context switches/ {print $2}' "$OUT/time-$label.txt")"
        invol="$(awk -F': ' '/Involuntary context switches/ {print $2}' "$OUT/time-$label.txt")"
        sum=""; same=""
        if [[ -s "$OUT/output-$label.bin" ]]; then
            sum="$(md5sum "$OUT/output-$label.bin" | cut -d' ' -f1)"
            [[ -n "$first_md5" ]] || first_md5="$sum"
            [[ "$sum" == "$first_md5" ]] && same=yes || same=NO
        fi
        echo "$config,$run,${OMP_NUM_THREADS:-default},${OMP_PROC_BIND:-none},${OMP_PLACES:-none},$wall,$cpu,$rss,$vol,$invol,$sum,$same,$code" >> "$SUMMARY"
        echo "    wall ${wall}s  cpu ${cpu}%  max RSS ${rss} MB  same output: ${same:-n/a}  exit $code"
    done
done

echo; echo "Summary: $SUMMARY"; column -s, -t "$SUMMARY" 2>/dev/null || cat "$SUMMARY"
if awk -F, 'NR>1 && $12=="NO" {found=1} END {exit !found}' "$SUMMARY"; then
    echo "WARNING: at least one output differs from the first run. Thread settings must not change results."
fi
