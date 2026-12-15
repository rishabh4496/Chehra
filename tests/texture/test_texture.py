"""Stage 12 tests: atlas, rasterizer, texture fusion, rendering, confidence and saved identities."""

import dataclasses
import json
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "workers/python"))
sys.path.insert(0, str(ROOT / "tests/calibration"))

import calibration as cal
import texture as tx
from test_calibration import _look_at_extrinsics, _make_synthetic_head_asset

INTR = cal.CameraIntrinsics(900.0, 900.0, 320.0, 240.0, 640, 480)
SHAPE = np.array([0.8, -0.5, 0.35, -0.4])
E0 = np.zeros(3)


def truth_texture(asset, size=256):
    """A smooth color field over the template surface, stored in the atlas."""
    atlas = tx.Atlas.for_faces(len(asset.faces), size)
    face, bary = atlas.texels()
    used = face >= 0
    pts = np.einsum("nk,nkd->nd", bary[used], asset.v_template[asset.faces[face[used]]])
    color = np.zeros(face.shape + (3,))
    color[used] = 0.25 + 0.2 * np.sin(pts * [40.0, 30.0, 50.0])
    ones = np.ones(face.shape)
    return tx.Texture(atlas, color, ones, np.full(face.shape, tx.SOURCE_GENUINE, np.uint8), np.ones((1, 3)))


def photograph(asset, texture, yaw, gain=1.0, pitch=0.0, genuine=True):
    ext = _look_at_extrinsics(yaw, pitch, 0.55)
    image = tx.linear_to_srgb(tx.render(asset, SHAPE, E0, texture, INTR, ext)["rgb"] * gain)
    return tx.FusionView(image, INTR, ext, E0, genuine)


def psnr(a, b, mask):
    d = a.astype(np.float64)[mask] - b.astype(np.float64)[mask]
    return 10 * np.log10(255.0**2 / np.mean(d**2))


class AtlasAndRasterTests(unittest.TestCase):
    def test_texels_carry_valid_barycentrics_and_round_trip_through_lookup(self):
        atlas = tx.Atlas.for_faces(37, 128)
        face, bary = atlas.texels()
        used = face >= 0
        self.assertEqual(set(np.unique(face[used])), set(range(37)))
        self.assertTrue((bary[used] >= 0).all())
        np.testing.assert_allclose(bary[used].sum(axis=-1), 1.0)
        ys, xs = np.nonzero(used & (bary[..., 0] > 0))  # texels inside their triangle, not clamped onto it
        x, y = atlas.lookup(face[ys, xs], bary[ys, xs])
        np.testing.assert_allclose(x, xs, atol=1e-9)
        np.testing.assert_allclose(y, ys, atol=1e-9)
        with self.assertRaises(cal.CalibrationError):
            tx.Atlas.for_faces(10_000, 256)

    def test_rasterized_pixels_reproject_to_themselves_with_correct_depth(self):
        asset = _make_synthetic_head_asset()
        verts = cal.deform_vertices(asset, SHAPE, E0)
        for yaw in (0.0, 35.0, -60.0):
            ext = _look_at_extrinsics(yaw, 10.0, 0.55)
            depth, face, bary = tx.rasterize(verts, asset.faces, INTR, ext)
            ys, xs = np.nonzero(face >= 0)
            pts = np.einsum("nk,nkd->nd", bary[ys, xs], verts[asset.faces[face[ys, xs]]])
            uv, z, _ = cal.project_points(pts, INTR, ext)
            with self.subTest(yaw=yaw):
                self.assertGreater(len(xs), 10_000)
                np.testing.assert_allclose(uv, np.column_stack([xs, ys]), atol=1e-6)  # perspective-correct
                np.testing.assert_allclose(z, depth[ys, xs], atol=1e-9)
        back = 3 * 16 + 8  # lat 0, lon 180: the back of the head is not drawn from the front
        depth, face, _ = tx.rasterize(verts, asset.faces, INTR, _look_at_extrinsics(0.0, 0.0, 0.55))
        self.assertFalse(np.isin(face, np.flatnonzero((asset.faces == back).any(axis=1))).any())

    def test_srgb_round_trip(self):
        values = np.arange(256, dtype=np.uint8)
        np.testing.assert_array_equal(tx.linear_to_srgb(tx.srgb_to_linear(values)), values)


class FusionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.asset = _make_synthetic_head_asset()
        cls.truth = truth_texture(cls.asset)
        cls.gains = (1.0, 1.3, 0.8, 1.0, 1.1)
        cls.views = [photograph(cls.asset, cls.truth, y, g) for y, g in zip((-45, -20, 0, 20, 45), cls.gains)]
        cls.fused = tx.fuse_texture(cls.asset, SHAPE, cls.views, atlas_size=256)

    def test_exposure_gains_are_recovered_relative_to_the_reference_view(self):
        ref = int(np.argmax(np.all(np.isclose(self.fused.gains, 1.0), axis=1)))
        expected = self.gains[ref] / np.array(self.gains)
        np.testing.assert_allclose(self.fused.gains[:, 0], expected, rtol=0.02)
        # Applied, not just estimated: fused colors match the truth at the reference exposure (measured median
        # 0.0006 with gains, 0.013 without).
        seen = self.fused.source == tx.SOURCE_GENUINE
        error = np.abs(self.fused.color[seen] - self.truth.color[seen] * self.gains[ref])
        self.assertLess(np.median(error), 0.004)

    def test_fused_texture_renders_held_out_views(self):
        for yaw, pitch in ((-35.0, 10.0), (10.0, -12.0)):
            ext = _look_at_extrinsics(yaw, pitch, 0.55)
            want = tx.render(self.asset, SHAPE, E0, self.truth, INTR, ext)
            got = tx.render(self.asset, SHAPE, E0, self.fused, INTR, ext)
            ref_gain = self.gains[int(np.argmax(np.all(np.isclose(self.fused.gains, 1.0), axis=1)))]
            mask = (want["alpha"] > 0) & (got["confidence"] > 0.3)
            with self.subTest(yaw=yaw):
                self.assertGreater(mask.mean(), 0.15)
                # The fused texture is at the reference view's exposure.
                self.assertGreater(psnr(tx.linear_to_srgb(want["rgb"] * ref_gain), tx.linear_to_srgb(got["rgb"]), mask), 30.0)

    def test_unseen_surface_is_marked_and_has_no_confidence(self):
        used = self.fused.atlas.texels()[0] >= 0
        unseen = used & (self.fused.source == tx.SOURCE_UNOBSERVED)
        self.assertGreater(unseen.sum(), 0)
        self.assertTrue((self.fused.confidence[unseen] == 0).all())
        back = tx.render(self.asset, SHAPE, E0, self.fused, INTR, _look_at_extrinsics(180.0, 0.0, 0.55))
        self.assertLess(back["confidence"][back["alpha"] > 0].mean(), 0.05)

    def test_genuine_views_take_priority_over_synthetic_ones(self):
        bright = dataclasses.replace(photograph(self.asset, self.truth, 0.0), genuine=False)
        bright = dataclasses.replace(bright, image_rgb=np.full_like(bright.image_rgb, 250))
        side = dataclasses.replace(photograph(self.asset, self.truth, 120.0), genuine=False)
        mixed = tx.fuse_texture(self.asset, SHAPE, [*self.views, bright, side], atlas_size=256)
        genuine = self.fused.source == tx.SOURCE_GENUINE
        np.testing.assert_allclose(mixed.color[genuine], self.fused.color[genuine])
        self.assertTrue(((mixed.source == tx.SOURCE_SYNTHETIC) & (self.fused.source == tx.SOURCE_UNOBSERVED)).any())
        self.assertTrue((mixed.confidence[mixed.source == tx.SOURCE_SYNTHETIC] == 0).all())
        with self.assertRaisesRegex(cal.CalibrationError, "genuine"):
            tx.fuse_texture(self.asset, SHAPE, [bright], atlas_size=256)

    def test_confidence_overlay_tints_only_uncertain_surface(self):
        rgb = np.full((2, 2, 3), 0.5)
        alpha = np.array([[1.0, 1.0], [0.0, 1.0]])
        conf = np.array([[1.0, 0.0], [0.0, 0.5]])
        out = tx.confidence_overlay(rgb, alpha, conf).astype(int)
        plain = int(tx.linear_to_srgb(np.array(0.5)))
        self.assertTrue((out[0, 0] == plain).all() and (out[1, 0] == plain).all())
        self.assertGreater(out[0, 1, 0], plain)
        self.assertLess(out[0, 1, 1], out[1, 1, 1])  # more tint where less confident


class OcclusionTests(unittest.TestCase):
    def test_silhouette_texels_do_not_pick_up_background_color(self):
        asset = _make_synthetic_head_asset()
        view = photograph(asset, truth_texture(asset), 25.0)
        verts = cal.deform_vertices(asset, SHAPE, E0)
        _, faces, _ = tx.rasterize(verts, asset.faces, INTR, view.extrinsics)
        foreground_color = np.array([110, 150, 210], dtype=np.uint8)
        foreground = np.where((faces >= 0)[..., None], foreground_color, 0)
        other_background = foreground.copy()
        other_background[faces < 0] = [255, 20, 170]
        view = dataclasses.replace(view, image_rgb=foreground)
        reference = tx.fuse_texture(asset, SHAPE, [view], atlas_size=256)
        alternate = tx.fuse_texture(
            asset, SHAPE, [dataclasses.replace(view, image_rgb=other_background)], atlas_size=256
        )
        seen = reference.source == tx.SOURCE_GENUINE
        self.assertGreater(np.count_nonzero(seen), 1_000)
        expected_color = np.broadcast_to(tx.srgb_to_linear(foreground_color), reference.color[seen].shape)
        np.testing.assert_allclose(reference.color[seen], expected_color, atol=1e-7)

        face, bary = reference.atlas.texels()
        triangles = verts[asset.faces[face[seen]]]
        points = np.einsum("nk,nkd->nd", bary[seen], triangles)
        uv, _, _ = cal.project_points(points, INTR, view.extrinsics)
        footprint = tx.bilinear((faces >= 0)[..., None], *uv.T)[:, 0]
        edge = (footprint > 0) & (footprint < 0.99)
        self.assertGreater(np.count_nonzero(edge), 10)
        normal = np.cross(triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0])
        to_camera = -view.extrinsics.rotation_matrix().T @ view.extrinsics.tvec - points
        cosine = np.einsum("ij,ij->i", normal, to_camera) / (
            np.linalg.norm(normal, axis=1) * np.linalg.norm(to_camera, axis=1)
        )
        np.testing.assert_allclose(reference.confidence[seen][edge], (cosine * footprint)[edge], atol=1e-7)
        np.testing.assert_array_equal(alternate.color, reference.color)
        np.testing.assert_array_equal(alternate.confidence, reference.confidence)

    def test_surface_behind_an_occluder_receives_no_color_from_it(self):
        head = _make_synthetic_head_asset()
        n = len(head.v_template)
        # A red card 3 cm in front of the face, facing the camera at yaw 0.
        card = np.array([[-0.03, -0.03, 0.125], [0.03, -0.03, 0.125], [0.0, 0.035, 0.125]])
        zeros = lambda k: np.zeros((3, 3, k))
        asset = dataclasses.replace(
            head, v_template=np.vstack([head.v_template, card]),
            shapedirs=np.concatenate([head.shapedirs, zeros(4)]), exprdirs=np.concatenate([head.exprdirs, zeros(3)]),
            faces=np.vstack([head.faces, [[n, n + 1, n + 2]]]).astype(np.int32))
        truth = truth_texture(asset)
        card_face = len(asset.faces) - 1
        face_map = truth.atlas.texels()[0]
        truth.color[face_map == card_face] = [1.0, 0.0, 0.0]
        view = photograph(asset, truth, 0.0)
        fused = tx.fuse_texture(asset, SHAPE, [view], atlas_size=256)
        # Skin texels whose pixel the card covers in this only view must stay unobserved.
        verts = cal.deform_vertices(asset, SHAPE, E0)
        _, face_px, _ = tx.rasterize(verts, asset.faces, INTR, view.extrinsics)
        face, bary = fused.atlas.texels()
        skin = (face >= 0) & (face != card_face)
        pts = np.einsum("nk,nkd->nd", bary[skin], verts[asset.faces[face[skin]]])
        uv, _, _ = cal.project_points(pts, INTR, view.extrinsics)
        px, py = np.round(uv).astype(int).T
        covered = face_px[np.clip(py, 0, 479), np.clip(px, 0, 639)] == card_face
        self.assertGreater(covered.sum(), 50)
        self.assertTrue((fused.source[skin][covered] == tx.SOURCE_UNOBSERVED).all())
        self.assertTrue((fused.color[skin][covered][:, 0] < 0.9).all())


class IdentityFileTests(unittest.TestCase):
    def setUp(self):
        self.asset = _make_synthetic_head_asset()
        truth = truth_texture(self.asset)
        self.texture = tx.fuse_texture(self.asset, SHAPE, [photograph(self.asset, truth, y) for y in (-30, 0, 30)],
                                       atlas_size=256)
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.dir = Path(self.tmp.name) / "identity"
        tx.save_identity(self.dir, head_sha256="a" * 64, shape=SHAPE, texture=self.texture,
                         provenance={"views": [0, 1, 2], "consent": "test"})

    def tearDown(self):
        self.tmp.cleanup()

    def test_reloaded_identity_renders_identically(self):
        shape, texture, provenance = tx.load_identity(self.dir, self.asset, "a" * 64)
        ext = _look_at_extrinsics(25.0, 5.0, 0.55)
        before = tx.render(self.asset, SHAPE, E0, self.texture, INTR, ext)
        after = tx.render(self.asset, shape, E0, texture, INTR, ext)
        for key in before:
            np.testing.assert_array_equal(before[key], after[key])
        self.assertEqual(provenance["views"], [0, 1, 2])
        self.assertFalse(list(self.dir.glob("*.tmp")))

    def test_tampered_or_mismatched_identities_are_refused(self):
        with self.assertRaisesRegex(cal.CalibrationError, "different head"):
            tx.load_identity(self.dir, self.asset, "b" * 64)
        data = self.dir / "identity.npz"
        raw = bytearray(data.read_bytes())
        raw[len(raw) // 2] ^= 1
        data.write_bytes(bytes(raw))
        with self.assertRaisesRegex(cal.CalibrationError, "hash"):
            tx.load_identity(self.dir, self.asset, "a" * 64)

    def test_pickled_or_malformed_data_is_refused_even_with_a_matching_hash(self):
        import hashlib
        manifest_path = self.dir / "identity.json"
        for payload in ({"shape": np.array([object()], dtype=object)}, {"shape": SHAPE}):
            with (self.dir / "identity.npz").open("wb") as f:
                np.savez(f, **payload)
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            manifest["data_sha256"] = hashlib.sha256((self.dir / "identity.npz").read_bytes()).hexdigest()
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            with self.subTest(keys=list(payload)), self.assertRaises(cal.CalibrationError):
                tx.load_identity(self.dir, self.asset, "a" * 64)
        manifest_path.write_text("[1, 2]", encoding="utf-8")
        with self.assertRaisesRegex(cal.CalibrationError, "object"):
            tx.load_identity(self.dir, self.asset, "a" * 64)

    def rewrite(self, **arrays):
        """Replace arrays in the saved data and re-pin its hash, as a careful attacker would."""
        import hashlib
        with np.load(self.dir / "identity.npz", allow_pickle=False) as z:
            data = {k: z[k] for k in z.files}
        data.update(arrays)
        with (self.dir / "identity.npz").open("wb") as f:
            np.savez(f, **data)
        manifest = json.loads((self.dir / "identity.json").read_text(encoding="utf-8"))
        manifest["data_sha256"] = hashlib.sha256((self.dir / "identity.npz").read_bytes()).hexdigest()
        (self.dir / "identity.json").write_text(json.dumps(manifest), encoding="utf-8")

    def test_non_finite_atlas_and_negative_color_are_clean_refusals(self):
        for arrays in ({"atlas": np.array([np.inf, 1.0, 1.0])}, {"color": -np.ones_like(self.texture.color)}):
            tx.save_identity(self.dir, head_sha256="a" * 64, shape=SHAPE, texture=self.texture, provenance={})
            self.rewrite(**arrays)
            with self.subTest(keys=list(arrays)), self.assertRaises(cal.CalibrationError):
                tx.load_identity(self.dir, self.asset, "a" * 64)

    def test_atlases_that_could_not_be_reloaded_are_never_written(self):
        with self.assertRaisesRegex(cal.CalibrationError, "texels per face"):
            tx.Atlas.for_faces(len(self.asset.faces), 1024)
        wide = dataclasses.replace(self.texture, atlas=tx.Atlas(len(self.asset.faces), 14, 80))
        with self.assertRaisesRegex(cal.CalibrationError, "reloadable"):
            tx.save_identity(Path(self.tmp.name) / "wide", head_sha256="a" * 64, shape=SHAPE, texture=wide,
                             provenance={})

    def test_identity_for_another_topology_is_refused(self):
        other = dataclasses.replace(self.asset, faces=self.asset.faces[:-2])
        with self.assertRaisesRegex(cal.CalibrationError, "atlas"):
            tx.load_identity(self.dir, other, "a" * 64)


if __name__ == "__main__":
    unittest.main()
