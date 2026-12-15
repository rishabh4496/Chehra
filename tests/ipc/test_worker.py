import io
import json
import os
import struct
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "workers/python"))
import project
import worker

TOKEN = "a" * 64
ID = "b" * 32


def request(kind="hello", payload=None, **changes):
    data = {"version": 1, "token": TOKEN, "id": ID, "kind": kind,
            "payload": {"versions": [1]} if payload is None else payload}
    data.update(changes)
    return json.dumps(data).encode()


def frame(data):
    return struct.pack(">I", len(data)) + data


class WorkerTests(unittest.TestCase):
    def test_negotiation(self):
        session = worker.Session(TOKEN)
        with self.assertRaises(ValueError):
            session.handle(request("ping", {}))
        self.assertEqual(session.handle(request())["kind"], "hello")
        self.assertEqual(session.handle(request("ping", {}))["kind"], "pong")
        with self.assertRaises(ValueError):
            session.handle(request())

    def test_rejects_invalid_requests(self):
        for data in (request(version=2), request(token="c" * 64), request(id="bad"),
                     request(payload={"versions": [2]}), request(extra=True),
                     request(payload={"versions": [True]}), b'{"version":1,"version":2}', b"\xff"):
            with self.subTest(data=data), self.assertRaises(ValueError):
                worker.Session(TOKEN).handle(data)

    def test_framing_limits(self):
        for data in (b"\0", struct.pack(">I", 0), struct.pack(">I", 65537), frame(b"abc")[:-1]):
            with self.subTest(data=data), self.assertRaises(ValueError):
                worker.read_frame(io.BytesIO(data))
        self.assertIsNone(worker.read_frame(io.BytesIO()))

    def test_process_redacts_logs(self):
        env = dict(os.environ, CHEHRA_SESSION_TOKEN=TOKEN)
        result = subprocess.run([sys.executable, "-B", str(ROOT / "workers/python/worker.py")],
                                input=frame(request()) + frame(request("ping", {})),
                                capture_output=True, env=env, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        stream = io.BytesIO(result.stdout)
        self.assertEqual(json.loads(worker.read_frame(stream))["kind"], "hello")
        self.assertEqual(json.loads(worker.read_frame(stream))["kind"], "pong")
        self.assertNotIn(TOKEN.encode(), result.stderr)
        self.assertNotIn(TOKEN.encode(), result.stdout)
        self.assertIsNone(worker.read_frame(stream))


class ProjectOverIpcTests(unittest.TestCase):
    def setUp(self):
        import tempfile
        self.tmp = tempfile.mkdtemp(prefix="chehra-ipc-")
        self.addCleanup(__import__("shutil").rmtree, self.tmp, True)
        self.session = worker.Session(TOKEN, project.Service(Path(self.tmp) / "home"))
        self.session.handle(request())

    def op(self, op, **args):
        reply = self.session.handle(request("project", {"op": op, "args": args}))
        self.assertEqual(reply["kind"], "project")
        return reply["payload"]

    def test_startup_is_empty_and_errors_are_replies(self):
        self.assertTrue(self.op("startup")["ok"])
        self.assertEqual(self.op("startup")["result"]["recent"], [])
        failed = self.op("project.save")
        self.assertEqual((failed["ok"], failed["code"]), (False, "no_project"))
        self.assertEqual(self.op("nope")["code"], "unknown_op")
        self.assertEqual(self.op("project.open", bogus=1)["code"], "invalid_argument")
        self.assertEqual(self.op("project.open", path="..\\x")["code"], "unsafe_path")
        self.assertEqual(self.session.handle(request("ping", {}))["kind"], "pong")  # session survives errors

    def test_create_save_close_over_ipc(self):
        parent = Path(self.tmp) / "p"
        parent.mkdir()
        created = self.op("project.create", parent=str(parent), name="ipc")
        self.assertTrue(created["ok"])
        self.assertTrue(self.op("project.save")["ok"])
        self.assertTrue(self.op("project.close")["ok"])

    def test_project_requires_negotiation_and_exact_shape(self):
        fresh = worker.Session(TOKEN, project.Service(Path(self.tmp) / "h2"))
        with self.assertRaises(ValueError):
            fresh.handle(request("project", {"op": "startup", "args": {}}))
        for payload in ({}, {"op": "startup"}, {"op": 5, "args": {}}, {"op": "startup", "args": []},
                        {"op": "startup", "args": {}, "extra": 1}):
            with self.subTest(payload=payload), self.assertRaises(ValueError):
                self.session.handle(request("project", payload))

    def test_unexpected_failure_does_not_leak_details(self):
        class Broken:
            def call(self, op, args):
                raise RuntimeError("secret C:\\Users\\someone")
        session = worker.Session(TOKEN, Broken())
        session.handle(request())
        reply = session.handle(request("project", {"op": "startup", "args": {}}))
        self.assertEqual(reply["payload"], {"ok": False, "code": "internal", "message": "Operation failed."})

    def test_process_round_trip_and_crash_recovery_prompt(self):
        home = Path(self.tmp) / "procHome"
        parent = Path(self.tmp) / "procParent"
        parent.mkdir()
        env = dict(os.environ, CHEHRA_SESSION_TOKEN=TOKEN, CHEHRA_HOME=str(home))
        script = str(ROOT / "workers/python/worker.py")
        calls = [request(), request("project", {"op": "project.create", "args": {"parent": str(parent), "name": "live"}}),
                 request("project", {"op": "project.rename", "args": {"name": "edited"}})]
        # Closing stdin without saving is a graceful worker exit with unsaved work: recoverable, lock released.
        result = subprocess.run([sys.executable, "-B", script], input=b"".join(frame(c) for c in calls),
                                capture_output=True, env=env, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        stream = io.BytesIO(result.stdout)
        replies = [json.loads(worker.read_frame(stream)) for _ in calls]
        self.assertTrue(replies[2]["payload"]["ok"])
        check = [request(), request("project", {"op": "startup", "args": {}})]
        again = subprocess.run([sys.executable, "-B", script], input=b"".join(frame(c) for c in check),
                               capture_output=True, env=env, timeout=30)
        stream = io.BytesIO(again.stdout)
        worker.read_frame(stream)
        info = json.loads(worker.read_frame(stream))["payload"]["result"]
        self.assertEqual([r["name"] for r in info["recovery"]], ["live"])
        self.assertIsNone(info["auto_open"])


if __name__ == "__main__":
    unittest.main()
