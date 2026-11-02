#!/usr/bin/env python3
"""Summarises fhe-benchmark-timeline.csv files of a staged run, per stage.

Usage: summarize_timeline.py <run-directory | timeline.csv> [...]

For every stage label it prints the mean and peak CPU use of the FHEServer process and of the
whole machine (percent of all online CPUs) and the mean and peak resident memory. Mean process
CPU well below 100% means the CPUs are not all busy, so more parallelism could help.
"""
import csv
import statistics
import sys
from collections import OrderedDict
from pathlib import Path


def find_files(arguments):
    files = []
    for argument in arguments:
        path = Path(argument)
        if path.is_dir():
            files.extend(sorted(path.rglob("fhe-benchmark-timeline.csv")))
        elif path.is_file():
            files.append(path)
    return files


def read_rows(files):
    rows = []
    for file in files:
        with file.open(newline="") as handle:
            for row in csv.DictReader(handle):
                rows.append({
                    "stage": row["stage"] or "(none)",
                    "process": float(row["process_cpu_percent"]),
                    "system": float(row["system_busy_percent"]),
                    "rss_gb": int(row["rss_kb"]) / 1048576.0,
                })
    return rows


def main(arguments):
    files = find_files(arguments)
    if not files:
        print("No fhe-benchmark-timeline.csv found.")
        return 1
    rows = read_rows(files)
    stages = OrderedDict()
    for row in rows:
        stages.setdefault(row["stage"], []).append(row)
    print(f"Timeline samples: {len(rows)} from {len(files)} file(s)")
    header = f"{'stage':32} {'n':>5} {'proc CPU mean':>14} {'proc CPU max':>13} {'machine busy':>13} {'RSS mean GB':>12} {'RSS max GB':>11}"
    print(header)
    print("-" * len(header))
    for stage, items in stages.items():
        proc = [item["process"] for item in items]
        system = [item["system"] for item in items]
        rss = [item["rss_gb"] for item in items]
        print(f"{stage:32} {len(items):5d} {statistics.mean(proc):13.1f}% {max(proc):12.1f}% "
              f"{statistics.mean(system):12.1f}% {statistics.mean(rss):12.2f} {max(rss):11.2f}")
    overall = statistics.mean(row["process"] for row in rows)
    print(f"\nOverall mean process CPU: {overall:.1f}% of all online CPUs")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]) if len(sys.argv) > 1 else print(__doc__) or 2)
