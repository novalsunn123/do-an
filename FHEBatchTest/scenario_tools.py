#!/usr/bin/env python3
"""Logging tools for the three final-run scenarios. Standard library only.

Subcommands:
  collect  sample CPU, RAM, per-core load and per-thread load into CSV files
  filter   turn FHEServer output into the display shown on screen
  split    write one step log per image
  summary  write SUMMARY.md for a finished run
  show     print one log of a run (used by view_log.sh)
"""

import argparse
import csv
import datetime
import os
import re
import select
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

TRACE = re.compile(
    r"\[trace \+\s*(?P<elapsed>[\d.]+)s\]\s*(?:\[image (?P<image>\d+)\]\s*)?"
    r"(?P<kind>\S+)\s+(?P<name>\S+)\s+took (?P<seconds>[\d.]+) s"
    r"(?:\s+level (?P<before>\d+)->(?P<after>\d+))?(?:\s+\[(?P<layer>[^\]]*)\])?"
)
STAGE = re.compile(r"\[stage (?P<name>\S+)\] wall (?P<wall>[\d.]+) s, images summed (?P<summed>[\d.]+) s, workers (?P<workers>\d+)")
ERROR = re.compile(r"terminate called|what\(\)|\bError\b|\berror:|Exception|Aborted|Segmentation fault")

BOOTSTRAPS, RELUS, CONVOLUTIONS = 21, 19, 21
STAGE_NAMES = {
    "layer1": "Layer 1",
    "layer2_transition_prepare": "Layer 2 transition, prepare",
    "layer2_downsample": "Layer 2 transition, downsample",
    "layer2": "Layer 2",
    "layer3_transition_prepare": "Layer 3 transition, prepare",
    "layer3_downsample": "Layer 3 transition, downsample",
    "layer3": "Layer 3",
    "final": "Final layer",
}


def parse_trace(line):
    match = TRACE.search(line)
    if not match:
        return None
    event = match.groupdict()
    event["elapsed"] = float(event["elapsed"])
    event["seconds"] = float(event["seconds"])
    event["image"] = int(event["image"]) if event["image"] else 0
    return event


def clock(seconds):
    seconds = int(seconds)
    return f"{seconds // 3600:02d}:{seconds % 3600 // 60:02d}:{seconds % 60:02d}"


def read_latest_resources(path):
    """Returns the newest row of resources.csv, or None."""
    try:
        with open(path, encoding="utf-8") as handle:
            rows = handle.readlines()
        if len(rows) < 2:
            return None
        return dict(zip(rows[0].strip().split(","), rows[-1].strip().split(",")))
    except OSError:
        return None


def resources_text(row):
    if not row:
        return "CPU -  RAM -"
    return f"CPU {row['cpu_busy_percent']}%  RAM {row['ram_used_gib']} GiB  swap {row['swap_used_mib']} MiB"


# ---------------------------------------------------------------- collect


def read_cpu_times():
    times = {}
    with open("/proc/stat", encoding="utf-8") as handle:
        for line in handle:
            if not line.startswith("cpu"):
                break
            fields = line.split()
            values = [int(value) for value in fields[1:8]]
            times[fields[0]] = (sum(values), values[3] + values[4])
    return times


def read_memory():
    info = {}
    with open("/proc/meminfo", encoding="utf-8") as handle:
        for line in handle:
            key, value = line.split(":", 1)
            info[key] = int(value.split()[0])
    return info


def find_server_pid(name="FHEServer"):
    for entry in os.listdir("/proc"):
        if not entry.isdigit():
            continue
        try:
            with open(f"/proc/{entry}/comm", encoding="utf-8") as handle:
                if handle.read().strip() == name:
                    return int(entry)
        except OSError:
            continue
    return None


def read_threads(pid):
    threads = {}
    try:
        tasks = os.listdir(f"/proc/{pid}/task")
    except OSError:
        return threads
    for tid in tasks:
        try:
            with open(f"/proc/{pid}/task/{tid}/stat", encoding="utf-8") as handle:
                text = handle.read()
        except OSError:
            continue
        name = text[text.index("(") + 1 : text.rindex(")")]
        fields = text[text.rindex(")") + 2 :].split()
        threads[int(tid)] = {"name": name, "state": fields[0], "ticks": int(fields[11]) + int(fields[12]), "core": fields[36]}
    return threads


def read_rss_gib(pid):
    try:
        with open(f"/proc/{pid}/status", encoding="utf-8") as handle:
            for line in handle:
                if line.startswith("VmRSS:"):
                    return int(line.split()[1]) / 1048576
    except OSError:
        pass
    return 0.0


def collect(arguments):
    """Samples until it is terminated. Every row is flushed, so the files can be followed live."""
    output = Path(arguments.directory)
    output.mkdir(parents=True, exist_ok=True)
    stop = []
    signal.signal(signal.SIGTERM, lambda *_: stop.append(True))
    signal.signal(signal.SIGINT, lambda *_: stop.append(True))
    hertz = os.sysconf("SC_CLK_TCK")
    with open(output / "resources.csv", "w", encoding="utf-8", buffering=1) as resources, \
            open(output / "threads.csv", "w", encoding="utf-8", buffering=1) as thread_log, \
            open(output / "cpu_cores.csv", "w", encoding="utf-8", buffering=1) as core_log:
        resources.write("time,elapsed_seconds,cpu_busy_percent,ram_used_gib,swap_used_mib,server_rss_gib,server_threads\n")
        thread_log.write("time,elapsed_seconds,pid,tid,thread_name,state,cpu_percent,core\n")
        core_log.write("time,elapsed_seconds,core,busy_percent\n")
        started = last_time = time.monotonic()
        last_cpu = read_cpu_times()
        last_threads = {}
        while not stop:
            deadline = time.monotonic() + arguments.interval
            while not stop and time.monotonic() < deadline:
                time.sleep(min(0.2, max(0.0, deadline - time.monotonic())))
            now = time.monotonic()
            stamp = datetime.datetime.now().strftime("%H:%M:%S")
            elapsed = now - started
            cpu = read_cpu_times()
            for name in sorted(cpu, key=lambda key: (len(key), key)):
                if name == "cpu":
                    continue
                total = cpu[name][0] - last_cpu.get(name, (0, 0))[0]
                idle = cpu[name][1] - last_cpu.get(name, (0, 0))[1]
                core_log.write(f"{stamp},{elapsed:.1f},{name[3:]},{100 * (total - idle) / total if total else 0:.1f}\n")
            total = cpu["cpu"][0] - last_cpu["cpu"][0]
            idle = cpu["cpu"][1] - last_cpu["cpu"][1]
            busy = 100 * (total - idle) / total if total else 0
            last_cpu = cpu
            memory = read_memory()
            ram = (memory["MemTotal"] - memory["MemAvailable"]) / 1048576
            swap = (memory["SwapTotal"] - memory["SwapFree"]) / 1024
            pid = find_server_pid()
            threads = read_threads(pid) if pid else {}
            span = max(now - last_time, 1e-6)
            for tid, thread in sorted(threads.items()):
                ticks = thread["ticks"] - last_threads.get(tid, {"ticks": thread["ticks"]})["ticks"]
                thread_log.write(f"{stamp},{elapsed:.1f},{pid},{tid},{thread['name']},{thread['state']},{100 * ticks / hertz / span:.1f},{thread['core']}\n")
            last_threads = threads
            last_time = now
            rss = read_rss_gib(pid) if pid else 0.0
            resources.write(f"{stamp},{elapsed:.1f},{busy:.0f},{ram:.1f},{swap:.0f},{rss:.2f},{len(threads)}\n")


# ---------------------------------------------------------------- filter


class Console:
    """Writes to the screen and, without control codes, to console.log."""

    def __init__(self, path):
        self.log = open(path, "a", encoding="utf-8", buffering=1)

    def line(self, text=""):
        print(text, flush=True)
        self.log.write(text + "\n")


class SingleView:
    """Scenario 1: every important step of one image, in order."""

    def __init__(self, console, resources):
        self.console, self.resources = console, resources
        self.bootstraps = self.relus = self.convolutions = 0
        self.last_monitor = time.monotonic()

    def format_event(self, event):
        kind, name = event["kind"], event["name"]
        prefix = f"[+{event['elapsed']:7.1f}s] {(event['layer'] or ''):8s}"
        levels = f"  level {event['before']} -> {event['after']}" if event["before"] else ""
        seconds = f"{event['seconds']:7.2f} s"
        if kind == "bootstrap":
            self.bootstraps += 1
            slots = name.split("_")[1]
            return f"{prefix} Bootstrap    {self.bootstraps:2d}/{BOOTSTRAPS}  {seconds}{levels}  ({slots} slots)"
        if kind == "activation":
            self.relus += 1
            return f"{prefix} ReLU         {self.relus:2d}/{RELUS}  {seconds}{levels}  (degree {name.split('_')[-1]})"
        if kind == "convolution":
            self.convolutions += 1
            return f"{prefix} Convolution  {self.convolutions:2d}/{CONVOLUTIONS}  {seconds}"
        if kind == "downsample":
            return f"{prefix} Downsample          {seconds}"
        if kind == "layer":
            title = name.replace("_", " ").capitalize()
            return f"{prefix} ---- {title} finished in {event['seconds']:.1f} s ----"
        if kind == "key_load" and name.startswith("rotation_keys_"):
            return f"[+{event['elapsed']:7.1f}s]          Loading evaluation keys {name[len('rotation_keys_rotations-'):]}  {seconds}"
        if kind == "pipeline" and name == "fhe_circuit":
            return f"[+{event['elapsed']:7.1f}s]          Encrypted circuit finished in {event['seconds']:.1f} s"
        return None

    def feed(self, line):
        event = parse_trace(line)
        if event:
            text = self.format_event(event)
            if text:
                self.console.line(text)
        elif ERROR.search(line):
            self.console.line("ERROR: " + line.rstrip())

    def tick(self):
        if time.monotonic() - self.last_monitor >= 30:
            self.last_monitor = time.monotonic()
            row = read_latest_resources(self.resources)
            if row:
                self.console.line(f"           Monitor  {resources_text(row)}  server threads {row['server_threads']}")

    def finish(self):
        pass


class BatchView:
    """Scenario 2: one row per image. Redraws in place on a terminal, prints at stage ends otherwise."""

    def __init__(self, console, resources, image_names, live):
        self.console, self.resources, self.live = console, resources, live
        self.names = image_names
        self.images = {i + 1: {"layer": "waiting", "boot": 0, "relu": 0, "conv": 0} for i in range(len(image_names))}
        self.stages, self.errors = [], []
        self.started = time.monotonic()
        self.last_draw = 0.0
        self.key_note = "Loading evaluation keys"

    def feed(self, line):
        event = parse_trace(line)
        if event:
            state = self.images.get(event["image"])
            if state is not None:
                if event["layer"]:
                    state["layer"] = event["layer"]
                state["boot"] += event["kind"] == "bootstrap"
                state["relu"] += event["kind"] == "activation"
                state["conv"] += event["kind"] == "convolution"
                self.key_note = ""
            elif event["kind"] == "key_load" and event["name"].startswith("rotation_keys_"):
                self.key_note = "Loaded keys " + event["name"][len("rotation_keys_rotations-"):]
            return
        stage = STAGE.search(line)
        if stage:
            wall, summed = float(stage["wall"]), float(stage["summed"])
            title = STAGE_NAMES.get(stage["name"], stage["name"])
            text = f"{title:32s} {wall:7.1f} s   images running at once {summed / wall if wall else 0:4.1f}"
            self.stages.append(text)
            if not self.live:
                self.console.line("Stage finished: " + text)
                self.console.line(self.table())
            else:
                self.console.log.write("Stage finished: " + text + "\n" + self.table() + "\n")
            return
        if ERROR.search(line):
            self.errors.append(line.rstrip())
            self.console.line("ERROR: " + line.rstrip())

    def table(self):
        rows = [f"{'#':>2s} {'Image':24s} {'Now in':9s} {'Bootstrap':>9s} {'ReLU':>6s} {'Conv':>6s}  Progress"]
        for index, state in self.images.items():
            done = state["boot"] + state["relu"] + state["conv"]
            total = BOOTSTRAPS + RELUS + CONVOLUTIONS
            filled = int(20 * done / total)
            rows.append(f"{index:2d} {self.names[index - 1]:24s} {state['layer']:9s} {state['boot']:6d}/{BOOTSTRAPS} "
                        f"{state['relu']:3d}/{RELUS} {state['conv']:3d}/{CONVOLUTIONS}  [{'#' * filled}{'.' * (20 - filled)}] {100 * done // total:3d}%")
        return "\n".join(rows)

    def draw(self):
        row = read_latest_resources(self.resources)
        frame = [
            "SCENE 3: Server processes 10 encrypted images at once",
            f"Elapsed {clock(time.monotonic() - self.started)}   {resources_text(row)}   {self.key_note}",
            "",
            self.table(),
            "",
            "Finished stages:",
        ] + [" " + text for text in self.stages[-8:]]
        sys.stdout.write("\033[H\033[J" + "\n".join(frame) + "\n")
        sys.stdout.flush()

    def tick(self):
        if self.live and time.monotonic() - self.last_draw >= 2:
            self.last_draw = time.monotonic()
            self.draw()

    def finish(self):
        if self.live:
            self.draw()
        self.console.log.write("Final state:\n" + self.table() + "\n")


class FullView:
    """Scenario 3: batches, stages, running accuracy and time left."""

    def __init__(self, console, results_path, total):
        self.console, self.results, self.total = console, results_path, total
        self.started = time.monotonic()
        self.seen_at_start = self.count_rows()[0]
        self.summary = False

    def count_rows(self):
        done = correct = errors = 0
        seconds = 0.0
        try:
            with open(self.results, encoding="utf-8", newline="") as handle:
                for row in csv.DictReader(handle):
                    done += 1
                    correct += row.get("correct") == "1"
                    errors += row.get("status") != "ok"
                    seconds += float(row.get("amortized_inference_seconds") or 0)
        except OSError:
            pass
        return done, correct, errors, seconds

    def progress(self):
        done, correct, errors, seconds = self.count_rows()
        if not done:
            return
        new = done - self.seen_at_start
        elapsed = time.monotonic() - self.started
        left = (self.total - done) * elapsed / new if new else 0
        self.console.line(f"Progress: {done}/{self.total} images | correct {correct}/{done} ({100 * correct / done:.2f}%) | "
                          f"decrypt errors {errors} | {seconds / done:.1f} s/image | elapsed {clock(elapsed)} | left about {clock(left)}")

    def feed(self, line):
        text = line.rstrip()
        if parse_trace(line):
            return
        if text.startswith("===== Batch"):
            self.progress()
            self.console.line(text)
            return
        stage = STAGE.search(line)
        if stage:
            wall, summed = float(stage["wall"]), float(stage["summed"])
            self.console.line(f"  {STAGE_NAMES.get(stage['name'], stage['name']):32s} {wall:7.1f} s   images running at once {summed / wall if wall else 0:4.1f}")
            return
        if "STAGED FULL-VAL SUMMARY" in text:
            self.summary = True
            self.progress()
        if self.summary or text.startswith(("Preflight", "Dataset:", "Image workers:", "Batch size:", "Batch count:", "Run directory", "Available RAM:", "Free disk:")):
            self.console.line(text)
        elif ERROR.search(line):
            self.console.line("ERROR: " + text)

    def tick(self):
        pass

    def finish(self):
        pass


def run_filter(arguments):
    console = Console(arguments.console)
    if arguments.mode == "single":
        view = SingleView(console, arguments.resources)
    elif arguments.mode == "batch":
        names = Path(arguments.images).read_text(encoding="utf-8").split()
        view = BatchView(console, arguments.resources, names, arguments.live)
    else:
        view = FullView(console, arguments.results, arguments.total)
    pending = b""
    descriptor = sys.stdin.fileno()
    while True:
        ready, _, _ = select.select([descriptor], [], [], 1.0)
        if ready:
            chunk = os.read(descriptor, 65536)
            if not chunk:
                break
            pending += chunk
            *lines, pending = pending.split(b"\n")
            for raw in lines:
                view.feed(raw.decode("utf-8", "replace"))
        view.tick()
    if pending:
        view.feed(pending.decode("utf-8", "replace"))
    view.finish()


# ---------------------------------------------------------------- split


def split_steps(lines, names):
    """Groups trace lines by image tag. Returns {image number: [lines]}; untagged lines go to 0."""
    groups = {}
    for line in lines:
        event = parse_trace(line)
        if event:
            groups.setdefault(event["image"], []).append(line.rstrip("\n"))
    return groups


def safe_name(image):
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", image).replace(".png", "")


def run_split(arguments):
    """Each input is 'log-file:names-file', where names-file lists the images of that log in order."""
    output = Path(arguments.output)
    output.mkdir(parents=True, exist_ok=True)
    for item in arguments.inputs:
        log_path, names_path = item.rsplit(":", 1)
        names = Path(names_path).read_text(encoding="utf-8").split()
        with open(log_path, encoding="utf-8", errors="replace") as handle:
            groups = split_steps(handle, names)
        for index, name in enumerate(names, start=1):
            if index in groups:
                (output / f"{safe_name(name)}.log").write_text("\n".join(groups[index]) + "\n", encoding="utf-8")


# ---------------------------------------------------------------- summary


def read_info(path):
    info = {}
    try:
        for line in Path(path).read_text(encoding="utf-8").splitlines():
            if "=" in line:
                key, value = line.split("=", 1)
                info[key] = value
    except OSError:
        pass
    return info


def summarize_results(path):
    rows = list(csv.DictReader(open(path, encoding="utf-8", newline="")))
    valid = [row for row in rows if row.get("status", "ok") == "ok"]
    summary = {"attempted": len(rows), "valid": len(valid), "correct": sum(row["correct"] == "1" for row in valid), "classes": {}}
    for row in valid:
        entry = summary["classes"].setdefault(row["true_class"], [0, 0])
        entry[0] += row["correct"] == "1"
        entry[1] += 1
    summary["wrong"] = [row["image"] for row in valid if row["correct"] != "1"]
    return summary


def summarize_resources(path):
    busy, ram, swap, rss = [], [], [], []
    try:
        for row in csv.DictReader(open(path, encoding="utf-8", newline="")):
            busy.append(float(row["cpu_busy_percent"]))
            ram.append(float(row["ram_used_gib"]))
            swap.append(float(row["swap_used_mib"]))
            rss.append(float(row["server_rss_gib"]))
    except OSError:
        pass
    active = [value for value, memory in zip(busy, rss) if memory > 0]
    return {
        "cpu_mean": sum(active) / len(active) if active else 0.0,
        "cpu_peak": max(busy, default=0.0),
        "ram_peak": max(ram, default=0.0),
        "swap_peak": max(swap, default=0.0),
        "rss_peak": max(rss, default=0.0),
    }


FILE_NOTES = {
    "SUMMARY.md": "This summary",
    "console.log": "What was displayed on screen",
    "server_full.log": "Complete server output",
    "runner_full.log": "Complete output of the batch runner",
    "steps.log": "Every traced step (bootstrap, ReLU, convolution, keys, I/O)",
    "resources.csv": "Machine CPU, RAM, swap and server RSS over time",
    "threads.csv": "CPU load, core and state of every server thread over time",
    "cpu_cores.csv": "Load of every CPU core over time",
    "environment.txt": "Machine, build, commit and settings",
    "results.csv": "Logits, prediction and timing per image",
    "images": "One step log per image",
    "benchmark": "Benchmark reports and per-operation events",
    "staged": "Raw output of the batch runner, per batch",
    "data": "Encrypted inputs and encrypted results",
}


def run_summary(arguments):
    run = Path(arguments.run)
    info = read_info(run / "run_info.txt")
    results = summarize_results(run / "results.csv")
    usage = summarize_resources(run / "resources.csv")
    lines = [f"# {info.get('title', run.name)}", "", "| Item | Value |", "|---|---|"]
    for key, label in (("started", "Started"), ("finished", "Finished"), ("commit", "Commit"), ("openfhe", "Library"),
                       ("configuration", "Configuration"), ("inference_seconds", "Inference time (s)"),
                       ("seconds_per_image", "Seconds per image")):
        if info.get(key):
            lines.append(f"| {label} | {info[key]} |")
    correct, valid = results["correct"], results["valid"]
    lines += [
        f"| Images attempted | {results['attempted']} |",
        f"| Decrypted successfully | {valid} |",
        f"| Decryption errors | {results['attempted'] - valid} |",
        f"| Correct | {correct}/{valid} ({100 * correct / valid if valid else 0:.2f}%) |",
    ]
    for name, (good, total) in sorted(results["classes"].items()):
        lines.append(f"| {name} | {good}/{total} ({100 * good / total:.2f}%) |")
    lines += [
        f"| CPU, mean while the server ran | {usage['cpu_mean']:.1f}% |",
        f"| CPU, peak | {usage['cpu_peak']:.0f}% |",
        f"| Server RSS, peak (sampled) | {usage['rss_peak']:.1f} GiB |",
        f"| Machine RAM used, peak (sampled) | {usage['ram_peak']:.1f} GiB |",
        f"| Machine swap used, peak | {usage['swap_peak']:.0f} MiB |",
    ]
    if results["wrong"]:
        lines += ["", "## Misclassified images", ""] + [f"- `{name}`" for name in results["wrong"]]
    lines += ["", "## Files", "", "| File | Contents |", "|---|---|"]
    for name, note in FILE_NOTES.items():
        if (run / name).exists():
            lines.append(f"| `{name}` | {note} |")
    (run / "SUMMARY.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


# ---------------------------------------------------------------- show


def resolve_run(root, value):
    if value:
        path = Path(value)
        return path if path.is_dir() else Path(root) / value
    return Path(root) / "latest"


def follow(paths):
    command = ["tail", "-n", "40", "-F"] + [str(path) for path in paths]
    try:
        subprocess.run(command, check=False)
    except KeyboardInterrupt:
        pass


def latest_threads(path):
    with open(path, encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    if not rows:
        return "No thread samples yet."
    stamp = rows[-1]["elapsed_seconds"]
    current = [row for row in rows if row["elapsed_seconds"] == stamp]
    groups = {}
    for row in current:
        groups.setdefault(row["thread_name"], []).append(row)
    lines = [f"Latest sample: {rows[-1]['time']}  ({len(current)} server threads, idle ones included)", "",
             f"{'Thread group':14s} {'Active':>6s} {'CPU':>8s}  Cores in use"]
    for name in sorted(groups):
        active = [row for row in groups[name] if float(row["cpu_percent"]) >= 1.0]
        cores = ",".join(sorted({row["core"] for row in active}, key=int)) or "-"
        lines.append(f"{name:14s} {len(active):6d} {sum(float(row['cpu_percent']) for row in active):7.0f}%  {cores}")
    return "\n".join(lines)


def run_show(arguments):
    run = resolve_run(arguments.root, arguments.run)
    if not run.exists():
        sys.exit(f"No run found: {run}")
    what = arguments.what
    if what == "summary":
        target = run / "SUMMARY.md"
        print(target.read_text(encoding="utf-8") if target.exists() else f"The run has not finished yet. See: {run}")
    elif what == "console":
        follow([run / "console.log"])
    elif what == "steps":
        logs = sorted(run.glob("staged/logs/*server*.log")) or [run / "server_full.log"]
        target = logs[-1]
        command = f"tail -n 40 -F {target} | grep --line-buffered '\\[trace'"
        try:
            subprocess.run(command, shell=True, check=False)
        except KeyboardInterrupt:
            pass
    elif what == "threads":
        print(latest_threads(run / "threads.csv"))
    elif what == "threads-live":
        try:
            while True:
                print("\033[H\033[J" + latest_threads(run / "threads.csv"), flush=True)
                time.sleep(5)
        except KeyboardInterrupt:
            pass
    elif what == "resources":
        follow([run / "resources.csv"])
    elif what == "image":
        matches = sorted((run / "images").glob(f"*{arguments.image}*"))
        if not matches:
            sys.exit(f"No image log matches '{arguments.image}'. Image logs are written when the run ends.")
        print(matches[0].read_text(encoding="utf-8"), end="")
    elif what == "list":
        for child in sorted(run.iterdir()):
            print(child.name)
    elif what == "dashboard":
        if not shutil.which("tmux"):
            sys.exit("tmux is not installed")
        tool = Path(__file__).resolve()
        base = f"python3 {tool} show --root {arguments.root} --run {run}"
        session = "fhe-dashboard"
        subprocess.run(["tmux", "kill-session", "-t", session], check=False, stderr=subprocess.DEVNULL)
        subprocess.run(["tmux", "new-session", "-d", "-s", session, f"{base} console"], check=True)
        subprocess.run(["tmux", "split-window", "-h", "-t", session, f"{base} threads-live"], check=True)
        subprocess.run(["tmux", "split-window", "-v", "-t", session, f"{base} resources"], check=True)
        if arguments.no_attach:
            print(f"tmux session {session} started")
        else:
            subprocess.run(["tmux", "attach", "-t", session], check=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)

    command = commands.add_parser("collect")
    command.add_argument("--directory", required=True)
    command.add_argument("--interval", type=float, default=5.0)
    command.set_defaults(handler=collect)

    command = commands.add_parser("filter")
    command.add_argument("--mode", choices=["single", "batch", "full"], required=True)
    command.add_argument("--console", required=True)
    command.add_argument("--resources", default="")
    command.add_argument("--images", default="")
    command.add_argument("--results", default="")
    command.add_argument("--total", type=int, default=190)
    command.add_argument("--live", action="store_true")
    command.set_defaults(handler=run_filter)

    command = commands.add_parser("split")
    command.add_argument("--output", required=True)
    command.add_argument("inputs", nargs="+")
    command.set_defaults(handler=run_split)

    command = commands.add_parser("summary")
    command.add_argument("--run", required=True)
    command.set_defaults(handler=run_summary)

    command = commands.add_parser("show")
    command.add_argument("what", choices=["summary", "console", "steps", "threads", "threads-live", "resources", "image", "list", "dashboard"])
    command.add_argument("image", nargs="?", default="")
    command.add_argument("--root", default=os.environ.get("FINAL_RUN_ROOT", "/home/ubuntu/HE/final_run_logs"))
    command.add_argument("--run", default=os.environ.get("FINAL_RUN", ""))
    command.add_argument("--no-attach", action="store_true")
    command.set_defaults(handler=run_show)

    arguments = parser.parse_args()
    arguments.handler(arguments)


if __name__ == "__main__":
    main()
