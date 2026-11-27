#!/usr/bin/env python3
"""Web page for scenario 1: upload a 32x32 image, watch it encrypted, evaluated and decrypted.

Standard library plus Pillow. One inference at a time (the machine has room for one 16-thread run).
Usage: server.py [--host 0.0.0.0] [--port 8080]
"""

import argparse
import html
import json
import re
import secrets
import subprocess
import threading
import time
import traceback
from collections import deque
from datetime import datetime
from http import HTTPStatus
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import images
import pipeline
from pipeline import Cancelled, Config, Job, StepFailed

HERE = pipeline.HERE
STATIC = {"index.html": "text/html; charset=utf-8", "app.js": "text/javascript; charset=utf-8", "style.css": "text/css; charset=utf-8"}
MAX_WAITING = 5
JOB_ID = re.compile(r"^[0-9a-f]{16}$")
AVERAGE_JOB_SECONDS = pipeline.REFERENCE["total_seconds"] + 25
RUN_NAME = re.compile(r"^web_\d{8}_\d{6}_[0-9a-f]{4}$")
# files of a run that may be read from the web. Uploaded pictures and key files are never listed.
RUN_FILES = {
    "run_info.txt": "Thông tin lần chạy", "environment.txt": "Máy và cấu hình", "keygen.log": "FHEClient: sinh khóa",
    "client_encrypt.log": "FHEClient: mã hóa", "client_encrypt_again.log": "FHEClient: mã hóa lần hai", "server_full.log": "FHEServer: toàn bộ đầu ra",
    "steps.log": "FHEServer: từng phép toán", "console.log": "Nhật ký hiển thị", "client_decrypt.log": "FHEClient: giải mã", "plain.log": "Mô hình bản rõ",
    "results.csv": "Kết quả", "resources.csv": "CPU và RAM theo thời gian", "SUMMARY.md": "Tóm tắt",
    "benchmark/fhe-operation-events.csv": "Mọi phép toán (CSV)", "benchmark/fhe-operation-profile.md": "Thống kê theo phép toán",
    "data/input.bin": "Bản mã đầu vào (tệp thật)", "data/input_again.bin": "Bản mã đầu vào, lần mã hóa hai", "data/result.bin": "Bản mã kết quả (tệp thật)",
}
BINARY = {"data/input.bin", "data/input_again.bin", "data/result.bin"}

class Manager:
    def __init__(self, cfg):
        self.cfg = cfg
        self.lock = threading.Lock()
        self.queue = deque()
        self.jobs = {}
        self.running = None
        self.wake = threading.Event()
        self.blocked_reason = None
        threading.Thread(target=self.worker, daemon=True, name="worker").start()

    # --- submitting

    def submit(self, owner, image, true_class="", sample="", new_keys=False, manual=False):
        with self.lock:
            for job in self.jobs.values():
                if job.owner == owner and not job.finished():
                    raise images.UploadError("Bạn đang có một ảnh đang chờ hoặc đang chạy. Hãy đợi hoặc hủy ảnh đó trước.")
            if len(self.queue) >= MAX_WAITING:
                raise QueueFull()
            job_id = secrets.token_hex(8)
            run_dir = self.cfg.runs_root / f"web_{datetime.now():%Y%m%d_%H%M%S}_{job_id[:4]}"
            run_dir.mkdir(parents=True)
            image.save(run_dir / "input.png", format="PNG")
            job = Job(job_id, owner, run_dir, true_class, sample, new_keys, manual)
            self.jobs[job_id] = job
            self.queue.append(job)
            self.forget_old_jobs()
            self.announce_positions()
        job.emit("state", state="queued")
        self.wake.set()
        return job

    def forget_old_jobs(self):
        finished = sorted((j for j in self.jobs.values() if j.finished()), key=lambda j: j.created)
        for job in finished[:-30]:
            del self.jobs[job.id]

    def get(self, job_id):
        return self.jobs.get(job_id) if JOB_ID.match(job_id) else None

    def cancel(self, job):
        with self.lock:
            if job in self.queue:
                self.queue.remove(job)
                self.announce_positions()
                job.cancelled = True
                job.emit("state", state="cancelled", step="queue")
                return
        job.cancel()

    # --- queue information

    def remaining_of_running(self):
        job = self.running
        if not job:
            return 0
        elapsed = max((e.get("elapsed", 0) for e in reversed(job.events) if e["type"] == "trace"), default=0)
        return max(30, round(pipeline.estimate_remaining(job.progress, elapsed))) if job.step == "infer" else AVERAGE_JOB_SECONDS

    def announce_positions(self):
        """Called with self.lock held."""
        ahead = self.remaining_of_running()
        for position, job in enumerate(self.queue, start=1):
            job.emit("queue", position=position, wait_seconds=ahead + (position - 1) * AVERAGE_JOB_SECONDS,
                     running_progress=round(self.running.progress, 3) if self.running else None)

    def status(self):
        running = self.running
        return {"busy": bool(running), "queue": len(self.queue), "max_waiting": MAX_WAITING,
                "free_gib": round(pipeline.available_gib(), 1), "problem": self.cfg.problem(), "blocked": self.blocked_reason,
                "running": {"id": running.id, "step": running.step, "progress": round(running.progress, 3)} if running else None,
                "seconds_per_image": AVERAGE_JOB_SECONDS, "threads": self.cfg.threads,
                "new_keys": self.cfg.allow_new_keys, "keygen_seconds": self.cfg.keygen_seconds_measured,
                "disk_free_gib": round(pipeline.disk_free_gib(self.cfg.keys_root if self.cfg.keys_root.exists() else self.cfg.keys_root.parent), 1),
                "min_disk_gib": self.cfg.min_disk_gib}

    # --- the worker

    def worker(self):
        while True:
            with self.lock:
                job = self.queue[0] if self.queue else None
            if job is None:
                self.wake.wait(timeout=5)
                self.wake.clear()
                continue
            handle, reason = pipeline.try_take_machine(self.cfg)
            if handle is None:
                if reason != self.blocked_reason:
                    self.blocked_reason = reason
                    job.emit("blocked", reason=reason)
                self.wake.wait(timeout=3)
                self.wake.clear()
                continue
            self.blocked_reason = None
            with self.lock:
                if not self.queue or self.queue[0] is not job:          # cancelled while we took the machine
                    handle.close()
                    continue
                self.queue.popleft()
                self.running = job
            job.emit("state", state="running")
            self.run(job)
            handle.close()
            with self.lock:
                self.running = None
                self.announce_positions()
            try:
                pipeline.clean_old_data(self.cfg)
            except OSError:
                pass

    def run(self, job):
        try:
            pipeline.run_pipeline(job, self.cfg)
            job.emit("state", state="done")
        except Cancelled:
            job.emit("state", state="cancelled", step=job.step)
        except StepFailed as error:
            job.emit("state", state="failed", step=job.step, message=str(error))
        except Exception as error:                                       # a bug: say so, do not hide it
            traceback.print_exc()
            job.emit("state", state="failed", step=job.step, message=f"Lỗi nội bộ: {error!r}")


class QueueFull(Exception):
    pass


def git_commit(cfg):
    try:
        return subprocess.run(["git", "-C", str(cfg.backend), "rev-parse", "--short", "HEAD"], capture_output=True, text=True,
                              timeout=5).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return ""


class Handler(BaseHTTPRequestHandler):
    manager = None
    server_version = "FHEWeb"

    def log_message(self, fmt, *args):
        pass

    # --- helpers

    def send_bytes(self, status, body, content_type, extra=None):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for key, value in (extra or {}).items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def send_json(self, status, payload):
        self.send_bytes(status, json.dumps(payload, ensure_ascii=False).encode(), "application/json; charset=utf-8")

    def error(self, status, message):
        self.send_json(status, {"error": message})

    def client_ip(self):
        return self.client_address[0]

    # --- routes

    def do_GET(self):
        url = urlparse(self.path)
        path, query = url.path, parse_qs(url.query)
        if path in ("/", "/index.html"):
            return self.static("index.html")
        if path.startswith("/static/") and path[8:] in STATIC:
            return self.static(path[8:])
        if path == "/api/status":
            return self.send_json(200, self.manager.status())
        if path == "/api/samples":
            return self.samples()
        if path == "/api/sample_image":
            return self.sample_image(query.get("path", [""])[0])
        if path == "/runs":
            return self.runs_index()
        match = re.match(r"^/runs/(web_[0-9_a-f]+)/?$", path)
        if match:
            return self.run_page(match.group(1))
        match = re.match(r"^/runs/(web_[0-9_a-f]+)/((?:benchmark/|data/)?[A-Za-z0-9_.-]+)$", path)
        if match:
            return self.run_file(match.group(1), match.group(2))
        match = re.match(r"^/api/jobs/([0-9a-f]{16})(?:/(events|image))?$", path)
        if match:
            job = self.manager.get(match.group(1))
            if job is None:
                return self.error(404, "Không tìm thấy lần chạy này.")
            what = match.group(2)
            if what == "events":
                return self.events(job, query)
            if what == "image":
                return self.job_file(job, "input.png")
            return self.send_json(200, {"id": job.id, "state": job.state, "step": job.step, "progress": job.progress})
        self.error(404, "Không có trang này.")

    def do_POST(self):
        url = urlparse(self.path)
        if url.path == "/api/jobs":
            return self.create_job(parse_qs(url.query))
        match = re.match(r"^/api/jobs/([0-9a-f]{16})/next$", url.path)
        if match:
            job = self.manager.get(match.group(1))
            if job is None:
                return self.error(404, "Không tìm thấy lần chạy này.")
            query = parse_qs(url.query)
            if not job.proceed(query.get("step", [""])[0], query.get("choice", [""])[0]):
                return self.error(409, "Lần chạy không đang chờ bước này.")
            return self.send_json(200, {"ok": True})
        match = re.match(r"^/api/jobs/([0-9a-f]{16})/cancel$", url.path)
        if match:
            job = self.manager.get(match.group(1))
            if job is None:
                return self.error(404, "Không tìm thấy lần chạy này.")
            if not job.finished():
                self.manager.cancel(job)
            return self.send_json(200, {"state": job.state})
        self.error(404, "Không có trang này.")

    def static(self, name):
        self.send_bytes(200, (HERE / "static" / name).read_bytes(), STATIC[name])

    def samples(self):
        dataset = self.manager.cfg.dataset
        items = [{"path": f"{cls}/{p.name}", "label": cls} for cls in ("Handgun", "Knife") for p in sorted((dataset / cls).glob("*.png"))]
        self.send_json(200, {"samples": items})

    def sample_image(self, name):
        if not images.SAMPLE_PATTERN.match(name):
            return self.error(400, "Tên ảnh mẫu không hợp lệ.")
        path = self.manager.cfg.dataset / name
        if not path.is_file():
            return self.error(404, "Không có ảnh mẫu này.")
        self.send_bytes(200, path.read_bytes(), "image/png")

    def job_file(self, job, name):
        path = job.run_dir / name
        if not path.is_file():
            return self.error(404, "Chưa có ảnh này.")
        self.send_bytes(200, path.read_bytes(), "image/png")

    def runs_index(self):
        root = self.manager.cfg.runs_root
        names = sorted((p.name for p in root.glob("web_*") if RUN_NAME.match(p.name)), reverse=True)[:100]
        rows = "".join(f'<li><a href="/runs/{n}/">{n}</a></li>' for n in names)
        self.send_bytes(200, f"<!doctype html><meta charset=utf-8><title>Các lần chạy</title><body style='font:16px system-ui;max-width:720px;margin:24px auto'>"
                             f"<h1>Các lần chạy (mới nhất trước)</h1><p><a href='/'>← Về trang chính</a></p><ul>{rows}</ul></body>".encode(), "text/html; charset=utf-8")

    def run_page(self, name):
        run = self.manager.cfg.runs_root / name
        if not RUN_NAME.match(name) or not run.is_dir():
            return self.error(404, "Không có lần chạy này.")
        links, shown = "", ""
        for rel, label in RUN_FILES.items():
            path = run / rel
            if path.is_file():
                links += f'<li><a href="/runs/{name}/{rel}">{label}</a> <small>({rel}, {path.stat().st_size:,} byte)</small></li>'
        # the logs that are short enough are shown on the page itself, in the order the steps ran
        for rel in ("run_info.txt", "keygen.log", "client_encrypt.log", "client_encrypt_again.log", "steps.log", "client_decrypt.log", "plain.log", "results.csv"):
            path = run / rel
            if path.is_file() and path.stat().st_size <= 200_000:
                text = html.escape(path.read_text(errors="replace"))
                shown += f"<h2>{RUN_FILES[rel]} <small>({rel})</small></h2><pre>{text}</pre>"
        style = ("<style>body{font:16px/1.5 system-ui;max-width:900px;margin:24px auto;padding:0 16px}pre{background:#f2f4f7;padding:12px;border-radius:8px;"
                 "overflow:auto;font-size:13px}h2{font-size:1.05rem;margin:22px 0 6px}small{color:#666}</style>")
        self.send_bytes(200, (f"<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'><title>{name}</title>{style}"
                              f"<h1>Nhật ký chi tiết: {name}</h1><p><a href='/runs'>← Các lần chạy</a> · <a href='/'>Trang chính</a></p>"
                              f"<h2>Tất cả các tệp của lần chạy</h2><ul>{links}</ul>{shown}").encode(), "text/html; charset=utf-8")

    def run_file(self, name, rel):
        run = self.manager.cfg.runs_root / name
        if not RUN_NAME.match(name) or rel not in RUN_FILES or not (run / rel).is_file():
            return self.error(404, "Không có tệp này.")
        kind = "application/octet-stream" if rel in BINARY else "text/plain; charset=utf-8"
        self.send_bytes(200, (run / rel).read_bytes(), kind, {"Content-Disposition": f'inline; filename="{Path(rel).name}"'})

    def drain(self, length, limit=8 * 1024 * 1024):
        """Reads and drops an oversized body so the browser sees our message, not a broken connection."""
        remaining = min(length, limit)
        while remaining > 0:
            chunk = self.rfile.read(min(65536, remaining))
            if not chunk:
                break
            remaining -= len(chunk)

    def create_job(self, query):
        sample = query.get("sample", [""])[0]
        true_class = query.get("label", [""])[0]
        if true_class not in ("", "Handgun", "Knife"):
            return self.error(400, "Nhãn thật không hợp lệ.")
        new_keys = query.get("newkeys", [""])[0] == "1"
        if new_keys and not self.manager.cfg.allow_new_keys:
            return self.error(400, "Máy chủ này không cho sinh khóa mới.")
        try:
            if sample:
                if not images.SAMPLE_PATTERN.match(sample) or not (self.manager.cfg.dataset / sample).is_file():
                    return self.error(400, "Ảnh mẫu không hợp lệ.")
                data = (self.manager.cfg.dataset / sample).read_bytes()
                true_class = sample.split("/")[0]
            else:
                try:
                    length = int(self.headers.get("Content-Length", ""))
                except ValueError:
                    return self.error(411, "Thiếu Content-Length.")
                if length > images.MAX_UPLOAD_BYTES:
                    self.drain(length)
                    return self.error(413, "Ảnh lớn hơn 2 MB.")
                data = self.rfile.read(length)
            image = images.load_upload(data)
            job = self.manager.submit(self.client_ip(), image, true_class, sample, new_keys, query.get("manual", [""])[0] == "1")
        except images.UploadError as error:
            return self.error(400, str(error))
        except QueueFull:
            return self.error(429, f"Hàng đợi đã đầy ({MAX_WAITING} ảnh). Thử lại sau.")
        self.send_json(201, {"id": job.id})

    def events(self, job, query):
        try:
            cursor = int(query.get("after", [self.headers.get("Last-Event-ID", "-1")])[0]) + 1
        except ValueError:
            cursor = 0
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Accel-Buffering", "no")
        self.end_headers()
        try:
            while True:
                with job.cond:
                    while cursor >= len(job.events) and not job.finished():
                        if not job.cond.wait(timeout=15):
                            self.wfile.write(b": keep-alive\n\n")
                            self.wfile.flush()
                    batch = job.events[cursor:]
                    done = job.finished() and cursor + len(batch) >= len(job.events)
                for event in batch:
                    self.wfile.write(f"id: {event['seq']}\ndata: {json.dumps(event, ensure_ascii=False)}\n\n".encode())
                cursor += len(batch)
                self.wfile.flush()
                if done:
                    return
        except (BrokenPipeError, ConnectionResetError):
            return


def make_server(cfg, host, port):
    cfg.commit = git_commit(cfg)
    cfg.runs_root.mkdir(parents=True, exist_ok=True)
    pipeline.clean_stale_keysets(cfg)
    Handler.manager = Manager(cfg)
    server = ThreadingHTTPServer((host, port), Handler)
    server.daemon_threads = True
    return server


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8080)
    arguments = parser.parse_args()
    cfg = Config()
    server = make_server(cfg, arguments.host, arguments.port)
    problem = cfg.problem()
    print(f"FHEWeb listening on http://{arguments.host}:{arguments.port}  (keyset {cfg.keyset}, runs in {cfg.runs_root})", flush=True)
    if problem:
        print(f"WARNING: {problem}. Requests will wait until this is fixed.", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
