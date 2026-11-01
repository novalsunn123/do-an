#!/usr/bin/env python3
"""Aggregate one staged validation run into benchmark files, optionally against a baseline.

Usage:
    aggregate_benchmark.py <run-dir> [--baseline <run-dir>]

Reads <run-dir>/results.csv and <run-dir>/benchmark/batch-*/fhe-benchmark.json, then writes
benchmark_summary.json, benchmark_summary.md and benchmark_per_image.csv under
<run-dir>/benchmark/. Standard library only.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import sys
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 1
CLASSES = ("Handgun", "Knife")
# Host fields that must match before timing can be compared between two runs.
COMPARABLE_HOST_FIELDS = ("cpu_model", "logical_cpus", "memory_total_kb")


def wilson_interval(successes: int, total: int, z: float = 1.959964) -> tuple[float, float]:
    """Return the Wilson score interval, in percent, for a binomial proportion."""
    if total == 0:
        return (0.0, 0.0)
    proportion = successes / total
    denominator = 1 + z * z / total
    centre = proportion + z * z / (2 * total)
    margin = z * math.sqrt(proportion * (1 - proportion) / total + z * z / (4 * total * total))
    return (100 * (centre - margin) / denominator, 100 * (centre + margin) / denominator)


def mcnemar_exact_p(only_baseline_correct: int, only_candidate_correct: int) -> float:
    """Two-sided exact McNemar p-value from the discordant pair counts."""
    discordant = only_baseline_correct + only_candidate_correct
    if discordant == 0:
        return 1.0
    smaller = min(only_baseline_correct, only_candidate_correct)
    tail = sum(math.comb(discordant, k) for k in range(smaller + 1)) / 2**discordant
    return min(1.0, 2 * tail)


def read_results(run_dir: Path) -> list[dict[str, str]]:
    path = run_dir / "results.csv"
    if not path.is_file():
        raise FileNotFoundError(f"Missing results file: {path}")
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def read_batch_reports(run_dir: Path) -> list[dict[str, Any]]:
    reports = []
    for path in sorted((run_dir / "benchmark").glob("batch-*/fhe-benchmark.json")):
        with path.open(encoding="utf-8") as handle:
            report = json.load(handle)
        report["_directory"] = path.parent.name
        reports.append(report)
    return reports


def _as_float(row: dict[str, str], key: str) -> float | None:
    value = row.get(key, "")
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def summarize_accuracy(rows: list[dict[str, str]]) -> dict[str, Any]:
    valid = [row for row in rows if row.get("status") == "ok"]
    correct = sum(row.get("correct") == "1" for row in valid)
    low, high = wilson_interval(correct, len(valid))
    per_class = {}
    confusion = {truth: {predicted: 0 for predicted in CLASSES} for truth in CLASSES}
    for class_name in CLASSES:
        members = [row for row in valid if row.get("true_class") == class_name]
        hits = sum(row.get("correct") == "1" for row in members)
        per_class[class_name] = {
            "correct": hits,
            "valid": len(members),
            "accuracy_percent": 100 * hits / len(members) if members else None,
        }
    for row in valid:
        if row.get("true_class") in confusion and row.get("prediction") in CLASSES:
            confusion[row["true_class"]][row["prediction"]] += 1
    return {
        "attempted": len(rows),
        "valid": len(valid),
        "correct": correct,
        "decrypt_errors": sum(row.get("status") == "decrypt_error" for row in rows),
        "accuracy_percent": 100 * correct / len(valid) if valid else None,
        "accuracy_wilson_95_percent": [low, high],
        "per_class": per_class,
        "confusion": confusion,
    }


def summarize_timing(rows: list[dict[str, str]]) -> dict[str, Any]:
    metrics = {}
    for key in ("amortized_inference_seconds", "circuit_seconds", "layer1_seconds", "layer2_seconds",
                "layer3_seconds", "final_seconds", "encrypt_seconds", "decrypt_seconds"):
        values = [value for value in (_as_float(row, key) for row in rows) if value is not None]
        metrics[key] = {
            "count": len(values),
            "average": sum(values) / len(values) if values else None,
            "minimum": min(values) if values else None,
            "maximum": max(values) if values else None,
        }
    return metrics


def summarize_operations(reports: list[dict[str, Any]]) -> dict[str, Any]:
    """Add per-batch operation counters; percentages use the summed inference time."""
    total_infer = sum(report["totals"].get("total_infer_seconds") or 0.0 for report in reports)
    images = sum(report["totals"].get("image_count") or 0 for report in reports)
    combined: dict[str, dict[str, float]] = {}
    for report in reports:
        for name, stats in report.get("operations", {}).items():
            entry = combined.setdefault(name, {"count": 0, "total_seconds": 0.0, "maximum_seconds": 0.0})
            entry["count"] += stats["count"]
            entry["total_seconds"] += stats["total_seconds"]
            entry["maximum_seconds"] = max(entry["maximum_seconds"], stats["maximum_seconds"])
    for entry in combined.values():
        entry["average_seconds"] = entry["total_seconds"] / entry["count"] if entry["count"] else None
        entry["percent_of_total_infer"] = 100 * entry["total_seconds"] / total_infer if total_infer else None
        entry["seconds_per_image"] = entry["total_seconds"] / images if images else None
        entry["count_per_image"] = entry["count"] / images if images else None
    return combined


def summarize_reports(reports: list[dict[str, Any]]) -> dict[str, Any]:
    totals = [report["totals"] for report in reports]
    resources = [report["resources"] for report in reports]
    counters: dict[str, int] = {}
    for report in reports:
        for name, value in report.get("counters", {}).items():
            counters[name] = counters.get(name, 0) + value
    images = sum(item.get("image_count") or 0 for item in totals)

    def total_of(key: str) -> float:
        return sum(item.get(key) or 0.0 for item in totals)

    return {
        "batches": len(reports),
        "images": images,
        "total_infer_seconds": total_of("total_infer_seconds"),
        "infer_seconds_per_image": total_of("total_infer_seconds") / images if images else None,
        "key_and_context_load_seconds": total_of("key_and_context_load_seconds"),
        "checkpoint_io_seconds": total_of("checkpoint_io_seconds"),
        "compute_seconds": total_of("compute_seconds"),
        "unattributed_seconds": total_of("unattributed_seconds"),
        "peak_rss_kb": max((item.get("peak_rss_kb") or 0 for item in resources), default=0),
        "peak_swap_kb": max((item.get("peak_swap_kb") or 0 for item in resources), default=0),
        "counters": counters,
        "operations": summarize_operations(reports),
    }


def describe_run(reports: list[dict[str, Any]]) -> dict[str, Any]:
    if not reports:
        return {}
    first = reports[0]
    return {
        "commit": first.get("commit"),
        "branch": first.get("branch"),
        "host": first.get("host", {}),
        "environment": first.get("environment", {}),
        "run": first.get("run", {}),
    }


def comparison_blockers(baseline: dict[str, Any], candidate: dict[str, Any],
                        baseline_rows: list[dict[str, str]],
                        candidate_rows: list[dict[str, str]]) -> list[str]:
    """Return the reasons two runs must not be compared. Empty means comparable."""
    blockers = []
    base_info, cand_info = baseline["configuration"], candidate["configuration"]
    if not base_info or not cand_info:
        blockers.append("a run has no fhe-benchmark.json files")
    else:
        for field in COMPARABLE_HOST_FIELDS:
            left, right = base_info["host"].get(field), cand_info["host"].get(field)
            if left != right:
                blockers.append(f"host.{field} differs: {left!r} vs {right!r}")
        for field in ("keyset", "ring_dimension", "towers_q", "relu_degree", "level_budget"):
            left, right = base_info["run"].get(field), cand_info["run"].get(field)
            if left != right:
                blockers.append(f"run.{field} differs: {left!r} vs {right!r}")
    base_images = {row["image"] for row in baseline_rows}
    cand_images = {row["image"] for row in candidate_rows}
    if base_images != cand_images:
        blockers.append(
            f"image sets differ: {len(base_images - cand_images)} only in baseline, "
            f"{len(cand_images - base_images)} only in candidate")
    return blockers


def _percent_change(baseline: float | None, candidate: float | None) -> float | None:
    if baseline in (None, 0) or candidate is None:
        return None
    return 100 * (candidate - baseline) / baseline


def compare_runs(baseline: dict[str, Any], candidate: dict[str, Any],
                 baseline_rows: list[dict[str, str]],
                 candidate_rows: list[dict[str, str]]) -> dict[str, Any]:
    blockers = comparison_blockers(baseline, candidate, baseline_rows, candidate_rows)
    if blockers:
        return {"comparable": False, "blockers": blockers}

    base_by_image = {row["image"]: row for row in baseline_rows}
    changed, logit_differences = [], []
    only_baseline, only_candidate = 0, 0
    for row in candidate_rows:
        base = base_by_image[row["image"]]
        if base.get("prediction") != row.get("prediction"):
            changed.append({"image": row["image"], "true_class": row.get("true_class"),
                            "baseline": base.get("prediction"), "candidate": row.get("prediction")})
        if base.get("correct") == "1" and row.get("correct") == "0":
            only_baseline += 1
        elif base.get("correct") == "0" and row.get("correct") == "1":
            only_candidate += 1
        for key in ("handgun_logit", "knife_logit"):
            left, right = _as_float(base, key), _as_float(row, key)
            if left is not None and right is not None:
                logit_differences.append(abs(left - right))

    base_metrics, cand_metrics = baseline["metrics"], candidate["metrics"]
    operations = {}
    for name in sorted(set(base_metrics["operations"]) | set(cand_metrics["operations"])):
        left = base_metrics["operations"].get(name, {})
        right = cand_metrics["operations"].get(name, {})
        operations[name] = {
            "baseline_seconds_per_image": left.get("seconds_per_image"),
            "candidate_seconds_per_image": right.get("seconds_per_image"),
            "change_percent": _percent_change(left.get("seconds_per_image"), right.get("seconds_per_image")),
            "baseline_count_per_image": left.get("count_per_image"),
            "candidate_count_per_image": right.get("count_per_image"),
        }
    return {
        "comparable": True,
        "blockers": [],
        "infer_seconds_per_image": {
            "baseline": base_metrics["infer_seconds_per_image"],
            "candidate": cand_metrics["infer_seconds_per_image"],
            "change_percent": _percent_change(base_metrics["infer_seconds_per_image"],
                                              cand_metrics["infer_seconds_per_image"]),
        },
        "peak_rss_kb": {
            "baseline": base_metrics["peak_rss_kb"],
            "candidate": cand_metrics["peak_rss_kb"],
            "change_percent": _percent_change(base_metrics["peak_rss_kb"], cand_metrics["peak_rss_kb"]),
        },
        "accuracy_percent": {
            "baseline": baseline["accuracy"]["accuracy_percent"],
            "candidate": candidate["accuracy"]["accuracy_percent"],
        },
        "changed_predictions": changed,
        "mcnemar": {
            "only_baseline_correct": only_baseline,
            "only_candidate_correct": only_candidate,
            "exact_p_value": mcnemar_exact_p(only_baseline, only_candidate),
        },
        "max_absolute_logit_difference": max(logit_differences) if logit_differences else None,
        "operations": operations,
    }


def build_summary(run_dir: Path, baseline_dir: Path | None = None) -> dict[str, Any]:
    rows = read_results(run_dir)
    reports = read_batch_reports(run_dir)
    summary: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "run_directory": str(run_dir),
        "configuration": describe_run(reports),
        "accuracy": summarize_accuracy(rows),
        "timing": summarize_timing(rows),
        "metrics": summarize_reports(reports),
    }
    if baseline_dir is not None:
        baseline_rows = read_results(baseline_dir)
        baseline_reports = read_batch_reports(baseline_dir)
        baseline = {
            "configuration": describe_run(baseline_reports),
            "accuracy": summarize_accuracy(baseline_rows),
            "metrics": summarize_reports(baseline_reports),
        }
        summary["baseline_directory"] = str(baseline_dir)
        summary["comparison"] = compare_runs(baseline, summary, baseline_rows, rows)
    return summary


def _format(value: Any, digits: int = 3) -> str:
    if value is None:
        return "—"
    return f"{value:.{digits}f}" if isinstance(value, float) else str(value)


def render_markdown(summary: dict[str, Any]) -> str:
    accuracy = summary["accuracy"]
    metrics = summary["metrics"]
    low, high = accuracy["accuracy_wilson_95_percent"]
    lines = [
        "# Benchmark summary", "",
        "| Metric | Value |", "|---|---:|",
        f"| Images attempted | {accuracy['attempted']} |",
        f"| Accuracy | {accuracy['correct']}/{accuracy['valid']} "
        f"({_format(accuracy['accuracy_percent'], 2)}%) |",
        f"| Accuracy, Wilson 95% interval | {low:.2f}% to {high:.2f}% |",
        f"| Decrypt errors | {accuracy['decrypt_errors']} |",
        f"| Inference per image | {_format(metrics['infer_seconds_per_image'])} s |",
        f"| Key and context loading, total | {_format(metrics['key_and_context_load_seconds'])} s |",
        f"| Ciphertext file I/O, total | {_format(metrics['checkpoint_io_seconds'])} s |",
        f"| Peak RSS | {metrics['peak_rss_kb']} kB |",
        f"| Peak swap | {metrics['peak_swap_kb']} kB |", "",
        "## Per class", "",
        "| Class | Correct | Valid | Accuracy |", "|---|---:|---:|---:|",
    ]
    for name, stats in accuracy["per_class"].items():
        lines.append(f"| {name} | {stats['correct']} | {stats['valid']} | "
                     f"{_format(stats['accuracy_percent'], 2)}% |")
    lines += ["", "## Time by operation", "",
              "| Operation | Per image | s per image | % of inference | Max s |",
              "|---|---:|---:|---:|---:|"]
    ordered = sorted(metrics["operations"].items(), key=lambda item: -item[1]["total_seconds"])
    for name, stats in ordered:
        lines.append(f"| {name} | {_format(stats['count_per_image'], 1)} | "
                     f"{_format(stats['seconds_per_image'])} | "
                     f"{_format(stats['percent_of_total_infer'], 2)} | "
                     f"{_format(stats['maximum_seconds'])} |")

    comparison = summary.get("comparison")
    if comparison is not None:
        lines += ["", "## Comparison with baseline", ""]
        if not comparison["comparable"]:
            lines.append("**Not comparable:**")
            lines += [f"- {reason}" for reason in comparison["blockers"]]
        else:
            infer = comparison["infer_seconds_per_image"]
            rss = comparison["peak_rss_kb"]
            mcnemar = comparison["mcnemar"]
            lines += [
                "| Metric | Baseline | Candidate | Change |", "|---|---:|---:|---:|",
                f"| Inference per image (s) | {_format(infer['baseline'])} | "
                f"{_format(infer['candidate'])} | {_format(infer['change_percent'], 2)}% |",
                f"| Peak RSS (kB) | {rss['baseline']} | {rss['candidate']} | "
                f"{_format(rss['change_percent'], 2)}% |",
                f"| Accuracy (%) | {_format(comparison['accuracy_percent']['baseline'], 2)} | "
                f"{_format(comparison['accuracy_percent']['candidate'], 2)} | — |", "",
                f"- Changed predictions: {len(comparison['changed_predictions'])}",
                f"- Max absolute logit difference: {_format(comparison['max_absolute_logit_difference'], 6)}",
                f"- McNemar exact p: {_format(mcnemar['exact_p_value'], 4)} "
                f"(only baseline correct {mcnemar['only_baseline_correct']}, "
                f"only candidate correct {mcnemar['only_candidate_correct']})", "",
                "| Operation | Baseline s/image | Candidate s/image | Change | Baseline count | Candidate count |",
                "|---|---:|---:|---:|---:|---:|",
            ]
            for name, stats in comparison["operations"].items():
                lines.append(
                    f"| {name} | {_format(stats['baseline_seconds_per_image'])} | "
                    f"{_format(stats['candidate_seconds_per_image'])} | "
                    f"{_format(stats['change_percent'], 2)}% | "
                    f"{_format(stats['baseline_count_per_image'], 1)} | "
                    f"{_format(stats['candidate_count_per_image'], 1)} |")
    return "\n".join(lines) + "\n"


def write_outputs(run_dir: Path, summary: dict[str, Any]) -> Path:
    output = run_dir / "benchmark"
    output.mkdir(parents=True, exist_ok=True)
    (output / "benchmark_summary.json").write_text(
        json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    (output / "benchmark_summary.md").write_text(render_markdown(summary), encoding="utf-8")
    rows = read_results(run_dir)
    with (output / "benchmark_per_image.csv").open("w", newline="", encoding="utf-8") as handle:
        if rows:
            writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
    return output


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("run_dir", type=Path)
    parser.add_argument("--baseline", type=Path, default=None)
    args = parser.parse_args(argv)
    try:
        summary = build_summary(args.run_dir, args.baseline)
        output = write_outputs(args.run_dir, summary)
    except (FileNotFoundError, KeyError, json.JSONDecodeError) as error:
        print(f"Cannot aggregate benchmark: {error}", file=sys.stderr)
        return 1
    print(f"Benchmark summary: {output / 'benchmark_summary.md'}")
    comparison = summary.get("comparison")
    if comparison is not None and not comparison["comparable"]:
        print("Runs are not comparable: " + "; ".join(comparison["blockers"]), file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
