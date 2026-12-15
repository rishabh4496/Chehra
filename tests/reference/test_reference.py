"""Synthetic inputs test the local workflow only. No identity inference is mocked as real."""

import hashlib
import shutil
import struct
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "workers/python"))
import project
import reference


def sample(pixel=(100, 120, 150)):
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    return (project.PNG_SIGNATURE + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(bytes((0, *pixel)))) + chunk(b"IEND", b""))


class ReferencesTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.service = project.Service(self.root / "preferences")
        self.service.op_project_create(str(self.root), "refs")
        self.addCleanup(self.service.shutdown)
        self.source = self.root / "captures"
        self.source.mkdir()
        self.image = self.source / "one.png"
        self.image.write_bytes(sample())

    def ingest(self, source=None, confirmed=True):
        return self.service.op_reference_ingest(
            str(source or self.image), "Subject A", "local_reference_analysis", confirmed)

    def test_denied_consent_has_no_ingestion(self):
        with self.assertRaisesRegex(project.ProjectError, "Confirm authorization"):
            self.ingest(confirmed=False)
        self.assertEqual(self.service.project.status()["media_count"], 0)
        self.assertIsNone(self.service.op_reference_status()["consent"])

    def test_folder_duplicate_and_original_hash_preservation(self):
        second = self.source / "two.png"
        shutil.copyfile(self.image, second)
        sha = hashlib.sha256(self.image.read_bytes()).hexdigest()
        report = self.ingest(self.source)["reference"]
        self.assertEqual(report["consent"]["original_hashes"], [sha])
        self.assertEqual([row["state"] for row in report["items"]], ["ready", "rejected"])
        self.assertEqual(report["duplicates"], 1)
        self.assertIn("new angle", report["items"][1]["advice"])
        self.assertEqual(report["plan"]["observed_views"], 0)
        self.assertEqual(hashlib.sha256(self.image.read_bytes()).hexdigest(), sha)
        self.assertEqual(self.service.project.verified_asset(sha).read_bytes(), self.image.read_bytes())

    def test_review_uses_only_explicitly_accepted_yaw(self):
        self.ingest()
        data = reference._load(self.service.project)
        # A synthetic observation verifies the state transition, never the detector.
        data["items"][0].update(state="review", frames=[{"faces": [
            {"yaw": 0, "reason": "Face appears blurred"},
            {"yaw": 60, "reason": None},
        ]}])
        reference._save(self.service.project, data)
        with self.assertRaisesRegex(project.ProjectError, "blurred"):
            self.service.op_reference_review(0, face=0, same_subject=True)
        good = self.service.op_reference_review(0, face=1, same_subject=True)["reference"]
        self.assertEqual(good["coverage"]["Right profile"], 1)
        self.assertEqual(good["coverage"]["Front"], 0)

    def test_save_as_does_not_copy_consent(self):
        self.ingest()
        self.service.op_project_save_as(str(self.root), "copy")
        self.assertIsNone(self.service.op_reference_status()["consent"])

    def test_clearing_consent_leaves_original_media(self):
        self.ingest()
        self.service.op_reference_clear(True)
        self.assertIsNone(self.service.op_reference_status()["consent"])
        self.assertEqual(self.service.project.status()["media_count"], 1)

    def test_clear_removes_only_new_reference_media(self):
        existing = self.root / "existing.png"
        existing.write_bytes(sample())
        old = self.service.project.import_media(str(existing))["sha256"]
        fresh = self.source / "distinct.png"
        original = sample((20, 30, 40))
        fresh.write_bytes(original)
        self.ingest(self.source)
        self.assertEqual(self.service.project.status()["media_count"], 2)
        added = self.service.project.verified_asset(hashlib.sha256(original).hexdigest())
        self.service.op_reference_clear(True, remove_imports=True)
        self.assertEqual(self.service.project.referenced(), {old})
        self.assertEqual(fresh.read_bytes(), original)
        self.service.op_project_save()
        self.service.op_project_close()
        self.assertFalse(added.exists())
        self.assertTrue(fresh.is_file())
