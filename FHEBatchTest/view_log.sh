#!/usr/bin/env bash
# Shows the logs of a final run. Works while the run is going and after it has finished.
# Usage:    ./view_log.sh <what> [--run <folder or folder name>]
#   summary           the results and the list of files
#   console           what the run displays on screen, updated live
#   steps             every traced step, updated live
#   threads           load per thread group in the latest sample
#   threads-live      the same, refreshed every 5 seconds
#   resources         CPU, RAM and swap samples, updated live
#   image <name>      the step log of one image, for example: image 2003_0
#   list              the files of the run
#   dashboard         three panes in tmux: console, threads, resources
# Without --run it uses the latest run. Press Ctrl+C to stop watching; the run keeps going.
exec python3 "$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)/scenario_tools.py" show "$@"
