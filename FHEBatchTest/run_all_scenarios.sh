#!/usr/bin/env bash
set -Euo pipefail
# Runs the three scenarios one after the other, with no input needed.
# Takes about 6 h 15 min. Run it inside tmux, so closing the terminal does not stop it.
# Logs: one folder per scenario under FINAL_RUN_ROOT (default /home/ubuntu/HE/final_run_logs).

cd -- "$(dirname -- "${BASH_SOURCE[0]}")" || exit 1
unset DEMO_PAUSE
for scenario in scenario1_single.sh scenario2_batch10.sh scenario3_full190.sh; do
    echo "===== $scenario started at $(date '+%Y-%m-%d %H:%M:%S') ====="
    if ! bash "./$scenario"; then
        echo "ERROR: $scenario failed, the remaining scenarios were not started." >&2
        exit 1
    fi
    echo "===== $scenario finished at $(date '+%Y-%m-%d %H:%M:%S') ====="
done
echo "All three scenarios finished."
