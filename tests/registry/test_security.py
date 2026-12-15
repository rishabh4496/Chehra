import json
import struct
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from test_models import GOOD, ROOT, entry, models, task_bytes

import model_security as security


def tensor_bytes(payload, descriptors=None):
    if descriptors is None:
        descriptors = {"sample": {"dtype": "F32", "shape": [1], "data_offsets": [0, 4]}}
    header = json.dumps(descriptors).encode()
    return len(header).to_bytes(8, "little") + header + payload


class SignedManifestTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        cls.root = Path(cls.temp.name)
        cls.keygen = security.ssh_keygen()
        if not cls.keygen:
            raise RuntimeError("required Stage 03 OpenSSH verifier is unavailable")
        key_path = cls.root / "test_key"
        subprocess.run([cls.keygen, "-q", "-t", "ed25519", "-N", "", "-f", str(key_path)],
                       check=True, capture_output=True, timeout=10)
        cls.signers = cls.root / "allowed_signers"
        public = key_path.with_suffix(".pub").read_text(encoding="ascii").split()[:2]
        cls.signers.write_text(f"{security.SIGNER} {' '.join(public)}\n", encoding="ascii")
        cls.key = key_path

    def sign(self, directory, registry, namespace=security.NAMESPACE):
        manifest = directory / "registry.json"
        manifest.write_bytes(json.dumps(registry).encode())
        subprocess.run([self.keygen, "-Y", "sign", "-n", namespace, "-f", str(self.key), str(manifest)],
                       check=True, capture_output=True, timeout=10)
        return manifest, manifest.with_suffix(".json.sig")

    def invoke(self, directory, manifest, signature, signers):
        source = directory / "input.asset"
        source.write_bytes(GOOD)
        dest = directory / "install"
        result = subprocess.run(
            [sys.executable, str(ROOT / "scripts/models.py"), "--registry", str(manifest), "--signature",
             str(signature), "--allowed-signers", str(signers), "import", str(source), "--dest", str(dest)],
            capture_output=True, text=True, timeout=15)
        return result, dest

    def test_real_signature_positive_negative_and_restricted(self):
        cases = ("good", "tampered", "wrong_namespace", "untrusted_signer", "restricted", "unknown")
        for case in cases:
            with self.subTest(case=case), tempfile.TemporaryDirectory(dir=self.root) as raw:
                directory = Path(raw)
                artifact = entry("good", GOOD, "https://example.invalid/task")
                if case == "restricted":
                    artifact.update(status="quarantined")
                registry = {"registry_version": "test", "artifacts": [] if case == "unknown" else [artifact]}
                namespace = "other-protocol" if case == "wrong_namespace" else security.NAMESPACE
                manifest, signature = self.sign(directory, registry, namespace)
                if case == "tampered":
                    manifest.write_bytes(manifest.read_bytes().replace(b"Task", b"task"))
                signers = self.signers
                if case == "untrusted_signer":
                    signers = directory / "untrusted_signers"
                    signers.write_text(self.signers.read_text().replace(security.SIGNER, "other-signer"))
                result, dest = self.invoke(directory, manifest, signature, signers)
                if case == "good":
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual((dest / "good.task").read_bytes(), GOOD)
                else:
                    self.assertEqual(result.returncode, 1, result.stderr)
                    expected = {"restricted": "quarantined", "unknown": "not in the registry"}
                    self.assertIn(expected.get(case, "signature verification failed"), result.stderr)
                    self.assertFalse(dest.exists())

    def test_missing_verifier_fails_closed(self):
        with tempfile.TemporaryDirectory(dir=self.root) as raw:
            manifest, signature = self.sign(Path(raw), {"registry_version": "test", "artifacts": []})
            with mock.patch.object(security, "ssh_keygen", return_value=None):
                with self.assertRaisesRegex(models.VerificationError, "required"):
                    models.load(manifest, signature=signature, allowed_signers=self.signers)


class ArtifactReaderTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.path = self.root / "input"
        self.dest = self.root / "dest"

    def fixture(self, body):
        self.path.write_bytes(body)
        return dict(entry("tensor", body, "https://example.invalid/tensor"),
                    filename="tensor.safetensors", format="safetensors")

    def test_safe_tensor_data_is_loaded_and_hash_checked(self):
        payload = struct.pack("<f", 2.5)
        body = tensor_bytes(payload)
        artifact = self.fixture(body)
        registry = models.validate({"registry_version": "test", "artifacts": [artifact]})
        _, result = models.import_file(registry, self.path, self.dest)
        self.assertEqual(result, "installed")
        installed = self.dest / artifact["filename"]
        self.assertEqual(security.load_tensor(installed, artifact, "sample"), ("F32", (1,), payload))
        installed.write_bytes(body[:-1] + bytes([body[-1] ^ 1]))
        with self.assertRaisesRegex(models.VerificationError, "checksum"):
            security.load_tensor(installed, artifact, "sample")

    def test_pinned_pickle_disguised_as_safetensors_is_quarantined(self):
        # Harmless pickle representation of an empty list. No pickle parser is invoked.
        candidate = self.fixture(b"\x80\x04]\x94.")
        registry = models.validate({"registry_version": "test", "artifacts": [candidate]})
        with self.assertRaisesRegex(models.VerificationError, "header length.*quarantined"):
            models.import_file(registry, self.path, self.dest)
        self.assertFalse((self.dest / candidate["filename"]).exists())
        self.assertTrue((self.dest / ".tensor.safetensors.quarantine").is_file())
        with self.assertRaisesRegex(models.VerificationError, "header length"):
            security.load_tensor(self.path, candidate, "sample")

    def test_invalid_tensor_offsets_and_metadata(self):
        descriptor = {"dtype": "F32", "shape": [1], "data_offsets": [0, 4]}
        cases = {
            "overlap": {"sample": descriptor, "overlap": descriptor},
            "gap": {"sample": dict(descriptor, data_offsets=[4, 8])},
            "metadata": {"sample": descriptor, "__metadata__": []},
            "rank": {"sample": dict(descriptor, shape=[1] * 33)},
        }
        for case, header in cases.items():
            with self.subTest(case=case):
                candidate = self.fixture(tensor_bytes(b"\0" * 8, header))
                with self.assertRaises(models.VerificationError):
                    security.load_tensor(self.path, candidate, "sample")

    def test_duplicate_and_nonfinite_json(self):
        for data in (b'{"k":0,"k":1}', b'{"k":NaN}'):
            with self.subTest(data=data), self.assertRaises(models.VerificationError):
                security.unique_json(data)

    def test_archive_limits_and_nested_or_nonmodel_members(self):
        cases = (
            (task_bytes(b"pk", "inner.zip"), security.TASK_LIMIT, "unsafe task ZIP member"),
            (task_bytes(b"\0" * 65536, compression=zipfile.ZIP_DEFLATED),
             security.TASK_LIMIT, "decompression limit"),
            (GOOD, len(GOOD) - 1, "artifact type or size"),
        )
        for body, limit, message in cases:
            with self.subTest(message=message):
                self.path.write_bytes(body)
                with (self.path.open("rb") as handle,
                      mock.patch.dict(security.FORMAT_LIMITS, {".task": limit}),
                      self.assertRaisesRegex(models.VerificationError, message)):
                    security.inspect_artifact(handle, "test.task", len(body))
        self.path.write_bytes(GOOD)
        with (self.path.open("rb") as handle, mock.patch.object(security, "ARCHIVE_ENTRIES", 0),
              self.assertRaisesRegex(models.VerificationError, "ZIP directory exceeds limits")):
            security.inspect_artifact(handle, "test.task", len(GOOD))


if __name__ == "__main__":
    unittest.main()
