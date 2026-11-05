#!/usr/bin/env bash
# Shared helpers for the three final-run scenarios. Source this file, do not run it.
#
# Every run gets its own folder under FINAL_RUN_ROOT, holding all of its logs.

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
WORKSPACE="$(cd -- "$SCRIPT_DIR/.." && pwd -P)"
BACKEND="${FHE_BATCH_BACKEND_ROOT:-$WORKSPACE/FHEBackend-batch-limit}"
DATASET="$WORKSPACE/LowMemoryFHEWeaponResNet20_v1/training/data/val"
KEYSET="${FHE_DEMO_KEYSET:-1}"
BUILD="${FHE_SERVER_BUILD:-build-opt}"
CLIENT_DIR="$BACKEND/FHEClient/build"
CLIENT_BIN="$CLIENT_DIR/FHEClient"
SERVER_DIR="$BACKEND/FHEServer/$BUILD"
SERVER_BIN="$SERVER_DIR/FHEServer"
CLIENT_KEYS="$BACKEND/FHEClient/keys_exp${KEYSET}"
SERVER_KEYS="$BACKEND/FHEServer/keys_exp${KEYSET}"
FINAL_RUN_ROOT="${FINAL_RUN_ROOT:-/home/ubuntu/HE/final_run_logs}"
TOOLS="$SCRIPT_DIR/scenario_tools.py"

# DEMO_PAUSE=1 waits for Enter between scenes. Otherwise scenes are DEMO_DELAY seconds apart.
DEMO_PAUSE="${DEMO_PAUSE:-0}"
DEMO_DELAY="${DEMO_DELAY:-3}"

bold() { printf '\033[1m%s\033[0m\n' "$*"; }
scene() {  # scene <number> <title>
    echo; echo "================================================================"
    bold "  SCENE $1: $2"
    echo "================================================================"
}
note() { printf '  \033[36m> %s\033[0m\n' "$*"; }
stamp() { printf '  [%s] %s\n' "$(date +%T)" "$*"; }
pause() {
    # Reads from the terminal because stdout and stderr may go through tee.
    if [[ "$DEMO_PAUSE" == "1" ]]; then read -r -p "  (Press Enter to continue) " _ </dev/tty; else sleep "$DEMO_DELAY"; fi
}
die() { echo "ERROR: $*" >&2; exit 1; }
elapsed_between() { awk -v a="$1" -v b="$2" 'BEGIN {printf "%.1f", b-a}'; }

check_environment() {  # check_environment <minimum free GiB>
    [[ -x "$CLIENT_BIN" && -x "$SERVER_BIN" ]] || die "FHEClient or FHEServer ($BUILD) is missing"
    [[ -f "$CLIENT_KEYS/secret-key.txt" ]] || die "the client has no secret key in $CLIENT_KEYS"
    [[ ! -f "$SERVER_KEYS/secret-key.txt" ]] || die "the server folder holds a secret key, stopping"
    if pgrep -x FHEServer >/dev/null; then die "another inference is already running"; fi
    exec 9>"$SCRIPT_DIR/batch_test.lock"; flock -n 9 || die "batch_test.lock is held by another run"
    local available; available=$(awk '/MemAvailable:/ {print int($2/1048576)}' /proc/meminfo)
    (( available >= $1 )) || die "only $available GiB of RAM is free, at least $1 GiB is needed"
}

# Creates the run folder and points <root>/latest at it. Sets RUN.
new_run() {  # new_run <folder prefix>
    mkdir -p "$FINAL_RUN_ROOT"
    RUN="$FINAL_RUN_ROOT/${1}_$(date +%Y%m%d_%H%M%S)"
    mkdir -p "$RUN"
    ln -sfn "$(basename "$RUN")" "$FINAL_RUN_ROOT/latest"
}

write_environment() {  # write_environment <file>
    {
        echo "Date: $(date '+%Y-%m-%d %H:%M:%S %Z')"
        echo "Host: $(hostname)"
        echo "Commit: $(git -C "$BACKEND" rev-parse HEAD 2>/dev/null) on $(git -C "$BACKEND" rev-parse --abbrev-ref HEAD 2>/dev/null)"
        echo "Uncommitted files: $(git -C "$BACKEND" status --short 2>/dev/null | wc -l)"
        echo "Server build: $BUILD"
        echo "Keyset: keys_exp$KEYSET"
        echo; echo "== CPU =="; lscpu
        echo; echo "== Memory =="; free -h
        echo; echo "== Disk =="; df -h "$SCRIPT_DIR" "$FINAL_RUN_ROOT"
        echo; echo "== Kernel =="; uname -a
        echo "Transparent huge pages: $(cat /sys/kernel/mm/transparent_hugepage/enabled 2>/dev/null)"
        echo; echo "== Linked libraries (FHEServer) =="; ldd "$SERVER_BIN"
        echo; echo "== Settings =="; env | grep -E '^(FHE_|OMP_|GOMP_|DEMO_)' | sort
    } > "$1" 2>&1
}

# Samples CPU, RAM, cores and threads. The collector must not inherit the lock.
start_collector() {  # start_collector <folder> <interval seconds>
    python3 "$TOOLS" collect --directory "$1" --interval "$2" 9>&- &
    COLLECTOR_PID=$!
    trap 'kill "${COLLECTOR_PID:-}" 2>/dev/null || true' EXIT
}
stop_collector() {
    kill "${COLLECTOR_PID:-}" 2>/dev/null || true
    wait "${COLLECTOR_PID:-}" 2>/dev/null || true
}

show_machine() {
    echo "  Machine: $(lscpu | awk -F: '/^Model name/ {gsub(/^ +/,"",$2); print $2}'), $(nproc) CPUs, $(awk '/MemTotal:/ {printf "%.0f", $2/1048576}' /proc/meminfo) GiB RAM"
}

show_security_split() {
    note "The secret key exists only on the client side:"
    echo "    client has secret-key.txt: $([[ -f "$CLIENT_KEYS/secret-key.txt" ]] && echo yes || echo no)"
    echo "    server has secret-key.txt: $([[ -f "$SERVER_KEYS/secret-key.txt" ]] && echo yes || echo no)"
    note "The server holds evaluation keys only, so it cannot decrypt anything."
}

# Sends stdout and stderr to the screen and console.log. fd 3 stays on the real screen for views
# that write console.log themselves.
capture_console() {  # capture_console <console.log>
    exec 3>&1
    exec > >(tee -a "$1" 9>&-) 2>&1
    TEE_PID=$!
}
# Waits until tee has printed everything, so the shell prompt comes after the last line.
finish_console() {
    exec 1>&3 2>&3
    wait "${TEE_PID:-}" 2>/dev/null || true
}
# Lets tee finish printing before another writer uses the screen.
flush_console() { sleep 0.3; }

write_info() {  # write_info <run folder> key=value ...
    local run="$1"; shift
    printf '%s\n' "$@" >> "$run/run_info.txt"
}
