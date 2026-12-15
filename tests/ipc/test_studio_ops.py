"""Stages 29-39 IPC tests: full studio.* worker operations through authenticated 64 KiB IPC."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "workers/python"))

import project as p
import studio_ops
import worker as w


class StudioOpsIpcTests(unittest.TestCase):
    def test_studio_ops_stay_within_64k_frame_and_roundtrip_end_to_end(self):
        studio_ops._KEYRING_OVERRIDE = studio_ops.ex.MemoryKeyring()
        try:
            with tempfile.TemporaryDirectory() as tmp:
                home = Path(tmp) / "home"
                proj_parent = Path(tmp) / "projects"
                proj_parent.mkdir()
                svc = p.Service(home=home)
                sess = w.Session("0" * 64, service=svc)

                def call(op: str, args: dict | None = None) -> dict:
                    req = {
                        "version": 1,
                        "token": "0" * 64,
                        "id": "1" * 32,
                        "kind": "project",
                        "payload": {"op": op, "args": args or {}},
                    }
                    rep = sess.handle(json.dumps(req).encode("utf-8"))
                    encoded = json.dumps(rep).encode("utf-8")
                    self.assertLessEqual(len(encoded), w.MAX_FRAME, f"{op} exceeded MAX_FRAME")
                    return rep["payload"]

                sess.handle(
                    json.dumps({"version": 1, "token": "0" * 64, "id": "1" * 32, "kind": "hello", "payload": {"versions": [1]}}).encode("utf-8")
                )

                try:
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

                    ks = call("studio.key_save", {"provider": "openai", "secret": "sk-testsecret999999"})
                    self.assertTrue(ks["ok"])
                    self.assertTrue(next(x for x in ks["result"]["providers"] if x["provider"] == "openai")["key_configured"])
                    self.assertNotIn("sk-testsecret999999", json.dumps(ks))
                    kd = call("studio.key_delete", {"provider": "openai"})
                    self.assertTrue(kd["ok"])

                    mi_bad = call("studio.model_install", {"artifact_id": "mediapipe-face-landmarker", "signature_path": "", "allowed_signers_path": ""})
                    self.assertFalse(mi_bad["ok"])

                    rec = call("studio.reconstruct_id", {"name": "hero_active", "mode": "calibrated"})
                    self.assertTrue(rec["ok"], rec)
                    self.assertEqual(rec["result"]["active"], "hero_active")
                    vp_active = call("studio.viewport_render", {"yaw_deg": 5.0})
                    self.assertEqual(vp_active["result"]["active_rig"], "faceset:hero_active")

                    fs_path = Path(create_rep["result"]["project"]["path"]) / "identities" / "hero_active.faceset3d"
                    imp_rep = call("studio.faceset_import", {"source_path": str(fs_path), "activate": True})
                    self.assertTrue(imp_rep["ok"], imp_rep)
                    self.assertTrue(call("studio.faceset_activate", {"name": "hero_active"})["ok"])

                    self.assertFalse(call("studio.expand_missing", {"consent_confirmed": False})["ok"])

                    vid = Path(tmp) / "clip.mp4"
                    subprocess.run(
                        ["ffmpeg", "-y", "-f", "lavfi", "-i", "color=c=gray:s=128x128:d=0.25", "-f", "lavfi", "-i", "sine=f=440:d=0.25", "-c:v", "libx264", "-c:a", "aac", str(vid)],
                        capture_output=True,
                        check=True,
                    )
                    imp_vid = call("project.import", {"path": str(vid)})
                    self.assertTrue(imp_vid["ok"], imp_vid)
                    tl0 = call("studio.timeline_state")
                    self.assertTrue(tl0["ok"])
                    v_sha = tl0["result"]["videos"][0]["sha256"]

                    pv_rep = call("studio.process_video", {"media_sha256": v_sha, "max_frames": 4, "consent_confirmed": True})
                    self.assertTrue(pv_rep["ok"], pv_rep)
                    self.assertIsNotNone(pv_rep["result"]["active_run"])
                    tf_rep = call("studio.timeline_frame", {"frame_index": 0})
                    self.assertTrue(tf_rep["ok"], tf_rep)
                    self.assertTrue(tf_rep["result"]["data_url"].startswith("data:image/jpeg;base64,"))

                    exp_tl = call("studio.export_run", {"rel_path": "timeline_out.mp4", "width": 256, "height": 256, "source": "timeline"})
                    self.assertTrue(exp_tl["ok"], exp_tl)
                    self.assertTrue(exp_tl["result"]["ffprobe_verified"])

                    jobs = call("studio.jobs_list")
                    self.assertTrue(jobs["ok"])
                    self.assertGreaterEqual(len(jobs["result"]["jobs"]), 2)
                    logs = call("studio.logs_get")
                    self.assertTrue(logs["ok"])
                    self.assertGreaterEqual(len(logs["result"]["entries"]), 1)
                    self.assertNotIn("sk-testsecret999999", json.dumps(logs))
                finally:
                    svc.shutdown()
        finally:
            studio_ops._KEYRING_OVERRIDE = None


if __name__ == "__main__":
    unittest.main()
