#!/usr/bin/env bash
# Shared helpers for demo_single.sh and demo_batch10.sh. Source this file, do not run it.

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
WORKSPACE="$(cd -- "$SCRIPT_DIR/.." && pwd -P)"
BACKEND="${FHE_BATCH_BACKEND_ROOT:-$WORKSPACE/FHEBackend-batch-limit}"
DATASET="$WORKSPACE/LowMemoryFHEWeaponResNet20_v1/training/data/val"
KEYSET="${FHE_DEMO_KEYSET:-1}"
BUILD="${FHE_SERVER_BUILD:-build-opt}"
CLIENT_BIN="$BACKEND/FHEClient/build/FHEClient"
SERVER_DIR="$BACKEND/FHEServer/$BUILD"
SERVER_BIN="$SERVER_DIR/FHEServer"
CLIENT_KEYS="$BACKEND/FHEClient/keys_exp${KEYSET}"
SERVER_KEYS="$BACKEND/FHEServer/keys_exp${KEYSET}"

# DEMO_PAUSE=1 waits for Enter between scenes (useful while recording). Default: short pause.
DEMO_PAUSE="${DEMO_PAUSE:-0}"
DEMO_DELAY="${DEMO_DELAY:-3}"

bold() { printf '\033[1m%s\033[0m\n' "$*"; }
scene() {  # scene <number> <title>
    echo; echo "================================================================"
    bold "  CẢNH $1: $2"
    echo "================================================================"
}
note() { printf '  \033[36m> %s\033[0m\n' "$*"; }
stamp() { printf '  [%s] %s\n' "$(date +%T)" "$*"; }
pause() {
    if [[ "$DEMO_PAUSE" == "1" ]]; then read -r -p "  (Enter để tiếp tục) " _; else sleep "$DEMO_DELAY"; fi
}
die() { echo "Lỗi: $*" >&2; exit 1; }

check_environment() {
    [[ -x "$CLIENT_BIN" && -x "$SERVER_BIN" ]] || die "thiếu FHEClient hoặc FHEServer ($BUILD)"
    [[ -f "$CLIENT_KEYS/secret-key.txt" ]] || die "client không có khóa bí mật $CLIENT_KEYS"
    [[ ! -f "$SERVER_KEYS/secret-key.txt" ]] || die "server đang chứa khóa bí mật, dừng lại"
    if pgrep -f '(^|/)FHEServer (infer|infer_batch) ' >/dev/null; then die "đang có một lần suy luận khác chạy"; fi
    exec 9>"$SCRIPT_DIR/batch_test.lock"; flock -n 9 || die "batch_test.lock đang bị giữ"
    local avail; avail=$(awk '/MemAvailable:/ {print int($2/1048576)}' /proc/meminfo)
    (( avail >= 20 )) || die "chỉ còn $avail GiB RAM trống, cần ít nhất 20 GiB"
}

show_security_split() {
    note "Khóa bí mật chỉ nằm ở phía client:"
    echo "    client: $(ls "$CLIENT_KEYS" | tr '\n' ' ')"
    echo "    server: $(ls "$SERVER_KEYS" | tr '\n' ' ')"
    note "Server không có secret-key.txt nên không thể giải mã bất cứ thứ gì."
}

# Background CPU/RAM sampler written to a file and printed as a one-line status every 30 s.
start_monitor() {  # start_monitor <csv-file>
    MONITOR_CSV="$1"; echo "time,cpu_busy_percent,ram_used_gib,swap_used_mib" > "$MONITOR_CSV"
    (
        exec 9>&-  # Its sleep would otherwise keep batch_test.lock after the demo ends.
        while true; do
            read -r _ u1 n1 s1 i1 w1 q1 sq1 _ < /proc/stat; sleep 1
            read -r _ u2 n2 s2 i2 w2 q2 sq2 _ < /proc/stat
            idle=$(( (i2+w2) - (i1+w1) )); total=$(( (u2+n2+s2+i2+w2+q2+sq2) - (u1+n1+s1+i1+w1+q1+sq1) ))
            cpu=$(( total > 0 ? 100 * (total - idle) / total : 0 ))
            ram=$(awk '/MemTotal:/ {t=$2} /MemAvailable:/ {a=$2} END {printf "%.1f", (t-a)/1048576}' /proc/meminfo)
            swap=$(awk '/SwapTotal:/ {t=$2} /SwapFree:/ {f=$2} END {printf "%d", (t-f)/1024}' /proc/meminfo)
            echo "$(date +%T),$cpu,$ram,$swap" >> "$MONITOR_CSV"
            printf '  [monitor %s] CPU %s%%  RAM dùng %s GiB  swap %s MiB\n' "$(date +%T)" "$cpu" "$ram" "$swap" >&2
            sleep 29
        done
    ) &
    MONITOR_PID=$!
    trap 'kill ${MONITOR_PID:-} 2>/dev/null || true' EXIT
}
stop_monitor() { kill "${MONITOR_PID:-}" 2>/dev/null || true; wait "${MONITOR_PID:-}" 2>/dev/null || true; }
