import hashlib
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import runtime_lock as lock

ALLOWED = {"Apache-2.0", "MIT", "MIT-0", "MIT-CMU", "BSD-3-Clause", "Apache-2.0 OR BSD-2-Clause", "MPL-2.0",
           "LicenseRef-Matplotlib", "Apache-2.0 AND LGPL-2.1-or-later",
           "BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0"}


class RuntimeLockTests(unittest.TestCase):
    def test_every_pin_is_exact_hashed_and_reviewed(self):
        packages = lock.entries()
        self.assertGreaterEqual(len(packages), 19)
        for p in packages:
            self.assertRegex(p["sha256"], lock.HEX64)
            self.assertRegex(p["version"], r"^\d+(\.\d+)*$")
            self.assertGreater(p["size"], 0)
            self.assertIn(p["license"], ALLOWED, p["name"])
            self.assertTrue(p["filename"].endswith(("win_amd64.whl", "any.whl")), p["filename"])
        names = [p["name"] for p in packages]
        self.assertEqual(len(names), len(set(names)))
        for needed in ("mediapipe", "numpy", "pillow"):
            self.assertIn(needed, names)

    def test_committed_outputs_match_the_lock(self):
        self.assertEqual((ROOT / "registry/python-runtime-requirements.txt").read_text(encoding="utf-8").replace("\r\n", "\n"),
                         lock.requirements())
        self.assertEqual(json.loads((ROOT / "registry/python-runtime.sbom.cdx.json").read_text(encoding="utf-8")), lock.sbom())
        self.assertEqual((ROOT / "THIRD_PARTY_RUNTIME_NOTICES.md").read_text(encoding="utf-8").replace("\r\n", "\n"),
                         lock.notices())

    def test_verify_rejects_tampered_extra_and_missing_wheels(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            for p in lock.entries():  # same names, wrong bytes: size or hash must differ
                (folder / p["filename"]).write_bytes(b"x" * p["size"])
            problems = lock.verify(folder)
            self.assertEqual(len(problems), len(lock.entries()))
            self.assertTrue(all("differs" in x for x in problems))
            (folder / "evil-1.0-py3-none-any.whl").write_bytes(b"x")
            self.assertTrue(any("not in the lock" in x for x in lock.verify(folder)))
            shutil.rmtree(folder)
            folder.mkdir()
            self.assertTrue(all("missing" in x for x in lock.verify(folder)))

    def test_unreviewed_package_cannot_be_locked(self):
        import zipfile
        with tempfile.TemporaryDirectory() as tmp:
            wheel = Path(tmp) / "newpkg-1.0-py3-none-any.whl"
            with zipfile.ZipFile(wheel, "w") as z:
                z.writestr("newpkg-1.0.dist-info/METADATA", "Name: newpkg\nVersion: 1.0\n")
            with self.assertRaisesRegex(ValueError, "no reviewed licence"):
                lock.generate(tmp)


if __name__ == "__main__":
    unittest.main()
