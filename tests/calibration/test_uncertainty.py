"""Stage 11 tests: landmark visibility, Laplace shape uncertainty, region summaries and held-out calibration."""

import dataclasses
import sys
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "workers/python"))
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import calibration as cal
import evaluate_multiview as evaluation
from test_calibration import _look_at_extrinsics, _make_synthetic_head_asset

INTR = cal.CameraIntrinsics(900.0, 900.0, 320.0, 240.0, 640, 480)
TRAIN_YAWS = (-45.0, -20.0, 0.0, 20.0, 45.0)


def observe(asset, shape, ext, rng, noise):
    uv, _, _ = cal.project_points(cal.deform_vertices(asset, shape, np.zeros(3))[asset.landmark_indices], INTR, ext)
    return cal.ViewObservation(uv + rng.normal(0.0, noise, uv.shape), np.ones(len(uv)))


def trial(asset, seed, noise):
    """Fit a random shape from five noisy views; return truth, fit and a held-out sample at -40 degrees."""
    rng = np.random.default_rng(seed)
    shape = rng.normal(0.0, 1.0, 4)
    exts = [_look_at_extrinsics(y, rng.normal(0, 4), 0.55 + rng.normal(0, 0.02)) for y in TRAIN_YAWS]
    obs = [observe(asset, shape, e, rng, noise) for e in exts]
    init = [cal.CameraExtrinsics(e.rvec + rng.normal(0, 0.03, 3), e.tvec + rng.normal(0, 0.01, 3)) for e in exts]
    fit = cal.fit_multiview(asset, obs, INTR, init, optimize_intrinsics=False)
    held = (0, -40.0, 0.0, None, observe(asset, shape, _look_at_extrinsics(-40.0, 0.0, 0.55), rng, noise))
    return shape, fit, held


class UncertaintyCalibrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.asset = _make_synthetic_head_asset()
        cls.noise = 1.0
        cls.trials = [trial(cls.asset, 100 + i, cls.noise) for i in range(24)]

    def test_shape_posterior_matches_the_spread_of_real_errors(self):
        z = np.concatenate([(fit.shape - truth) / np.sqrt(np.diag(fit.shape_covariance))
                            for truth, fit, _ in self.trials])
        self.assertTrue(0.9 < z.std() < 1.2, z.std())  # 1.0 when the posterior is calibrated; measured 1.06
        self.assertTrue(0.9 < np.mean(np.abs(z) < 2.0) < 0.99)
        sigma = np.mean([fit.residual_sigma_px for _, fit, _ in self.trials])
        self.assertAlmostEqual(sigma, self.noise, delta=0.05 * self.noise)  # measured 1.007; dof matters here

    def test_noise_estimate_survives_strong_regularization(self):
        # A strong prior leaves large regularizer residuals; they must not count as landmark noise.
        rng = np.random.default_rng(5)
        shape = rng.normal(0.0, 1.0, 4)
        exts = [_look_at_extrinsics(y, 0.0, 0.55) for y in TRAIN_YAWS]
        sigmas = []
        for i in range(12):
            trial_rng = np.random.default_rng(200 + i)
            obs = [observe(self.asset, shape, e, trial_rng, self.noise) for e in exts]
            fit = cal.fit_multiview(self.asset, obs, INTR, exts, optimize_intrinsics=False, shape_reg=50.0, expr_reg=50.0)
            sigmas.append(fit.residual_sigma_px)
        self.assertAlmostEqual(np.mean(sigmas), self.noise, delta=0.06 * self.noise)  # measured 1.019

    def test_vertex_std_matches_vertex_error(self):
        ratios = []
        for truth, fit, _ in self.trials:
            err = cal.deform_vertices(self.asset, fit.shape, np.zeros(3)) - cal.deform_vertices(self.asset, truth, np.zeros(3))
            ratios.append(np.mean(np.sum(err**2, axis=1) / fit.vertex_std_m**2))
            self.assertTrue(np.isfinite(fit.vertex_std_m).all() and (fit.vertex_std_m > 0).all())
        self.assertTrue(0.6 < np.mean(ratios) < 1.6, np.mean(ratios))

    def test_held_out_prediction_covers_held_out_errors(self):
        stats = [evaluation.calibration(self.asset, INTR, fit.shape, fit,
                                        evaluation.held_out_error(self.asset, INTR, held, fit.shape)["folds"])
                 for _, fit, held in self.trials]
        ratio = np.mean([s["error_to_predicted_ratio"] for s in stats])
        coverage = np.mean([s["coverage_95"] for s in stats])
        self.assertTrue(0.7 < ratio < 1.1, ratio)  # measured 0.84: slightly conservative
        self.assertTrue(0.9 < coverage < 0.99, coverage)  # measured 0.957

    def test_held_out_prediction_uses_the_training_noise_scale(self):
        _, fit, held = self.trials[0]
        folds = evaluation.held_out_error(self.asset, INTR, held, fit.shape)["folds"]
        fold, ho_fit, _ = folds[0]
        base = evaluation.predicted_error_var_px2(self.asset, INTR, fit, fit.shape, fold, ho_fit)
        # A held-out refit that reports twice the noise has four times the covariance; after rescaling to the
        # training noise the prediction must not change.
        louder = dataclasses.replace(ho_fit, residual_sigma_px=2 * ho_fit.residual_sigma_px,
                                     parameter_covariance=4 * ho_fit.parameter_covariance)
        np.testing.assert_allclose(
            evaluation.predicted_error_var_px2(self.asset, INTR, fit, fit.shape, fold, louder), base, rtol=1e-12)

    def test_calibration_refuses_a_refit_without_uncertainty(self):
        _, fit, held = self.trials[0]
        fold, ho_fit, err = evaluation.held_out_error(self.asset, INTR, held, fit.shape)["folds"][0]
        bare = dataclasses.replace(ho_fit, parameter_covariance=None, residual_sigma_px=None)
        with self.assertRaisesRegex(ValueError, "too few landmarks"):
            evaluation.calibration(self.asset, INTR, fit.shape, fit, [(fold, bare, err)])

    def test_more_noise_means_more_uncertainty(self):
        _, quiet, _ = trial(self.asset, 7, 0.5)
        _, noisy, _ = trial(self.asset, 7, 2.0)
        self.assertGreater(noisy.vertex_std_m.mean(), 2.0 * quiet.vertex_std_m.mean())


class VisibilityTests(unittest.TestCase):
    def setUp(self):
        self.asset = _make_synthetic_head_asset()
        self.shape = np.array([0.8, -0.5, 0.35, -0.4])
        rng = np.random.default_rng(3)
        self.exts = [_look_at_extrinsics(y, 0.0, 0.55) for y in (-55.0, -20.0, 0.0, 20.0, 55.0)]
        self.obs = [observe(self.asset, self.shape, e, rng, 0.3) for e in self.exts]

    def hidden(self, ext):
        normals = cal.compute_vertex_normals(self.asset.v_template, self.asset.faces)[self.asset.landmark_indices]
        rot = ext.rotation_matrix()
        cam = self.asset.v_template[self.asset.landmark_indices] @ rot.T + ext.tvec
        return np.sum((normals @ rot.T) * -cam / np.linalg.norm(cam, axis=1, keepdims=True), axis=1) <= cal.MIN_VISIBLE_COS

    def test_landmarks_facing_away_are_not_observations(self):
        clean = cal.fit_multiview(self.asset, self.obs, INTR, self.exts, optimize_intrinsics=False)
        hidden = self.hidden(self.exts[0])
        self.assertGreater(hidden.sum(), 0)
        poisoned = list(self.obs)
        moved = self.obs[0].landmarks_px.copy()
        moved[hidden] += 300.0  # a detector's guess at a point it cannot see
        poisoned[0] = dataclasses.replace(self.obs[0], landmarks_px=moved)
        again = cal.fit_multiview(self.asset, poisoned, INTR, self.exts, optimize_intrinsics=False)
        np.testing.assert_allclose(again.shape, clean.shape, atol=1e-9)
        self.assertEqual(again.rejected_outliers, clean.rejected_outliers)
        self.assertEqual(again.hidden_landmarks, clean.hidden_landmarks)
        self.assertGreaterEqual(clean.hidden_landmarks, int(hidden.sum()))
        self.assertEqual(clean.landmark_inlier_views.shape, (len(self.asset.landmark_indices),))
        self.assertTrue(np.all(clean.landmark_inlier_views[hidden] <= len(self.exts) - 1))

    def test_too_few_visible_landmarks_is_refused(self):
        weights = np.where(self.hidden(self.exts[0]), 1.0, 0.0)
        weights[np.flatnonzero(weights == 0)[:3]] = 1.0  # three visible, the rest hidden
        view = cal.ViewObservation(self.obs[0].landmarks_px, weights)
        with self.assertRaisesRegex(cal.CalibrationError, "facing its camera"):
            cal.fit_multiview(self.asset, [view], INTR, [self.exts[0]], init_shape=self.shape, freeze_shape=True)


class RegionAndContractTests(unittest.TestCase):
    def setUp(self):
        self.asset = _make_synthetic_head_asset()

    def test_regions_cover_every_vertex_and_separate_unconstrained_ones(self):
        std = np.linspace(0.001, 0.002, len(self.asset.v_template))
        counts = np.ones(len(self.asset.landmark_indices), dtype=np.int32)
        regions = cal.region_uncertainty(self.asset, std, counts)
        self.assertEqual(set(regions), {"landmarks", "unconstrained"})
        self.assertEqual(sum(r["vertices"] for r in regions.values()), len(std))
        back = 3 * 16 + 8
        self.assertGreater(np.linalg.norm(self.asset.v_template[back] - self.asset.v_template[self.asset.landmark_indices], axis=1).min(), 0.03)
        with self.assertRaises(cal.CalibrationError):
            cal.region_uncertainty(self.asset, std, np.zeros_like(counts))
        with self.assertRaises(cal.CalibrationError):
            cal.region_uncertainty(self.asset, std[:-1], counts)

    def test_dense105_landmarks_get_ibug_region_names(self):
        self.assertEqual(cal.IBUG_REGIONS, (("jaw", 0, 17), ("brows", 17, 27), ("nose", 27, 36), ("eyes", 36, 48),
                                            ("mouth", 48, 68), ("extra", 68, 105)))  # iBUG 68 order, then extras
        ids = np.resize(self.asset.landmark_indices, 105)
        asset = dataclasses.replace(self.asset, landmark_indices=ids)
        for name, start, stop in cal.IBUG_REGIONS:
            counts = np.zeros(105, dtype=np.int32)
            counts[start:stop] = 1  # only this region's landmarks fitted
            regions = cal.region_uncertainty(asset, np.full(len(asset.v_template), 0.001), counts)
            with self.subTest(region=name):
                self.assertIn(name, regions)
                self.assertLessEqual(set(regions), {name, "unconstrained"})

    def test_frozen_shape_returns_pose_uncertainty_but_no_shape_uncertainty(self):
        ext = _look_at_extrinsics(0.0, 0.0, 0.55)
        obs = observe(self.asset, np.zeros(4), ext, np.random.default_rng(1), 0.5)
        fit = cal.fit_multiview(self.asset, [obs], INTR, [ext], freeze_shape=True, optimize_intrinsics=False)
        self.assertIsNone(fit.shape_covariance)
        self.assertIsNone(fit.vertex_std_m)
        self.assertEqual(fit.parameter_covariance.shape, (6 + 3, 6 + 3))
        self.assertTrue(np.all(np.linalg.eigvalsh(fit.parameter_covariance) > 0))

    def test_underdetermined_frozen_refit_returns_no_uncertainty(self):
        # 15 expression components plus pose exceed 25 landmarks x 2 axes minus hidden ones at 50 degrees: no dof.
        rng = np.random.default_rng(2)
        wide = dataclasses.replace(self.asset, exprdirs=rng.normal(0.0, 0.003, (len(self.asset.v_template), 3, 40)))
        ext = _look_at_extrinsics(50.0, 0.0, 0.55)
        uv, _, _ = cal.project_points(wide.v_template[wide.landmark_indices], INTR, ext)
        fit = cal.fit_multiview(wide, [cal.ViewObservation(uv, np.ones(len(uv)))], INTR, [ext],
                                freeze_shape=True, optimize_intrinsics=False)
        self.assertIsNone(fit.parameter_covariance)
        self.assertIsNone(fit.residual_sigma_px)
        with self.assertRaisesRegex(cal.CalibrationError, "Too few"):
            cal.fit_multiview(wide, [cal.ViewObservation(uv, np.ones(len(uv)))] * 2, INTR, [ext, ext],
                              optimize_intrinsics=False)  # a shared shape without uncertainty is refused


if __name__ == "__main__":
    unittest.main()
