#!/usr/bin/env bash
set -Eeuo pipefail

# Runs one infer_batch configuration on a fixed set of 16 encrypted images and records its time,
# memory and result md5. The md5 of the first ten images is compared with the 10-image result of
# the stable build; the first configuration that runs here becomes the reference for the rest.
#
# Usage: ./run_config_test.sh <label> <workers> [server_build]
# Other settings come from the environment (FHE_WORKER_PIN, FHE_INNER_THREADS, OMP_*).

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
WORKSPACE="$(cd -- "$SCRIPT_DIR/.." && pwd -P)"
BACKEND="${FHE_BATCH_BACKEND_ROOT:-$WORKSPACE/FHEBackend-batch-limit}"
DATASET="$WORKSPACE/LowMemoryFHEWeaponResNet20_v1/training/data/val"
LABEL="$1"; WORKERS="$2"; BUILD="${3:-build-opt2}"; KEYSET="${FHE_SWEEP_KEYSET:-1}"
STABLE="$SCRIPT_DIR/results/parallel_check_20261102_183908/ten_images_workers_10"
ROOT="$SCRIPT_DIR/results/config_tests"
OUT="$ROOT/$LABEL"
IMAGE_COUNT="${FHE_TEST_IMAGES:-16}"

die() { echo "Error: $*" >&2; exit 1; }
[[ ! -e "$OUT" ]] || die "$OUT already exists"
[[ -x "$BACKEND/FHEServer/$BUILD/FHEServer" ]] || die "missing FHEServer in $BUILD"
if pgrep -f '(^|/)FHEServer (infer|infer_batch) ' >/dev/null; then die "another inference is running"; fi
exec 9>"$SCRIPT_DIR/batch_test.lock"; flock -n 9 || die "batch_test.lock is held"
mkdir -p "$OUT/results" "$ROOT/inputs"

for n in 01 02 03 04 05 06 07 08 09 10; do
    [[ -s "$ROOT/inputs/$n.bin" ]] || cp "$STABLE/inputs/$n.bin" "$ROOT/inputs/$n.bin"
done
extra=(Handgun/2007_0.png Handgun/2008_0.png Handgun/2009_0.png Knife/4084_0.png Knife/4085_0.png Knife/4086_0.png)
index=10
for relative in "${extra[@]}"; do
    index=$((index+1)); printf -v name '%02d' "$index"
    if [[ ! -s "$ROOT/inputs/$name.bin" ]]; then
        (cd "$BACKEND/FHEClient/build"; ./FHEClient encrypt "$KEYSET" "$DATASET/$relative" "$ROOT/inputs/$name.bin") >/dev/null
    fi
done

: > "$OUT/manifest.tsv"
for ((i=1; i<=IMAGE_COUNT; i++)); do
    printf -v name '%02d' "$i"
    printf '%s\t%s\n' "$ROOT/inputs/$name.bin" "$OUT/results/$name.bin" >> "$OUT/manifest.tsv"
done

export FHE_PROFILE=1 FHE_PROFILE_DIR="$OUT/benchmark" FHE_IMAGE_PARALLEL="$WORKERS"
env | grep -E '^(FHE_|OMP_|GOMP_|TCMALLOC_)' | sort > "$OUT/environment.txt"
cat /sys/kernel/mm/transparent_hugepage/enabled >> "$OUT/environment.txt"
ldd "$BACKEND/FHEServer/$BUILD/FHEServer" | grep -E 'OPENFHEpke|gomp|libomp|tcmalloc' >> "$OUT/environment.txt"

echo "[$(date +%T)] START $LABEL: $IMAGE_COUNT images, $WORKERS workers, build $BUILD"
start="$(date +%s.%N)"
(cd "$BACKEND/FHEServer/$BUILD"; FHE_BINARY_WEIGHTS=1 ./FHEServer infer_batch "$KEYSET" \
    "$OUT/manifest.tsv" "$OUT/checkpoints" "$OUT/metrics.tsv" 1) 2>&1 | tee "$OUT/server.log"
exit_code=${PIPESTATUS[0]}
end="$(date +%s.%N)"
[[ "$exit_code" == 0 ]] || die "FHEServer exited with $exit_code"
rm -rf "$OUT/checkpoints"

# md5 comparison. reference.md5 holds the first result seen for each image from the stable build
# (01-10) or from the first configuration tested here (11-16).
reference="$ROOT/reference.md5"
[[ -f "$reference" ]] || for n in 01 02 03 04 05 06 07 08 09 10; do
    echo "$n $(md5sum "$STABLE/results/$n.bin" | cut -d' ' -f1)" >> "$reference"
done
same=0; different=0; added=0
for ((i=1; i<=IMAGE_COUNT; i++)); do
    printf -v name '%02d' "$i"
    actual="$(md5sum "$OUT/results/$name.bin" | cut -d' ' -f1)"
    expected="$(awk -v n="$name" '$1==n {print $2}' "$reference")"
    if [[ -z "$expected" ]]; then
        echo "$name $actual" >> "$reference"; added=$((added+1))
        echo "image $name: new reference"
    elif [[ "$actual" == "$expected" ]]; then
        same=$((same+1)); echo "image $name: identical"
    else
        different=$((different+1)); echo "image $name: DIFFERENT"
    fi
done | tee "$OUT/md5-comparison.txt"
same=$(grep -c identical "$OUT/md5-comparison.txt" || true)
different=$(grep -c DIFFERENT "$OUT/md5-comparison.txt" || true)

python3 - "$OUT" "$LABEL" "$WORKERS" "$start" "$end" "$IMAGE_COUNT" "$same" "$different" "$ROOT/summary.tsv" <<'PY'
import csv, os, sys
out, label, workers, start, end, images, same, different, summary = sys.argv[1:]
wall = float(end) - float(start)
rows = list(csv.DictReader(open(os.path.join(out, "benchmark", "fhe-benchmark-timeline.csv"))))
cpu = [float(r["process_cpu_percent"]) for r in rows if r["process_cpu_percent"]]
peak = max(int(r["rss_kb"]) for r in rows) / 1048576
swap = 0.0
for line in open(os.path.join(out, "benchmark", "fhe-benchmark.md")):
    if line.startswith("| Peak swap"):
        swap = int(line.split("|")[2].split()[0]) / 1024
header = "label\tworkers\timages\twall_s\ts_per_image\tmean_cpu_pct\tpeak_rss_gib\tpeak_swap_mib\tmd5_same\tmd5_different\n"
line = f"{label}\t{workers}\t{images}\t{wall:.1f}\t{wall/int(images):.1f}\t{sum(cpu)/len(cpu):.1f}\t{peak:.2f}\t{swap:.0f}\t{same}\t{different}\n"
new = not os.path.exists(summary)
with open(summary, "a") as handle:
    if new: handle.write(header)
    handle.write(line)
print(header + line, end="")
PY
echo "[$(date +%T)] END $LABEL"
