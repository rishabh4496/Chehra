"""Synthetic checks of the detector-side logic. They never claim real-face accuracy:
yaw sign, thresholds and the analyze flow still need authorized fixtures (see docs/stages/08/review.md)."""

import hashlib
import io
import math
import sys
import tempfile
import types
import unittest
import zipfile
from contextlib import contextmanager
from pathlib import Path
from unittest import mock

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "workers/python"))
import project
import reference


def pt(x, y, presence=None):
    return types.SimpleNamespace(x=x, y=y, presence=presence)


def yaw_matrix(degrees):
    t = math.radians(degrees)
    m = np.eye(4)
    m[0, 0], m[0, 2], m[2, 0], m[2, 2] = math.cos(t), math.sin(t), -math.sin(t), math.cos(t)
    return m


def textured(size=100):
    return np.random.default_rng(1).integers(0, 256, (size, size, 3), dtype=np.uint8)


FULL = [pt(0.1, 0.1, 0.9), pt(0.9, 0.9, 0.7)]


class FaceItemTests(unittest.TestCase):
    def face(self, landmarks=FULL, matrix=None, pixels=None):
        return reference._face_item(landmarks, matrix, textured() if pixels is None else pixels, np)

    def test_yaw_sign_and_magnitude(self):
        for degrees in (-70, -30, 0, 30, 70):
            self.assertAlmostEqual(self.face(matrix=yaw_matrix(degrees))["yaw"], degrees, places=1)

    def test_missing_or_degenerate_matrix_reports_unavailable_pose(self):
        self.assertEqual(self.face(matrix=None)["reason"], "Pose unavailable")
        for bad in (np.zeros((4, 4)), np.full((4, 4), np.nan)):
            result = self.face(matrix=bad)
            self.assertIsNone(result["yaw"])
            self.assertEqual(result["reason"], "Pose unavailable")

    def test_sharp_face_has_no_rejection_reason(self):
        self.assertIsNone(self.face(matrix=yaw_matrix(0))["reason"])

    def test_quality_rejections(self):
        flat = np.full((100, 100, 3), 128, np.uint8)
        self.assertEqual(self.face(pixels=flat)["reason"], "Face appears blurred")
        for value in (0, 255):
            self.assertEqual(self.face(pixels=np.full((100, 100, 3), value, np.uint8))["reason"],
                             "Face is underexposed or overexposed")
        self.assertEqual(self.face([pt(0.1, 0.1), pt(0.2, 0.2)])["reason"], "Face crop too small")

    def test_non_finite_landmarks_are_ignored(self):
        self.assertEqual(self.face([pt(float("nan"), 0.5)])["reason"], "No finite landmarks")
        self.assertEqual(self.face([pt(float("inf"), 0.5), *FULL])["box"], [0.1, 0.1, 0.9, 0.9])

    def test_box_is_clamped_to_the_image(self):
        box = self.face([pt(-0.5, -0.5), pt(1.5, 1.5)])["box"]
        self.assertEqual(box, [0.0, 0.0, 1.0, 1.0])

    def test_landmark_confidence_is_a_mean_or_unavailable(self):
        self.assertEqual(self.face()["landmark_confidence"], 0.8)
        self.assertIsNone(self.face([pt(0.1, 0.1), pt(0.9, 0.9)])["landmark_confidence"])

    def test_angle_bins(self):
        cases = {-90: "Left profile", -50: "Left profile", -49.9: "Left three-quarter", -15.1: "Left three-quarter", -15: "Front",
                 0: "Front", 15: "Front", 15.1: "Right three-quarter",
                 49.9: "Right three-quarter", 50: "Right profile"}
        for yaw, label in cases.items():
            self.assertEqual(reference.angle(yaw), label, yaw)
        self.assertIsNone(reference.angle(None))


class NearDuplicateTests(unittest.TestCase):
    def test_dhash_flags_noise_but_not_a_different_picture(self):
        base = Image.fromarray(textured(96))
        noisy = np.asarray(base).astype(np.int16)
        noisy[::7, ::7] += 3  # sparse sensor-like noise
        close = Image.fromarray(np.clip(noisy, 0, 255).astype(np.uint8))
        other = Image.fromarray(np.random.default_rng(2).integers(0, 256, (96, 96, 3), dtype=np.uint8))
        h = lambda image: reference._dhash(image, np)
        self.assertLessEqual((h(base) ^ h(close)).bit_count(), reference.NEAR_DUPLICATE_BITS)
        self.assertGreater((h(base) ^ h(other)).bit_count(), reference.NEAR_DUPLICATE_BITS)


class DetectionScoreTests(unittest.TestCase):
    def test_bundle_requires_one_bounded_detector(self):
        bundle = io.BytesIO()
        with zipfile.ZipFile(bundle, "w") as archive:
            archive.writestr("face_detector.tflite", b"detector")
        self.assertEqual(reference._detector_bytes(bundle.getvalue()), b"detector")
        for invalid in (b"not a zip", b"PK"):
            with self.assertRaises(project.ProjectError):
                reference._detector_bytes(invalid)

    def test_scores_match_overlapping_boxes_once(self):
        box = types.SimpleNamespace(origin_x=0, origin_y=0, width=50, height=50)
        detection = types.SimpleNamespace(bounding_box=box, categories=[types.SimpleNamespace(score=0.93)])
        faces = [{"box": [0, 0, 0.5, 0.5]}, {"box": [0.6, 0.6, 1, 1]}, {"box": None}]
        self.assertEqual(reference._detection_scores(faces, [detection], 100, 100), [0.93, None, None])
        self.assertEqual(reference._detection_scores([faces[0], faces[0]], [detection], 100, 100).count(0.93), 1)


class FakeMediaPipe:
    """Stands in for mediapipe so the analyze flow runs without the real runtime."""

    def __init__(self, faces, hands=()):
        self.faces = faces
        self.hands = hands
        mp = types.ModuleType("mediapipe")
        outer = self

        class Engine:
            def detect(self, _image):
                return types.SimpleNamespace(
                    face_landmarks=[FULL for _ in range(outer.faces)],
                    facial_transformation_matrixes=[yaw_matrix(20)] * outer.faces,
                    face_blendshapes=[[types.SimpleNamespace(category_name="jawOpen", score=0.9)]] * outer.faces)

            def __enter__(self):
                return self

            def __exit__(self, *_):
                return False

        class Detector(Engine):
            def detect(self, _image):
                return types.SimpleNamespace(detections=[])

        class HandEngine(Engine):
            def __init__(self, hands):
                self.hands = hands

            def detect(self, _image):
                return types.SimpleNamespace(hand_landmarks=self.hands)

        vision = types.SimpleNamespace(
            FaceLandmarkerOptions=lambda **kw: kw,
            FaceLandmarker=types.SimpleNamespace(create_from_options=lambda _o: Engine()),
            FaceDetectorOptions=lambda **kw: kw,
            FaceDetector=types.SimpleNamespace(create_from_options=lambda _o: Detector()),
            HandLandmarkerOptions=lambda **kw: kw,
            HandLandmarker=types.SimpleNamespace(
                create_from_options=lambda _o: HandEngine(outer.hands)))
        mp.tasks = types.SimpleNamespace(BaseOptions=lambda **kw: kw, vision=vision)
        mp.Image = lambda **kw: kw
        mp.ImageFormat = types.SimpleNamespace(SRGB=1)
        self.module = mp


@contextmanager
def fake_runtime(faces):
    with mock.patch.dict(sys.modules, {"mediapipe": FakeMediaPipe(faces).module}), \
            mock.patch.object(reference, "_model_bytes", return_value=b"model"), \
            mock.patch.object(reference, "_detector_bytes", return_value=b"detector"):
        yield


class AnalyzeFlowTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.service = project.Service(self.root / "prefs")
        self.service.op_project_create(str(self.root), "det")
        self.addCleanup(self.service.shutdown)
        self.image = self.root / "face.png"
        Image.fromarray(textured(96)).save(self.image)
        self.sha = hashlib.sha256(self.image.read_bytes()).hexdigest()
        self.service.op_reference_ingest(str(self.image), "Subject A", "local_reference_analysis", True)

    def test_detected_face_goes_to_review_and_coverage_needs_confirmation(self):
        with fake_runtime(faces=1):
            report = self.service.op_reference_analyze(0)["reference"]
        self.assertEqual(report["items"][0]["state"], "review")
        self.assertEqual(sum(report["coverage"].values()), 0)
        detail = self.service.op_reference_detail(0, 0)
        self.assertEqual(detail["faces"][0]["yaw"], 20.0)
        self.assertTrue(detail["preview"].startswith("data:image/jpeg;base64,"))
        self.assertEqual(detail["faces"][0]["pitch"], 0.0)
        self.assertIn("Expression is not neutral: mouth open", detail["faces"][0]["warnings"])
        self.assertEqual(len(report["plan"]["next"]), 6)  # nothing confirmed yet: five required views plus the tilt view
        confirmed = self.service.op_reference_review(0, face=0, same_subject=True)["reference"]
        self.assertEqual(confirmed["coverage"]["Right three-quarter"], 1)
        plan = confirmed["plan"]
        self.assertEqual(plan["observed_views"], 1)  # yaw 20 at level pitch: Right three-quarter
        status = {item["view"]: item["status"] for item in plan["next"]}
        self.assertNotIn("Right three-quarter", status)
        self.assertEqual(status["Left three-quarter"], "inferred")

    def test_no_face_is_rejected_visibly(self):
        with fake_runtime(faces=0):
            item = self.service.op_reference_analyze(0)["reference"]["items"][0]
        self.assertEqual((item["state"], item["reason"]), ("rejected", "No distinct sample contains a face"))
        self.assertIn("retake", item["advice"])

    def test_original_hash_unchanged_and_reanalysis_refused(self):
        with fake_runtime(faces=2):
            self.service.op_reference_analyze(0)
            with self.assertRaises(project.ProjectError) as caught:
                self.service.op_reference_analyze(0)
        self.assertEqual(caught.exception.code, "already_processed")
        self.assertEqual(hashlib.sha256(self.image.read_bytes()).hexdigest(), self.sha)
        self.assertEqual(self.service.project.verified_asset(self.sha).read_bytes(), self.image.read_bytes())

    def test_unverified_model_blocks_analysis(self):
        with mock.patch.dict(sys.modules, {"mediapipe": FakeMediaPipe(1).module}):
            with self.assertRaises(project.ProjectError) as caught:
                self.service.op_reference_analyze(0)
        self.assertEqual(caught.exception.code, "model_unverified")

    def test_hand_occlusion_rejects_face_when_hand_model_present(self):
        mp_mod = FakeMediaPipe(1, hands=[[pt(0.4, 0.4), pt(0.6, 0.6)]]).module
        with mock.patch.dict(sys.modules, {"mediapipe": mp_mod}), \
                mock.patch.object(reference, "_model_bytes", return_value=b"model"), \
                mock.patch.object(reference, "_detector_bytes", return_value=b"detector"), \
                mock.patch.object(reference, "_hand_model_bytes", return_value=b"hand"):
            report = self.service.op_reference_analyze(0)["reference"]
        self.assertTrue(report["items"][0]["hand_occlusion_checked"])
        detail = self.service.op_reference_detail(0, 0)
        self.assertEqual(detail["faces"][0]["reason"], "Face is partially occluded by a hand")
        self.assertIn("Move hands", detail["faces"][0]["advice"])
        with self.assertRaises(project.ProjectError) as caught:
            self.service.op_reference_review(0, face=0, same_subject=True)
        self.assertEqual(caught.exception.code, "quality_rejected")


if __name__ == "__main__":
    unittest.main()
