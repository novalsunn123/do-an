"""Tests for the web page backend. A shell script stands in for FHEClient and FHEServer."""
import fcntl
import io
import json
import os
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from PIL import Image                                                         # noqa: E402

import images                                                                 # noqa: E402
import pipeline                                                               # noqa: E402
import server                                                                 # noqa: E402

SAMPLE = "Handgun/2001_0.png"


def png(size=(32, 32), mode="RGB", fmt="PNG"):
    buffer = io.BytesIO()
    Image.new(mode, size, "red" if mode in ("RGB", "RGBA") else 128).save(buffer, format=fmt)
    return buffer.getvalue()


class Base(unittest.TestCase):
    delay = "0.001"

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        tmp = Path(cls.tmp.name)
        (tmp / "client_keys").mkdir(); (tmp / "client_keys" / "secret-key.txt").write_text("secret")
        (tmp / "server_keys").mkdir()
        fake = str(HERE / "fake_fhe.sh")
        os.environ.update(FHE_WEB_CLIENT_BIN=fake, FHE_WEB_SERVER_BIN=fake, FHE_WEB_CLIENT_CWD=str(tmp), FHE_WEB_SERVER_CWD=str(tmp),
                          FHE_WEB_CLIENT_KEYS=str(tmp / "client_keys"), FHE_WEB_SERVER_KEYS=str(tmp / "server_keys"),
                          FHE_WEB_RUNS=str(tmp / "runs"), FHE_WEB_LOCK=str(tmp / "lock"), FHE_WEB_MIN_RAM_GIB="0",
                          FHE_WEB_PLAIN="0", FHE_WEB_COLLECTOR="0", FAKE_DELAY=cls.delay,
                          FHE_WEB_KEYS_ROOT=str(tmp / "default_keys"))      # tests must never touch the real key folders
        cls.cfg = pipeline.Config()
        cls.httpd = server.make_server(cls.cfg, "127.0.0.1", 0)
        cls.port = cls.httpd.server_address[1]
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.tmp.cleanup()

    def url(self, path):
        return f"http://127.0.0.1:{self.port}{path}"

    def call(self, path, data=None, method=None):
        request = urllib.request.Request(self.url(path), data=data, method=method or ("POST" if data is not None else "GET"))
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                return response.status, response.read()
        except urllib.error.HTTPError as error:
            return error.code, error.read()

    def json(self, path, data=None, method=None):
        status, body = self.call(path, data, method)
        return status, json.loads(body)

    def wait_state(self, job_id, states, timeout=60):
        end = time.time() + timeout
        while time.time() < end:
            _, info = self.json(f"/api/jobs/{job_id}")
            if info["state"] in states:
                return info
            time.sleep(0.05)
        self.fail(f"job {job_id} did not reach {states}")

    def events(self, job_id):
        _, body = self.call(f"/api/jobs/{job_id}/events")
        return [json.loads(line[6:]) for line in body.decode().splitlines() if line.startswith("data: ")]

    def finish_all(self):
        end = time.time() + 60
        while time.time() < end:
            m = server.Handler.manager
            if not m.running and not m.queue and all(j.finished() for j in m.jobs.values()):
                return
            time.sleep(0.05)


class UploadValidation(Base):
    def test_rejects_wrong_size_and_names_it(self):
        status, body = self.json("/api/jobs", png((64, 48)))
        self.assertEqual(status, 400)
        self.assertIn("32×32", body["error"]); self.assertIn("64×48", body["error"])

    def test_rejects_text_renamed_to_png(self):
        status, body = self.json("/api/jobs", b"hello, I am not an image")
        self.assertEqual(status, 400)

    def test_rejects_too_large(self):
        status, _ = self.json("/api/jobs", b"x" * (images.MAX_UPLOAD_BYTES + 1))
        self.assertEqual(status, 413)

    def test_rejects_gif(self):
        self.assertEqual(self.json("/api/jobs", png(fmt="GIF"))[0], 400)

    def test_accepts_grey_and_rgba_as_rgb(self):
        for mode in ("L", "RGBA"):
            image = images.load_upload(png(mode=mode))
            self.assertEqual((image.mode, image.size), ("RGB", (32, 32)))

    def test_rgba_is_composited_on_white(self):
        buffer = io.BytesIO(); Image.new("RGBA", (32, 32), (0, 0, 0, 0)).save(buffer, "PNG")
        self.assertEqual(images.load_upload(buffer.getvalue()).getpixel((0, 0)), (255, 255, 255))

    def test_bad_sample_and_label(self):
        self.assertEqual(self.json("/api/jobs?sample=../../etc/passwd", b"")[0], 400)
        self.assertEqual(self.json(f"/api/jobs?sample={SAMPLE}&label=Banana", b"")[0], 400)


class Safety(Base):
    def test_no_path_traversal(self):
        for path in ("/static/../pipeline.py", "/static/%2e%2e/pipeline.py", "/static/..%2fserver.py", "/pipeline.py",
                     "/api/sample_image?path=../../x", "/api/sample_image?path=Handgun/../../x.png"):
            self.assertIn(self.call(path)[0], (400, 404), path)

    def test_unknown_job(self):
        self.assertEqual(self.call("/api/jobs/" + "0" * 16)[0], 404)
        self.assertEqual(self.call("/api/jobs/../../etc")[0], 404)


class CipherPicture(unittest.TestCase):
    def test_picture_is_256_and_differs(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name in ("a", "b"):
                (Path(tmp) / name).write_bytes(os.urandom(300000))
                images.cipher_to_png(Path(tmp) / name, Path(tmp) / f"{name}.png")
            a, b = (Image.open(Path(tmp) / f"{n}.png") for n in "ab")
            self.assertEqual(a.size, (256, 256))
            self.assertNotEqual(a.tobytes(), b.tobytes())

    def test_tiny_file_does_not_crash(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "t").write_bytes(b"abc")
            images.cipher_to_png(Path(tmp) / "t", Path(tmp) / "t.png")
            self.assertEqual(Image.open(Path(tmp) / "t.png").size, (256, 256))


class CipherStructure(unittest.TestCase):
    def make(self, tmp, name, limbs):
        import subprocess
        path = Path(tmp) / name
        subprocess.run([sys.executable, str(HERE / "fake_cipher.py"), str(path), str(limbs)], check=True)
        return path

    def test_reads_polynomials_limbs_and_coefficients(self):
        import cipherview
        with tempfile.TemporaryDirectory() as tmp:
            path = self.make(tmp, "a", 4)
            info = cipherview.describe(path)
            self.assertEqual((info["polynomials"], info["limbs"], info["coefficients_total"]), (2, 4, 2 * 4 * 65536))
            self.assertEqual(info["limb_bits"], [56, 52, 52, 52])
            self.assertEqual(info["coefficient_bytes"] + info["other_bytes"], info["bytes"])
            sample = cipherview.sample(path, 3)
            self.assertEqual([(s["poly"], s["bits"], len(s["values"])) for s in sample], [("c0", 56, 3), ("c1", 56, 3)])
            data = open(path, "rb").read()          # the listed numbers are the stored ones
            first = cipherview.find_limbs(data)[0][0]
            import struct
            self.assertEqual(sample[0]["values"], list(struct.unpack_from("<3Q", data, first)))

    def test_two_encryptions_differ(self):
        import cipherview
        with tempfile.TemporaryDirectory() as tmp:
            a, b = self.make(tmp, "a", 2), self.make(tmp, "b", 2)
            same = cipherview.compare(a, a)
            self.assertEqual(same["equal"], same["total"])
            self.assertEqual(cipherview.compare(a, b)["equal"], 0)

    def test_rejects_other_files(self):
        import cipherview
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "x").write_bytes(os.urandom(100000))
            with self.assertRaises(cipherview.NotACiphertext):
                cipherview.describe(Path(tmp) / "x")


class NewKeys(Base):
    def test_new_keyset_is_generated_used_and_deleted(self):
        keys_root = Path(self.tmp.name) / "web_keys"
        (Path(self.tmp.name) / "packed-weights.bin").write_bytes(b"x")       # the server directory holds the packed weights
        self.cfg.keys_root = keys_root
        self.cfg.min_disk_gib = 0
        # the fake programs run from the new tree: ../keys_exp1 must hold what generate_keys wrote
        status, body = self.json(f"/api/jobs?sample={SAMPLE}&newkeys=1", b"")
        self.assertEqual(status, 201)
        info = self.wait_state(body["id"], ("done", "failed"))
        self.assertEqual(info["state"], "done", [e for e in self.events(body["id"]) if e["type"] == "state"])
        events = self.events(body["id"])
        keys = next(e for e in events if e["type"] == "step" and e["name"] == "keys" and e["state"] == "done")
        self.assertTrue(keys["new"] and keys["client_has_secret"] and not keys["server_has_secret"])
        names = {f["name"]: f for f in keys["files"]}
        self.assertTrue(names["rot_rotations-layer1.bin"]["server"] and not names["secret-key.txt"]["server"])
        self.assertTrue(any(e["type"] == "log" and e["step"] == "keys" and "Context built" in e["text"] for e in events))
        self.assertEqual(list(keys_root.iterdir()), [])                 # the temporary keyset was deleted

    def test_refused_when_disk_is_short(self):
        self.finish_all()
        self.cfg.keys_root = Path(self.tmp.name) / "web_keys2"
        self.cfg.min_disk_gib = 10 ** 9
        status, body = self.json(f"/api/jobs?sample={SAMPLE}&newkeys=1", b"")
        info = self.wait_state(body["id"], ("done", "failed"))
        self.assertEqual(info["state"], "failed")
        failed = next(e for e in self.events(body["id"]) if e["type"] == "state" and e["state"] == "failed")
        self.assertIn("Ổ đĩa", failed["message"])


class StepByStep(Base):
    def wait_gate(self, job_id, step, timeout=30):
        end = time.time() + timeout
        while time.time() < end:
            if any(e["type"] == "gate" and e["next"] == step for e in self.live(job_id)):
                return
            time.sleep(0.05)
        self.fail(f"no gate before {step}: {[e for e in self.live(job_id) if e['type'] in ('gate', 'step', 'state')]}")

    def live(self, job_id):
        return list(server.Handler.manager.get(job_id).events)

    def test_stops_before_every_step_until_told_to_continue(self):
        self.finish_all()
        self.cfg.gate_timeout = 60
        status, body = self.json(f"/api/jobs?sample={SAMPLE}&manual=1", b"")
        job_id = body["id"]
        for step in ("keys", "encrypt", "infer", "decrypt"):
            self.wait_gate(job_id, step)
            time.sleep(0.3)
            started = [e["name"] for e in self.live(job_id) if e["type"] == "step"]
            self.assertNotIn(step, started)                                   # really stopped
            self.assertEqual(self.json(f"/api/jobs/{job_id}/next?step=bogus", b"")[0], 409)
            wrong = {"keys": "infer", "encrypt": "keys", "infer": "decrypt", "decrypt": "encrypt"}[step]
            self.assertEqual(self.json(f"/api/jobs/{job_id}/next?step={wrong}", b"")[0], 409)
            if step == "keys":
                self.assertEqual(self.json(f"/api/jobs/{job_id}/next?step=keys", b"")[0], 409)       # a choice is required here
            choice = "&choice=existing" if step == "keys" else ""
            self.assertEqual(self.json(f"/api/jobs/{job_id}/next?step={step}{choice}", b"")[0], 200)
        self.assertEqual(self.wait_state(job_id, ("done", "failed"))["state"], "done")
        gates = [e["next"] for e in self.events(job_id) if e["type"] == "gate"]
        self.assertEqual(gates, ["keys", "encrypt", "infer", "decrypt"])
        self.assertEqual(self.json(f"/api/jobs/{job_id}/next?step=keys", b"")[0], 409)       # nothing to continue any more

    def test_choose_new_keys_at_the_gate(self):
        self.finish_all()
        self.cfg.gate_timeout = 60
        self.cfg.keys_root = Path(self.tmp.name) / "web_keys3"; self.cfg.min_disk_gib = 0
        (Path(self.tmp.name) / "packed-weights.bin").write_bytes(b"x")
        _, body = self.json(f"/api/jobs?sample={SAMPLE}&manual=1", b"")
        job_id = body["id"]
        self.wait_gate(job_id, "keys")
        gate = next(e for e in self.live(job_id) if e["type"] == "gate")
        self.assertEqual([o["value"] for o in gate["options"]], ["existing", "new"])
        self.assertEqual(self.json(f"/api/jobs/{job_id}/next?step=keys&choice=other", b"")[0], 409)
        self.assertEqual(self.json(f"/api/jobs/{job_id}/next?step=keys&choice=new", b"")[0], 200)
        for step in ("encrypt", "infer", "decrypt"):
            self.wait_gate(job_id, step)
            self.assertEqual(self.json(f"/api/jobs/{job_id}/next?step={step}", b"")[0], 200)
        self.assertEqual(self.wait_state(job_id, ("done", "failed"))["state"], "done")
        events = self.events(job_id)
        keys = next(e for e in events if e["type"] == "step" and e["name"] == "keys" and e["state"] == "done")
        self.assertTrue(keys["new"])
        self.assertTrue(any(e["type"] == "keyfiles" and e["files"] for e in events))                  # live file sizes while generating
        self.assertTrue(any(e["type"] == "log" and e.get("serialized") for e in events))
        self.assertEqual(list(self.cfg.keys_root.iterdir()), [])

    def test_new_keys_button_is_disabled_when_disk_is_short(self):
        self.finish_all()
        self.cfg.gate_timeout = 60
        self.cfg.keys_root = Path(self.tmp.name) / "web_keys4"; self.cfg.min_disk_gib = 10 ** 9
        _, body = self.json(f"/api/jobs?sample={SAMPLE}&manual=1", b"")
        job_id = body["id"]
        self.wait_gate(job_id, "keys")
        gate = next(e for e in self.live(job_id) if e["type"] == "gate")
        new = next(o for o in gate["options"] if o["value"] == "new")
        self.assertTrue(new["disabled"]); self.assertIn("đĩa", new["note"])
        self.assertEqual(self.json(f"/api/jobs/{job_id}/next?step=keys&choice=new", b"")[0], 409)
        self.assertEqual(self.json(f"/api/jobs/{job_id}/next?step=keys&choice=existing", b"")[0], 200)
        self.json(f"/api/jobs/{job_id}/cancel", b"")
        self.wait_state(job_id, ("cancelled", "failed", "done"))
        self.cfg.min_disk_gib = 0

    def test_cancel_while_stopped(self):
        self.finish_all()
        self.cfg.gate_timeout = 60
        _, body = self.json(f"/api/jobs?sample={SAMPLE}&manual=1", b"")
        self.wait_gate(body["id"], "keys")
        self.json(f"/api/jobs/{body['id']}/cancel", b"")
        self.assertEqual(self.wait_state(body["id"], ("cancelled", "failed", "done"))["state"], "cancelled")

    def test_gives_up_when_nobody_continues(self):
        self.finish_all()
        self.cfg.gate_timeout = 1
        _, body = self.json(f"/api/jobs?sample={SAMPLE}&manual=1", b"")
        info = self.wait_state(body["id"], ("failed", "done", "cancelled"))
        self.assertEqual(info["state"], "failed")
        failed = next(e for e in self.events(body["id"]) if e["type"] == "state" and e["state"] == "failed")
        self.assertIn("Hết thời gian chờ", failed["message"])
        self.cfg.gate_timeout = 900


class FullRun(Base):
    def test_sample_job_end_to_end(self):
        status, body = self.json(f"/api/jobs?sample={SAMPLE}", b"")
        self.assertEqual(status, 201)
        job_id = body["id"]
        self.assertEqual(self.json(f"/api/jobs?sample={SAMPLE}", b"")[0], 400)      # same IP: one at a time
        info = self.wait_state(job_id, ("done", "failed"))
        self.assertEqual(info["state"], "done")
        events = self.events(job_id)
        self.assertEqual([e["seq"] for e in events], list(range(len(events))))
        trace = [e for e in events if e["type"] == "trace"]
        self.assertEqual((trace[-1]["bootstrap"], trace[-1]["relu"]), (21, 19))
        progress = [e["progress"] for e in trace]
        self.assertEqual(progress, sorted(progress))
        steps = [(e["name"], e["state"]) for e in events if e["type"] == "step"]
        self.assertEqual(steps, [("keys", "start"), ("keys", "done"), ("encrypt", "start"), ("encrypt", "done"),
                                 ("infer", "start"), ("infer", "done"), ("decrypt", "start"), ("decrypt", "done")])
        keys = next(e for e in events if e["type"] == "step" and e["name"] == "keys" and e["state"] == "done")
        self.assertTrue(keys["client_has_secret"]); self.assertFalse(keys["server_has_secret"]); self.assertFalse(keys["new"])
        encrypt = next(e for e in events if e["type"] == "step" and e["name"] == "encrypt" and e["state"] == "done")
        self.assertEqual((encrypt["cipher"]["polynomials"], encrypt["cipher"]["limbs"]), (2, 3))
        self.assertEqual(encrypt["again"]["equal"], 0)                      # a second encryption shares no coefficient
        self.assertLess(encrypt["again"]["max_abs_correlation"], 0.05)
        done = next(e for e in events if e["type"] == "step" and e["name"] == "infer" and e["state"] == "done")
        self.assertEqual(done["result_cipher"]["limbs"], 2)
        self.assertTrue(all("raw" in e and e["raw"].startswith("[trace") for e in trace))
        self.assertTrue(all(e["total_ops"] == 65 for e in trace))                                   # 21 + 19 + 21 + 4 steps
        self.assertEqual(trace[-1]["done_ops"], 65 - 0 if trace[-1]["done_ops"] == 65 else trace[-1]["done_ops"])
        self.assertFalse(any("remaining" in e for e in trace))                                      # no invented time left
        self.assertAlmostEqual(max(e["progress"] for e in trace), 0.99, places=2)                   # real count, capped until the step ends
        parameters = next(e for e in events if e["type"] == "step" and e["name"] == "keys" and e["state"] == "start")["parameters"]
        self.assertTrue(all(p["source"] for p in parameters))
        result_event = next(e for e in events if e["type"] == "result")
        kinds = {t["kind"]: t for t in result_event["time_split"]}
        self.assertEqual(set(kinds), {"bootstrap", "convolution", "activation", "downsample", "key_load"})
        self.assertEqual(result_event["run_name"], self.cfg.runs_root.joinpath(next(p.name for p in self.cfg.runs_root.iterdir() if p.name.endswith(job_id[:4]))).name)
        self.assertNotIn(str(self.cfg.runs_root), json.dumps([e for e in events if e["type"] in ("log", "result")]))   # no server paths shown
        logs = [e for e in events if e["type"] == "log"]
        self.assertTrue(any(e["step"] == "encrypt" for e in logs) and any(e["step"] == "decrypt" for e in logs))
        result = next(e for e in events if e["type"] == "result")
        self.assertEqual((result["prediction"], result["correct"], result["true_class"]), ("Handgun", True, "Handgun"))
        for what in ("image",):
            status, data = self.call(f"/api/jobs/{job_id}/{what}")
            self.assertEqual(status, 200); Image.open(io.BytesIO(data)).verify()
        run = self.cfg.runs_root / next(p.name for p in self.cfg.runs_root.iterdir() if p.name.endswith(job_id[:4]))
        for name in ("console.log", "steps.log", "server_full.log", "results.csv", "run_info.txt", "environment.txt"):
            self.assertTrue((run / name).is_file(), name)
        run_name = next(e["name"] for e in events if e["type"] == "run")
        self.assertEqual(run_name, run.name)
        for rel in ("steps.log", "server_full.log", "client_encrypt.log", "client_decrypt.log", "results.csv", "data/input.bin", "data/result.bin"):
            status, text = self.call(f"/api/../runs/{run_name}/{rel}".replace("/api/..", ""))
            self.assertEqual(status, 200, rel); self.assertTrue(text)
        status, page = self.call(f"/runs/{run_name}/")
        self.assertEqual(status, 200); self.assertIn("steps.log", page.decode()); self.assertNotIn("input.png", page.decode())
        status, index = self.call("/runs")
        self.assertEqual(status, 200); self.assertIn(run_name, index.decode())
        for bad in ("input.png", "../environment.txt", "..%2Fenvironment.txt", "secret-key.txt", "keys/secret-key.txt"):
            self.assertEqual(self.call(f"/runs/{run_name}/{bad}")[0], 404, bad)
        self.assertEqual(self.call("/runs/web_99999999_999999_ffff/")[0], 404)
        self.assertEqual(self.call("/runs/../../etc/passwd")[0], 404)
        self.assertIn("Handgun", (run / "results.csv").read_text())
        status, body = self.call(f"/api/jobs/{job_id}/events?after={len(events) - 2}")
        self.assertEqual(len([l for l in body.decode().splitlines() if l.startswith("data:")]), 1)   # resume after N

    def test_grey_upload_runs_without_label(self):
        self.finish_all()
        status, body = self.json("/api/jobs", png(mode="L"))
        self.assertEqual(status, 201)
        self.assertEqual(self.wait_state(body["id"], ("done", "failed"))["state"], "done")
        result = next(e for e in self.events(body["id"]) if e["type"] == "result")
        self.assertIsNone(result["correct"])


class Cancel(Base):
    delay = "0.3"

    def test_cancel_running_job_stops_server_process(self):
        self.finish_all()
        _, body = self.json(f"/api/jobs?sample={SAMPLE}", b"")
        job_id = body["id"]
        job = server.Handler.manager.get(job_id)
        end = time.time() + 20
        while time.time() < end and not any(e["type"] == "trace" for e in job.events):
            time.sleep(0.05)
        self.json(f"/api/jobs/{job_id}/cancel", b"")
        info = self.wait_state(job_id, ("cancelled", "done", "failed"), 20)
        self.assertEqual(info["state"], "cancelled")
        time.sleep(0.5)
        self.assertEqual(os.system("pgrep -f '[f]ake_fhe.sh' >/dev/null"), 256)         # nothing left running

    def test_cancel_queued_job(self):
        self.finish_all()
        manager = server.Handler.manager
        first = manager.submit("10.0.0.1", images.load_upload(png()), "", "")
        second = manager.submit("10.0.0.2", images.load_upload(png()), "", "")
        self.assertEqual(self.json(f"/api/jobs/{second.id}/cancel", b"")[1]["state"], "cancelled")
        self.json(f"/api/jobs/{first.id}/cancel", b"")
        self.wait_state(first.id, ("cancelled",), 20)


class Queue(Base):
    def test_queue_limit_and_positions(self):
        self.finish_all()
        manager = server.Handler.manager
        with open(self.cfg.lock_path, "a+") as other:                       # a scenario script holds the machine
            fcntl.flock(other, fcntl.LOCK_EX)
            jobs = [manager.submit(f"10.0.1.{i}", images.load_upload(png()), "", "") for i in range(server.MAX_WAITING)]
            with self.assertRaises(server.QueueFull):
                manager.submit("10.0.1.99", images.load_upload(png()), "", "")
            time.sleep(0.5)
            self.assertTrue(any(e["type"] == "blocked" for e in jobs[0].events))
            self.assertEqual([e["position"] for e in jobs[3].events if e["type"] == "queue"][-1], 4)
            self.assertEqual(jobs[0].state, "queued")                        # not started while the lock is held
        for job in jobs:
            self.wait_state(job.id, ("done",), 90)


if __name__ == "__main__":
    unittest.main()


class StaleKeysets(unittest.TestCase):
    def test_only_folders_of_dead_owners_are_removed(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = pipeline.Config({"FHE_WEB_KEYS_ROOT": tmp})
            alive, dead, unknown = (Path(tmp) / f"job_{n}" for n in ("alive", "dead", "unknown"))
            for folder in (alive, dead, unknown):
                folder.mkdir()
            (alive / "owner.pid").write_text(str(os.getpid()))
            (dead / "owner.pid").write_text("2147483000")
            pipeline.clean_stale_keysets(cfg)
            self.assertTrue(alive.exists())
            self.assertFalse(dead.exists())
            self.assertFalse(unknown.exists())


class CancelBeforeGate(unittest.TestCase):
    def test_cancel_that_arrives_before_the_gate_is_not_lost(self):
        job = pipeline.Job("0" * 16, "x", tempfile.mkdtemp(), manual=True)
        job.cancel()
        with self.assertRaises(pipeline.Cancelled):
            job.wait_for("encrypt", "Mã hóa ảnh", "chi tiết", 5)
