"""Stage 18 tests: .faceset3d export/import, offline render reproduction, migration, deletion, and archive hardening."""

from __future__ import annotations

import hashlib
import io
import json
import stat
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "workers/python"))
sys.path.insert(0, str(ROOT / "tests/calibration"))
sys.path.insert(0, str(ROOT / "tests/texture"))

import appearance as ap
import faceset3d as fs
import texture as tx
from test_calibration import _look_at_extrinsics, _make_synthetic_head_asset
from test_texture import E0, INTR, SHAPE, photograph, truth_texture


def _repack_zip(src_path: Path, dst_path: Path, transform) -> Path:
    with zipfile.ZipFile(src_path, "r") as src, zipfile.ZipFile(dst_path, "w", compression=zipfile.ZIP_DEFLATED) as dst:
        for item in src.infolist():
            res = transform(item.filename, src.read(item.filename))
            if res is None:
                continue
            dst.writestr(res[0], res[1])
    return dst_path


class Faceset3dTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.asset = _make_synthetic_head_asset()
        cls.truth = truth_texture(cls.asset, size=256)
        cls.head_sha = "1" * 64

    def test_offline_export_import_diffuse_and_appearance_reproduce_identically(self):
        views = [photograph(self.asset, self.truth, y) for y in (-30.0, 0.0, 30.0)]
        syn = photograph(self.asset, self.truth, 60.0, genuine=False)
        app = ap.estimate_appearance(self.asset, SHAPE, views, atlas_size=256)
        prov = {"subject": "test-subj", "consent_scope": "local_identity", "original_hashes": ["a" * 64]}
        mvers = {"chehra_head": self.head_sha, "mediapipe": "1.4.0"}

        with tempfile.TemporaryDirectory() as tmp:
            pkg_path = Path(tmp) / "subject.faceset3d"
            fs.export_faceset(
                pkg_path, asset=self.asset, head_sha256=self.head_sha, shape=SHAPE,
                texture=app.diffuse, appearance=app, views=[*views, syn],
                provenance=prov, model_versions=mvers,
            )
            loaded = fs.import_faceset(pkg_path, self.asset, self.head_sha)
            self.assertEqual(loaded.version, fs.CURRENT_VERSION)
            self.assertEqual(loaded.provenance, prov)
            self.assertEqual(loaded.model_versions, mvers)
            self.assertEqual(len(loaded.views), 4)
            self.assertTrue(loaded.views[0].genuine)
            self.assertFalse(loaded.views[3].genuine)
            self.assertFalse(loaded.gaussian_state["supported"])
            np.testing.assert_array_equal(loaded.views[0].image_rgb, views[0].image_rgb)
            np.testing.assert_allclose(loaded.views[0].extrinsics.rvec, views[0].extrinsics.rvec)
            np.testing.assert_allclose(loaded.views[0].expression, views[0].expression)

            ext = _look_at_extrinsics(15.0, 5.0, 0.55)
            r_orig = ap.render_appearance(self.asset, SHAPE, E0, app, INTR, ext)
            r_load = ap.render_appearance(self.asset, loaded.shape, E0, loaded.appearance, INTR, ext)
            np.testing.assert_allclose(r_orig["rgb"], r_load["rgb"], atol=1e-12)

            # Diffuse-only (appearance=None) export/import reproduces tx.render identically
            diff_pkg = Path(tmp) / "diffuse_only.faceset3d"
            fs.export_faceset(diff_pkg, asset=self.asset, head_sha256=self.head_sha, shape=SHAPE,
                              texture=app.diffuse, views=views, provenance=prov)
            loaded_diff = fs.import_faceset(diff_pkg, self.asset, self.head_sha)
            self.assertIsNone(loaded_diff.appearance)
            np.testing.assert_allclose(
                tx.render(self.asset, SHAPE, E0, app.diffuse, INTR, ext)["rgb"],
                tx.render(self.asset, loaded_diff.shape, E0, loaded_diff.texture, INTR, ext)["rgb"],
                atol=1e-12,
            )

            with self.assertRaises(fs.FacesetError):
                fs.delete_faceset(pkg_path, confirmed=False)
            fs.delete_faceset(pkg_path, confirmed=True)
            self.assertFalse(pkg_path.exists())

    def test_v1_archive_import_and_malicious_archive_rejection(self):
        views = [photograph(self.asset, self.truth, 0.0)]
        tex = tx.fuse_texture(self.asset, SHAPE, views, atlas_size=256)

        with tempfile.TemporaryDirectory() as tmp:
            base_pkg = Path(tmp) / "valid.faceset3d"
            fs.export_faceset(base_pkg, asset=self.asset, head_sha256=self.head_sha, shape=SHAPE,
                              texture=tex, views=views, provenance={"subject": "s"})

            # 1. Real v1 .faceset3d archive migration on import
            v1_pkg = Path(tmp) / "v1.faceset3d"
            def to_v1(name, data):
                if name == "manifest.json":
                    m = json.loads(data.decode("utf-8"))
                    m["version"] = 1
                    m.pop("gaussian_state", None)
                    m.pop("model_versions", None)
                    m.pop("has_appearance", None)
                    return name, json.dumps(m).encode("utf-8")
                return name, data
            _repack_zip(base_pkg, v1_pkg, to_v1)
            loaded_v1 = fs.import_faceset(v1_pkg, self.asset, self.head_sha)
            self.assertEqual(loaded_v1.version, 2)
            self.assertFalse(loaded_v1.gaussian_state["supported"])

            # 2. Traversal variants & symlink entry rejected
            for bad_name in ("../evil.txt", "..\\evil.txt", "/abs.txt", "C:drive.txt"):
                bad_zip = Path(tmp) / "badname.faceset3d"
                with zipfile.ZipFile(bad_zip, "w") as zf:
                    zf.writestr(bad_name, b"boom")
                    zf.writestr("manifest.json", b"{}")
                with self.assertRaises(fs.FacesetError):
                    fs.import_faceset(bad_zip, self.asset, self.head_sha)

            sym_zip = Path(tmp) / "symlink.faceset3d"
            with zipfile.ZipFile(sym_zip, "w") as zf:
                zi = zipfile.ZipInfo("views/link.png")
                zi.external_attr = (stat.S_IFLNK | 0o777) << 16
                zf.writestr(zi, b"target")
                zf.writestr("manifest.json", b"{}")
            with self.assertRaises(fs.FacesetError):
                fs.import_faceset(sym_zip, self.asset, self.head_sha)

            # 3. Zip-bomb ratio & spoofed file_size bypass attempt
            bomb_zip = Path(tmp) / "bomb.faceset3d"
            zeros = b"\x00" * (11 * 1024 * 1024)
            with zipfile.ZipFile(bomb_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                zf.writestr("manifest.json", json.dumps({"format": fs.FACESET_FORMAT, "version": 2, "head_sha256": self.head_sha,
                                                         "provenance": {}, "model_versions": {}, "gaussian_state": {"supported": False},
                                                         "views": [], "files": {"identity/arrays.npz": {"sha256": hashlib.sha256(zeros).hexdigest(), "size": len(zeros)}}}))
                zf.writestr("identity/arrays.npz", zeros)
            with self.assertRaises(fs.FacesetError):
                fs.import_faceset(bomb_zip, self.asset, self.head_sha)

            # Spoof ZipInfo.file_size smaller than actual deflate stream -> triggers mid-stream abort inside _stream_read_zip_entry / import_faceset
            class _FakeStream:
                def __init__(self, data: bytes):
                    self._mv = memoryview(data)
                    self._pos = 0
                def __enter__(self):
                    return self
                def __exit__(self, *args):
                    return False
                def read(self, n: int) -> bytes:
                    chunk = bytes(self._mv[self._pos:self._pos + n])
                    self._pos += len(chunk)
                    return chunk

            class _SpoofZip:
                def open(self, info, mode="r"):
                    return _FakeStream(b"x" * 1024)

            spoof_info = zipfile.ZipInfo("views/orig_000.png")
            spoof_info.file_size = 128
            spoof_info.compress_size = 64
            with self.assertRaises(fs.FacesetError):
                fs._stream_read_zip_entry(_SpoofZip(), spoof_info, fs.MAX_ENTRY_BYTES, fs.MAX_TOTAL_UNCOMPRESSED)

            # Real archive with Central Directory & Local File Header file_size patched to 64 bytes -> import_faceset rejects
            raw_bytes = bytearray(bomb_zip.read_bytes())
            idx = raw_bytes.find(b"identity/arrays.npz")
            if idx > 4:
                # Patch Local File Header uncompressed size (offset -8 from filename) and Central Dir if found
                import struct
                lh_pos = raw_bytes.rfind(b"PK\x03\x04", 0, idx)
                cd_pos = raw_bytes.find(b"PK\x01\x02", idx)
                if lh_pos >= 0:
                    raw_bytes[lh_pos + 22:lh_pos + 26] = struct.pack("<I", 64)
                if cd_pos >= 0:
                    raw_bytes[cd_pos + 24:cd_pos + 28] = struct.pack("<I", 64)
                spoof_pkg = Path(tmp) / "spoof.faceset3d"
                spoof_pkg.write_bytes(raw_bytes)
                with self.assertRaises(fs.FacesetError):
                    fs.import_faceset(spoof_pkg, self.asset, self.head_sha)

            # 4. Pickled object array inside NPZ rejected even with valid manifest checksum
            pickled_npz = io.BytesIO()
            np.savez(pickled_npz, obj=np.array([{"evil": 1}], dtype=object))
            p_bytes = pickled_npz.getvalue()
            p_zip = Path(tmp) / "pickle.faceset3d"
            with zipfile.ZipFile(p_zip, "w") as zf:
                manifest = {"format": fs.FACESET_FORMAT, "version": 2, "head_sha256": self.head_sha,
                            "provenance": {"s": 1}, "model_versions": {}, "gaussian_state": {"supported": False},
                            "views": [], "files": {"identity/arrays.npz": {"sha256": hashlib.sha256(p_bytes).hexdigest(), "size": len(p_bytes)}}}
                zf.writestr("manifest.json", json.dumps(manifest))
                zf.writestr("identity/arrays.npz", p_bytes)
            with self.assertRaises(fs.FacesetError):
                fs.import_faceset(p_zip, self.asset, self.head_sha)

            # 5. Tampered checksum, extra unlisted entry, wrong head_sha256, NaN JSON, missing manifest
            tampered = Path(tmp) / "tampered.faceset3d"
            _repack_zip(base_pkg, tampered, lambda n, d: (n, d + b"x") if n == "views/orig_000.png" else (n, d))
            with self.assertRaises(fs.FacesetError):
                fs.import_faceset(tampered, self.asset, self.head_sha)

            extra = Path(tmp) / "extra.faceset3d"
            with zipfile.ZipFile(base_pkg, "r") as src, zipfile.ZipFile(extra, "w") as dst:
                for item in src.infolist():
                    dst.writestr(item.filename, src.read(item.filename))
                dst.writestr("views/unlisted.png", b"sneaky")
            with self.assertRaises(fs.FacesetError):
                fs.import_faceset(extra, self.asset, self.head_sha)

            nan_pkg = Path(tmp) / "nan.faceset3d"
            _repack_zip(base_pkg, nan_pkg, lambda n, d: (n, b'{"format":"chehra-faceset3d","version":NaN}') if n == "manifest.json" else (n, d))
            with self.assertRaises(fs.FacesetError):
                fs.import_faceset(nan_pkg, self.asset, self.head_sha)

            no_manifest = Path(tmp) / "nomanifest.faceset3d"
            _repack_zip(base_pkg, no_manifest, lambda n, d: None if n == "manifest.json" else (n, d))
            with self.assertRaises(fs.FacesetError):
                fs.import_faceset(no_manifest, self.asset, self.head_sha)

            # 6. Symlink rejection on import/export/delete (tested via _is_link monkeypatch if OS denies symlink)
            with self.assertRaises(fs.FacesetError):
                fs.import_faceset(base_pkg, self.asset, "2" * 64)

            orig_is_link = fs._is_link
            try:
                fs._is_link = lambda p: p == base_pkg
                with self.assertRaises(fs.FacesetError):
                    fs.import_faceset(base_pkg, self.asset, self.head_sha)
                with self.assertRaises(fs.FacesetError):
                    fs.delete_faceset(base_pkg, confirmed=True)
                with self.assertRaises(fs.FacesetError):
                    fs.export_faceset(base_pkg, asset=self.asset, head_sha256=self.head_sha,
                                      shape=SHAPE, texture=tex, views=views, provenance={"subject": "s"})
            finally:
                fs._is_link = orig_is_link
