"""Driving-video head tracking: MediaPipe pose/blendshape conversion and no-face fallback (no invented motion)."""

from __future__ import annotations

import math
import sys
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "workers/python"))
sys.path.insert(0, str(ROOT / "tests/calibration"))

import calibration as cal
import performance as perf
from test_calibration import _make_synthetic_head_asset


def _face_matrix(yaw_deg: float, t_cm=(0.0, 0.0, -60.0)) -> np.ndarray:
    """MediaPipe-style canonical-face -> OpenGL-camera matrix, head turned about +y."""
    a = math.radians(yaw_deg)
    m = np.eye(4)
    m[:3, :3] = [[math.cos(a), 0.0, math.sin(a)], [0.0, 1.0, 0.0], [-math.sin(a), 0.0, math.cos(a)]]
    m[:3, 3] = t_cm
    return m


LANDMARKS = np.array([[0.4, 0.3], [0.6, 0.3], [0.5, 0.6]])


class HeadObservationTests(unittest.TestCase):
    def test_pose_and_expression_follow_the_measurement(self):
        intr = perf.mediapipe_intrinsics(640, 360)
        blend = {"jawOpen": 0.7, "eyeBlinkLeft": 0.9, "eyeBlinkRight": 1.4, "mouthSmileLeft": 0.5}
        front = perf.head_observation_from_mediapipe(_face_matrix(0.0), blend, LANDMARKS)
        turned = perf.head_observation_from_mediapipe(_face_matrix(30.0), blend, LANDMARKS)
        self.assertAlmostEqual(front.yaw_deg, 0.0, places=6)
        self.assertAlmostEqual(turned.yaw_deg, 30.0, places=6)
        self.assertAlmostEqual(turned.pitch_deg, 0.0, places=6)
        self.assertEqual((turned.jaw_open, turned.blink_left, turned.blink_right), (0.7, 0.9, 1.0))  # clamped to [0, 1]
        np.testing.assert_allclose(front.bbox_xywh, (0.4, 0.3, 0.2, 0.3))

        pts = np.array([[0.0, 0.0, 0.0], [0.05, 0.0, 0.0], [0.0, 0.05, 0.0], [0.0, 0.0, 0.1]])  # origin, +x, +y, nose
        uv0, z0, ok0 = cal.project_points(pts, intr, front.extrinsics)
        uv1, _, ok1 = cal.project_points(pts, intr, turned.extrinsics)
        self.assertTrue(ok0.all() and ok1.all())
        np.testing.assert_allclose(uv0[0], (320.0, 180.0), atol=1e-6)  # head on the optical axis
        self.assertAlmostEqual(float(z0[0]), 0.60, places=6)  # 60 cm -> 0.60 m
        self.assertGreater(uv0[1, 0], 320.0)  # rig +x is image-right
        self.assertLess(uv0[2, 1], 180.0)  # rig +y is image-up
        self.assertGreater(uv1[3, 0], uv0[3, 0] + 5.0)  # turning toward image-right swings the nose right

    def test_translation_moves_the_projected_head(self):
        intr = perf.mediapipe_intrinsics(640, 360)
        obs = perf.head_observation_from_mediapipe(_face_matrix(0.0, (10.0, 5.0, -60.0)), {}, LANDMARKS)
        uv, _, _ = cal.project_points(np.zeros((1, 3)), intr, obs.extrinsics)
        self.assertGreater(uv[0, 0], 320.0)
        self.assertLess(uv[0, 1], 180.0)
        self.assertEqual((obs.jaw_open, obs.blink_left), (0.0, 0.0))

    def test_rejects_impossible_poses(self):
        with self.assertRaises(perf.PerformanceError):
            perf.head_observation_from_mediapipe(_face_matrix(0.0, (0.0, 0.0, 60.0)), {}, LANDMARKS)  # behind camera
        mirrored = _face_matrix(0.0)
        mirrored[0, 0] = -1.0
        with self.assertRaises(perf.PerformanceError):
            perf.head_observation_from_mediapipe(mirrored, {}, LANDMARKS)
        bad = _face_matrix(0.0)
        bad[0, 3] = float("nan")
        with self.assertRaises(cal.CalibrationError):
            perf.head_observation_from_mediapipe(bad, {}, LANDMARKS)


class TrackedFrameTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.asset = _make_synthetic_head_asset()
        cls.shape = np.zeros(cls.asset.shapedirs.shape[2])

    def test_no_face_is_an_unlocked_fallback_without_motion(self):
        f = perf.tracked_frame_from_observation(self.asset, self.shape, 7, 0.29, None, 0.0, None)
        self.assertFalse(f.locked)
        self.assertTrue(f.low_confidence)
        self.assertEqual(f.confidence, 0.0)
        self.assertEqual(f.reason, "No face detected in frame")
        self.assertFalse(f.expression.any())
        self.assertEqual(f.oral.jaw_open, 0.0)

    def test_measured_face_drives_expression_and_flags_low_confidence(self):
        obs = perf.head_observation_from_mediapipe(_face_matrix(10.0), {"jawOpen": 0.6, "eyeBlinkLeft": 0.2, "eyeBlinkRight": 0.4}, LANDMARKS)
        f = perf.tracked_frame_from_observation(self.asset, self.shape, 3, 0.1, obs, 0.9, None)
        self.assertTrue(f.locked and not f.low_confidence)
        self.assertIsNone(f.reason)
        self.assertIs(f.extrinsics, obs.extrinsics)
        self.assertAlmostEqual(f.oral.jaw_open, 0.6)
        self.assertAlmostEqual(f.eye.blink_left, 0.2)
        weak = perf.tracked_frame_from_observation(self.asset, self.shape, 4, 0.2, obs, 0.3, None)
        self.assertTrue(weak.locked and weak.low_confidence)
        self.assertIn("below", weak.reason)


class TrackerModelTests(unittest.TestCase):
    """Runs the real approved Face Landmarker when it is installed locally."""

    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(ROOT))
        import studio_ops
        import project as p
        try:
            cls.tracker = studio_ops._open_tracker()
        except p.ProjectError as exc:
            raise unittest.SkipTest(f"Face Landmarker unavailable: {exc.message}")

    @classmethod
    def tearDownClass(cls):
        cls.tracker.close()

    def test_frames_without_a_face_yield_no_observation(self):
        rng = np.random.default_rng(3)
        for i in range(6):
            frame = np.full((240, 320, 3), 40 + 20 * i, dtype=np.uint8)
            frame[::7] = rng.integers(0, 255, (len(frame[::7]), 320, 3), dtype=np.uint8)  # texture, still no face
            obs, conf, reason = self.tracker.observe(frame, i / 24.0)
            self.assertIsNone(obs)
            self.assertEqual(conf, 0.0)
            self.assertEqual(reason, "No face detected in frame")


if __name__ == "__main__":
    unittest.main()
