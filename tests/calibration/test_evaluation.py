"""The local evaluator must refuse unconsented or unpinned inputs before decoding."""
import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests/calibration"))
import evaluate_multiview as evaluation
import calibration as cal
from test_calibration import _look_at_extrinsics, _make_synthetic_head_asset


class EvaluationBoundaryTests(unittest.TestCase):
    def test_consent_and_subject_confirmation_are_required(self):
        with tempfile.TemporaryDirectory() as directory:
            config = Path(directory) / "consent.json"
            for values in ({}, {"consent": True, "scope": "local_fitting_evaluation"},
                           {"consent": True, "scope": "other", "same_subject_confirmed": True}):
                config.write_text(json.dumps(values), encoding="utf-8")
                with self.subTest(values=values), self.assertRaisesRegex(ValueError, "consent"):
                    evaluation.run(config, None, None, None, None)

    def test_decodes_verified_snapshot_after_source_is_replaced(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            video, task = root / "video.mp4", root / "face.task"
            authorized = b"authorized fixture"
            video.write_bytes(authorized)
            task.write_bytes(b"pinned fixture")
            pin = {"size": task.stat().st_size, "sha256": evaluation.sha256(task)}
            cfg = {"video": str(video), "video_sha256": evaluation.sha256(video)}
            decoded = []

            def load_head(**kwargs):
                video.write_bytes(b"replacement outside consent scope")

            def decode(snapshot):
                decoded.append(snapshot)
                self.assertNotEqual(snapshot, video)
                self.assertEqual(snapshot.read_bytes(), authorized)
                return np.empty((0, 2, 2, 3), dtype=np.uint8)

            with patch.object(evaluation, "read_consent", return_value=cfg), \
                    patch.object(evaluation.models, "load", return_value={}), \
                    patch.object(evaluation.models, "pick", return_value=[pin]), \
                    patch.object(evaluation.cal, "load_approved_flame_asset", side_effect=load_head), \
                    patch.object(evaluation, "sample_frames", side_effect=decode), \
                    patch.object(evaluation, "collect", return_value=[]):
                with self.assertRaisesRegex(ValueError, "five distinct"):
                    evaluation.prepare(None, None, task, None, None)

            self.assertEqual(len(decoded), 1)
            self.assertFalse(decoded[0].exists())

    def test_tampered_video_and_task_are_refused_before_decode(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            video, task, config = root / "video.mp4", root / "face.task", root / "consent.json"
            video.write_bytes(b"authorized fixture")
            task.write_bytes(b"tampered")
            settings = {"consent": True, "scope": "local_fitting_evaluation",
                        "same_subject_confirmed": True, "video": str(video), "video_sha256": "0" * 64}
            auth = {"authorized_by": "subject", "subject_reference": "fixture", "purpose": "local testing",
                    "date": "2026-12-16", "permitted_operations": [evaluation.FITTING_OPERATION],
                    "video_sha256": settings["video_sha256"]}
            config.write_text(json.dumps(settings), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "recorded subject authorization"):
                evaluation.run(config, None, task, None, None)
            settings["subject_authorization"] = auth
            config.write_text(json.dumps(settings), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "hash mismatch"):
                evaluation.run(config, None, task, None, None)
            settings["video_sha256"] = auth["video_sha256"] = hashlib.sha256(video.read_bytes()).hexdigest()
            config.write_text(json.dumps(settings), encoding="utf-8")
            pin = {"size": task.stat().st_size, "sha256": "0" * 64}
            with patch.object(evaluation.models, "load", return_value={}), \
                    patch.object(evaluation.models, "pick", return_value=[pin]), \
                    patch.object(evaluation, "sample_frames") as decode:
                with self.assertRaisesRegex(ValueError, "signed pin"):
                    evaluation.run(config, None, task, None, None)
                decode.assert_not_called()


def synthetic_sample(asset, intr, yaw, shape, noise=0.0, seed=0):
    ext = _look_at_extrinsics(yaw, 0.0, 0.55)
    verts = cal.deform_vertices(asset, shape, np.zeros(asset.exprdirs.shape[2]))
    uv, _, _ = cal.project_points(verts[asset.landmark_indices], intr, ext)
    uv = uv + np.random.default_rng(seed).normal(0, noise, uv.shape)
    return (seed, yaw, 0.0, None, cal.ViewObservation(uv, np.ones(len(uv))))


class HeldOutProtocolTests(unittest.TestCase):
    def setUp(self):
        self.asset = _make_synthetic_head_asset()
        self.intr = cal.CameraIntrinsics(900.0, 900.0, 320.0, 240.0, 640, 480)
        self.shape = np.array([0.8, -0.5, 0.35, -0.4])

    def test_split_trains_on_a_yaw_range_and_holds_out_the_most_turned(self):
        samples = [(i, yaw, 0, None, None, None) for i, yaw in enumerate((-1, -2, 20, -25, -42, -45, -50))]
        train, held = evaluation.split_views(samples)
        self.assertEqual(sorted(s[1] for s in held), [-50, -45])
        self.assertEqual(sorted(s[1] for s in train), [-25, -2, -1, 20])  # -42 is within 5 degrees of -45
        with self.assertRaisesRegex(ValueError, "span"):
            evaluation.split_views([(i, yaw, 0, None, None, None) for i, yaw in enumerate((-1, -2, -3, -45, -50))])

    def test_normalizer_ignores_yaw_but_tracks_depth(self):
        def scale(yaw, depth):
            ext = _look_at_extrinsics(yaw, 0.0, depth)
            return evaluation.pose_invariant_iod_px(self.asset, self.intr, ext, self.shape, np.zeros(3))
        def image_iod(yaw):  # what the old normalizer measured
            ext = _look_at_extrinsics(yaw, 0.0, 0.55)
            verts = cal.deform_vertices(self.asset, self.shape, np.zeros(3))
            uv, _, _ = cal.project_points(verts[self.asset.landmark_indices[list(self.asset.iod_pair)]], self.intr, ext)
            return float(np.linalg.norm(uv[0] - uv[1]))
        self.assertLess(image_iod(50.0), 0.8 * image_iod(0.0))
        self.assertAlmostEqual(scale(50.0, 0.55), scale(0.0, 0.55), delta=1e-9)
        self.assertAlmostEqual(scale(0.0, 1.1), scale(0.0, 0.55) / 2, delta=1e-9)

    def test_fitted_and_template_share_one_normalizer(self):
        sample = synthetic_sample(self.asset, self.intr, -40.0, self.shape, noise=0.2)
        result = evaluation.compare_to_template(self.asset, self.intr, sample, self.shape)
        self.assertEqual(result["scored_landmarks"], len(self.asset.landmark_indices))
        self.assertLess(result["held_out_nme"], 0.01)
        self.assertGreater(result["template_baseline_nme"], result["held_out_nme"])
        self.assertAlmostEqual(result["held_out_nme"] / result["template_baseline_nme"],
                               result["held_out_mean_px"] / result["template_baseline_mean_px"], places=12)
        same = evaluation.compare_to_template(self.asset, self.intr, sample, np.zeros(4))
        self.assertEqual(same["held_out_nme"], same["template_baseline_nme"])

    def test_initial_pose_comes_from_the_given_landmarks_only(self):
        for yaw in (0.0, -40.0, 60.0):
            truth = _look_at_extrinsics(yaw, 0.0, 0.55)
            sample = synthetic_sample(self.asset, self.intr, yaw, np.zeros(4))
            half = np.arange(0, len(self.asset.landmark_indices), 2)
            guess = evaluation.initial_camera(self.asset, sample, self.intr, use=half)
            delta = guess.rotation_matrix() @ truth.rotation_matrix().T
            angle = np.degrees(np.arccos(np.clip((np.trace(delta) - 1) / 2, -1, 1)))
            with self.subTest(yaw=yaw):
                self.assertLess(angle, 8.0)  # weak perspective at 0.55 m on a shallow front-only landmark set; the fit refines it
                self.assertAlmostEqual(guess.tvec[2], 0.55, delta=0.03)
                self.assertGreater(np.linalg.det(guess.rotation_matrix()), 0)
            poisoned = synthetic_sample(self.asset, self.intr, yaw, np.zeros(4))
            poisoned[4].landmarks_px[1::2] += 500.0  # moving the unused landmarks must not move the guess
            again = evaluation.initial_camera(self.asset, poisoned, self.intr, use=half)
            self.assertTrue(np.allclose(again.rvec, guess.rvec) and np.allclose(again.tvec, guess.tvec))

    def test_scored_landmarks_never_reach_the_fit_or_its_initialization(self):
        sample = synthetic_sample(self.asset, self.intr, -40.0, self.shape)
        usable = np.flatnonzero(sample[4].landmark_weights > 0)
        weights, inits = [], []
        real_fit, real_init = evaluation.cal.fit_multiview, evaluation.initial_camera
        def fit(asset, views, *args, **kwargs):
            weights.append(views[0].landmark_weights.copy())
            return real_fit(asset, views, *args, **kwargs)
        def init(asset, smp, intr, use=None):
            inits.append(use)
            return real_init(asset, smp, intr, use=use)
        with patch.object(evaluation.cal, "fit_multiview", side_effect=fit), \
                patch.object(evaluation, "initial_camera", side_effect=init):
            evaluation.held_out_error(self.asset, self.intr, sample, self.shape)
        folds = (usable[0::2], usable[1::2])
        self.assertEqual(len(weights), 2)
        for w, use, fold in zip(weights, inits, folds):
            self.assertTrue(np.all(w[fold] == 0))
            self.assertIsNotNone(use)
            self.assertFalse(np.intersect1d(use, fold).size)
        self.assertEqual(sorted(np.concatenate(folds)), sorted(usable))
