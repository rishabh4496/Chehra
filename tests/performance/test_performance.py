"""Stages 19-22 tests: VFR timestamps, identity lock, ambiguity, smoothing, eye/corneal, and oral proxy."""

from __future__ import annotations

import dataclasses
import math
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "workers/python"))
sys.path.insert(0, str(ROOT / "tests/calibration"))
sys.path.insert(0, str(ROOT / "tests/texture"))

import appearance as ap
import calibration as cal
import performance as perf
import texture as tx
from test_calibration import _look_at_extrinsics, _make_synthetic_head_asset
from test_texture import E0, INTR, SHAPE, truth_texture


def _make_68lm_head_asset():
    """Extend synthetic head with 68 iBUG landmarks (including eyes 36..47 and inner mouth 60..67)."""
    base = _make_synthetic_head_asset()
    v = base.v_template.copy()
    ed = base.exprdirs.copy()
    # Append 68 explicit front-surface eye/mouth vertices or map existing ones + 8 inner-mouth vertices
    n0 = len(v)
    extra_pts = np.zeros((68, 3), dtype=np.float64)
    # Place 0..35 on front grid, 36..41 left eye ring, 42..47 right eye ring, 48..59 outer lip, 60..67 inner lip
    for i in range(36):
        extra_pts[i] = np.array([-0.03 + 0.002 * i, 0.02, 0.085])
    for k, cx in enumerate((-0.032, 0.032)):
        for j in range(6):
            ang = 2 * math.pi * j / 6.0
            extra_pts[36 + 6 * k + j] = np.array([cx + 0.012 * math.cos(ang), 0.02 + 0.005 * math.sin(ang), 0.085])
    for j in range(12):
        ang = 2 * math.pi * j / 12.0
        extra_pts[48 + j] = np.array([0.022 * math.cos(ang), -0.035 + 0.008 * math.sin(ang), 0.085])
    # Inner mouth 60..67: 61,62,63 upper lip; 65,66,67 lower lip; 60,64 corners
    mouth_offsets = [(-0.016, 0.0), (-0.008, 0.004), (0.0, 0.005), (0.008, 0.004),
                     (0.016, 0.0), (0.008, -0.004), (0.0, -0.005), (-0.008, -0.004)]
    for j, (ox, oy) in enumerate(mouth_offsets):
        extra_pts[60 + j] = np.array([ox, -0.035 + oy, 0.086])

    v_new = np.vstack([v, extra_pts])
    sd_new = np.concatenate([base.shapedirs, np.zeros((68, 3, base.shapedirs.shape[2]))], axis=0)
    ed_extra = np.zeros((68, 3, base.exprdirs.shape[2]))
    # Make expr component 0 control jaw opening (moves upper lip up / lower lip down)
    ed_extra[61:64, 1, 0] = 0.008
    ed_extra[65:68, 1, 0] = -0.008
    ed_new = np.concatenate([ed, ed_extra], axis=0)
    lm_idx = np.arange(n0, n0 + 68, dtype=np.int32)
    return cal.ParametricHeadAsset(
        "synthetic-68lm", v_new, sd_new, ed_new, base.faces, lm_idx, base.contour_indices, (36, 45)
    )


def _project_landmarks(asset, shape, expr, ext, intr):
    verts = cal.deform_vertices(asset, shape, expr)
    uv, _, _ = cal.project_points(verts[asset.landmark_indices], intr, ext)
    return uv


class DrivingPerformanceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.asset = _make_68lm_head_asset()
        cls.truth = truth_texture(cls.asset, size=256)
        cls.target_desc = np.array([1.0, 0.0, 0.0, 0.0])
        cls.other_desc = np.array([0.0, 1.0, 0.0, 0.0])

    def test_true_vfr_ffprobe_pts_extraction(self):
        with tempfile.TemporaryDirectory() as tmp:
            clip = Path(tmp) / "vfr_test.mkv"
            # Generate 5 frames with unequal VFR timestamps via setpts
            cmd = [
                "ffmpeg", "-y", "-f", "lavfi", "-i", "testsrc=duration=0.3:size=160x120:rate=25",
                "-vf", "select='eq(n,0)+eq(n,1)+eq(n,4)+eq(n,6)',setpts='if(eq(N,0),0,if(eq(N,1),0.03,if(eq(N,2),0.15,0.22)))/TB'",
                "-fps_mode", "vfr", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(clip),
            ]
            proc = subprocess.run(cmd, capture_output=True)
            if proc.returncode != 0:
                self.skipTest("ffmpeg libx264 unavailable")
            pts = perf.probe_video_pts(clip)
            self.assertEqual(len(pts), 4)
            dts = [round(b - a, 3) for a, b in zip(pts, pts[1:])]
            self.assertNotEqual(min(dts), max(dts))  # truly variable frame intervals preserved

    def test_identity_ranking_3_face_ambiguity_and_full_shot_cut_reset(self):
        ext0 = _look_at_extrinsics(0.0, 0.0, 0.55)
        ext1 = _look_at_extrinsics(15.0, 0.0, 0.55)
        lm0 = _project_landmarks(self.asset, SHAPE, E0, ext0, INTR)
        lm1 = _project_landmarks(self.asset, SHAPE, E0, ext1, INTR)

        img_a = np.full((64, 64, 3), 40, dtype=np.uint8)
        img_b = np.full((64, 64, 3), 220, dtype=np.uint8)

        frames = [
            # Frame 0: target at (0.2, 0.1)
            perf.DrivingFrame(0, 0.00, img_a, (
                perf.FrameObservation("other", (0.6, 0.1, 0.2, 0.3), lm0, self.other_desc),
                perf.FrameObservation("target", (0.2, 0.1, 0.2, 0.3), lm0, self.target_desc, jaw_open=0.35),
            )),
            # Frame 1: intruder sits on prev_bbox (iou=1.0, sim=0.0), while target moved (iou=0.0, sim=1.0) -> still picks target!
            perf.DrivingFrame(1, 0.04, img_a, (
                perf.FrameObservation("other", (0.2, 0.1, 0.2, 0.3), lm0, self.other_desc),
                perf.FrameObservation("target", (0.7, 0.1, 0.2, 0.3), lm0, self.target_desc),
            )),
            # Frame 2: 3 faces where a low-sim overlapping distractor wouldn't mask ambiguity between two similar faces
            perf.DrivingFrame(2, 0.08, img_a, (
                perf.FrameObservation("a", (0.1, 0.1, 0.2, 0.3), lm0, np.array([0.99, 0.10, 0.0, 0.0])),
                perf.FrameObservation("distractor", (0.7, 0.1, 0.2, 0.3), lm0, np.array([0.75, 0.66, 0.0, 0.0])),
                perf.FrameObservation("b", (0.4, 0.1, 0.2, 0.3), lm0, np.array([0.98, 0.18, 0.0, 0.0])),
            )),
            # Frame 3: shot cut + target re-enters cleanly
            perf.DrivingFrame(3, 0.12, img_b, (
                perf.FrameObservation("target", (0.2, 0.1, 0.2, 0.3), lm1, self.target_desc, eye_blink_left=0.9, eye_blink_right=0.9),
            )),
        ]
        tracked = perf.track_driving_performance(frames, self.asset, SHAPE, INTR, self.target_desc)
        self.assertTrue(tracked[0].locked)
        self.assertTrue(tracked[1].locked)  # IoU distractor did NOT override higher similarity target
        self.assertFalse(tracked[2].locked)
        self.assertTrue(tracked[2].identity_ambiguous)
        self.assertEqual(tracked[3].shot_id, 1)
        self.assertTrue(tracked[3].locked)

    def test_one_euro_blink_corneal_oral_rendering_and_lip_non_penetration(self):
        # Verify OneEuroFilter rejects non-finite t_s and preserves rapid impulse while smoothing jitter.
        f = perf.OneEuroFilter(min_cutoff=1.5, beta=6.0)
        with self.assertRaises(perf.PerformanceError):
            f(float("nan"), np.array([0.0]))
        f(0.0, np.array([0.0]))
        f(0.033, np.array([0.02]))
        peak = float(f(0.066, np.array([1.0]))[0])
        self.assertGreater(peak, 0.75)

        # Lip non-penetration solver corrects negative expression forcing upper lip below lower lip
        _, _, oral_fixed = perf.clamp_anatomy_and_expression(
            self.asset, SHAPE, np.array([-2.0, 0.0, 0.0]),
            jaw_open=0.0, blink_left=0.0, blink_right=0.0, gaze_yaw_rad=0.0, gaze_pitch_rad=0.0,
        )
        self.assertGreaterEqual(oral_fixed.lip_clearance_m, -0.00051)
        self.assertTrue(oral_fixed.lip_contact)
        self.assertFalse(oral_fixed.inner_mouth_observed)
        self.assertEqual(oral_fixed.teeth_visibility_confidence, 0.0)

        ext = _look_at_extrinsics(0.0, 0.0, 0.55)
        lm = _project_landmarks(self.asset, SHAPE, E0, ext, INTR)
        frames = [
            perf.DrivingFrame(
                i, i * 0.033, None,
                (perf.FrameObservation("t", (0.2, 0.1, 0.2, 0.3), lm, self.target_desc,
                                       eye_blink_left=(1.0 if i == 3 else 0.0),
                                       eye_blink_right=(1.0 if i == 3 else 0.0),
                                       jaw_open=(0.55 if i in (1, 2) else 0.0),
                                       gaze_yaw_rad=0.2, gaze_pitch_rad=0.1),),
            )
            for i in range(6)
        ]
        tracked = perf.track_driving_performance(
            frames, self.asset, SHAPE, INTR, self.target_desc, eye_overrides={4: (-0.25, 0.0)},
        )
        self.assertGreater(tracked[3].eye.blink_left, 0.75)
        self.assertTrue(tracked[1].oral.inner_mouth_observed)
        self.assertTrue(tracked[1].oral.dental_detail_inferred)
        self.assertTrue(tracked[4].eye.manual_corrected)
        self.assertAlmostEqual(tracked[4].eye.gaze_yaw_rad, -0.25)

        # Verify corneal glint brightens eyes and oral proxy darkens inner mouth on 68-lm mesh!
        base = tx.render(self.asset, SHAPE, E0, self.truth, INTR, ext)["rgb"]
        front_light = ap.LightRig(direction=np.array([0.2, 0.2, 1.0]), color=np.array([1.0, 1.0, 1.0]))
        over = perf.render_corneal_and_oral_overlay(base, self.asset, SHAPE, tracked[1], INTR, light=front_light)
        self.assertGreater(float(over.max()), float(base.max()))
        self.assertLess(float(over[over < base].mean()), float(base[over < base].mean()))
