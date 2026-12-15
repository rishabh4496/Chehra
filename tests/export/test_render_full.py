"""Full-length driving-video render: streamed segments, VFR timing, audio, progress and cancel via the jobs list."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "workers/python"))

import exporter as exp
import project as p
import studio_ops


def _ffprobe(path: Path) -> dict:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type:format=duration",
                          "-show_entries", "frame=pts_time", "-select_streams", "v:0", "-of", "json", str(path)],
                         capture_output=True, text=True, check=True).stdout
    data = json.loads(out)
    audio = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=codec_type",
                            "-of", "json", str(path)], capture_output=True, text=True, check=True).stdout
    return {"pts": [float(f["pts_time"]) for f in data["frames"]], "duration": float(data["format"]["duration"]),
            "audio": bool(json.loads(audio).get("streams"))}


class RenderFullTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        caps = exp.probe_export_capabilities()
        if not (caps.ffmpeg_available and caps.ffprobe_available and caps.software_h264_usable):
            raise unittest.SkipTest("ffmpeg/ffprobe/libx264 unavailable")
        try:
            studio_ops._landmarker_bytes()
        except p.ProjectError as exc:
            raise unittest.SkipTest(f"Face Landmarker unavailable: {exc.message}")

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        (self.tmp / "projects").mkdir()
        self.svc = p.Service(home=self.tmp / "home")
        self.svc.call("project.create", {"parent": str(self.tmp / "projects"), "name": "render"})

    def tearDown(self):
        self.svc.shutdown()
        self._tmp.cleanup()

    def _import_clip(self, n: int, pts: tuple[float, ...] = ()) -> tuple[str, Path]:
        """Faceless VFR clip with an AAC track, built and ffprobe-verified by the exporter itself."""
        wav = self.tmp / "tone.m4a"
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "sine=f=330:d=4", "-c:a", "aac", str(wav)], check=True)
        frames = [np.full((96, 160, 3), (i * 9) % 255, dtype=np.uint8) for i in range(n)]
        src = self.tmp / f"drive_{n}.mp4"
        exp.export_video_atomic(frames, exp.ExportConfig(src, width=160, height=96, fps=24.0, vfr_pts_s=pts, audio_source=wav, preview_mode=True))
        self.svc.call("project.import", {"path": str(src)})
        sha = next(v["sha256"] for v in self.svc.call("studio.timeline_state", {})["videos"] if v["name"] == src.name)
        return sha, src

    def _wait(self, job_id: str) -> dict:
        deadline = time.time() + 180
        while time.time() < deadline:
            job = next(j for j in self.svc.call("studio.jobs_list", {})["jobs"] if j["job_id"] == job_id)
            if job["status"] != "running" and not any(t.name == job_id for t in threading.enumerate()):
                return job
            time.sleep(0.2)
        self.fail("render did not finish")

    def test_full_render_matches_source_frames_timing_and_audio(self):
        pts = tuple(round(i / 24.0 + (0.03 if i >= 20 else 0.0), 4) for i in range(37))  # one VFR gap, 2 segments
        sha, src = self._import_clip(len(pts), pts)
        start = self.svc.call("studio.render_full", {"media_sha256": sha, "rel_path": "renders/full", "height": 720, "consent_confirmed": True})
        self.assertEqual((start["frames"], start["width"], start["height"], start["has_audio"]), (37, 160, 96, True))
        job = self._wait(start["job_id"])
        self.assertEqual(job["status"], "completed", job)
        self.assertEqual(job["progress"], 100)
        self.assertIn("tracked 0/37", job["note"])  # faceless clip: every frame is an honest fallback

        out = Path(self.svc.project.root) / job["output"]
        self.assertEqual(out.name, "full.mp4")
        a, b = _ffprobe(src), _ffprobe(out)
        self.assertEqual(len(b["pts"]), len(a["pts"]))
        np.testing.assert_allclose(np.array(b["pts"]) - b["pts"][0], np.array(a["pts"]) - a["pts"][0], atol=0.002)
        self.assertAlmostEqual(b["duration"], a["duration"], delta=0.05)
        self.assertTrue(b["audio"])

        with self.assertRaises(p.ProjectError) as caught:
            self.svc.call("studio.job_cancel", {"job_id": start["job_id"]})
        self.assertEqual(caught.exception.code, "not_found")

    def test_cancel_stops_the_render_without_publishing(self):
        sha, _ = self._import_clip(96)
        start = self.svc.call("studio.render_full", {"media_sha256": sha, "rel_path": "cancelled.mp4", "height": 720, "consent_confirmed": True})
        with self.assertRaises(p.ProjectError) as busy:
            self.svc.call("studio.render_full", {"media_sha256": sha, "rel_path": "second.mp4", "height": 720, "consent_confirmed": True})
        self.assertEqual(busy.exception.code, "busy")
        self.svc.call("studio.job_cancel", {"job_id": start["job_id"]})
        job = self._wait(start["job_id"])
        self.assertEqual(job["status"], "cancelled")
        self.assertFalse((Path(self.svc.project.root) / "exports" / "cancelled.mp4").exists())

    def test_preview_of_a_faceless_clip_is_all_fallback(self):
        sha, _ = self._import_clip(12)
        run = self.svc.call("studio.process_video", {"media_sha256": sha, "max_frames": 12, "consent_confirmed": True})["active_run"]
        self.assertEqual(run["tracking_backend"], "mediapipe-face-landmarker")
        self.assertEqual(run["tracked_frames"], 0)
        for f in run["frames"]:
            self.assertTrue(f["fallback"])
            self.assertIsNone(f["yaw_deg"])
            self.assertIsNone(f["jaw_open"])
            self.assertEqual(f["confidence"], 0.0)
            self.assertEqual(f["reason"], "No face detected in frame")

    def test_rejects_bad_arguments(self):
        sha, _ = self._import_clip(4)
        for args, code in (({"height": 100}, "invalid_argument"), ({"codec": "gif"}, "invalid_argument"),
                           ({"rel_path": "../x.mp4"}, "unsafe_path"), ({"consent_confirmed": False}, "consent_required")):
            with self.assertRaises(p.ProjectError) as caught:
                self.svc.call("studio.render_full", {"media_sha256": sha, "rel_path": "ok.mp4", "consent_confirmed": True, **args})
            self.assertEqual(caught.exception.code, code)


class StreamDecodeTests(unittest.TestCase):
    def test_iter_video_frames_streams_every_vfr_frame_scaled(self):
        caps = exp.probe_export_capabilities()
        if not (caps.ffmpeg_available and caps.software_h264_usable):
            self.skipTest("ffmpeg/libx264 unavailable")
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "v.mp4"
            frames = [np.full((64, 96, 3), 30 * i, dtype=np.uint8) for i in range(5)]
            exp.export_video_atomic(frames, exp.ExportConfig(src, width=96, height=64, vfr_pts_s=(0.0, 0.04, 0.3, 0.34, 0.9), preview_mode=True))
            got = list(exp.iter_video_frames(src, 48, 32))
        self.assertEqual(len(got), 5)
        self.assertEqual(got[0].shape, (32, 48, 3))
        self.assertLess(abs(int(got[3].mean()) - 90), 6)


if __name__ == "__main__":
    unittest.main()
