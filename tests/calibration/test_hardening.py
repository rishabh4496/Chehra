"""Stage 10 review hardening: input validation, tight near-pi rotations, honest focal bounds, bounded asset reads."""

import dataclasses
import math
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

import calibration as cal
import test_calibration as base

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))


class RotationTests(unittest.TestCase):
    def test_round_trip_is_tight_everywhere_including_near_pi(self):
        rng = np.random.default_rng(5)
        for gap in (1.0, 1e-2, 1e-3, 2e-4, 1e-4, 5e-5, 1e-5, 1e-7, 0.0):
            for _ in range(8):
                axis = rng.normal(size=3)
                axis /= np.linalg.norm(axis)
                r = cal.rodrigues_to_matrix(axis * (math.pi - gap))
                again = cal.rodrigues_to_matrix(cal.matrix_to_rodrigues(r))
                self.assertLess(float(np.abs(r - again).max()), 1e-9, gap)


class ValidationTests(unittest.TestCase):
    def test_asset_rejects_bad_landmark_pair_and_face_shapes(self):
        asset = base._make_synthetic_head_asset()
        n_landmarks = len(asset.landmark_indices)
        for bad in ({"iod_pair": (0, n_landmarks)}, {"iod_pair": (3, 3)}, {"iod_pair": (-1, 2)},
                    {"faces": asset.faces[:, :2]}, {"landmark_indices": asset.landmark_indices[:0]}):
            with self.assertRaises(cal.CalibrationError, msg=bad):
                dataclasses.replace(asset, **bad)

    def test_observation_rejects_bad_weights_values_and_shapes(self):
        good = np.zeros((5, 2))
        weights = np.ones(5)
        cal.ViewObservation(good, weights)  # valid input still works
        for args in ((good, -weights), (good, np.full(5, np.nan)), (np.full((5, 2), np.inf), weights),
                     (good, np.ones(4)), (np.zeros((5, 3)), weights), (good, weights, np.zeros((4, 3)))):
            with self.assertRaises(cal.CalibrationError, msg=args):
                cal.ViewObservation(*args)


class FocalBoundTests(unittest.TestCase):
    def setUp(self):
        self.asset = base._make_synthetic_head_asset()
        self.truth = cal.CameraIntrinsics(920.0, 920.0, 320.0, 240.0, 640, 480)
        self.exts = [base._look_at_extrinsics(y, 0.0, 0.55) for y in (-40.0, -15.0, 0.0, 15.0, 40.0)]
        verts = self.asset.v_template[self.asset.landmark_indices]
        self.obs = [cal.ViewObservation(cal.project_points(verts, self.truth, e)[0], np.ones(len(verts))) for e in self.exts]

    def fit(self, fx):
        init = dataclasses.replace(self.truth, fx=fx, fy=fx)
        return cal.fit_multiview(self.asset, self.obs, init, self.exts, init_shape=np.zeros(4), max_iters=30)

    def test_reasonable_initial_focal_converges(self):
        self.assertAlmostEqual(self.fit(650.0).intrinsics.fx, 920.0, delta=20.0)

    def test_focal_far_from_truth_is_refused_not_silently_clamped(self):
        with self.assertRaisesRegex(cal.CalibrationError, "bound"):
            self.fit(300.0)


class BoundedAssetReadTests(unittest.TestCase):
    def test_oversized_file_is_refused_before_it_is_read(self):
        import models
        entry = {"id": "flame-2023-open", "filename": "f.safetensors", "size": 10, "sha256": "0" * 64}
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as raw:
            target = Path(raw) / "f.safetensors"
            target.write_bytes(b"x" * 1000)
            with mock.patch.object(models, "load", return_value={}), mock.patch.object(models, "pick", return_value=[entry]), \
                    mock.patch.object(Path, "read_bytes", side_effect=AssertionError("read before size check")):
                with self.assertRaisesRegex(cal.AssetBlockedError, "size"):
                    cal.load_approved_flame_asset(asset_path=target, signature=Path("s"), allowed_signers=Path("a"))


class ComponentCountTests(unittest.TestCase):
    def test_with_components_keeps_the_leading_basis_vectors_and_checks_bounds(self):
        asset = base._make_synthetic_head_asset()  # 4 shape and 3 expression components
        small = asset.with_components(2, 1)
        np.testing.assert_array_equal(small.shapedirs, asset.shapedirs[:, :, :2])
        np.testing.assert_array_equal(small.exprdirs, asset.exprdirs[:, :, :1])
        self.assertEqual(cal.deform_vertices(small, np.zeros(2), np.zeros(1)).shape, asset.v_template.shape)
        for bad in ((0, 1), (1, 0), (5, 1), (1, 4)):
            with self.assertRaises(cal.CalibrationError, msg=bad):
                asset.with_components(*bad)


class ReviewTwoTests(unittest.TestCase):
    def test_landmark_count_mismatch_and_empty_contour_are_clean_errors(self):
        asset = base._make_synthetic_head_asset()
        intr = cal.CameraIntrinsics(900.0, 900.0, 320.0, 240.0, 640, 480)
        ext = base._look_at_extrinsics(0.0, 0.0, 0.55)
        short = cal.ViewObservation(np.zeros((5, 2)), np.ones(5))
        with self.assertRaisesRegex(cal.CalibrationError, "exactly"):
            cal.fit_multiview(asset, [short], intr, [ext])
        with self.assertRaises(cal.CalibrationError):
            dataclasses.replace(asset, contour_indices=asset.contour_indices[:0])

    def test_linked_asset_file_fails_as_asset_blocked(self):
        import models
        entry = {"id": "chehra-head", "filename": "f.safetensors", "size": 10, "sha256": "0" * 64}
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as raw:
            target = Path(raw) / "f.safetensors"
            target.write_bytes(b"x" * 10)
            import model_security
            with mock.patch.object(models, "load", return_value={}), mock.patch.object(models, "pick", return_value=[entry]), \
                    mock.patch.object(model_security, "regular_stat", side_effect=model_security.VerificationError("link")):
                with self.assertRaises(cal.AssetBlockedError):
                    cal.load_approved_flame_asset(asset_path=target, signature=Path("s"), allowed_signers=Path("a"))


if __name__ == "__main__":
    unittest.main()
