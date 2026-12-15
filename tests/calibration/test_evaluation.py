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

    def test_tampered_video_and_task_are_refused_before_decode(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            video, task, config = root / "video.mp4", root / "face.task", root / "consent.json"
            video.write_bytes(b"authorized fixture")
            task.write_bytes(b"tampered")
            settings = {"consent": True, "scope": "local_fitting_evaluation",
                        "same_subject_confirmed": True, "video": str(video), "video_sha256": "wrong"}
            config.write_text(json.dumps(settings), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "hash mismatch"):
                evaluation.run(config, None, task, None, None)
            settings["video_sha256"] = hashlib.sha256(video.read_bytes()).hexdigest()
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
    # initial_camera converts a MediaPipe-style rotation with diag(1, -1, -1); invert that here.
    return (seed, yaw, 0.0, None, cal.ViewObservation(uv, np.ones(len(uv))),
            np.diag([1.0, -1.0, -1.0]) @ ext.rotation_matrix())


class HeldOutProtocolTests(unittest.TestCase):
    def setUp(self):
        self.asset = _make_synthetic_head_asset()
        self.intr = cal.CameraIntrinsics(900.0, 900.0, 320.0, 240.0, 640, 480)
        self.shape = np.array([0.8, -0.5, 0.35, -0.4])

    def test_split_trains_on_a_yaw_range_and_holds_out_the_most_turned(self):
        samples = [(i, yaw, 0, None, None, None) for i, yaw in enumerate((-1, -2, 20, -25, -45, -50))]
        train, held = evaluation.split_views(samples)
        self.assertEqual(sorted(s[1] for s in held), [-50, -45])
        self.assertEqual(sorted(s[1] for s in train), [-25, -2, -1, 20])
        with self.assertRaisesRegex(ValueError, "span"):
            evaluation.split_views([(i, yaw, 0, None, None, None) for i, yaw in enumerate((-1, -2, -3, -45, -50))])

    def test_normalizer_does_not_shrink_with_yaw(self):
        scales = []
        for yaw in (0.0, 50.0):
            ext = _look_at_extrinsics(yaw, 0.0, 0.55)
            scales.append(evaluation.pose_invariant_iod_px(self.asset, self.intr, ext, self.shape, np.zeros(3)))
        self.assertAlmostEqual(scales[0], scales[1], delta=0.02 * scales[0])

    def test_held_out_error_scores_unseen_landmarks_and_beats_a_wrong_shape(self):
        sample = synthetic_sample(self.asset, self.intr, -40.0, self.shape, noise=0.2)
        right = evaluation.held_out_error(self.asset, self.intr, sample, self.shape)
        wrong = evaluation.held_out_error(self.asset, self.intr, sample, np.zeros(4))
        self.assertEqual(right["scored"], len(self.asset.landmark_indices))
        self.assertLess(right["nme"], 0.01)
        self.assertGreater(wrong["nme"], right["nme"])
