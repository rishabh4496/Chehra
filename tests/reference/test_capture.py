"""Stage 09: capture quality and coverage planning. Known-angle inputs are analytic rotation matrices,
so these tests check the geometry and planner, not detector accuracy on real faces."""

import itertools
import math
import sys
import types
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "workers/python"))
import capture
import reference


def rotation(yaw, pitch):
    """Forward axis (matrix column 3) at the given yaw about +y and pitch toward +y, in degrees."""
    y, p = math.radians(yaw), math.radians(pitch)
    f = np.array([math.cos(p) * math.sin(y), math.sin(p), math.cos(p) * math.cos(y)])
    right = np.cross([0, 1, 0], f); right /= np.linalg.norm(right)
    m = np.eye(4)
    m[:3, :3] = np.column_stack([right, np.cross(f, right), f])
    return m


def pt(x, y):
    return types.SimpleNamespace(x=x, y=y, presence=None)


def textured(size=100):
    return np.random.default_rng(1).integers(0, 256, (size, size, 3), dtype=np.uint8)


def shapes(**scores):
    return [types.SimpleNamespace(category_name=k, score=v) for k, v in scores.items()]


class PoseTests(unittest.TestCase):
    def test_known_angles_round_trip(self):
        for yaw, pitch in itertools.product(range(-80, 81, 10), range(-40, 41, 10)):
            got = capture.pose(rotation(yaw, pitch), np)
            self.assertAlmostEqual(got[0], yaw, delta=0.11, msg=(yaw, pitch))
            self.assertAlmostEqual(got[1], pitch, delta=0.11, msg=(yaw, pitch))

    def test_known_angles_land_in_the_expected_bins(self):
        cases = {-75: "Left profile", -35: "Left three-quarter", 0: "Front", 35: "Right three-quarter", 75: "Right profile"}
        for yaw, label in cases.items():
            self.assertEqual(capture.yaw_bin(capture.pose(rotation(yaw, 0), np)[0]), label)
        for pitch, label in {0: "Level", 14: "Level", 20: "Moderate tilt", -20: "Moderate tilt", 50: "Steep tilt", -50: "Steep tilt"}.items():
            self.assertEqual(capture.pitch_bin(capture.pose(rotation(0, pitch), np)[1]), label, pitch)
        self.assertIsNone(capture.pitch_bin(None))

    def test_bad_matrices_give_no_pose(self):
        for bad in (None, np.zeros((4, 4)), np.full((4, 4), np.nan), np.eye(2)):
            self.assertEqual(capture.pose(bad, np), (None, None))


class QualityTests(unittest.TestCase):
    def face(self, landmarks=None, matrix=None, pixels=None, blend=None):
        landmarks = landmarks or [pt(0.1, 0.1), pt(0.9, 0.9)]
        return reference._face_item(landmarks, matrix, textured() if pixels is None else pixels, np, blend)

    def test_measurements_are_reported(self):
        sharp = self.face(matrix=rotation(20, 10))
        self.assertGreater(sharp["metrics"]["sharpness"], 18)
        self.assertEqual((sharp["yaw"], sharp["pitch"]), (20.0, 10.0))
        flat = self.face(pixels=np.full((100, 100, 3), 128, np.uint8))
        self.assertLess(flat["metrics"]["sharpness"], 1)
        dark = self.face(pixels=np.zeros((100, 100, 3), np.uint8))
        self.assertEqual(dark["metrics"]["dark"], 1.0)

    def test_face_cut_by_the_frame_edge_is_rejected(self):
        for landmarks in ([pt(-0.2, 0.2), pt(0.8, 0.9)], [pt(0.1, 0.1), pt(1.2, 0.9)]):
            self.assertEqual(self.face(landmarks)["reason"], "Face is cut off by the image edge")

    def test_expression_is_a_warning_not_a_rejection(self):
        neutral = self.face(matrix=rotation(0, 0), blend=shapes(jawOpen=0.05, mouthSmileLeft=0.1))
        self.assertEqual((neutral["reason"], neutral["warnings"]), (None, []))
        for name, text in (("jawOpen", "mouth open"), ("mouthSmileLeft", "smiling"), ("eyeBlinkRight", "eyes closed")):
            got = self.face(matrix=rotation(0, 0), blend=shapes(**{name: 0.8}))
            self.assertIsNone(got["reason"])
            self.assertTrue(any(text in w for w in got["warnings"]), (name, got["warnings"]))

    def test_steep_pose_is_flagged_but_not_rejected(self):
        got = self.face(matrix=rotation(85, 0))
        self.assertIsNone(got["reason"])
        self.assertTrue(any("extreme" in w for w in got["warnings"]))

    def test_hand_occlusion_requires_at_least_two_landmarks_inside_face_box(self):
        box = [0.2, 0.2, 0.8, 0.8]
        self.assertFalse(capture.hand_occluded(box, []))
        self.assertFalse(capture.hand_occluded(box, [[pt(0.5, 0.5), pt(0.05, 0.05)]]))
        self.assertFalse(capture.hand_occluded(box, [[pt(float("nan"), 0.5), pt(0.5, 0.5)]]))
        self.assertTrue(capture.hand_occluded(box, [[pt(0.4, 0.4), pt(0.6, 0.6)]]))

    def test_every_rejection_has_an_actionable_reason(self):
        for reason in capture.REASONS:
            self.assertGreater(len(capture.advice(reason)), 20, reason)
        self.assertIn("supported", capture.advice("File content does not match its extension."))
        self.assertIsNone(capture.advice(None))


class PlanTests(unittest.TestCase):
    def views(self, plan):
        return [item["view"] for item in plan["next"]]

    def test_empty_set_asks_for_every_genuine_view_front_first(self):
        plan = capture.plan([])
        self.assertEqual(self.views(plan)[:5], ["Front", "Left three-quarter", "Right three-quarter", "Left profile", "Right profile"])
        self.assertTrue(all(item["status"] == "missing" for item in plan["next"][:5]))
        self.assertEqual(plan["observed_views"], 0)

    def test_mirror_is_inferred_never_observed_and_asked_for_last(self):
        plan = capture.plan([(-75.0, 0.0), (0.0, 0.0)])
        by = {item["view"]: item for item in plan["next"]}
        self.assertNotIn("Front", by)
        self.assertEqual(by["Right profile"]["status"], "inferred")
        self.assertIn("not evidence", by["Right profile"]["note"])
        self.assertEqual(self.views(plan).index("Right profile"), len(self.views(plan)) - 2)  # before the optional tilt view
        self.assertEqual(plan["observed_views"], 2)

    def test_full_level_coverage_leaves_only_the_optional_tilt_view(self):
        samples = [(y, 0.0) for y in (-75, -35, 0, 35, 75)]
        plan = capture.plan(samples)
        self.assertEqual(self.views(plan), ["Front, moderate tilt"])
        self.assertEqual(plan["next"][0]["kind"], "optional")

    def test_unmeasured_pitch_does_not_count_as_observed(self):
        plan = capture.plan([(0.0, None)])
        self.assertEqual(plan["unmeasured"], 1)
        self.assertEqual(plan["observed_views"], 0)
        self.assertIn("Front", self.views(plan))

    def test_enough_samples_are_reported_as_redundant(self):
        plan = capture.plan([(0.0, 0.0)] * 4)
        self.assertEqual(plan["redundant"], ["Front"])


if __name__ == "__main__":
    unittest.main()
