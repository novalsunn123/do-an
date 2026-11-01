#!/usr/bin/env python3
"""Tests for aggregate_benchmark.py. Run: python3 -m unittest test_aggregate_benchmark"""

import csv
import json
import tempfile
import unittest
from pathlib import Path

import aggregate_benchmark as aggregate

FIELDS = ["image", "true_class", "handgun_logit", "knife_logit", "prediction", "correct",
          "batch_id", "encrypt_seconds", "batch_inference_seconds", "amortized_inference_seconds",
          "decrypt_seconds", "circuit_seconds", "layer1_seconds", "layer2_seconds",
          "layer3_seconds", "final_seconds", "status"]


def result(image, truth, prediction, handgun=1.0, knife=0.0, status="ok", seconds="100.0"):
    correct = "" if status != "ok" else ("1" if prediction == truth else "0")
    row = dict.fromkeys(FIELDS, "1.0")
    row.update(image=image, true_class=truth, prediction=prediction, correct=correct, status=status,
               handgun_logit=str(handgun), knife_logit=str(knife),
               amortized_inference_seconds=seconds)
    return row


def report(infer=200.0, images=2, cpu="cpu-a", keyset="keys_exp1", rotation_count=20):
    return {
        "commit": "abc", "branch": "test",
        "host": {"cpu_model": cpu, "logical_cpus": "16", "memory_total_kb": "1000"},
        "environment": {},
        "run": {"keyset": keyset, "ring_dimension": "65536", "towers_q": "24",
                "relu_degree": "59", "level_budget": "3,3"},
        "totals": {"image_count": images, "total_infer_seconds": infer,
                   "key_and_context_load_seconds": 40.0, "checkpoint_io_seconds": 10.0,
                   "compute_seconds": 145.0, "unattributed_seconds": 5.0},
        "resources": {"peak_rss_kb": 500, "peak_swap_kb": 0},
        "counters": {"mask_cache_hit": 4},
        "operations": {"rotation": {"count": rotation_count, "total_seconds": 20.0,
                                    "maximum_seconds": 2.0}},
    }


def write_run(root, name, rows, reports):
    run = Path(root) / name
    run.mkdir()
    with (run / "results.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    for index, item in enumerate(reports):
        directory = run / "benchmark" / f"batch-{index}"
        directory.mkdir(parents=True)
        (directory / "fhe-benchmark.json").write_text(json.dumps(item), encoding="utf-8")
    return run


class StatisticsTest(unittest.TestCase):
    def test_wilson_matches_published_value(self):
        low, high = aggregate.wilson_interval(172, 190)
        self.assertAlmostEqual(low, 85.5, delta=0.1)
        self.assertAlmostEqual(high, 93.9, delta=0.1)

    def test_wilson_handles_empty(self):
        self.assertEqual(aggregate.wilson_interval(0, 0), (0.0, 0.0))

    def test_mcnemar_exact(self):
        self.assertEqual(aggregate.mcnemar_exact_p(0, 0), 1.0)
        self.assertAlmostEqual(aggregate.mcnemar_exact_p(0, 5), 0.0625)
        self.assertAlmostEqual(aggregate.mcnemar_exact_p(3, 3), 1.0)


class SummaryTest(unittest.TestCase):
    def test_accuracy_ignores_decrypt_errors_and_builds_confusion(self):
        rows = [result("a", "Handgun", "Handgun"), result("b", "Knife", "Handgun"),
                result("c", "Knife", "DECRYPT_ERROR", status="decrypt_error")]
        accuracy = aggregate.summarize_accuracy(rows)
        self.assertEqual(accuracy["valid"], 2)
        self.assertEqual(accuracy["correct"], 1)
        self.assertEqual(accuracy["decrypt_errors"], 1)
        self.assertEqual(accuracy["confusion"]["Knife"]["Handgun"], 1)
        self.assertEqual(accuracy["per_class"]["Handgun"]["accuracy_percent"], 100.0)

    def test_metrics_add_across_batches(self):
        metrics = aggregate.summarize_reports([report(), report(infer=100.0, images=1)])
        self.assertEqual(metrics["images"], 3)
        self.assertEqual(metrics["total_infer_seconds"], 300.0)
        self.assertEqual(metrics["infer_seconds_per_image"], 100.0)
        self.assertEqual(metrics["counters"]["mask_cache_hit"], 8)
        self.assertEqual(metrics["operations"]["rotation"]["count"], 40)


class ComparisonTest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.rows = [result("a", "Handgun", "Handgun", 2.0, 1.0), result("b", "Knife", "Knife", 0.0, 1.0)]

    def test_writes_all_outputs_and_reports_changes(self):
        baseline = write_run(self.directory.name, "base", self.rows, [report()])
        changed = [result("a", "Handgun", "Knife", 1.5, 1.6), self.rows[1]]
        candidate = write_run(self.directory.name, "cand", changed, [report(infer=150.0, rotation_count=18)])
        self.assertEqual(aggregate.main([str(candidate), "--baseline", str(baseline)]), 0)
        summary = json.loads((candidate / "benchmark" / "benchmark_summary.json").read_text("utf-8"))
        comparison = summary["comparison"]
        self.assertTrue(comparison["comparable"])
        self.assertEqual(comparison["infer_seconds_per_image"]["change_percent"], -25.0)
        self.assertEqual(len(comparison["changed_predictions"]), 1)
        self.assertEqual(comparison["mcnemar"]["only_baseline_correct"], 1)
        self.assertAlmostEqual(comparison["max_absolute_logit_difference"], 0.6)
        self.assertEqual(comparison["operations"]["rotation"]["candidate_count_per_image"], 9.0)
        self.assertTrue((candidate / "benchmark" / "benchmark_per_image.csv").is_file())
        self.assertIn("Comparison with baseline", (candidate / "benchmark" / "benchmark_summary.md").read_text("utf-8"))

    def test_refuses_different_host(self):
        baseline = write_run(self.directory.name, "base", self.rows, [report()])
        candidate = write_run(self.directory.name, "cand", self.rows, [report(cpu="cpu-b")])
        summary = aggregate.build_summary(candidate, baseline)
        self.assertFalse(summary["comparison"]["comparable"])
        self.assertIn("cpu_model", summary["comparison"]["blockers"][0])

    def test_refuses_different_keyset_and_images(self):
        baseline = write_run(self.directory.name, "base", self.rows, [report()])
        candidate = write_run(self.directory.name, "cand", self.rows[:1], [report(keyset="keys_exp4")])
        blockers = aggregate.build_summary(candidate, baseline)["comparison"]["blockers"]
        self.assertTrue(any("keyset" in reason for reason in blockers))
        self.assertTrue(any("image sets" in reason for reason in blockers))

    def test_refuses_run_without_reports(self):
        baseline = write_run(self.directory.name, "base", self.rows, [])
        candidate = write_run(self.directory.name, "cand", self.rows, [report()])
        self.assertFalse(aggregate.build_summary(candidate, baseline)["comparison"]["comparable"])

    def test_missing_results_returns_error(self):
        empty = Path(self.directory.name) / "empty"
        empty.mkdir()
        self.assertEqual(aggregate.main([str(empty)]), 1)


if __name__ == "__main__":
    unittest.main()
