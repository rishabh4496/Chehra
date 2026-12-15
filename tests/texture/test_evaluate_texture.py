"""Stage 12 evaluator tests on the synthetic head: held-out frames never reach the texture, and scoring works."""

import sys
import unittest
from pathlib import Path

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

    def test_orbit_covers_the_whole_head(self):
        texture = self.fuse(self.frames)
        preview, overlay = evaluation.orbit(self.asset, self.fit.shape, texture, INTR)
        self.assertEqual(preview.shape, (3 * INTR.height, 4 * INTR.width, 3))
        tiles = [preview[r * 480:(r + 1) * 480, c * 640:(c + 1) * 640] for r in range(3) for c in range(4)]
        self.assertTrue(all(t.any() for t in tiles))  # every angle draws the head, including the back
        self.assertFalse(np.array_equal(preview, overlay))


if __name__ == "__main__":
    unittest.main()
