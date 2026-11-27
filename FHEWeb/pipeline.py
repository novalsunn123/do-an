"""Runs one image through scenario 1: encrypt, encrypted inference, decrypt, plaintext comparison.

Every step calls the same binaries with the same settings as FHEBatchTest/scenario1_single.sh.
Progress is published as events on a Job; the HTTP layer only forwards them.
"""

import collections
import datetime
import fcntl
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
WORKSPACE = HERE.parent
sys.path.insert(0, str(WORKSPACE / "FHEBatchTest"))
import scenario_tools as st                                                    # noqa: E402

REFERENCE = json.loads((HERE / "reference_timeline.json").read_text())
COUNTED_KINDS = {"convolution", "bootstrap", "activation", "downsample"}
COUNTED_TOTAL = st.BOOTSTRAPS + st.RELUS + st.CONVOLUTIONS + 4      # 21 + 19 + 21 convolutions + 4 downsamples = 65 steps
TIMED_KINDS = {"bootstrap", "convolution", "activation", "downsample", "key_load"}
LAYER_BLOCKS = {"initial_layer": "Initial", "layer_1": "Layer 1", "layer_2": "Layer 2", "layer_3": "Layer 3", "final_layer": "Final"}
LOGIT_LINE = re.compile(r"^(Handgun|Knife|Prediction):\s*(\S+)", re.M)


class Config:
    def __init__(self, env=os.environ):
        get = env.get
        self.backend = Path(get("FHE_BATCH_BACKEND_ROOT", WORKSPACE / "FHEBackend-batch-limit"))
        self.keyset = get("FHE_DEMO_KEYSET", "1")
        build = get("FHE_SERVER_BUILD", "build-opt")
        self.client_dir = Path(get("FHE_WEB_CLIENT_CWD", self.backend / "FHEClient" / "build"))
        self.client_bin = Path(get("FHE_WEB_CLIENT_BIN", self.backend / "FHEClient" / "build" / "FHEClient"))
        self.server_dir = Path(get("FHE_WEB_SERVER_CWD", self.backend / "FHEServer" / build))
        self.server_bin = Path(get("FHE_WEB_SERVER_BIN", self.server_dir / "FHEServer"))
        self.client_keys = Path(get("FHE_WEB_CLIENT_KEYS", self.backend / "FHEClient" / f"keys_exp{self.keyset}"))
        self.server_keys = Path(get("FHE_WEB_SERVER_KEYS", self.backend / "FHEServer" / f"keys_exp{self.keyset}"))
        self.dataset = Path(get("FHE_WEB_DATASET", WORKSPACE / "LowMemoryFHEWeaponResNet20_v1" / "training" / "data" / "val"))
        self.runs_root = Path(get("FHE_WEB_RUNS", "/home/ubuntu/HE/web_runs"))
        self.lock_path = Path(get("FHE_WEB_LOCK", WORKSPACE / "FHEBatchTest" / "batch_test.lock"))
        self.min_ram_gib = float(get("FHE_WEB_MIN_RAM_GIB", "20"))
        self.threads = get("FHE_WEB_THREADS", "16")
        self.python = get("FHE_WEB_PYTHON", sys.executable)
        self.plain_enabled = get("FHE_WEB_PLAIN", "1") == "1"
        self.keep_data = int(get("FHE_WEB_KEEP_DATA", "10"))
        self.collector = get("FHE_WEB_COLLECTOR", "1") == "1"
        self.commit = ""
        self.keys_root = Path(get("FHE_WEB_KEYS_ROOT", "/home/ubuntu/HE/web_keys"))
        self.min_disk_gib = float(get("FHE_WEB_MIN_DISK_GIB", "40"))
        self.allow_new_keys = get("FHE_WEB_NEW_KEYS", "1") == "1"
        self.gate_timeout = float(get("FHE_WEB_GATE_TIMEOUT", "900"))     # seconds a stopped run waits for the next click
        self.keygen_seconds_measured = 92     # FHEClient generate_keys on this machine: 1 min 32 s, 13,9 GiB peak, 28 GB written

    def default_keyset(self):
        return Keyset("existing", self.client_dir, self.client_keys, self.server_dir, self.server_keys, self.keyset)

    def problem(self):
        """Why this machine cannot serve requests at all, or None."""
        for path in (self.client_bin, self.server_bin):
            if not os.access(path, os.X_OK):
                return f"thiếu chương trình {path.name}"
        if not (self.client_keys / "secret-key.txt").is_file():
            return "client không có khóa bí mật"
        if (self.server_keys / "secret-key.txt").exists():
            return "thư mục khóa của server đang chứa khóa bí mật, dừng để an toàn"
        return None


class Keyset:
    """Where one keyset lives and from which working directories the programs must run (they use ../keys_expN)."""

    def __init__(self, kind, client_dir, client_keys, server_dir, server_keys, experiment, root=None):
        self.kind, self.client_dir, self.client_keys = kind, Path(client_dir), Path(client_keys)
        self.server_dir, self.server_keys, self.experiment = Path(server_dir), Path(server_keys), experiment
        self.root = Path(root) if root else None

    def listing(self):
        """Every key file with its real size and who holds it."""
        server_files = {p.name for p in self.server_keys.iterdir()} if self.server_keys.is_dir() else set()
        rows = []
        for path in sorted(self.client_keys.iterdir()):
            if path.is_file():
                rows.append({"name": path.name, "bytes": path.stat().st_size, "client": True,
                             "server": path.name in server_files and path.name != "secret-key.txt"})
        return rows


def key_parameters(keyset=None):
    """Values stored as small files in the key folder, read from there. Nothing is filled in from memory."""
    rows = []
    for name, label in (("level_budget.txt", "Level budget của bootstrap"), ("relu_degree.txt", "Bậc đa thức ReLU")):
        try:
            rows.append({"name": label, "value": (keyset.client_keys / name).read_text().strip(), "source": name})
        except (AttributeError, OSError):
            pass
    return rows


def disk_free_gib(path):
    usage = shutil.disk_usage(path)
    return usage.free / 1073741824


KEYGEN_SERIALIZED_LINES = 10      # lines "... have been serialized" in a complete run (measured): EvalMult, context, public, secret, 6 rotation sets


def watch_key_folder(job, directory, stop):
    """While keys are being written, report the real size of every file in the folder once a second, when it changes."""
    last = None
    began = time.monotonic()
    while not stop.wait(1.0):
        try:
            files = sorted((p.name, p.stat().st_size) for p in Path(directory).iterdir() if p.is_file())
        except OSError:
            continue
        if files != last:
            last = files
            job.emit("keyfiles", files=[{"name": n, "bytes": b} for n, b in files], elapsed=round(time.monotonic() - began, 1))


def make_new_keyset(job, cfg, run):
    """Generates a complete keyset with FHEClient generate_keys, in its own folder tree. Never touches keys_exp1."""
    root = cfg.keys_root / f"job_{job.id}"
    resolved = root.resolve()
    if cfg.keys_root.resolve() not in resolved.parents:
        raise StepFailed("đường dẫn khóa không hợp lệ")
    free = disk_free_gib(cfg.keys_root if cfg.keys_root.exists() else cfg.keys_root.parent)
    if free < cfg.min_disk_gib:
        raise StepFailed(f"Ổ đĩa chỉ còn {free:.0f} GiB trống, cần ít nhất {cfg.min_disk_gib:.0f} GiB để sinh bộ khóa mới.")
    client_side, server_side = root / "c", root / "s"
    (client_side / "client").mkdir(parents=True)
    (server_side / "server").mkdir(parents=True)
    (root / "owner.pid").write_text(str(os.getpid()))
    keyset = Keyset("new", client_side / "client", client_side / "keys_exp1", server_side / "server", server_side / "keys_exp1", "1", root)
    argv = [str(cfg.client_bin), "generate_keys", "1"]
    job.process = subprocess.Popen(argv, cwd=keyset.client_dir, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1,
                                   start_new_session=True)
    lines = []
    stop = threading.Event()
    threading.Thread(target=watch_key_folder, args=(job, keyset.client_keys, stop), daemon=True).start()
    try:
        with open(run / "keygen.log", "w") as out:
            for line in job.process.stdout:
                out.write(line)
                lines.append(line.rstrip())
                done = sum("have been serialized" in l for l in lines)
                job.emit("log", step="keys", text=line.rstrip(), serialized=done, expected=KEYGEN_SERIALIZED_LINES)
    finally:
        stop.set()
        code = job.process.wait()
        job.process = None
    if job.cancelled:
        raise Cancelled()
    if code != 0:
        raise StepFailed("FHEClient không sinh được khóa.\n" + "\n".join(lines[-15:]))
    exported = client_side / "server_keys_exp1"
    (server_side / "keys_exp1").mkdir()
    for path in exported.iterdir():
        if path.name == "secret-key.txt":
            continue
        os.link(path, server_side / "keys_exp1" / path.name)
    if (server_side / "keys_exp1" / "secret-key.txt").exists():
        raise StepFailed("thư mục khóa của server có khóa bí mật")
    os.symlink(cfg.backend / "FHEServer" / "weights", server_side / "weights")
    packed = cfg.server_dir / "packed-weights.bin"          # FHEServer opens it relative to its working directory
    if packed.is_file():
        os.symlink(packed, keyset.server_dir / "packed-weights.bin")
    return keyset


def process_alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def clean_stale_keysets(cfg):
    """A server that was killed mid-run leaves its temporary keyset behind. Only folders whose owner process is gone are
    removed: another server instance, or a test, must never delete the keys of a run that is still going."""
    if not cfg.keys_root.is_dir():
        return
    for old in cfg.keys_root.glob("job_*"):
        try:
            owner = int((old / "owner.pid").read_text())
        except (OSError, ValueError):
            owner = None
        if owner is not None and process_alive(owner):
            continue
        shutil.rmtree(old, ignore_errors=True)


def remove_keyset(cfg, keyset):
    if keyset and keyset.kind == "new" and keyset.root and cfg.keys_root.resolve() in keyset.root.resolve().parents:
        shutil.rmtree(keyset.root, ignore_errors=True)


class Job:
    def __init__(self, job_id, owner, run_dir, true_class="", sample="", new_keys=False, manual=False):
        self.id, self.owner, self.run_dir = job_id, owner, Path(run_dir)
        self.new_keys, self.manual = new_keys, manual
        self.waiting = None                  # name of the step the run is stopped in front of
        self.go = threading.Event()
        self.true_class, self.sample = true_class, sample
        self.created = time.time()
        self.state = "queued"
        self.events = []
        self.cond = threading.Condition()
        self.cancelled = False
        self.process = None
        self.progress = 0.0
        self.step = ""

    def emit(self, etype, /, **data):
        with self.cond:
            event = {"seq": len(self.events), "t": round(time.time() - self.created, 2), "type": etype, **data}
            if etype == "state":
                self.state = data["state"]
            self.events.append(event)
            self.cond.notify_all()
        return event

    def wait_for(self, step, label, detail, timeout, options=None):
        """Manual mode: stop in front of `step` until the page asks to continue. Raises Cancelled or StepFailed.
        `options` are the buttons offered, each {value, label, note, disabled}; the chosen value ends up in self.choice."""
        if not self.manual:
            return
        self.go.clear()
        if self.cancelled:                       # a cancel that arrived while the previous step was running must not be lost
            raise Cancelled()
        options = options or [{"value": "", "label": label}]
        self.allowed = {o["value"] for o in options if not o.get("disabled")}
        self.choice = ""
        self.waiting = step
        self.emit("gate", next=step, label=label, detail=detail, timeout=timeout, options=options)
        released = self.go.wait(timeout)
        self.waiting = None
        if self.cancelled:
            raise Cancelled()
        if not released:
            raise StepFailed(f"Hết thời gian chờ ({int(timeout // 60)} phút) mà không bấm tiếp tục, nên lần chạy đã dừng.")

    def proceed(self, step, choice=""):
        """Called by the HTTP layer. False when the run is not stopped in front of this step or the choice is not offered."""
        if self.waiting != step or choice not in getattr(self, "allowed", {""}):
            return False
        self.choice = choice
        self.go.set()
        return True

    def finished(self):
        return self.state in ("done", "failed", "cancelled")

    def cancel(self):
        self.cancelled = True
        self.go.set()
        process = self.process
        if process and process.poll() is None:
            try:
                os.killpg(process.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
        with self.cond:
            self.cond.notify_all()


class Cancelled(Exception):
    pass


class StepFailed(Exception):
    pass


# ---------------------------------------------------------------- machine checks

def server_processes_running():
    for entry in Path("/proc").iterdir():
        if entry.name.isdigit():
            try:
                if (entry / "comm").read_text().strip() == "FHEServer":
                    return True
            except OSError:
                pass
    return False


def available_gib():
    for line in Path("/proc/meminfo").read_text().splitlines():
        if line.startswith("MemAvailable:"):
            return int(line.split()[1]) / 1048576
    return 0.0


def try_take_machine(cfg):
    """Returns (lock file, None) when the machine is free, or (None, reason in Vietnamese)."""
    problem = cfg.problem()
    if problem:
        return None, problem
    handle = open(cfg.lock_path, "a+")
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        handle.close()
        return None, "một kịch bản khác đang chạy trên máy (batch_test.lock)"
    if server_processes_running():
        handle.close()
        return None, "một tiến trình FHEServer khác đang chạy"
    free = available_gib()
    if free < cfg.min_ram_gib:
        handle.close()
        return None, f"RAM trống chỉ còn {free:.0f} GiB, cần ít nhất {cfg.min_ram_gib:.0f} GiB"
    return handle, None


# ---------------------------------------------------------------- pipeline

class Console:
    """Collects the text lines SingleView would print, and mirrors them to console.log."""

    def __init__(self, path):
        self.lines = []
        self.file = open(path, "a", encoding="utf-8", buffering=1)

    def close(self):
        self.file.close()

    def line(self, text=""):
        self.lines.append(text)
        self.file.write(text + "\n")

    def take(self):
        lines, self.lines = self.lines, []
        return lines


def run_command(job, argv, cwd, log_path, env=None, timeout=600):
    """Runs a fixed argument list (never through a shell) and returns its output."""
    job.process = subprocess.Popen(argv, cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                   start_new_session=True)
    try:
        output, _ = job.process.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        os.killpg(job.process.pid, signal.SIGKILL)
        output, _ = job.process.communicate()
    code = job.process.returncode
    job.process = None
    Path(log_path).write_text(output)
    if job.cancelled:
        raise Cancelled()
    return code, output


def sample_hex(path, count=32):
    """32 bytes from the same region of the file that is drawn as a picture (not the header or trailer)."""
    with open(path, "rb") as handle:
        handle.seek((os.path.getsize(path) // 4) // 8 * 8)
        return handle.read(count).hex(" ")


def estimate_remaining(fraction, elapsed):
    """Rough seconds left: reference duration of the unfinished part, scaled by this run's speed."""
    if fraction <= 0.02:
        return REFERENCE["total_seconds"] * (1 - fraction)
    return elapsed * (1 - fraction) / fraction


def monitor_resources(job, pid, stop):
    ticks = os.sysconf("SC_CLK_TCK")
    last_cpu, last_time = None, time.monotonic()
    while not stop.wait(2.0):
        try:
            status = Path(f"/proc/{pid}/status").read_text()
            stat = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
        except OSError:
            return
        rss = next((int(line.split()[1]) for line in status.splitlines() if line.startswith("VmRSS:")), 0) / 1048576
        cpu = (int(stat[11]) + int(stat[12])) / ticks
        now = time.monotonic()
        cores = (cpu - last_cpu) / (now - last_time) if last_cpu is not None else 0.0
        last_cpu, last_time = cpu, now
        job.emit("resource", rss_gib=round(rss, 2), cores=round(cores, 1))


def infer_stage(job, cfg, keyset, input_bin, result_bin, run):
    env = dict(os.environ, FHE_BINARY_WEIGHTS="1", FHE_PROFILE="1", FHE_TRACE="1", FHE_PROFILE_DIR=str(run / "benchmark"),
               OMP_NUM_THREADS=cfg.threads, OMP_PROC_BIND="close", OMP_PLACES="cores")
    argv = [str(cfg.server_bin), "infer", keyset.experiment, str(input_bin), str(result_bin), "1"]
    console = Console(run / "console.log")
    view = st.SingleView(console)
    counted = 0
    layers = {}
    kind_seconds = collections.defaultdict(float)
    total_command = 0.0
    started = time.monotonic()
    job.process = subprocess.Popen(argv, cwd=keyset.server_dir, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                   text=True, bufsize=1, start_new_session=True)
    stop = threading.Event()
    threading.Thread(target=monitor_resources, args=(job, job.process.pid, stop), daemon=True).start()
    tail = []
    try:
        with open(run / "server_full.log", "w") as full, open(run / "steps.log", "w") as steps:
            for line in job.process.stdout:
                full.write(line)
                tail = (tail + [line.rstrip()])[-20:]
                event = st.parse_trace(line)
                if not event:
                    continue
                steps.write(line)
                view.feed(line)
                text = console.take()
                elapsed = time.monotonic() - started
                if event["kind"] in COUNTED_KINDS:
                    counted += 1
                    job.progress = min(0.99, counted / COUNTED_TOTAL)       # operations finished / operations in the circuit
                if event["kind"] == "layer":
                    layers[event["name"]] = event["seconds"]
                if event["kind"] in TIMED_KINDS:
                    kind_seconds[event["kind"]] += event["seconds"]
                if event["kind"] == "pipeline" and event["name"] == "total_infer_command":
                    total_command = event["seconds"]
                job.emit("trace", text=text[0] if text else "", raw=line.rstrip(), kind=event["kind"], name=event["name"],
                         seconds=event["seconds"], block=event["layer"] or "", level_before=event["before"], level_after=event["after"],
                         bootstrap=view.bootstraps, relu=view.relus, conv=view.convolutions,
                         progress=round(job.progress, 4), elapsed=round(elapsed, 1), done_ops=counted, total_ops=COUNTED_TOTAL,
                         layer_done=LAYER_BLOCKS.get(event["name"], ""))
    finally:
        stop.set()
        console.close()
    code = job.process.wait()
    job.process = None
    if job.cancelled:
        raise Cancelled()
    if code != 0 or not result_bin.is_file():
        raise StepFailed("FHEServer dừng với lỗi.\n" + "\n".join(tail))
    split = [{"kind": kind, "seconds": round(kind_seconds[kind], 2), "share": round(kind_seconds[kind] / total_command * 100, 1) if total_command else None}
             for kind in ("bootstrap", "convolution", "activation", "downsample", "key_load")]
    return time.monotonic() - started, layers, (view.bootstraps, view.relus, view.convolutions), {"total": total_command, "split": split}


def parse_decrypt(output):
    found = dict(LOGIT_LINE.findall(output))
    try:
        return float(found["Handgun"]), float(found["Knife"]), found["Prediction"]
    except (KeyError, ValueError):
        raise StepFailed("Không đọc được kết quả giải mã.\n" + output[-500:])


def write_environment(path, cfg):
    def text(*argv):
        try:
            return subprocess.run(argv, capture_output=True, text=True, timeout=20).stdout
        except (OSError, subprocess.TimeoutExpired):
            return ""
    with open(path, "w") as out:
        out.write(f"Date: {datetime.datetime.now():%Y-%m-%d %H:%M:%S}\nCommit: {cfg.commit}\nKeyset: keys_exp{cfg.keyset}\n")
        out.write(f"Threads: {cfg.threads} (OMP_PROC_BIND=close, OMP_PLACES=cores)\n\n== CPU ==\n{text('lscpu')}\n== Memory ==\n{text('free', '-h')}\n")


def clean_old_data(cfg):
    runs = sorted(p for p in cfg.runs_root.glob("web_*") if (p / "data").is_dir())
    for old in runs[:-cfg.keep_data]:
        for item in (old / "data").iterdir():
            item.unlink()
        (old / "data").rmdir()


def emit_log(job, step, text, limit=120):
    """Shows the program output as it is, except that the server's own directory names are shortened."""
    for line in text.splitlines()[-limit:]:
        if line.strip():
            job.emit("log", step=step, text=line.rstrip().replace(str(job.run_dir), "<thư mục lần chạy>"))


def describe_cipher(path):
    """Structure of one ciphertext file and its first coefficients, as stored. Soft failure: the page can still show the rest."""
    import cipherview
    try:
        info = cipherview.describe(path)
        info["sample"] = cipherview.sample(path)
        return info
    except cipherview.NotACiphertext as error:
        return {"error": str(error)}


def key_options(cfg):
    """The two buttons offered before the key step."""
    existing = cfg.default_keyset()
    stamp = existing.client_keys / "crypto-context.txt"
    created = datetime.datetime.fromtimestamp(stamp.stat().st_mtime).strftime("%d/%m/%Y %H:%M") if stamp.is_file() else ""
    options = [{"value": "existing", "label": "Dùng khóa có sẵn",
                "note": "Bộ khóa đã sinh và lưu trên máy" + (f" (lúc {created})" if created else "") + ". Dùng ngay, không ghi thêm gì vào đĩa."}]
    if cfg.allow_new_keys:
        free = disk_free_gib(cfg.keys_root if cfg.keys_root.exists() else cfg.keys_root.parent)
        seconds = cfg.keygen_seconds_measured
        option = {"value": "new", "label": "Sinh khóa mới",
                  "note": f"Chạy thật FHEClient generate_keys: đo trên máy này {seconds // 60} phút {seconds % 60} giây, ghi khoảng 28 GB "
                          "vào đĩa và xóa ngay sau khi xong."}
        if free < cfg.min_disk_gib:
            option.update(disabled=True, note=option["note"] + f" Hiện đĩa chỉ còn {free:.0f} GiB, cần ít nhất {cfg.min_disk_gib:.0f} GiB.")
        options.append(option)
    return options


def keys_step(job, cfg, run):
    """Step 2: the keyset. Either the existing one is listed, or a new one is really generated first."""
    job.step = "keys"
    existing = cfg.default_keyset()
    job.emit("step", name="keys", state="start", new=job.new_keys, parameters=key_parameters(None if job.new_keys else existing))
    if not job.new_keys:
        listing = existing.listing()
        created = datetime.datetime.fromtimestamp((existing.client_keys / "crypto-context.txt").stat().st_mtime).strftime("%Y-%m-%d %H:%M") \
            if (existing.client_keys / "crypto-context.txt").is_file() else ""
        emit_log(job, "keys", f"Dùng bộ khóa đã lưu sẵn trên máy{f' (sinh lúc {created})' if created else ''}. Không sinh khóa mới.")
        job.emit("step", name="keys", state="done", new=False, files=listing, seconds=0, created=created, parameters=key_parameters(existing),
                 client_has_secret=(existing.client_keys / "secret-key.txt").is_file(),
                 server_has_secret=(existing.server_keys / "secret-key.txt").exists(), total_bytes=sum(r["bytes"] for r in listing))
        return existing
    began = time.monotonic()
    keyset = make_new_keyset(job, cfg, run)
    seconds = time.monotonic() - began
    listing = keyset.listing()
    job.emit("step", name="keys", state="done", new=True, files=listing, seconds=round(seconds, 1), parameters=key_parameters(keyset),
             client_has_secret=(keyset.client_keys / "secret-key.txt").is_file(),
             server_has_secret=(keyset.server_keys / "secret-key.txt").exists(), total_bytes=sum(r["bytes"] for r in listing))
    return keyset


def run_pipeline(job, cfg):
    """Executes all steps. Raises Cancelled or StepFailed; any other exception is a bug and is reported as such."""
    import cipherview
    run = job.run_dir
    data = run / "data"
    (run / "benchmark").mkdir(parents=True, exist_ok=True)
    data.mkdir(exist_ok=True)
    input_png, input_bin, second_bin, result_bin = run / "input.png", data / "input.bin", data / "input_again.bin", data / "result.bin"
    info = {"started": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "job": job.id, "sample": job.sample or "upload",
            "configuration": f"1 image, {cfg.threads} pinned OpenMP threads", "keys": "new" if job.new_keys else "existing"}
    write_environment(run / "environment.txt", cfg)
    job.emit("run", name=run.name)
    collector = None
    keyset = None
    try:
        if job.manual:
            job.wait_for("keys", "Chọn bộ khóa", "Chọn dùng bộ khóa đã lưu sẵn trên máy hoặc sinh một bộ khóa mới.", cfg.gate_timeout,
                         key_options(cfg))
            job.new_keys = job.choice == "new"
        keyset = keys_step(job, cfg, run)
        info["keys"] = "new" if job.new_keys else "existing"
        if cfg.collector:
            collector = subprocess.Popen([cfg.python, str(WORKSPACE / "FHEBatchTest" / "scenario_tools.py"), "collect",
                                          "--directory", str(run), "--interval", "5"], stdout=subprocess.DEVNULL,
                                         stderr=subprocess.DEVNULL, start_new_session=True)
        # Step 3: the client encrypts.
        job.wait_for("encrypt", "Mã hóa ảnh", "FHEClient sẽ mã hóa ảnh bằng khóa công khai, rồi mã hóa lại lần thứ hai để so sánh.", cfg.gate_timeout)
        job.step = "encrypt"
        job.emit("step", name="encrypt", state="start")
        began = time.monotonic()
        code, output = run_command(job, [str(cfg.client_bin), "encrypt", keyset.experiment, str(input_png), str(input_bin)],
                                   keyset.client_dir, run / "client_encrypt.log")
        if code != 0 or not input_bin.is_file():
            raise StepFailed("FHEClient không mã hóa được ảnh.\n" + output[-500:])
        encrypt_seconds = time.monotonic() - began
        emit_log(job, "encrypt", output)
        cipher = describe_cipher(input_bin)
        # The same image encrypted a second time: a real second run of the same command.
        again = None
        code2, output2 = run_command(job, [str(cfg.client_bin), "encrypt", keyset.experiment, str(input_png), str(second_bin)],
                                     keyset.client_dir, run / "client_encrypt_again.log")
        if code2 == 0 and second_bin.is_file() and "error" not in cipher:
            try:
                again = cipherview.compare(input_bin, second_bin)
            except cipherview.NotACiphertext:
                again = None
            emit_log(job, "encrypt", "[lần mã hóa thứ hai, cùng ảnh] " + output2.strip().splitlines()[-1] if output2.strip() else "")
        job.emit("step", name="encrypt", state="done", seconds=round(encrypt_seconds, 2), bytes=input_bin.stat().st_size,
                 cipher=cipher, again=again)

        # Step 4: the server computes on the ciphertext.
        job.wait_for("infer", "Suy luận trên bản mã", "FHEServer sẽ tính toàn bộ ResNet-20 trên bản mã. Các lần đo trước mất khoảng 8–9 phút.", cfg.gate_timeout)
        job.step = "infer"
        job.emit("step", name="infer", state="start", input_bytes=input_bin.stat().st_size,
                 total_ops={"bootstrap": st.BOOTSTRAPS, "relu": st.RELUS, "conv": st.CONVOLUTIONS})
        infer_seconds, layers, ops, split = infer_stage(job, cfg, keyset, input_bin, result_bin, run)
        job.progress = 1.0
        result_cipher = describe_cipher(result_bin)
        job.emit("step", name="infer", state="done", seconds=round(infer_seconds, 1), layers=layers,
                 result_bytes=result_bin.stat().st_size, result_cipher=result_cipher)

        # Step 6: the client decrypts.
        job.wait_for("decrypt", "Giải mã kết quả", "FHEClient sẽ giải mã bản mã kết quả bằng khóa bí mật để ra hai điểm số.", cfg.gate_timeout)
        job.step = "decrypt"
        job.emit("step", name="decrypt", state="start", result_bytes=result_bin.stat().st_size)
        began = time.monotonic()
        code, output = run_command(job, [str(cfg.client_bin), "decrypt", keyset.experiment, str(result_bin)], keyset.client_dir, run / "client_decrypt.log")
        if code != 0:
            raise StepFailed("FHEClient không giải mã được kết quả.\n" + output[-500:])
        emit_log(job, "decrypt", output)
        handgun, knife, prediction = parse_decrypt(output)
        decrypt_seconds = time.monotonic() - began
        correct = (prediction == job.true_class) if job.true_class else None
        job.emit("step", name="decrypt", state="done", seconds=round(decrypt_seconds, 2), handgun=handgun, knife=knife,
                 prediction=prediction, true_class=job.true_class, correct=correct)

        # Step 7: the same image through the plaintext model (soft failure).
        plain = None
        if cfg.plain_enabled:
            job.step = "plain"
            job.emit("step", name="plain", state="start")
            try:
                code, output = run_command(job, [cfg.python, str(HERE / "plain_infer.py"), str(input_png)], str(HERE), run / "plain.log", timeout=180)
                plain = json.loads(output.strip().splitlines()[-1]) if code == 0 else None
            except (ValueError, IndexError):
                plain = None
            job.emit("step", name="plain", state="done", plain=plain)

        with open(run / "results.csv", "w") as handle:
            handle.write("image,true_class,handgun_logit,knife_logit,prediction,correct,inference_seconds,status\n")
            handle.write(f"{job.sample or 'upload'},{job.true_class},{handgun},{knife},{prediction},"
                         f"{'' if correct is None else int(correct)},{infer_seconds:.1f},ok\n")
        info.update(finished=datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"), inference_seconds=f"{infer_seconds:.1f}",
                    seconds_per_image=f"{infer_seconds:.1f}")
        job.emit("result", handgun=handgun, knife=knife, prediction=prediction, true_class=job.true_class, correct=correct,
                 plain=plain, encrypt_seconds=round(encrypt_seconds, 2), infer_seconds=round(infer_seconds, 1),
                 decrypt_seconds=round(decrypt_seconds, 2), layers=layers, time_split=split["split"], command_seconds=round(split["total"], 1),
                 ops={"bootstrap": ops[0], "relu": ops[1], "conv": ops[2]}, run_name=Path(run).name)
    finally:
        if collector:
            collector.terminate()
            try:
                collector.wait(timeout=10)
            except subprocess.TimeoutExpired:
                collector.kill()
        remove_keyset(cfg, keyset)
        (run / "run_info.txt").write_text("".join(f"{k}={v}\n" for k, v in info.items()))
        if cfg.collector and (run / "results.csv").is_file():
            subprocess.run([cfg.python, str(WORKSPACE / "FHEBatchTest" / "scenario_tools.py"), "summary", "--run", str(run)],
                           capture_output=True, timeout=60)
