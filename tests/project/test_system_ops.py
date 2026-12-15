"""system.pick_path (native file dialog) and system.reveal (show a project file in the OS file manager)."""

import json
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "workers/python"))
import project as P  # noqa: E402


class PickPathTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.service = P.Service(Path(self.tmp.name) / "home")

    def tearDown(self):
        self.tmp.cleanup()

    def fake_run(self, stdout: str, returncode: int = 0):
        return mock.patch.object(P.subprocess, "run", return_value=subprocess.CompletedProcess([], returncode, stdout=stdout, stderr=""))

    def test_rejects_unknown_kind_filter_and_long_title(self):
        for args in ({"kind": "device"}, {"accept": "exe"}, {"title": "x" * 121}, {"title": 5}):
            with self.assertRaises(P.ProjectError) as ctx:
                self.service.call("system.pick_path", args)
            self.assertEqual(ctx.exception.code, "invalid_argument", args)

    def test_returns_normalized_path_and_passes_filter(self):
        with self.fake_run(json.dumps("C:/Footage/clip.mp4")) as run:
            res = self.service.call("system.pick_path", {"kind": "file", "accept": "video", "title": "Pick"})
        self.assertEqual(res["path"], str(Path("C:/Footage/clip.mp4")))
        argv = run.call_args.args[0]
        self.assertEqual(argv[-3:], ["file", "Pick", json.dumps(P.PICK_FILTERS["video"])])

    def test_cancel_returns_none(self):
        with self.fake_run(json.dumps("")):
            self.assertIsNone(self.service.call("system.pick_path", {"kind": "folder"})["path"])

    def test_dialog_failure_is_reported_not_crashed(self):
        for stdout, code in (("", 1), ("not json", 0), (json.dumps(["a"]), 0)):
            with self.fake_run(stdout, code), self.assertRaises(P.ProjectError) as ctx:
                self.service.call("system.pick_path", {})
            self.assertEqual(ctx.exception.code, "picker_unavailable")

    @unittest.skipUnless(sys.platform == "win32", "closes the real dialog through the Win32 API")
    def test_real_dialog_opens_and_cancel_returns_none(self):
        import ctypes

        user32 = ctypes.windll.user32
        title = f"Chehra picker self-test {time.time_ns()}"
        result: dict = {}
        worker = threading.Thread(target=lambda: result.update(self.service.call("system.pick_path", {"title": title})))
        worker.start()
        hwnd = 0
        for _ in range(100):  # up to 10 s for Tk to start and show the dialog
            hwnd = user32.FindWindowW(None, title)
            if hwnd:
                break
            time.sleep(0.1)
        if hwnd:
            user32.PostMessageW(hwnd, 0x0010, 0, 0)  # WM_CLOSE == Cancel
        worker.join(timeout=20)
        self.assertTrue(hwnd, "file dialog window never appeared")
        self.assertFalse(worker.is_alive())
        self.assertEqual(result, {"path": None})


class RevealTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.service = P.Service(base / "home")
        self.service.call("project.create", {"parent": str(base), "name": "reveal"})
        self.root = self.service.project.root
        (self.root / "exports").mkdir(exist_ok=True)
        (self.root / "exports" / "out.mp4").write_bytes(b"x")

    def tearDown(self):
        self.service.call("project.close", {"discard": True})
        self.tmp.cleanup()

    def test_opens_file_manager_for_project_file(self):
        with mock.patch.object(P.subprocess, "Popen") as popen:
            res = self.service.call("system.reveal", {"rel_path": "exports/out.mp4"})
        target = (self.root / "exports" / "out.mp4").resolve()
        self.assertEqual(res["path"], str(target))
        expected = {
            "win32": ["explorer", f"/select,{target}"],
            "darwin": ["open", "-R", str(target)],
        }.get(sys.platform, ["xdg-open", str(target.parent)])
        self.assertEqual(popen.call_args.args[0], expected)

    def test_refuses_paths_outside_project_or_missing(self):
        outside = Path(self.tmp.name) / "secret.txt"
        outside.write_text("x")
        with mock.patch.object(P.subprocess, "Popen") as popen:
            for rel in ("../secret.txt", str(outside), "exports/missing.mp4", "", 7):
                with self.assertRaises(P.ProjectError, msg=rel) as ctx:
                    self.service.call("system.reveal", {"rel_path": rel})
                self.assertEqual(ctx.exception.code, "not_found")
        popen.assert_not_called()

    def test_needs_open_project(self):
        self.service.call("project.close", {"discard": True})
        with self.assertRaises(P.ProjectError) as ctx:
            self.service.call("system.reveal", {"rel_path": "exports/out.mp4"})
        self.assertEqual(ctx.exception.code, "no_project")
        self.service.call("project.create", {"parent": self.tmp.name, "name": "again"})


if __name__ == "__main__":
    unittest.main()
