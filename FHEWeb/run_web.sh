#!/usr/bin/env bash
# Starts the web page for scenario 1.   Usage: ./run_web.sh [port]     (default 8080)
# HOST=127.0.0.1 keeps it local. Open it with http://<this machine>:<port>/
set -Eeuo pipefail
HERE="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
PORT="${1:-${PORT:-8080}}"
PY="${FHE_WEB_PYTHON:-/home/ubuntu/HE/.venv-fhe/bin/python}"
[[ -x "$PY" ]] || PY="$(command -v python3)"
export FHE_WEB_PYTHON="$PY"
echo "Runs are written to ${FHE_WEB_RUNS:-/home/ubuntu/HE/web_runs}. Stop with Ctrl+C."
exec "$PY" "$HERE/server.py" --host "${HOST:-0.0.0.0}" --port "$PORT"
