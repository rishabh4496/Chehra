"""Chehra head conversion: pin enforcement, no pickle execution, geometry and landmark sanity, registry state."""

import hashlib
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import convert_chehra as conv
import models
from model_security import inspect_artifact

V = np.array([[1, 0, 0], [-1, 0, 0], [0, 1, 0], [0, -1, 0], [0, 0, 1], [0, 0, -1]], dtype=np.float64) * 0.1
F = np.array([[0, 2, 4], [2, 1, 4], [1, 3, 4], [3, 0, 4], [2, 0, 5], [1, 2, 5], [3, 1, 5], [0, 3, 5]], dtype=np.uint32)
NAMES = ([f"contour_{i:02d}" for i in range(17)] + [f"ibug_inner_{i}" for i in range(17, 68)] + [f"extra_{i}" for i in range(37)])


def model_bytes(v=V, f=F, shapedirs=None, **extra):
    shapedirs = np.random.default_rng(1).normal(0, 0.001, (len(v), 3, 400)) if shapedirs is None else shapedirs
    buf = io.BytesIO()
    np.savez_compressed(buf, v_template=v, f=f, shapedirs=shapedirs, **extra)
    return buf.getvalue()


def landmark_bytes(face_idx=None, bary=None, names=None):
    face_idx = [i % len(F) for i in range(105)] if face_idx is None else face_idx
    bary = [[1.0, 0.0, 0.0]] * 105 if bary is None else bary
    return json.dumps({"lmk_face_idx": face_idx, "lmk_b_coords": bary, "metadata": {"region_names": names or NAMES}}).encode()


class Env:
    """A temp dir with a registry pinning the given model and landmark bytes plus one rejected academic file."""

    def __init__(self, test, model=None, landmarks=None, bad=b"academic"):
        self.dir = Path(tempfile.mkdtemp())
        test.addCleanup(lambda: shutil.rmtree(self.dir, ignore_errors=True))
        model, landmarks = model or model_bytes(), landmarks or landmark_bytes()
        (self.dir / "m.npz").write_bytes(model)
        (self.dir / "l.json").write_bytes(landmarks)
        (self.dir / "bad.pkl").write_bytes(bad)
        pin = lambda data: {"sha256": hashlib.sha256(data).hexdigest(), "size": len(data)}  # noqa: E731
        entry = {"id": conv.ENTRY_ID, "source_artifact": pin(model), "landmark_source": pin(landmarks),
                 "rejected_sources": [{"filename": "FLAME2023/flame2023.pkl", **pin(bad), "reason": "Academic Model License"}]}
        self.registry = self.dir / "models.json"
        self.registry.write_text(json.dumps({"artifacts": [entry]}), encoding="utf-8")

    def run(self, out="out.safetensors", model="m.npz", landmarks="l.json"):
        return conv.convert(self.dir / model, self.dir / landmarks, self.dir / out, self.registry)


class ConversionTests(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.object(conv, "N_VERTS", 6)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_converts_deterministically_to_a_file_the_installer_inspector_accepts(self):
        env = Env(self)
        first, second = env.run("a.safetensors"), env.run("b.safetensors")
        self.assertEqual(first, second)
        blob = (env.dir / "a.safetensors").read_bytes()
        self.assertEqual(hashlib.sha256(blob).hexdigest(), first["sha256"])
        with (env.dir / "a.safetensors").open("rb") as handle:
            _, index = inspect_artifact(handle, "a.safetensors", len(blob))
        self.assertEqual({k: v["shape"] for k, v in index.items()},
                         {"v_template": [6, 3], "shapedirs": [6, 3, 300], "exprdirs": [6, 3, 100], "faces": [8, 3],
                          "landmark_indices": [105], "contour_indices": [17], "iod_pair": [2]})
        header_len = int.from_bytes(blob[:8], "little")
        start, end = index["landmark_indices"]["data_offsets"]
        ids = np.frombuffer(blob[8 + header_len + start:8 + header_len + end], dtype="<i4")
        np.testing.assert_array_equal(ids, [F[i % 8, 0] for i in range(105)])

    def test_refuses_unpinned_rejected_and_unsafe_inputs(self):
        env = Env(self)
        with self.assertRaisesRegex(conv.ConversionError, "Academic Model License"):
            env.run(model="bad.pkl")
        (env.dir / "other.npz").write_bytes(model_bytes(v=V * 2))
        with self.assertRaisesRegex(conv.ConversionError, "model bytes do not match"):
            env.run(model="other.npz")
        (env.dir / "other.json").write_bytes(landmark_bytes(names=NAMES[::-1]))
        with self.assertRaisesRegex(conv.ConversionError, "landmark bytes do not match"):
            env.run(landmarks="other.json")
        env.run("once.safetensors")
        for out in ("once.safetensors", "model.pkl"):
            with self.assertRaisesRegex(conv.ConversionError, "new .safetensors"):
                env.run(out)
        self.assertEqual(list(env.dir.glob("*.part")), [])

    def test_pickle_inside_the_archive_is_never_executed(self):
        marker = Path(tempfile.mkdtemp()) / "pwned"

        class Evil:
            def __reduce__(self):
                return (os.system, (f'echo x > "{marker}"',))

        buf = io.BytesIO()
        np.savez(buf, v_template=np.array([Evil()], dtype=object), f=F, shapedirs=np.zeros((6, 3, 400)))
        with self.assertRaisesRegex(conv.ConversionError, "plain numeric"):
            Env(self, model=buf.getvalue()).run()
        self.assertFalse(marker.exists())

    def test_oversized_archive_is_refused_before_unpacking(self):
        with mock.patch.object(conv, "MODEL_UNPACKED_LIMIT", 1000), self.assertRaisesRegex(conv.ConversionError, "size limit"):
            Env(self).run()

    def test_bad_geometry_is_refused(self):
        nan = V.copy()
        nan[0, 0] = np.nan
        cases = {
            "mirrored winding": model_bytes(f=F[:, ::-1].copy()),
            "non-finite": model_bytes(v=nan),
            "face index out of range": model_bytes(f=F + 1),
            "wrong shapedirs": model_bytes(shapedirs=np.zeros((6, 3, 399))),
            "wrong vertex count": model_bytes(v=V[:5]),
        }
        for label, data in cases.items():
            with self.subTest(label), self.assertRaises(conv.ConversionError):
                Env(self, model=data).run()

    def test_bad_landmarks_are_refused(self):
        cases = {
            "between vertices": landmark_bytes(bary=[[0.4, 0.3, 0.3]] * 105),
            "wrong order": landmark_bytes(names=NAMES[1:] + NAMES[:1]),
            "face out of range": landmark_bytes(face_idx=[99] * 105),
            "wrong count": landmark_bytes(face_idx=[0] * 104, bary=[[1.0, 0.0, 0.0]] * 104),
        }
        for label, data in cases.items():
            with self.subTest(label), self.assertRaises(conv.ConversionError):
                Env(self, landmarks=data).run()


class RegistryStateTests(unittest.TestCase):
    def test_chehra_head_is_local_only_with_exact_pins(self):
        registry = models.validate(json.loads((ROOT / "registry/models.json").read_text(encoding="utf-8")))
        entry = next(a for a in registry["artifacts"] if a["id"] == "chehra-head")
        self.assertEqual(entry["status"], "approved")
        self.assertEqual(entry["distribution"], "local-only")
        self.assertIsNone(entry["source_url"])
        self.assertEqual(entry["license"]["spdx"], "CC-BY-4.0")
        pins = [entry[k] for k in ("source_artifact", "landmark_source")] + [{"sha256": next(a for a in registry["artifacts"] if a["id"] == "flame-2023-open")["sha256"]}]
        hashes = [entry["sha256"]] + [p["sha256"] for p in pins] + [r["sha256"] for r in entry["rejected_sources"]]
        self.assertEqual(len(entry["rejected_sources"]), 5)
        self.assertEqual(len(set(hashes)), len(hashes))
        self.assertTrue(all(len(h) == 64 and h == h.lower() for h in hashes))
        self.assertIsInstance(entry["size"], int)
        self.assertIn("pornographic", entry["data_terms"])  # preserve provider restrictions


@unittest.skipUnless(os.environ.get("CHEHRA_BUNDLE_DIR"), "needs the owner's Chehra bundle (CHEHRA_BUNDLE_DIR)")
class RealBundleTests(unittest.TestCase):
    """Run against the owner's real files; they never enter Git."""

    @classmethod
    def setUpClass(cls):
        cls.dir = Path(os.environ["CHEHRA_BUNDLE_DIR"])
        cls.out = Path(tempfile.mkdtemp()) / "chehra_head.safetensors"
        cls.result = conv.convert(cls.dir / "chehra.npz", cls.dir / "landmarks/chehra_landmarks_dense105.json", cls.out)

    def test_conversion_reproduces_the_registry_pin(self):
        entry = next(a for a in json.loads(conv.REGISTRY.read_text(encoding="utf-8"))["artifacts"] if a["id"] == "chehra-head")
        self.assertEqual((self.result["sha256"], self.result["size"]), (entry["sha256"], entry["size"]))

    def test_geometry_matches_the_coordinate_convention(self):
        raw = self.out.read_bytes()
        length = int.from_bytes(raw[:8], "little")
        header = json.loads(raw[8:8 + length])

        def tensor(name, dtype):
            start, end = header[name]["data_offsets"]
            return np.frombuffer(raw[8 + length + start:8 + length + end], dtype=dtype).reshape(header[name]["shape"])

        v, ids = tensor("v_template", "<f8"), tensor("landmark_indices", "<i4")
        self.assertEqual((v.shape, ids.shape), ((5023, 3), (105,)))
        self.assertLess(abs(v[v[:, 2].argmax(), 0]), 0.005)  # nose tip is +Z and centred
        self.assertGreater((v[:, 1] > (v[:, 1].min() + v[:, 1].max()) / 2).mean(), 0.6)  # +Y up
        a, b = tensor("iod_pair", "<i4")
        self.assertTrue(0.07 < np.linalg.norm(v[ids[a]] - v[ids[b]]) < 0.11)  # outer eye corners, metres
        self.assertLess(v[ids[a], 0], 0)  # landmark 36 is on the -X side, 45 on +X
        self.assertGreater(v[ids[b], 0], 0)

    def test_every_academic_flame_file_is_refused(self):
        landmarks = self.dir / "landmarks/chehra_landmarks_dense105.json"
        for rel in ("FLAME2020/female_model.pkl", "FLAME2020/generic_model.pkl", "FLAME2020/male_model.pkl",
                    "FLAME2023/flame2023.pkl", "FLAME2023/flame2023_no_jaw.pkl"):
            with self.subTest(rel), self.assertRaisesRegex(conv.ConversionError, "Academic Model License"):
                conv.convert(self.dir.parent / rel, landmarks, Path(tempfile.mkdtemp()) / "x.safetensors")


if __name__ == "__main__":
    unittest.main()
