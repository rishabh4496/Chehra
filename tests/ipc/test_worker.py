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


if __name__ == "__main__":
    unittest.main()
