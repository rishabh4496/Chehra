"""Stage 10 landmark adapter and optimizer input boundaries."""
import sys
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "workers/python"))
sys.path.insert(0, str(ROOT / "tests/calibration"))
import calibration as cal
from test_calibration import _make_synthetic_head_asset, _look_at_extrinsics


class MappingTests(unittest.TestCase):
    def test_mapping_only_marks_supported_visible_points(self):
        points = np.full((478, 2), 0.5)
        points[70] = [float("nan"), 0.5]
        points[63] = [1.1, 0.5]
        obs = cal.chehra_observation_from_mediapipe(points, 640, 480)
        self.assertEqual(len(set(cal.MEDIAPIPE_IBUG_INNER)), 51)
        self.assertEqual(int(obs.landmark_weights.sum()), 49)
        self.assertTrue(np.all(obs.landmark_weights[:17] == 0))
        self.assertTrue(np.all(obs.landmark_weights[68:] == 0))
        np.testing.assert_array_equal(obs.landmarks_px[36], [320, 240])

    def test_invalid_mapping_inputs_fail(self):
        points = np.full((468, 2), 0.5)
        points[33, 0] = float("nan")
        for xy, width, height in ((points, 640, 480), (points[:10], 640, 480),
                                  (np.ones((468, 2)), 0, 480)):
            with self.subTest(width=width, shape=xy.shape), self.assertRaises(cal.CalibrationError):
                cal.chehra_observation_from_mediapipe(xy, width, height)

    def test_fit_rejects_underdetermined_and_invalid_settings(self):
        asset = _make_synthetic_head_asset()
        intr = cal.CameraIntrinsics(800, 800, 320, 240, 640, 480)
        ext = _look_at_extrinsics(0, 0, 0.8)
        uv, _, _ = cal.project_points(asset.v_template[asset.landmark_indices], intr, ext)
        obs = cal.ViewObservation(uv, np.ones(len(uv)))
        with self.assertRaisesRegex(cal.CalibrationError, "two views"):
            cal.fit_multiview(asset, [obs], intr, [ext])
        for kw in ({"huber_delta_px": 0}, {"shape_reg": -1}, {"expr_reg": float("nan")},
                   {"max_iters": 1}, {"init_shape": np.zeros(2)}):
            with self.subTest(kw=kw), self.assertRaises(cal.CalibrationError):
                cal.fit_multiview(asset, [obs, obs], intr, [ext, ext], **kw)
        short = cal.ViewObservation(uv, np.r_[np.ones(5), np.zeros(len(uv) - 5)])
        with self.assertRaisesRegex(cal.CalibrationError, "six"):
            cal.fit_multiview(asset, [short], intr, [ext], freeze_shape=True)

    def test_unusable_observations_do_not_return_a_fit(self):
        asset = _make_synthetic_head_asset()
        intr = cal.CameraIntrinsics(800, 800, 320, 240, 640, 480)
        ext = _look_at_extrinsics(0, 0, 0.8)
        uv, _, _ = cal.project_points(asset.v_template[asset.landmark_indices], intr, ext)
        rng = np.random.default_rng(18)
        bad = cal.ViewObservation(uv + rng.normal(0, 100, uv.shape), np.ones(len(uv)))
        with self.assertRaises(cal.CalibrationError):
            cal.fit_multiview(asset, [bad], intr, [ext], freeze_shape=True, max_iters=12)
