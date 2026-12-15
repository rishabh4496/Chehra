"""Stages 23-25 tests: non-target protection, hand occlusion, transparency, IoU/F-score, contact & edge cases."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "workers/python"))
sys.path.insert(0, str(ROOT / "tests/calibration"))

import scene as sc
from test_calibration import _make_synthetic_head_asset


class SceneProtectionAndContactTests(unittest.TestCase):
    def test_non_target_person_hand_occlusion_transparency_and_iou(self):
        h, w = 120, 160
        head_alpha = np.zeros((h, w), dtype=np.float64)
        head_alpha[20:100, 40:120] = 1.0
        head_depth = np.where(head_alpha > 0, 0.55, 0.0)
        guide = np.full((h, w, 3), 128, dtype=np.uint8)

        hand = np.array([[75.0, 50.0], [90.0, 50.0], [90.0, 80.0], [75.0, 80.0]])
        poly = sc.polygon_to_mask(h, w, [(50, 85), (65, 85), (65, 95), (50, 95)])
        man_trans = np.zeros((h, w), dtype=np.float64)
        man_trans[40:50, 100:115] = 0.5
        inp = sc.SceneProtectionInput(
            height=h,
            width=w,
            non_target_boxes_xywh=((0.02, 0.1, 0.25, 0.8),),
            hand_landmarks_px=(hand,),
            hand_depths_m=(0.45,),
            manual_protect_mask=poly,
            manual_transparent_mask=man_trans,
            transparent_boxes_xywh=(("glasses", (0.35, 0.25, 0.30, 0.15)), ("cup", (0.55, 0.60, 0.15, 0.20)),
                                    ("reflective", (0.28, 0.20, 0.10, 0.10))),
        )
        res = sc.resolve_scene_protection(head_alpha, head_depth, guide, inp, refine_edges=True)

        self.assertTrue(res.protected_hard_mask[20:100, 4:40].all())
        self.assertEqual(float(res.composite_alpha[20:100, 4:40].max()), 0.0)
        self.assertLess(float(res.composite_alpha[55:75, 78:88].max()), 0.05)

        self.assertTrue(res.transparency_warning)
        self.assertTrue(res.refraction_unsupported)
        self.assertEqual(len(res.warnings), 4)  # manual transparent + 3 boxes
        glass_alpha = res.composite_alpha[33:42, 60:95]
        self.assertGreater(float(glass_alpha.mean()), 0.05)
        self.assertLess(float(glass_alpha.mean()), 0.80)

        gt_occ = (poly > 0.5).copy()
        gt_occ[41:90, 66:100] = True
        metrics = sc.evaluate_occlusion_metrics(res.occlusion_mask > 0.5, gt_occ)
        self.assertGreater(metrics["iou"], 0.70)
        self.assertGreater(metrics["boundary_f_score"], 0.65)

    def test_hand_behind_head_and_validation_errors(self):
        h, w = 80, 80
        head_alpha = np.ones((h, w), dtype=np.float64)
        head_depth = np.full((h, w), 0.50, dtype=np.float64)
        guide = np.full((h, w, 3), 120, dtype=np.uint8)
        hand = np.array([[30.0, 30.0], [50.0, 30.0], [50.0, 50.0], [30.0, 50.0]])
        inp = sc.SceneProtectionInput(h, w, hand_landmarks_px=(hand,), hand_depths_m=(0.80,))
        res = sc.resolve_scene_protection(head_alpha, head_depth, guide, inp, refine_edges=False)
        self.assertEqual(float(res.occlusion_mask.max()), 0.0)
        np.testing.assert_allclose(res.composite_alpha, 1.0)

        # Validation: non-uint8/NaN guide, non-positive dims, negative box, depth length/sign mismatch, huge coords
        with self.assertRaises(sc.SceneError):
            sc.SceneProtectionInput(0, 80)
        with self.assertRaises(sc.SceneError):
            sc.SceneProtectionInput(h, w, hand_landmarks_px=(hand, hand), hand_depths_m=(0.4,))
        with self.assertRaises(sc.SceneError):
            sc.SceneProtectionInput(h, w, transparent_boxes_xywh=(("bad_kind", (0.1, 0.1, 0.2, 0.2)),))  # type: ignore[arg-type]
        with self.assertRaises(sc.SceneError):
            sc.resolve_scene_protection(head_alpha, head_depth, np.full((h, w, 3), float("nan"), dtype=np.float32),
                                        sc.SceneProtectionInput(h, w))
        with self.assertRaises(sc.SceneError):
            sc.resolve_scene_protection(head_alpha, head_depth, guide,
                                        sc.SceneProtectionInput(h, w, non_target_boxes_xywh=((0.5, 0.5, -0.2, 0.2),)))
        with self.assertRaises(sc.SceneError):
            sc.resolve_scene_protection(head_alpha, head_depth, guide,
                                        sc.SceneProtectionInput(h, w, hand_landmarks_px=(hand,), hand_depths_m=(-0.5,)))
        # Large finite coordinates do not crash OpenCV
        huge_poly = sc.polygon_to_mask(h, w, [(0.0, 0.0), (1e12, 0.0), (1e12, 1e12)])
        self.assertEqual(huge_poly.shape, (h, w))
        # evaluate_occlusion_metrics rejects NaN, empty, negative tolerance
        with self.assertRaises(sc.SceneError):
            sc.evaluate_occlusion_metrics(np.full((8, 8), float("nan")), np.ones((8, 8)))
        with self.assertRaises(sc.SceneError):
            sc.evaluate_occlusion_metrics(np.zeros((0, 0)), np.zeros((0, 0)))
        with self.assertRaises(sc.SceneError):
            sc.evaluate_occlusion_metrics(np.ones((8, 8)), np.ones((8, 8)), boundary_tol_px=-1)

    def test_contact_deformation_temporal_blend_decay_post_clamp_and_validation(self):
        asset = _make_synthetic_head_asset()
        verts = asset.v_template
        front_pt = verts[verts[:, 2].argmax()] + np.array([0.0, 0.0, 0.01])

        # Oversized prev_displacement is still clamped <= max_displacement_m after temporal blending!
        huge_prev = np.full_like(verts, 0.1)
        c_res = sc.apply_contact_deformation(
            verts, asset.faces, np.array([front_pt]),
            contact_radius_m=0.025, max_displacement_m=0.005, prev_displacement=huge_prev, temporal_blend=0.5,
        )
        self.assertTrue(c_res.in_contact)
        self.assertLessEqual(c_res.max_applied_displacement_m, 0.005 + 1e-6)
        self.assertFalse(c_res.physically_exact)
        self.assertTrue(c_res.ambiguous_force_unsupported)

        # Contact release decays prev_displacement smoothly when contact_points_world is empty (0, 3)
        released = sc.apply_contact_deformation(
            verts, asset.faces, np.zeros((0, 3), dtype=np.float64),
            max_displacement_m=0.005, prev_displacement=c_res.applied_displacement, temporal_blend=0.5,
        )
        self.assertFalse(released.in_contact)
        self.assertAlmostEqual(released.max_applied_displacement_m, c_res.max_applied_displacement_m * 0.5, places=4)

        # Validation errors for empty vertices, bad faces, invalid contact shape
        with self.assertRaises(sc.SceneError):
            sc.apply_contact_deformation(np.zeros((0, 3)), asset.faces, np.zeros((0, 3)))
        with self.assertRaises(sc.SceneError):
            sc.apply_contact_deformation(verts, np.zeros((0, 3), dtype=np.int32), np.zeros((0, 3)))
        with self.assertRaises(sc.SceneError):
            sc.apply_contact_deformation(verts, asset.faces, np.zeros((0, 5)))
