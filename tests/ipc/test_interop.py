"""Exercise the same wire messages against both process implementations."""
import json
import os
import secrets
import struct
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TOKEN = secrets.token_hex(32)
IDENTIFIER = secrets.token_hex(16)


def frame(kind, payload, version=1):
    data = json.dumps({"version": version, "token": TOKEN, "id": IDENTIFIER,
                       "kind": kind, "payload": payload}).encode()
    return struct.pack(">I", len(data)) + data


def replies(data):
    result = []
    while data:
        if len(data) < 4:
            raise AssertionError("truncated reply")
        size = struct.unpack(">I", data[:4])[0]
        if len(data) < 4 + size:
            raise AssertionError("truncated reply")
        result.append(json.loads(data[4:4 + size]))
        data = data[4 + size:]
    return result


class InteropTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        subprocess.run(["cargo", "build", "--locked", "-p", "chehra-supervisor"],
                       cwd=ROOT, check=True, timeout=180)
        cls.commands = [
            [str(ROOT / "target/debug" / ("chehra-supervisor.exe" if os.name == "nt" else "chehra-supervisor"))],
            [sys.executable, "-B", str(ROOT / "workers/python/worker.py")],
        ]

    def run_worker(self, command, data):
        return subprocess.run(command, input=data, capture_output=True, timeout=15,
                              env=dict(os.environ, CHEHRA_SESSION_TOKEN=TOKEN))

    def test_both_implementations_negotiate_and_redact(self):
        data = frame("hello", {"versions": [2, 1]}) + frame("ping", {})
        for command in self.commands:
            with self.subTest(command=command[0]):
                result = self.run_worker(command, data)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual([reply["kind"] for reply in replies(result.stdout)], ["hello", "pong"])
                self.assertNotIn(TOKEN.encode(), result.stdout + result.stderr)

    def test_shared_fixture_cases(self):
        cases = json.loads((ROOT / "fixtures/ipc/requests.json").read_text(encoding="utf-8"))
        for case in cases:
            request = dict(case["request"], token=TOKEN if case["request"]["token"] == "a" * 64 else "0" * 64)
            data = json.dumps(request).encode()
            packet = struct.pack(">I", len(data)) + data
            for command in self.commands:
                with self.subTest(case=case["name"], command=command[0]):
                    result = self.run_worker(command, packet)
                    self.assertEqual(result.returncode == 0, case["accepted"])

    def test_invalid_inputs_fail_closed_in_both(self):
        cases = [frame("ping", {}), frame("hello", {"versions": [2]}),
                 frame("hello", {"versions": [1]}, version=2), struct.pack(">I", 65537),
                 frame("hello", {"versions": [1]})[:-2]]
        for command in self.commands:
            for data in cases:
                with self.subTest(command=command[0], data_length=len(data)):
                    result = self.run_worker(command, data)
                    self.assertEqual(result.returncode, 1, result.stderr)
                    self.assertEqual(result.stdout, b"")
                    self.assertNotIn(TOKEN.encode(), result.stderr)


if __name__ == "__main__":
    unittest.main()
