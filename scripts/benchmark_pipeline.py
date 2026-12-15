"""Stages 32-33 hardware & pipeline benchmark on the local RTX 4070 / i9-14900K machine."""

from __future__ import annotations

import json
import sys
import tempfile
import time
import tracemalloc
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "workers/python"))
sys.path.insert(0, str(ROOT / "tests/calibration"))
sys.path.insert(0, str(ROOT / "tests/texture"))

import appearance as ap
import calibration as cal
import compositor as cmp
import exporter as exp
from workers.python import hardware as hw
import performance as perf
import texture as tx
from test_calibration import _look_at_extrinsics, _make_synthetic_head_asset


def main() -> int:
    hw_probe = hw.probe(ROOT)
    exp_caps = exp.probe_export_capabilities()

    # Read GPU thermals & power draw via nvidia-smi if available
    gpu_metrics = None
    code, smi_out = hw.command(
        "nvidia-smi",
        "--query-gpu=name,driver_version,temperature.gpu,power.draw,memory.used,memory.total",
        "--format=csv,noheader,nounits",
    )
    if code == 0 and smi_out.strip():
        gpu_metrics = smi_out.strip().splitlines()

    asset = _make_synthetic_head_asset()
    shape = np.array([0.8, -0.5, 0.35, -0.4])
    e0 = np.zeros(3)
    atlas = tx.Atlas.for_faces(len(asset.faces), 256)
    face, bary = atlas.texels()
    used = face >= 0
    color = np.zeros(face.shape + (3,))
    color[used] = 0.35
    truth = tx.Texture(atlas, color, np.ones(face.shape), np.full(face.shape, tx.SOURCE_GENUINE, np.uint8), np.ones((1, 3)))

    intr_512 = cal.CameraIntrinsics(720.0, 720.0, 256.0, 256.0, 512, 512)
    ext0 = _look_at_extrinsics(0.0, 0.0, 0.55)
    views = []
    for yaw in (-30.0, 0.0, 30.0):
        ex_v = _look_at_extrinsics(yaw, 0.0, 0.55)
        img = tx.linear_to_srgb(tx.render(asset, shape, e0, truth, intr_512, ex_v)["rgb"])
        views.append(tx.FusionView(img, intr_512, ex_v, e0, True))

    tracemalloc.start()
    t_fit0 = time.perf_counter()
    app = ap.estimate_appearance(asset, shape, views, atlas_size=256)
    fit_s = time.perf_counter() - t_fit0

    # Benchmark 20 frames at 512x512 adaptive preview
    bg_512 = np.full((512, 512, 3), 64, dtype=np.uint8)
    pf = perf.TrackedPerformanceFrame(
        0, 0.0, 0, True, False, False, 0.95, ext0, e0,
        perf.EyeState(0.0, 0.0, 0.0, 0.0, 0.0),
        perf.OralCavityState(0.0, True, False, True, 0.0, 0.0),
    )
    frame_ms_512: list[float] = []
    out_frames: list[np.ndarray] = []
    prev_v = None
    for i in range(20):
        t0 = time.perf_counter()
        planes, prev_v = cmp.render_frame_planes(asset, shape, pf, app, intr_512, prev_verts=prev_v, prev_ext=ext0)
        comp = cmp.composite_frame(bg_512, planes, pf)
        frame_ms_512.append((time.perf_counter() - t0) * 1000.0)
        out_frames.append(comp.image_srgb_u8)

    # Benchmark 512x512 export via libx264 and (if usable) h264_nvenc
    export_results = {}
    with tempfile.TemporaryDirectory() as tmp:
        for label, prefer_nvenc in (("software_libx264", False), ("nvenc_h264", True)):
            if prefer_nvenc and not exp_caps.nvenc_h264_usable:
                export_results[label] = {"status": "unavailable"}
                continue
            t0 = time.perf_counter()
            res = exp.export_video_atomic(
                out_frames,
                exp.ExportConfig(Path(tmp) / f"{label}.mp4", width=512, height=512, fps=24.0,
                                 preview_mode=False, prefer_nvenc=prefer_nvenc, segment_frames=20),
            )
            dt = time.perf_counter() - t0
            export_results[label] = {
                "encoder": res.encoder_used,
                "frames": res.frame_count,
                "seconds": round(dt, 4),
                "export_fps": round(res.frame_count / max(dt, 1e-6), 2),
                "ffprobe_verified": res.ffprobe_verified,
            }

    _, peak_ram_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    arr_ms = np.array(frame_ms_512)
    report = {
        "hardware_probe": hw_probe,
        "gpu_thermals_power_csv": gpu_metrics,
        "export_capabilities": exp_caps.__dict__,
        "untested_hardware": ["RTX 3060 laptop / 16GB (not physically attached)"],
        "gaussian_status": "BLOCKED (Stage 12 PyTorch 2.14.1+cu126 0xC0000005 / gsplat CUDA 12.1 build failure)",
        "appearance_fit_seconds_256_atlas": round(fit_s, 4),
        "preview_512px_cpu_mesh": {
            "frames": len(frame_ms_512),
            "p50_ms": round(float(np.percentile(arr_ms, 50)), 2),
            "p95_ms": round(float(np.percentile(arr_ms, 95)), 2),
            "mean_fps": round(1000.0 / max(float(arr_ms.mean()), 1e-6), 2),
        },
        "export_512px": export_results,
        "peak_python_traced_ram_bytes": int(peak_ram_bytes),
    }
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
