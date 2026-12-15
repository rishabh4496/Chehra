"""Stages 29-30 IPC tests: studio.* worker operations through authenticated framed IPC."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "workers/python"))

import project as p
import worker as w


class StudioOpsIpcTests(unittest.TestCase):
    def test_studio_ops_stay_within_64k_frame_and_roundtrip_end_to_end(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "home"
            proj_parent = Path(tmp) / "projects"
            proj_parent.mkdir()
            svc = p.Service(home=home)
            sess = w.Session("0" * 64, service=svc)

            def call(op: str, args: dict | None = None) -> dict:
                req = {"version": 1, "token": "0" * 64, "id": "1" * 32, "kind": "project",
                       "payload": {"op": op, "args": args or {}}}
                rep = sess.handle(json.dumps(req).encode("utf-8"))
                encoded = json.dumps(rep).encode("utf-8")
                self.assertLessEqual(len(encoded), w.MAX_FRAME, f"{op} exceeded MAX_FRAME")
                return rep["payload"]

            call("hello", {}) if False else sess.handle(json.dumps(
                {"version": 1, "token": "0" * 64, "id": "1" * 32, "kind": "hello", "payload": {"versions": [1]}}
            ).encode("utf-8"))

            hw_rep = call("studio.hardware_probe")
            self.assertTrue(hw_rep["ok"])
            self.assertFalse(hw_rep["result"]["gaussian_supported"])

            mod_rep = call("studio.models_status")
            self.assertTrue(mod_rep["ok"])
            self.assertGreater(len(mod_rep["result"]["items"]), 5)

            create_rep = call("project.create", {"parent": str(proj_parent), "name": "StudioTest"})
            self.assertTrue(create_rep["ok"])

            vp_rep = call("studio.viewport_render", {"yaw_deg": 20.0, "pitch_deg": -5.0, "pass_id": "confidence"})
            self.assertTrue(vp_rep["ok"])
            self.assertTrue(vp_rep["result"]["data_url"].startswith("data:image/jpeg;base64,"))
            for p_name in ("motion", "ab", "depth", "normals"):
                self.assertTrue(call("studio.viewport_render", {"yaw_deg": 10.0, "jaw_open": 0.4, "pass_id": p_name})["ok"])
            self.assertFalse(call("studio.viewport_render", {"pass_id": "bad_pass"})["ok"])
            self.assertFalse(call("studio.export_run", {"rel_path": "demo.mp4", "width": "256"})["ok"])

            mask_rep = call("studio.masks_save", {"mode": "full-head", "feather_px": 10})
            self.assertTrue(mask_rep["ok"])
            self.assertEqual(call("studio.masks_get")["result"]["mode"], "full-head")

            fs_rep = call("studio.faceset_export", {"name": "calib_rig"})
            self.assertTrue(fs_rep["ok"])
            self.assertEqual(call("studio.faceset_list")["result"]["identities"][0]["name"], "calib_rig")

            bad_exp = call("studio.export_run", {"rel_path": "../escape.mp4"})
            self.assertFalse(bad_exp["ok"])

            exp_rep = call("studio.export_run", {"rel_path": "demo.mp4", "codec": "h264-mp4", "width": 256, "height": 256})
            self.assertTrue(exp_rep["ok"])
            self.assertTrue(exp_rep["result"]["ffprobe_verified"])

            diag = call("studio.diagnostics")
            self.assertTrue(diag["ok"])
            self.assertTrue(diag["result"]["redacted_secrets"])

            svc.shutdown()
