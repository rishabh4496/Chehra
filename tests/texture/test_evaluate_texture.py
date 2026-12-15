"""Stage 12 evaluator tests on the synthetic head: held-out frames never reach the texture, and scoring works."""

import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from functools import partial
from pathlib import Path
from unittest import mock

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import evaluate_texture as evaluation
from test_texture import E0, INTR, SHAPE, _look_at_extrinsics, _make_synthetic_head_asset, cal, photograph, truth_texture, tx


class TextureEvaluationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.asset = _make_synthetic_head_asset()
        truth = truth_texture(cls.asset)
        yaws = (-40.0, -15.0, 0.0, 15.0, 40.0, -55.0)  # the last frame is held out
        cls.frames = np.stack([photograph(cls.asset, truth, y).image_rgb for y in yaws])
        cls.samples = []
        for i, yaw in enumerate(yaws):
            ext = _look_at_extrinsics(yaw, 0.0, 0.55)
            uv, _, _ = cal.project_points(cal.deform_vertices(cls.asset, SHAPE, E0)[cls.asset.landmark_indices], INTR, ext)
            cls.samples.append((i, yaw, 0.0, None, cal.ViewObservation(uv, np.ones(len(uv)))))
        cls.train, cls.held = cls.samples[:5], cls.samples[5]
        cls.fit = cal.fit_multiview(cls.asset, [s[4] for s in cls.train], INTR,
                                    [_look_at_extrinsics(s[1], 0.0, 0.55) for s in cls.train], optimize_intrinsics=False)

    def fuse(self, frames):
        return tx.fuse_texture(self.asset, self.fit.shape, evaluation.fusion_views(INTR, self.fit, frames, self.train),
                               atlas_size=256)

    def test_held_out_frames_never_reach_the_texture(self):
        poisoned = self.frames.copy()
        poisoned[self.held[0]] = 255
        np.testing.assert_array_equal(self.fuse(self.frames).color, self.fuse(poisoned).color)

    def test_held_out_scoring_beats_a_flat_color_baseline(self):
        texture = self.fuse(self.frames)
        result, images, _ = evaluation.held_out_view(self.asset, INTR, self.fit.shape, texture, self.held,
                                                     self.frames[self.held[0]])
        self.assertGreater(result["fused"]["psnr_db"], 28.0)
        self.assertGreater(result["fused"]["psnr_db"], result["flat_color_baseline"]["psnr_db"] + 5.0)
        self.assertEqual(images.shape, (INTR.height, 3 * INTR.width, 3))
        flat = evaluation.flat_like(texture)
        self.assertEqual(len(np.unique(flat.color.reshape(-1, 3), axis=0)), 1)

    def test_run_saves_held_out_orbit_and_reloaded_identity(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            head = root / "fixture.safetensors"
            head.write_bytes(b"synthetic head fixture")
            sha = hashlib.sha256(head.read_bytes()).hexdigest()
            auth = {"authorized_by": "subject", "subject_reference": "synthetic fixture", "date": "2026-12-16",
                    "permitted_operations": [evaluation.REQUIRED_OPERATION]}
            prepared = ({"subject_authorization": auth}, {"sha256": "0" * 64}, self.asset,
                        self.frames, self.samples, self.train, [self.held], INTR)
            components = (len(SHAPE), len(E0))
            with mock.patch.object(evaluation.ev, "prepare", return_value=prepared) as prepare, \
                    mock.patch.object(evaluation, "COMPONENTS", components), \
                    mock.patch.object(tx, "fuse_texture", side_effect=partial(tx.fuse_texture, atlas_size=256)):
                result = evaluation.run(root / "config.json", head, None, None, None, root / "out")
            prepare.assert_called_once_with(root / "config.json", head, None, None, None,
                                            required_operation=evaluation.REQUIRED_OPERATION)
            self.assertEqual(result["head_sha256"], sha)
            self.assertTrue(result["identity"]["reload_render_identical"])
            self.assertEqual(result["held_out_sample_indices"], [self.held[0]])
            for name in ("held_out_0.png", "preview_360.png", "preview_360_confidence.png"):
                self.assertEqual(hashlib.sha256((root / "out" / name).read_bytes()).hexdigest(),
                                 result["private_output_sha256"][name])
            self.assertTrue((root / "out" / "identity" / "identity.npz").is_file())

    def test_orbit_covers_the_whole_head(self):
        texture = self.fuse(self.frames)
        preview, overlay = evaluation.orbit(self.asset, self.fit.shape, texture, INTR)
        self.assertEqual(preview.shape, (3 * INTR.height, 4 * INTR.width, 3))
        tiles = [preview[r * 480:(r + 1) * 480, c * 640:(c + 1) * 640] for r in range(3) for c in range(4)]
        self.assertTrue(all(t.any() for t in tiles))  # every angle draws the head, including the back
        self.assertFalse(np.array_equal(preview, overlay))


class ConsentAndPrivacyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.dir = Path(self.tmp.name)
        self.config = self.dir / "consent.json"
        self.auth = {"authorized_by": "subject", "subject_reference": "S-01", "purpose": "local reconstruction test",
                     "date": "2026-12-16", "permitted_operations": ["persistent_texture_identity"],
                     "video_sha256": "a" * 64}

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, **changes):
        auth = dict(self.auth, **changes)
        cfg = {"consent": True, "scope": "local_fitting_evaluation", "same_subject_confirmed": True,
               "video": str(self.dir / "v.mp4"), "subject_authorization": auth,
               "video_sha256": None if auth["video_sha256"] is None else "a" * 64}  # None on both sides must fail
        self.config.write_text(json.dumps(cfg), encoding="utf-8")

    def test_a_complete_subject_authorization_is_accepted(self):
        self.write()
        record = evaluation.ev.read_consent(self.config, evaluation.REQUIRED_OPERATION)
        self.assertEqual(record["subject_authorization"]["subject_reference"], "S-01")

    def test_missing_or_partial_authorizations_are_refused_before_any_decode(self):
        cases = {"owner only": {"authorized_by": "owner"}, "no operation": {"permitted_operations": ["fitting"]},
                 "other video": {"video_sha256": "b" * 64}, "no subject": {"subject_reference": " "},
                 "no video hash": {"video_sha256": None}, "bad date": {"date": "16/12/2026"},
                 "impossible date": {"date": "2026-02-30"}, "revoked": {"revoked": True}}
        for name, change in cases.items():
            self.write(**change)
            with self.subTest(name), mock.patch.object(evaluation.ev, "snapshot_video") as snapshot:
                with self.assertRaises(ValueError):
                    evaluation.run(self.config, None, None, None, None, self.dir / "out")
            snapshot.assert_not_called()
        self.write()
        config = json.loads(self.config.read_text(encoding="utf-8"))
        del config["subject_authorization"]
        self.config.write_text(json.dumps(config), encoding="utf-8")
        with mock.patch.object(evaluation.ev, "snapshot_video") as snapshot:
            with self.assertRaisesRegex(ValueError, "recorded"):
                evaluation.run(self.config, None, None, None, None, self.dir / "out")
        snapshot.assert_not_called()

    def test_private_outputs_stay_out_of_the_repository(self):
        root = evaluation.ROOT
        for bad in (root / "docs" / "out", root / "out"):
            with self.subTest(path=bad), self.assertRaisesRegex(ValueError, "outside the repository"):
                evaluation.private_output(bad)
        self.write()
        with mock.patch.object(evaluation.ev, "prepare") as prepare, \
                self.assertRaisesRegex(ValueError, "outside the repository"):
            evaluation.run(self.config, None, None, None, None, root / "docs" / "out")
        prepare.assert_not_called()
        evaluation.private_output(root / ".cache" / "new-texture-evaluation")
        evaluation.private_output(self.dir / "out")
        existing = self.dir / "existing"
        existing.mkdir()
        sentinel = existing / "preview_360.png"
        sentinel.write_bytes(b"preexisting output")
        with mock.patch.object(evaluation.ev, "prepare") as prepare:
            with self.assertRaisesRegex(ValueError, "already exists"):
                evaluation.run(self.config, None, None, None, None, existing)
        prepare.assert_not_called()
        self.assertEqual(sentinel.read_bytes(), b"preexisting output")
        for path in ("docs/identity/identity.npz", "docs/identity/identity.json", "docs/identity.npz.tmp"):
            with self.subTest(path=path):
                result = subprocess.run(["git", "check-ignore", "-q", path], cwd=root)
                self.assertEqual(result.returncode, 0, f"{path} is not ignored")


if __name__ == "__main__":
    unittest.main()
