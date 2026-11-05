#!/usr/bin/env python3
"""Tests for scenario_tools.py. Run with: python3 -m unittest test_scenario_tools"""

import csv
import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

import scenario_tools as tools

BOOTSTRAP = "[trace +  498.9s] bootstrap     bootstrap_4096_slots  took 8.08 s  level 22->15  [Layer 3]"
TAGGED = "[trace +   12.5s] [image 03] activation    relu_degree_59  took 2.01 s  level 15->21  [Layer 1]"
LAYER = "[trace +  508.8s] layer         layer_3  took 213.00 s  [Layer 3]"
PIPELINE = "[trace +  517.1s] pipeline      fhe_circuit  took 488.57 s  [pipeline]"
KEYS = "[trace +   28.5s] key_load      rotation_keys_rotations-layer1.bin  took 24.59 s"


class ParseTraceTest(unittest.TestCase):
    def test_untagged_line(self):
        event = tools.parse_trace(BOOTSTRAP)
        self.assertEqual(event["kind"], "bootstrap")
        self.assertEqual(event["image"], 0)
        self.assertEqual((event["before"], event["after"]), ("22", "15"))
        self.assertEqual(event["layer"], "Layer 3")

    def test_tagged_line(self):
        event = tools.parse_trace(TAGGED)
        self.assertEqual(event["image"], 3)
        self.assertAlmostEqual(event["seconds"], 2.01)

    def test_line_without_levels(self):
        event = tools.parse_trace(KEYS)
        self.assertIsNone(event["before"])
        self.assertIsNone(event["layer"])

    def test_other_line(self):
        self.assertIsNone(tools.parse_trace("Encrypted result saved to /tmp/x.bin"))


class SingleViewTest(unittest.TestCase):
    def make(self, directory):
        return tools.SingleView(tools.Console(Path(directory) / "console.log"))

    def test_counts_and_hides(self):
        with tempfile.TemporaryDirectory() as directory, redirect_stdout(io.StringIO()) as screen:
            view = self.make(directory)
            view.feed(BOOTSTRAP)
            view.feed(BOOTSTRAP)
            view.feed(KEYS)
            view.feed(LAYER)
            view.feed(PIPELINE)
            view.feed("[trace +    0.8s] key_load      public_key_deserialization  took 0.22 s")
            view.feed("Encrypted result saved to /tmp/x.bin")
            text = screen.getvalue()
            logged = (Path(directory) / "console.log").read_text(encoding="utf-8")
        self.assertIn("Bootstrap     2/21", text)
        self.assertIn("level 22 -> 15", text)
        self.assertIn("Layer 3 finished in 213.0 s", text)
        self.assertIn("Encrypted circuit finished in 488.6 s", text)
        self.assertIn("Loading evaluation keys layer1.bin", text)
        self.assertNotIn("public_key", text)
        self.assertNotIn("saved to", text)
        self.assertEqual(text, logged)

    def test_errors_are_shown(self):
        with tempfile.TemporaryDirectory() as directory, redirect_stdout(io.StringIO()) as screen:
            self.make(directory).feed("terminate called after throwing an instance of 'x'")
        self.assertIn("ERROR: terminate called", screen.getvalue())


class BatchViewTest(unittest.TestCase):
    def test_tracks_each_image_and_stage(self):
        with tempfile.TemporaryDirectory() as directory, redirect_stdout(io.StringIO()) as screen:
            view = tools.BatchView(tools.Console(Path(directory) / "console.log"), ["Handgun/a.png", "Knife/b.png", "Knife/c.png"], False)
            view.feed(TAGGED)
            view.feed("[trace +   13.0s] [image 01] bootstrap     bootstrap_16384_slots  took 30.00 s  level 22->15  [Layer 1]")
            view.feed("[stage layer1] wall 266.571 s, images summed 2661.602 s, workers 10")
            text = screen.getvalue()
        self.assertEqual(view.images[3]["relu"], 1)
        self.assertEqual(view.images[1]["boot"], 1)
        self.assertEqual(view.images[2]["boot"], 0)
        self.assertIn("Layer 1", text)
        self.assertIn("images running at once 10.0", text)


class FullViewTest(unittest.TestCase):
    def test_progress_line(self):
        with tempfile.TemporaryDirectory() as directory, redirect_stdout(io.StringIO()) as screen:
            results = Path(directory) / "results.csv"
            view = tools.FullView(tools.Console(Path(directory) / "console.log"), results, 4)
            with open(results, "w", newline="") as handle:
                writer = csv.writer(handle)
                writer.writerow(["image", "correct", "amortized_inference_seconds", "status"])
                writer.writerow(["a", 1, 100, "ok"])
                writer.writerow(["b", 0, 110, "ok"])
            view.feed("===== Batch x-002: 2 images =====")
            view.feed(TAGGED)
            text = screen.getvalue()
        self.assertIn("Progress: 2/4 images | correct 1/2 (50.00%) | decrypt errors 0 | 105.0 s/image", text)
        self.assertIn("===== Batch x-002", text)
        self.assertNotIn("relu", text)

    def test_hides_machine_usage(self):
        with tempfile.TemporaryDirectory() as directory, redirect_stdout(io.StringIO()) as screen:
            view = tools.FullView(tools.Console(Path(directory) / "console.log"), Path(directory) / "results.csv", 4)
            view.feed("Preflight OK")
            view.feed("Available RAM: 29.73 GiB")
            view.feed("========== STAGED FULL-VAL SUMMARY ==========")
            view.feed("Accuracy:        2/2 (100.00%)")
            view.feed("Results CSV:     /tmp/results.csv")
            view.feed("stage    n  proc CPU mean  RSS max GB")
            text = screen.getvalue()
        self.assertIn("Preflight OK", text)
        self.assertIn("Accuracy:", text)
        self.assertNotIn("RAM", text)
        self.assertNotIn("CPU", text)


class SplitTest(unittest.TestCase):
    def test_groups_by_image(self):
        groups = tools.split_steps([TAGGED + "\n", BOOTSTRAP + "\n", "other\n"], ["a", "b", "c"])
        self.assertEqual(sorted(groups), [0, 3])
        self.assertEqual(groups[3], [TAGGED])

    def test_writes_named_files(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "server.log").write_text(TAGGED + "\n")
            (root / "names.txt").write_text("Handgun/1.png\nKnife/2.png\nKnife/3.png\n")
            arguments = type("A", (), {"output": str(root / "images"), "inputs": [f"{root}/server.log:{root}/names.txt"]})
            tools.run_split(arguments)
            self.assertEqual([path.name for path in (root / "images").iterdir()], ["Knife_3.log"])


class SummaryTest(unittest.TestCase):
    def test_summary_file(self):
        with tempfile.TemporaryDirectory() as directory:
            run = Path(directory)
            (run / "run_info.txt").write_text("title=Test run\ncommit=abc\nseconds_per_image=105.4\n")
            (run / "results.csv").write_text(
                "image,true_class,handgun_logit,knife_logit,prediction,correct,status\n"
                "Handgun/1.png,Handgun,1,-1,Handgun,1,ok\n"
                "Knife/2.png,Knife,1,-1,Handgun,0,ok\n"
                "Knife/3.png,Knife,,,,0,decrypt_error\n"
            )
            (run / "resources.csv").write_text(
                "time,elapsed_seconds,cpu_busy_percent,ram_used_gib,swap_used_mib,server_rss_gib,server_threads\n"
                "10:00:00,5.0,50,10.0,0,8.00,33\n10:00:05,10.0,70,12.0,5,9.50,33\n10:00:10,15.0,3,2.0,5,0.00,0\n"
            )
            tools.run_summary(type("A", (), {"run": str(run)}))
            text = (run / "SUMMARY.md").read_text(encoding="utf-8")
        self.assertIn("# Test run", text)
        self.assertIn("| Correct | 1/2 (50.00%) |", text)
        self.assertIn("| Decryption errors | 1 |", text)
        self.assertIn("| CPU, mean while the server ran | 60.0% |", text)
        self.assertIn("| Server RSS, peak (sampled) | 9.5 GiB |", text)
        self.assertIn("`Knife/2.png`", text)


class CollectorHelpersTest(unittest.TestCase):
    def test_reads_own_process(self):
        import os
        threads = tools.read_threads(os.getpid())
        self.assertIn(os.getpid(), threads)
        self.assertGreater(tools.read_rss_gib(os.getpid()), 0)
        self.assertIn("cpu", tools.read_cpu_times())


if __name__ == "__main__":
    unittest.main()
