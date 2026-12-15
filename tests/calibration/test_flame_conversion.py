"""FLAME 2023 Open conversion: pin enforcement, pickle containment, geometry sanity, registry state."""

import hashlib
import json
import os
import pickle
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import convert_flame as conv
import models
from model_security import inspect_artifact

OCTAHEDRON_V = np.array([[1, 0, 0], [-1, 0, 0], [0, 1, 0], [0, -1, 0], [0, 0, 1], [0, 0, -1]], dtype=np.float64) * 0.1
OCTAHEDRON_F = np.array([[0, 2, 4], [2, 1, 4], [1, 3, 4], [3, 0, 4], [2, 0, 5], [1, 2, 5], [3, 1, 5], [0, 3, 5]], dtype=np.uint32)


def _pickle(v=OCTAHEDRON_V, f=OCTAHEDRON_F, shapedirs=None):
    shapedirs = np.random.default_rng(1).normal(0, 0.001, (len(v), 3, 400)) if shapedirs is None else shapedirs
    return pickle.dumps({"v_template": v, "shapedirs": shapedirs, "f": f, "bs_style": "lbs"}, protocol=5)


class Env:
    """A temp dir holding a registry that pins `data` as the source and `bad` as a rejected academic file."""

    def __init__(self, test, data, bad=b"academic"):
        self.dir = Path(tempfile.mkdtemp())
        test.addCleanup(lambda: __import__("shutil").rmtree(self.dir, ignore_errors=True))
        self.src = self.dir / "src.pkl"
        self.src.write_bytes(data)
        entry = {"id": conv.ENTRY_ID,
                 "source_artifact": {"sha256": hashlib.sha256(data).hexdigest(), "size": len(data)},
                 "rejected_sources": [{"filename": "FLAME2023/flame2023.pkl", "sha256": hashlib.sha256(bad).hexdigest(),
                                       "reason": "Academic Model License"}]}
        self.registry = self.dir / "models.json"
        self.registry.write_text(json.dumps({"artifacts": [entry]}), encoding="utf-8")
        self.bad = self.dir / "bad.pkl"
        self.bad.write_bytes(bad)

    def run(self, name="out.safetensors", source=None):
        return conv.convert(source or self.src, self.dir / name, self.registry)


class ConversionTests(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.object(conv, "N_VERTS", 6)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_converts_deterministically_to_a_file_the_installer_inspector_accepts(self):
        env = Env(self, _pickle())
        first, second = env.run("a.safetensors"), env.run("b.safetensors")
        self.assertEqual(first, second)
        blob = (env.dir / "a.safetensors").read_bytes()
        self.assertEqual(hashlib.sha256(blob).hexdigest(), first["sha256"])
        with (env.dir / "a.safetensors").open("rb") as handle:
            _, index = inspect_artifact(handle, "a.safetensors", len(blob))
        self.assertEqual({k: v["shape"] for k, v in index.items()},
                         {"v_template": [6, 3], "shapedirs": [6, 3, 300], "exprdirs": [6, 3, 100], "faces": [8, 3]})
        self.assertEqual(index["faces"]["dtype"], "I32")

    def test_refuses_unpinned_rejected_and_unsafe_outputs(self):
        env = Env(self, _pickle())
        with self.assertRaisesRegex(conv.ConversionError, "Academic Model License"):
            env.run(source=env.bad)
        other = env.dir / "other.pkl"
        other.write_bytes(_pickle(v=OCTAHEDRON_V * 2))
        with self.assertRaisesRegex(conv.ConversionError, "do not match the pinned"):
            env.run(source=other)
        env.run("once.safetensors")
        with self.assertRaisesRegex(conv.ConversionError, "new .safetensors"):
            env.run("once.safetensors")
        with self.assertRaisesRegex(conv.ConversionError, "new .safetensors"):
            env.run("model.pkl")
        self.assertEqual(sorted(p.name for p in env.dir.glob("*.part")), [])

    def test_pickle_code_execution_is_blocked(self):
        marker = Path(tempfile.mkdtemp()) / "pwned"

        class Evil:
            def __reduce__(self):
                return (os.system, (f'echo x > "{marker}"',))

        env = Env(self, pickle.dumps({"v_template": Evil()}, protocol=5))
        with self.assertRaisesRegex(conv.ConversionError, "blocked pickle global"):
            env.run()
        self.assertFalse(marker.exists())

    def test_bad_geometry_is_refused(self):
        n = len(OCTAHEDRON_V)
        nan = OCTAHEDRON_V.copy()
        nan[0, 0] = np.nan
        cases = {
            "mirrored winding": _pickle(f=OCTAHEDRON_F[:, ::-1].copy()),
            "non-finite": _pickle(v=nan),
            "face index out of range": _pickle(f=OCTAHEDRON_F + 1),
            "wrong shapedirs": _pickle(shapedirs=np.zeros((n, 3, 399))),
            "wrong vertex count": _pickle(v=OCTAHEDRON_V[:5]),
        }
        for label, data in cases.items():
            with self.subTest(label), self.assertRaises(conv.ConversionError):
                Env(self, data).run()


class RegistryStateTests(unittest.TestCase):
    def test_flame_stays_quarantined_with_exact_source_pins(self):
        registry = models.validate(json.loads((ROOT / "registry/models.json").read_text(encoding="utf-8")))
        entry = next(a for a in registry["artifacts"] if a["id"] == "flame-2023-open")
        self.assertEqual(entry["status"], "quarantined")
        self.assertIsNone(entry["sha256"])
        pin = entry["source_artifact"]
        hashes = [pin["sha256"]] + [r["sha256"] for r in entry["rejected_sources"]]
        self.assertEqual(len(entry["rejected_sources"]), 5)
        self.assertEqual(len(set(hashes)), 6)
        self.assertTrue(all(len(h) == 64 and h == h.lower() for h in hashes))
        self.assertEqual(entry["license"]["spdx"], "CC-BY-4.0")


@unittest.skipUnless(os.environ.get("CHEHRA_FLAME_TEST_DIR"), "needs the owner-supplied FLAME files (CHEHRA_FLAME_TEST_DIR)")
class RealAssetTests(unittest.TestCase):
    """Run against the owner's real files; they never enter Git."""

    @classmethod
    def setUpClass(cls):
        cls.dir = Path(os.environ["CHEHRA_FLAME_TEST_DIR"])

    def test_open_pickle_converts_and_matches_the_coordinate_convention(self):
        out = Path(tempfile.mkdtemp()) / "open.safetensors"
        conv.convert(self.dir / "flame2023_Open.pkl", out)
        raw = out.read_bytes()
        length = int.from_bytes(raw[:8], "little")
        header = json.loads(raw[8:8 + length])

        def tensor(name, dtype):
            start, end = header[name]["data_offsets"]
            return np.frombuffer(raw[8 + length + start:8 + length + end], dtype=dtype).reshape(header[name]["shape"])

        v, faces = tensor("v_template", "<f8"), tensor("faces", "<i4")
        self.assertEqual((v.shape, faces.shape, header["shapedirs"]["shape"], header["exprdirs"]["shape"]),
                         ((5023, 3), (9976, 3), [5023, 3, 300], [5023, 3, 100]))
        nose = v[v[:, 2].argmax()]
        self.assertLess(abs(nose[0]), 0.005)  # front of the head is +Z and centred on x
        self.assertTrue(0.15 < v[:, 0].max() - v[:, 0].min() < 0.3)  # metres
        self.assertGreater((v[:, 1] > (v[:, 1].min() + v[:, 1].max()) / 2).mean(), 0.6)  # +Y is up: the dense head sits above the sparse neck and shoulders

    def test_every_academic_version_is_refused(self):
        for rel in ("FLAME2020/female_model.pkl", "FLAME2020/generic_model.pkl", "FLAME2020/male_model.pkl",
                    "FLAME2023/flame2023.pkl", "FLAME2023/flame2023_no_jaw.pkl"):
            with self.subTest(rel), self.assertRaisesRegex(conv.ConversionError, "Academic Model License"):
                conv.convert(self.dir / rel, Path(tempfile.mkdtemp()) / "x.safetensors")


if __name__ == "__main__":
    unittest.main()
