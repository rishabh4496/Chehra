"""Stage 34 fault injection and bounded stability soak tests.

NOTE: Runs a bounded 25-frame render -> composite -> export soak plus scheduler
CudaOutOfMemory downgrade and worker-process crash/recovery checks. Does NOT
claim a multi-hour 2h continuous thermal soak (documented as an unrun gate).
"""

from __future__ import annotations

import json
import os
import secrets
import shutil
import struct
import subprocess
import sys
import tempfile
import tracemalloc
import unittest
from contextlib import contextmanager
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "workers/python"))
sys.path.insert(0, str(ROOT / "tests/calibration"))

import appearance as ap
import calibration as cal
import compositor as cmp
import exporter as exp
import performance as perf
import scheduler as sched
import texture as tx
from test_calibration import _look_at_extrinsics, _make_synthetic_head_asset


class FaultInjectionAndBoundedSoakTests(unittest.TestCase):
    def test_scheduler_cuda_oom_downgrades_cleanly_to_cpu(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "stage_out.bin"

            @contextmanager
            def cuda_oom():
                def work(staged: Path, checkpoint):
                    staged.write_bytes(b"partial-cuda")
                    raise sched.CudaOutOfMemory("simulated 12GB VRAM exhaustion")

                yield work

            @contextmanager
            def cpu_ok():
                def work(staged: Path, checkpoint):
                    checkpoint()
                    staged.write_bytes(b"clean-cpu-output")

                yield work

            s = sched.Scheduler(capacity=2, cuda_free_bytes=lambda: 8 * 1024**3, vram_limit_bytes=8 * 1024**3)
            job = s.submit(sched.Stage(cpu=cpu_ok, cuda=cuda_oom, cuda_bytes=1024**3), dest)
            s.run_next()
            self.assertEqual(job.status, "succeeded")
            self.assertEqual(job.backend, "cpu")
            self.assertEqual(job.downgrade, "cuda_oom")
            self.assertEqual(dest.read_bytes(), b"clean-cpu-output")
            leftover = [p for p in Path(tmp).iterdir() if p.name.startswith(".chehra-")]
            self.assertEqual(leftover, [])

    def test_worker_crash_preserves_saved_project_and_restarts_cleanly(self):
        tmp = Path(tempfile.mkdtemp(prefix="chehra-crash-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        home, parent = tmp / "home", tmp / "projects"
        home.mkdir()
        parent.mkdir()
        worker_py = ROOT / "workers/python/worker.py"

        def spawn_and_hello():
            tok = secrets.token_hex(32)
            env = dict(os.environ, CHEHRA_SESSION_TOKEN=tok, CHEHRA_HOME=str(home))
            proc = subprocess.Popen(
                [sys.executable, "-B", str(worker_py)],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                env=env,
            )

            def call(kind: str, payload: dict):
                body = json.dumps({"version": 1, "token": tok, "id": secrets.token_hex(16), "kind": kind, "payload": payload}).encode()
                proc.stdin.write(struct.pack(">I", len(body)) + body)
                proc.stdin.flush()
                size = struct.unpack(">I", proc.stdout.read(4))[0]
                return json.loads(proc.stdout.read(size))

            self.assertEqual(call("hello", {"versions": [1]})["kind"], "hello")
            return proc, call

        p1, call1 = spawn_and_hello()
        try:
            r_create = call1("project", {"op": "project.create", "args": {"parent": str(parent), "name": "resilient"}})["payload"]
            self.assertTrue(r_create["ok"])
            r_mask = call1("project", {"op": "studio.masks_save", "args": {"mode": "full-head", "protect_non_target": True, "protect_hands": True, "protect_glass": True, "feather_px": 10}})["payload"]
            self.assertTrue(r_mask["ok"])
            self.assertTrue(call1("project", {"op": "project.save", "args": {}})["payload"]["ok"])
        finally:
            p1.kill()
            p1.wait(timeout=5)
            p1.stdin.close()
            p1.stdout.close()

        # Respawn fresh worker after crash: recovery is requested if dirty, or saved project reopens cleanly
        p2, call2 = spawn_and_hello()
        try:
            proj_dir = r_create["result"]["project"]["path"]
            r_open = call2("project", {"op": "project.open", "args": {"path": proj_dir}})["payload"]
            if not r_open["ok"] and r_open.get("code") == "recovery_required":
                r_open = call2("project", {"op": "project.open", "args": {"path": proj_dir, "recovery": "recover"}})["payload"]
            self.assertTrue(r_open["ok"], r_open)
            r_get = call2("project", {"op": "studio.masks_get", "args": {}})["payload"]
            self.assertTrue(r_get["ok"], r_get)
            self.assertEqual(r_get["result"]["mode"], "full-head")
            self.assertEqual(r_get["result"]["feather_px"], 10)
        finally:
            p2.stdin.close()
            p2.wait(timeout=5)
            p2.stdout.close()

    def test_bounded_25_frame_render_composite_export_memory_stability(self):
        caps = exp.probe_export_capabilities()
        if not caps.ffmpeg_available or not caps.ffprobe_available:
            self.skipTest("ffmpeg/ffprobe unavailable")

        asset = _make_synthetic_head_asset()
        shape = np.array([0.8, -0.5, 0.35, -0.4])
        e0 = np.zeros(3)
        atlas = tx.Atlas.for_faces(len(asset.faces), 128)
        face, _ = atlas.texels()
        color = np.where((face >= 0)[..., None], 0.4, 0.0)
        tex = tx.Texture(atlas, color, np.ones(face.shape), np.full(face.shape, tx.SOURCE_GENUINE, np.uint8), np.ones((1, 3)))
        intr = cal.CameraIntrinsics(360.0, 360.0, 128.0, 128.0, 256, 256)
        ext0 = _look_at_extrinsics(0.0, 0.0, 0.55)
        v_img = tx.linear_to_srgb(tx.render(asset, shape, e0, tex, intr, ext0)["rgb"])
        app = ap.estimate_appearance(asset, shape, [tx.FusionView(v_img, intr, ext0, e0, True)], atlas_size=128)
        bg = np.full((256, 256, 3), 64, dtype=np.uint8)
        pf = perf.TrackedPerformanceFrame(
            0, 0.0, 0, True, False, False, 0.95, ext0, e0,
            perf.EyeState(0.0, 0.0, 0.0, 0.0, 0.0),
            perf.OralCavityState(0.0, True, False, True, 0.0, 0.0),
        )

        tracemalloc.start()
        try:
            cur_start, _ = tracemalloc.get_traced_memory()
            frames = []
            prev_v = None
            for i in range(25):
                ext = _look_at_extrinsics(-15.0 + i * 1.2, 0.0, 0.55)
                pf_i = perf.TrackedPerformanceFrame(
                    i, i / 24.0, 0, True, False, False, 0.95, ext, e0,
                    pf.eye, pf.oral,
                )
                planes, prev_v = cmp.render_frame_planes(asset, shape, pf_i, app, intr, prev_verts=prev_v, prev_ext=ext0)
                frames.append(cmp.composite_frame(bg, planes, pf_i).image_srgb_u8)
            cur_end, _ = tracemalloc.get_traced_memory()
            # Retained Python/NumPy buffers for 25 frames (~4.9 MiB) should remain strictly bounded under 25 MiB
            self.assertLess(cur_end - cur_start, 25 * 1024 * 1024)

            with tempfile.TemporaryDirectory() as tmp:
                out_mp4 = Path(tmp) / "soak_25.mp4"
                res = exp.export_video_atomic(
                    frames,
                    exp.ExportConfig(out_mp4, width=256, height=256, fps=24.0, preview_mode=True, segment_frames=10),
                )
                self.assertTrue(res.ffprobe_verified)
                self.assertEqual(res.frame_count, 25)
        finally:
            tracemalloc.stop()


if __name__ == "__main__":
    unittest.main()
