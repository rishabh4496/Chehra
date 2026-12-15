"""Stages 26-28 tests: 6-plane rendering, contact alignment, DIS temporal flow, lighting, QA & anti-hallucination."""

from __future__ import annotations

import dataclasses
import sys
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "workers/python"))
sys.path.insert(0, str(ROOT / "tests/calibration"))
sys.path.insert(0, str(ROOT / "tests/texture"))

import appearance as ap
import calibration as cal
import compositor as cmp
import performance as perf
import scene as sc
from test_calibration import _look_at_extrinsics, _make_synthetic_head_asset
from test_texture import E0, INTR, SHAPE, photograph, truth_texture


class RenderCompositeAndGateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.asset = _make_synthetic_head_asset()
        cls.truth = truth_texture(cls.asset, size=256)
        views = [photograph(cls.asset, cls.truth, y) for y in (-30.0, 0.0, 30.0)]
        cls.app = ap.estimate_appearance(cls.asset, SHAPE, views, atlas_size=256)
        cls.target_desc = np.array([1.0, 0.0, 0.0, 0.0])

    def _make_perf_frame(self, idx: int, pts: float, yaw: float, shot_id: int = 0, locked: bool = True, low_conf: bool = False):
        ext = _look_at_extrinsics(yaw, 0.0, 0.55)
        verts = cal.deform_vertices(self.asset, SHAPE, E0)
        lm, _, _ = cal.project_points(verts[self.asset.landmark_indices], INTR, ext)
        pf = perf.TrackedPerformanceFrame(
            frame_index=idx, pts_s=pts, shot_id=shot_id, locked=locked,
            identity_ambiguous=False, low_confidence=(low_conf or not locked),
            confidence=(0.95 if (locked and not low_conf) else 0.1),
            extrinsics=ext, expression=E0,
            eye=perf.EyeState(0.0, 0.0, 0.0, 0.0, 0.0),
            oral=perf.OralCavityState(0.0, True, False, True, 0.0, 0.0),
        )
        return pf, lm

    def test_six_planes_contact_relighting_intra_shot_dis_flow_and_qa_summary(self):
        pf0, lm0 = self._make_perf_frame(0, 0.00, 0.0)
        pf1, lm1 = self._make_perf_frame(1, 0.04, 8.0)

        rng = np.random.default_rng(7)
        bg = rng.integers(30, 220, size=(INTR.height, INTR.width, 3), dtype=np.uint8)

        # Estimate constrained lighting from background
        p0, v0 = cmp.render_frame_planes(self.asset, SHAPE, pf0, self.app, INTR)
        lit = cmp.estimate_constrained_lighting(bg, p0.rgb_linear, p0.alpha)
        self.assertTrue((lit.color >= 0.4).all() and (lit.color <= 1.6).all())

        # Render frame 1 with contact deformation + constrained lighting + face-only mode
        front_pt = v0[v0[:, 2].argmax()] + np.array([0.0, 0.0, 0.01])
        p1, v1 = cmp.render_frame_planes(
            self.asset, SHAPE, pf1, self.app, INTR,
            prev_verts=v0, prev_ext=pf0.extrinsics, same_shot=True,
            light=lit, mode="face-only", contact_points_world=[front_pt.tolist()],
        )
        self.assertFalse(p1.gaussian_supported)
        self.assertEqual(p1.backend, "mesh-texture")
        self.assertGreater(float(np.linalg.norm(p1.motion[p1.alpha > 0.5], axis=-1).mean()), 1.0)
        np.testing.assert_allclose(p1.motion[p1.alpha == 0.0], 0.0)
        self.assertGreater(float(np.linalg.norm(v1 - v0, axis=1).max()), 0.0)

        # Composite frame 0 and intra-shot frame 1 with DIS optical flow check
        s_in = sc.SceneProtectionInput(height=INTR.height, width=INTR.width, non_target_boxes_xywh=((0.0, 0.0, 0.35, 1.0),))
        c0 = cmp.composite_frame(bg, p0, pf0, s_in)
        c1 = cmp.composite_frame(bg, p1, pf1, s_in, prev_bg_u8=bg, prev_comp_u8=c0.image_srgb_u8, prev_shot_id=0)
        self.assertIsNotNone(c1.temporal_warp_error)
        self.assertTrue(np.array_equal(c1.image_srgb_u8[c1.protected_hard_mask], bg[c1.protected_hard_mask]))
        # Guided-filter dilation did not leak onto pixels where p1.alpha == 0
        self.assertTrue(np.array_equal(c1.image_srgb_u8[p1.alpha == 0.0], bg[p1.alpha == 0.0]))

        gate = cmp.AntiHallucinationGate()
        v_0 = gate.verify_frame(self.asset, SHAPE, pf0, lm0, INTR, bg, c0,
                                selected_descriptor=self.target_desc, observed_descriptor=self.target_desc)
        v_1 = gate.verify_frame(self.asset, SHAPE, pf1, lm1, INTR, bg, c1,
                                selected_descriptor=self.target_desc, observed_descriptor=self.target_desc)
        self.assertTrue(v_0.passed)
        self.assertTrue(v_1.passed)

        qa = cmp.summarize_sequence_qa([c0, c1], [v_0, v_1])
        self.assertEqual(qa["total_frames"], 2)
        self.assertEqual(qa["accepted_frames"], 2)
        self.assertTrue(qa["protected_invariance_ok"])

    def test_shot_cuts_injected_failures_nan_guards_and_policy_errors(self):
        pf0, lm0 = self._make_perf_frame(0, 0.00, 0.0, shot_id=0)
        pf_cut, lm_cut = self._make_perf_frame(1, 0.04, 25.0, shot_id=1)
        p0, v0 = cmp.render_frame_planes(self.asset, SHAPE, pf0, self.app, INTR)
        p_cut, _ = cmp.render_frame_planes(self.asset, SHAPE, pf_cut, self.app, INTR, prev_verts=v0, prev_ext=pf0.extrinsics, same_shot=False)
        np.testing.assert_allclose(p_cut.motion, 0.0)

        bg = np.full((INTR.height, INTR.width, 3), 90, dtype=np.uint8)
        c0 = cmp.composite_frame(bg, p0, pf0)
        c_cut = cmp.composite_frame(bg, p_cut, pf_cut, prev_bg_u8=bg, prev_comp_u8=c0.image_srgb_u8, prev_shot_id=0)
        self.assertIsNone(c_cut.temporal_warp_error)

        # Restoration disabled by default
        with self.assertRaises(cmp.CompositorError):
            cmp.composite_frame(bg, p_cut, pf_cut, restoration_enabled=True)

        gate = cmp.AntiHallucinationGate()

        # 1. Wrong person detected -> reject
        v_wrong = gate.verify_frame(self.asset, SHAPE, pf_cut, lm_cut, INTR, bg, c_cut,
                                    selected_descriptor=self.target_desc, observed_descriptor=np.array([0.0, 1.0, 0.0, 0.0]))
        self.assertEqual(v_wrong.action, "reject")
        self.assertIn("wrong_person_detected", v_wrong.failures)

        # 2. Protected-pixel breach -> reject
        breached_img = c_cut.image_srgb_u8.copy()
        breached_img[0, 0] ^= 127
        v_breach = gate.verify_frame(self.asset, SHAPE, pf_cut, lm_cut, INTR, bg,
                                     dataclasses.replace(c_cut, image_srgb_u8=breached_img))
        self.assertEqual(v_breach.action, "reject")
        self.assertIn("protected_pixel_breach", v_breach.failures)

        # 3. Geometry behind camera -> reject
        pf_behind = dataclasses.replace(pf_cut, extrinsics=cal.CameraExtrinsics(pf_cut.extrinsics.rvec, np.array([0.0, 0.0, -0.5])))
        v_behind = gate.verify_frame(self.asset, SHAPE, pf_behind, lm_cut, INTR, bg, c_cut)
        self.assertEqual(v_behind.action, "reject")
        self.assertIn("geometry_behind_camera", v_behind.failures)

        # 4. Pose drift & temporal drift & low confidence (allow_original_fallback=False)
        v_drift = gate.verify_frame(self.asset, SHAPE, pf_cut, lm_cut + 50.0, INTR, bg, c_cut)
        self.assertEqual(v_drift.action, "review")
        self.assertIn("pose_or_geometry_drift", v_drift.failures)

        v_temp = gate.verify_frame(self.asset, SHAPE, pf_cut, lm_cut, INTR, bg,
                                    dataclasses.replace(c_cut, temporal_warp_error=0.95))
        self.assertIn("temporal_drift", v_temp.failures)

        pf_low, lm_low = self._make_perf_frame(2, 0.08, 0.0, shot_id=1, locked=True, low_conf=True)
        p_low = dataclasses.replace(p0, confidence=np.full_like(p0.confidence, 0.1))
        c_no_fb = cmp.composite_frame(bg, p_low, pf_low, allow_original_fallback=False)
        v_low = gate.verify_frame(self.asset, SHAPE, pf_low, lm_low, INTR, bg, c_no_fb)
        self.assertIn("low_confidence", v_low.failures)

        # 5. Zero-mask frame triggers original fallback cleanly
        p_zero = dataclasses.replace(p_cut, alpha=np.zeros_like(p_cut.alpha))
        c_zero = cmp.composite_frame(bg, p_zero, pf_cut)
        self.assertTrue(c_zero.fallback_used)
        self.assertTrue(np.array_equal(c_zero.image_srgb_u8, bg))

        # 6. NaN / malformed inputs fail closed with CompositorError
        bad_conf = p_cut.confidence.copy()
        bad_conf[0, 0] = float("nan")
        with self.assertRaises(cmp.CompositorError):
            cmp.composite_frame(bg, dataclasses.replace(p_cut, confidence=bad_conf), pf_cut)
        with self.assertRaises(cmp.CompositorError):
            gate.verify_frame(self.asset, SHAPE, pf_cut, lm_cut, INTR, bg, c_cut,
                              selected_descriptor=np.array([float("nan"), 0.0, 0.0, 0.0]),
                              observed_descriptor=self.target_desc)
        with self.assertRaises(cmp.CompositorError):
            gate.verify_frame(self.asset, SHAPE, pf_cut, lm_cut, INTR, bg,
                              dataclasses.replace(c_cut, temporal_warp_error=float("-inf")))
