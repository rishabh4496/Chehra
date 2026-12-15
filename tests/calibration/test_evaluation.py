"""The local evaluator must refuse unconsented or unpinned inputs before decoding."""
import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import evaluate_multiview as evaluation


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
