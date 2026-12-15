"""Stages 13-14 tests: diffuse/specular/normal appearance separation, lighting ablation, and head-region boundaries."""

from __future__ import annotations

import math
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
import texture as tx
from test_calibration import _look_at_extrinsics, _make_synthetic_head_asset
from test_texture import E0, INTR, SHAPE, photograph, psnr, truth_texture


class SkinAppearanceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.asset = _make_synthetic_head_asset()
        cls.truth = truth_texture(cls.asset, size=256)

    def test_diffuse_specular_ablation_beats_baseline_under_relit_held_out_view(self):
        views = []
        for idx, yaw in enumerate((-35.0, -15.0, 0.0, 15.0, 35.0)):
            v = photograph(self.asset, self.truth, yaw)
            if idx == 2:
                img = v.image_rgb.copy()
                img[215:255, 295:345] = np.clip(img[215:255, 295:345].astype(np.int32) + 120, 0, 255).astype(np.uint8)
                v = tx.FusionView(img, v.intrinsics, v.extrinsics, v.expression, True)
            views.append(v)

        baseline = tx.fuse_texture(self.asset, SHAPE, views, atlas_size=256)
        app = ap.estimate_appearance(self.asset, SHAPE, views, atlas_size=256)

        held_ext = _look_at_extrinsics(20.0, 5.0, 0.55)
        light = ap.LightRig(direction=np.array([0.0, 0.0, 1.0]), color=np.array([1.0, 1.0, 1.0]), ambient=1.0, specular_scale=0.0)
        gt_render = tx.render(self.asset, SHAPE, E0, self.truth, INTR, held_ext)
        base_render = tx.render(self.asset, SHAPE, E0, baseline, INTR, held_ext)
        app_diff_only = ap.render_appearance(self.asset, SHAPE, E0, app, INTR, held_ext, light=None)
        app_lit = ap.render_appearance(self.asset, SHAPE, E0, app, INTR, held_ext, light=light)

        mask = gt_render["alpha"] > 0.5
        base_psnr = psnr(tx.linear_to_srgb(base_render["rgb"]), tx.linear_to_srgb(gt_render["rgb"]), mask)
        diff_psnr = psnr(tx.linear_to_srgb(app_diff_only["diffuse"]), tx.linear_to_srgb(gt_render["rgb"]), mask)
        lit_psnr = psnr(tx.linear_to_srgb(app_lit["rgb"]), tx.linear_to_srgb(gt_render["rgb"]), mask)

        self.assertGreater(diff_psnr, base_psnr)
        self.assertAlmostEqual(lit_psnr, diff_psnr, places=3)
        self.assertGreater(float(app.specular.max()), 0.05)

        # Held-out directional relighting ablation (specular + Lambertian vs flat diffuse).
        side_light = ap.LightRig(direction=np.array([-0.8, 0.2, 0.5]), color=np.array([1.0, 0.95, 0.9]), ambient=0.25)
        relit = ap.render_appearance(self.asset, SHAPE, E0, app, INTR, held_ext, light=side_light)
        self.assertNotAlmostEqual(float(relit["rgb"][mask].mean()), float(app_diff_only["diffuse"][mask].mean()), places=2)

    def test_no_invented_specular_or_detail_from_single_same_pose_low_conf_or_albedo_edges(self):
        # 1. Single view -> zero specular & detail
        single = [photograph(self.asset, self.truth, 0.0)]
        app_single = ap.estimate_appearance(self.asset, SHAPE, single, atlas_size=256)
        np.testing.assert_allclose(app_single.specular, 0.0)
        np.testing.assert_allclose(app_single.detail_normal, 0.0)

        # 2. Same-pose views with different brightness (v_spread == 0) -> zero specular & detail
        v0 = photograph(self.asset, self.truth, 0.0)
        bright_img = np.clip(v0.image_rgb.astype(np.int32) + 80, 0, 255).astype(np.uint8)
        v1 = tx.FusionView(bright_img, v0.intrinsics, v0.extrinsics, v0.expression, True)
        app_same_pose = ap.estimate_appearance(self.asset, SHAPE, [v0, v1], atlas_size=256)
        np.testing.assert_allclose(app_same_pose.specular, 0.0)
        np.testing.assert_allclose(app_same_pose.detail_normal, 0.0)

        # 3. Sharp albedo edge under uniform multi-view lighting -> zero invented detail normals
        atlas = tx.Atlas.for_faces(len(self.asset.faces), 256)
        face, bary = atlas.texels()
        used = face >= 0
        pts = np.einsum("nk,nkd->nd", bary[used], self.asset.v_template[self.asset.faces[face[used]]])
        step_color = np.zeros(face.shape + (3,))
        step_color[used] = np.where((pts[:, 0] > 0)[:, None], 0.7, 0.15)
        step_tex = tx.Texture(atlas, step_color, np.ones(face.shape), np.full(face.shape, tx.SOURCE_GENUINE, np.uint8), np.ones((1, 3)))
        flat_views = [photograph(self.asset, step_tex, yaw) for yaw in (-25.0, 0.0, 25.0)]
        app_edge = ap.estimate_appearance(self.asset, SHAPE, flat_views, atlas_size=256)
        self.assertLess(float(np.abs(app_edge.detail_normal).max()), 0.05)

        # 4. Low-confidence gate suppresses specular and detail on grazing/oblique observations
        app_low_conf = ap.estimate_appearance(
            self.asset, SHAPE,
            [photograph(self.asset, self.truth, -70.0), photograph(self.asset, self.truth, 70.0)],
            atlas_size=256, min_detail_conf=0.95,
        )
        np.testing.assert_allclose(app_low_conf.specular, 0.0)
        np.testing.assert_allclose(app_low_conf.detail_normal, 0.0)

    def test_relighting_outputs_unit_normals_backside_specular_zero_and_validates_scalars(self):
        views = [photograph(self.asset, self.truth, yaw) for yaw in (-30.0, 0.0, 30.0)]
        app = ap.estimate_appearance(self.asset, SHAPE, views, atlas_size=256)
        ext = _look_at_extrinsics(0.0, 0.0, 0.55)
        left_light = ap.LightRig(direction=np.array([-1.0, 0.2, 0.5]), color=np.array([1.0, 1.0, 1.0]))
        right_light = ap.LightRig(direction=np.array([1.0, 0.2, 0.5]), color=np.array([1.0, 1.0, 1.0]))

        r_left = ap.render_appearance(self.asset, SHAPE, E0, app, INTR, ext, light=left_light)
        r_right = ap.render_appearance(self.asset, SHAPE, E0, app, INTR, ext, light=right_light)
        hit = r_left["alpha"] > 0.5
        np.testing.assert_allclose(np.linalg.norm(r_left["normals"][hit], axis=-1), 1.0, atol=1e-6)
        self.assertGreater(r_left["rgb"][:, :320].mean(), r_right["rgb"][:, :320].mean())
        self.assertGreater(r_right["rgb"][:, 320:].mean(), r_left["rgb"][:, 320:].mean())

        # Rear light (ndotl <= 0 where normal_z >= 0) produces zero specular contribution above ambient.
        back_light = ap.LightRig(direction=np.array([0.0, 0.0, -1.0]), color=np.array([1.0, 1.0, 1.0]), ambient=0.2, specular_scale=1.0)
        r_back = ap.render_appearance(self.asset, SHAPE, E0, app, INTR, ext, light=back_light)
        front_facing = hit & (r_back["normals"][..., 2] >= 0.0)
        np.testing.assert_allclose(r_back["rgb"][front_facing], r_back["diffuse"][front_facing] * 0.2, atol=1e-6)

        for bad in (
            dict(direction=np.array([0.0, 0.0, 1.0]), color=np.array([1.0, 1.0, 1.0]), ambient=float("nan")),
            dict(direction=np.array([0.0, 0.0, 1.0]), color=np.array([1.0, 1.0, 1.0]), ambient=1.5),
            dict(direction=np.array([0.0, 0.0, 1.0]), color=np.array([1.0, 1.0, 1.0]), shininess=float("nan")),
            dict(direction=np.array([0.0, 0.0, 1.0]), color=np.array([1.0, 1.0, 1.0]), specular_scale=float("inf")),
        ):
            with self.assertRaises(cal.CalibrationError):
                ap.LightRig(**bad)


class HeadBoundaryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.asset = _make_synthetic_head_asset()
        cls.truth = truth_texture(cls.asset, size=256)

    def test_regions_partition_head_with_ears_neck_and_rendered_seams(self):
        # Construct an asset spanning jaw, cheeks, lateral ear protrusions, neck drop, and back scalp.
        v = self.asset.v_template.copy()
        # Push bottom ring down to form a distinct neck below chin landmarks, and lateral mid-back vertices out for ears.
        v[v[:, 1] < -0.075, 1] -= 0.06
        lat_ear = (np.abs(v[:, 0]) > 0.065) & (v[:, 1] > -0.04) & (v[:, 1] < 0.03) & (v[:, 2] < 0.02) & (v[:, 2] > -0.04)
        v[lat_ear, 0] *= 1.35
        ext_asset = cal.ParametricHeadAsset(
            name="synthetic-head-with-ears-neck",
            v_template=v,
            shapedirs=self.asset.shapedirs,
            exprdirs=self.asset.exprdirs,
            faces=self.asset.faces,
            landmark_indices=self.asset.landmark_indices,
            contour_indices=self.asset.contour_indices,
            iod_pair=self.asset.iod_pair,
        )
        regions = ap.classify_head_regions(ext_asset)
        for r in (ap.REGION_FACE_CORE, ap.REGION_EARS, ap.REGION_NECK, ap.REGION_SCALP_BACK):
            self.assertTrue((regions.face_region == r).any(), f"Missing region {r}")
        self.assertTrue(regions.seam_faces.any())

        views = [photograph(self.asset, self.truth, yaw) for yaw in (-30.0, 0.0, 30.0)]
        app = ap.estimate_appearance(self.asset, SHAPE, views, atlas_size=256)
        r = ap.render_appearance(self.asset, SHAPE, E0, app, INTR, _look_at_extrinsics(45.0, 0.0, 0.55))
        self.assertTrue(r["seam"].any())

    def test_face_only_mode_protects_non_face_pixels_and_checks_topology(self):
        views = [photograph(self.asset, self.truth, yaw) for yaw in (-40.0, 0.0, 40.0)]
        app = ap.estimate_appearance(self.asset, SHAPE, views, atlas_size=256)
        ext = _look_at_extrinsics(75.0, 0.0, 0.55)
        full = ap.render_appearance(self.asset, SHAPE, E0, app, INTR, ext, mode="full-head")
        face_only = ap.render_appearance(self.asset, SHAPE, E0, app, INTR, ext, mode="face-only")

        self.assertGreater(full["alpha"].sum(), face_only["alpha"].sum())
        outside_face = face_only["alpha"] == 0.0
        np.testing.assert_allclose(face_only["rgb"][outside_face], 0.0)

        bad_regions = ap.HeadRegions(app.regions.face_region[:-1], app.regions.seam_faces[:-1], app.regions.bounds)
        with self.assertRaises(cal.CalibrationError):
            ap.region_uncertainty_summary(bad_regions, app.diffuse)

    def test_unsupported_rear_views_boundaries_and_uncertainty_summary(self):
        front = photograph(self.asset, self.truth, 0.0)
        for bad_yaw in (-155.0, 155.0):
            rear = photograph(self.asset, self.truth, bad_yaw)
            with self.assertRaises(cal.CalibrationError):
                ap.estimate_appearance(self.asset, SHAPE, [front, rear], atlas_size=256)
        with self.assertRaises(cal.CalibrationError):
            ap.filter_supported_views([front], self.asset, max_rear_yaw_deg=float("nan"))

        # Exact 110 deg boundary is accepted, and reject_unsupported=False keeps only supported views.
        at_bound = photograph(self.asset, self.truth, 110.0)
        rear = photograph(self.asset, self.truth, -155.0)
        kept = ap.filter_supported_views([front, at_bound, rear], self.asset, max_rear_yaw_deg=110.0, reject_unsupported=False)
        self.assertEqual(len(kept), 2)

        app = ap.estimate_appearance(self.asset, SHAPE, [front, photograph(self.asset, self.truth, 30.0)], atlas_size=256)
        summary = ap.region_uncertainty_summary(app.regions, app.diffuse)
        self.assertGreater(summary["face_core"]["observed_fraction"], summary["scalp_back"]["observed_fraction"])
        self.assertGreater(summary["face_core"]["mean_confidence"], summary["scalp_back"]["mean_confidence"])
        self.assertLess(summary["scalp_back"]["mean_confidence"], 0.15)
