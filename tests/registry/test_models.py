import contextlib
import copy
import hashlib
import io
import json
import subprocess
import sys
import tempfile
import threading
import unittest
import zipfile
from unittest import mock
from collections import namedtuple
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import models  # noqa: E402

def task_bytes(payload, name="model.tflite", compression=zipfile.ZIP_STORED):
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w", compression=compression) as bundle:
        bundle.writestr(name, b"\x1c\x00\x00\x00TFL3" + payload)
    return data.getvalue()


GOOD = task_bytes(b"approved-bytes-" * 4096)
OTHER = task_bytes(b"other-bytes-" * 512)


class FixtureServer(ThreadingHTTPServer):
    """Serves in-memory bytes; can honour Range, corrupt, or cut the first response short."""

    def __init__(self):
        super().__init__(("127.0.0.1", 0), Handler)
        self.files, self.requests = {}, []
        self.honour_range, self.cut_first = True, None
        self.content_range = None
        self.redirect = None


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        server = self.server
        server.requests.append((self.path, self.headers.get("Range")))
        if server.redirect and self.path == "/good":
            self.send_response(302)
            self.send_header("Location", server.redirect)
            self.end_headers()
            return
        body = server.files.get(self.path)
        if body is None:
            self.send_error(404)
            return
        start = 0
        rng = self.headers.get("Range")
        if rng and server.honour_range:
            start = int(rng.split("=")[1].split("-")[0])
            self.send_response(206)
            self.send_header("Content-Range", server.content_range or f"bytes {start}-{len(body) - 1}/{len(body)}")
        else:
            self.send_response(200)
        self.send_header("Content-Length", str(len(body) - start))
        self.end_headers()
        payload = body[start:]
        if server.cut_first is not None:
            payload, server.cut_first = payload[:server.cut_first], None
        self.wfile.write(payload)

    def log_message(self, *args):
        pass


def entry(aid, body, url, status="approved", spdx="Apache-2.0"):
    return {"id": aid, "name": aid, "status": status, "reason": "test fixture", "kind": "model",
            "supplier": "test", "source_url": url, "revision": "r1", "filename": f"{aid}.task",
            "sha256": hashlib.sha256(body).hexdigest(), "size": len(body),
            "license": {"spdx": spdx, "evidence": ["https://example.invalid/license"]},
            "format": "MediaPipe Tasks bundle", "backend": "none", "fallback": "none", "attribution": "test"}


class VerifierTests(unittest.TestCase):
    def setUp(self):
        self.server = FixtureServer()
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        base = f"http://127.0.0.1:{self.server.server_port}"
        self.server.files = {"/good": GOOD, "/quarantined": OTHER, "/rejected": OTHER + b"x"}
        self.registry = models.validate({"registry_version": "test", "artifacts": [
            entry("good", GOOD, base + "/good"),
            entry("held", OTHER, base + "/quarantined", status="quarantined"),
            entry("nc", OTHER + b"x", base + "/rejected", status="rejected", spdx="CC-BY-NC-4.0"),
        ]})
        self.dest = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(self.dest, ignore_errors=True))

    def good(self):
        return self.registry["artifacts"][0]

    def partial(self):
        return self.dest / f".good.task.{self.good()['sha256']}.part"

    def leftovers(self):
        return sorted(p.name for p in self.dest.iterdir())

    def test_clean_install_downloads_only_approved(self):
        for e in models.pick(self.registry, []):
            self.assertEqual(models.install(e, self.dest), "installed")
        self.assertEqual([p for p, _ in self.server.requests], ["/good"])
        self.assertEqual(self.leftovers(), ["good.task"])
        self.assertEqual((self.dest / "good.task").read_bytes(), GOOD)

    def test_unapproved_and_unknown_ids_refused(self):
        for aid in ("held", "nc", "missing"):
            with self.subTest(aid=aid), self.assertRaises(models.VerificationError):
                models.pick(self.registry, [aid])
        with self.assertRaises(models.VerificationError):
            models.install(self.registry["artifacts"][1], self.dest)
        self.assertEqual(self.server.requests, [])

    def test_corrupted_download_quarantined(self):
        self.server.files["/good"] = GOOD[:-1] + b"!"
        with self.assertRaisesRegex(models.VerificationError, "checksum failed"):
            models.install(self.good(), self.dest)
        self.assertEqual(self.leftovers(), [".good.task.quarantine"])

    def test_interrupted_download_resumes_with_range(self):
        self.server.cut_first = len(GOOD) // 3
        with self.assertRaisesRegex(models.VerificationError, "rerun to resume"):
            models.install(self.good(), self.dest)
        self.assertEqual(self.leftovers(), [self.partial().name])
        self.assertEqual(models.install(self.good(), self.dest), "installed")
        self.assertEqual(self.server.requests[-1][1], f"bytes={len(GOOD) // 3}-")
        self.assertEqual(self.leftovers(), ["good.task"])
        self.assertEqual((self.dest / "good.task").read_bytes(), GOOD)

    def test_wrong_content_range_fails_closed(self):
        partial = self.partial()
        partial.write_bytes(GOOD[:100])
        self.server.content_range = f"bytes 0-{len(GOOD) - 1}/{len(GOOD)}"
        with self.assertRaisesRegex(models.VerificationError, "Content-Range"):
            models.install(self.good(), self.dest)
        self.assertEqual(partial.read_bytes(), GOOD[:100])
        self.assertFalse((self.dest / "good.task").exists())

    def test_unsigned_cli_has_no_side_effect(self):
        registry = self.dest / "registry.json"
        registry.write_text(json.dumps(self.registry), encoding="utf-8")
        dest = self.dest / "install"
        result = subprocess.run(
            [sys.executable, str(ROOT / "scripts/models.py"), "--registry", str(registry),
             "install", "good", "--dest", str(dest)],
            capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertFalse(dest.exists())
        self.assertEqual(self.server.requests, [])

    def test_approved_pickle_filename_is_rejected(self):
        candidate = dict(self.good(), filename="unsafe.pt")
        with self.assertRaises(models.RegistryError):
            models.validate({"registry_version": "test", "artifacts": [candidate]})

    def test_resume_restarts_when_server_ignores_range(self):
        self.server.honour_range = False
        self.partial().write_bytes(GOOD[:100])
        self.assertEqual(models.install(self.good(), self.dest), "installed")
        self.assertEqual((self.dest / "good.task").read_bytes(), GOOD)

    def test_corrupt_complete_partial_is_redownloaded(self):
        self.partial().write_bytes(b"\0" * len(GOOD))
        self.assertEqual(models.install(self.good(), self.dest), "installed")
        self.assertEqual(self.server.requests[-1][1], None)

    def test_already_installed_is_not_downloaded_again(self):
        models.install(self.good(), self.dest)
        self.assertEqual(models.install(self.good(), self.dest), "present")
        self.assertEqual(len(self.server.requests), 1)

    def test_redirect_is_refused_without_following(self):
        self.server.redirect = "/quarantined"
        with self.assertRaisesRegex(models.VerificationError, "redirect refused"):
            models.install(self.good(), self.dest)
        self.assertEqual(self.server.requests, [("/good", None)])
        self.assertEqual(self.leftovers(), [])

    def test_approved_hash_cannot_alias_quarantined_bytes(self):
        duplicate = dict(self.good(), id="held", status="quarantined")
        with self.assertRaisesRegex(models.RegistryError, "restricted"):
            models.validate({"registry_version": "test", "artifacts": [self.good(), duplicate]})

    def test_busy_destination_fails_before_network(self):
        (self.dest / ".good.task.lock").mkdir()
        with self.assertRaisesRegex(models.VerificationError, "active or left a stale lock"):
            models.install(self.good(), self.dest)
        self.assertEqual(self.server.requests, [])

    def test_pinned_unsafe_archive_quarantined(self):
        invalid = task_bytes(b"fixture", name="../model.tflite")
        malformed = entry("archive", invalid, self.good()["source_url"])
        self.server.files["/good"] = invalid
        with self.assertRaisesRegex(models.VerificationError, "unsafe task ZIP member"):
            models.install(malformed, self.dest)
        self.assertEqual(self.leftovers(), [".archive.task.quarantine"])
        self.assertEqual((self.dest / ".archive.task.quarantine").read_bytes(), invalid)

    def test_insufficient_disk_space_fails_before_download(self):
        usage = namedtuple("usage", "total used free")(10, 10, 0)
        with mock.patch.object(models.shutil, "disk_usage", return_value=usage):
            with self.assertRaisesRegex(models.VerificationError, "disk space"):
                models.install(self.good(), self.dest)
        self.assertEqual(self.server.requests, [])

    def test_offline_import(self):
        source = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(source, ignore_errors=True))
        (source / "renamed.task").write_bytes(GOOD)
        (source / "held.bin").write_bytes(OTHER)
        (source / "unknown.bin").write_bytes(b"unknown")
        e, result = models.import_file(self.registry, source / "renamed.task", self.dest)
        self.assertEqual((e["id"], result), ("good", "installed"))
        with self.assertRaisesRegex(models.VerificationError, "quarantined"):
            models.import_file(self.registry, source / "held.bin", self.dest)
        with self.assertRaisesRegex(models.VerificationError, "not in the registry"):
            models.import_file(self.registry, source / "unknown.bin", self.dest)
        self.assertEqual(self.leftovers(), ["good.task"])
        self.assertEqual(self.server.requests, [])

    def test_local_only_requires_pinned_offline_import(self):
        local = dict(self.good(), distribution="local-only", source_url=None)
        models.validate({"registry_version": "test", "artifacts": [local]})
        with self.assertRaisesRegex(models.VerificationError, "offline"):
            models.install(local, self.dest)
        source = Path(tempfile.mkdtemp()) / "source.task"
        self.addCleanup(lambda: __import__("shutil").rmtree(source.parent, ignore_errors=True))
        source.write_bytes(GOOD)
        registry = {"registry_version": "test", "artifacts": [local]}
        self.assertEqual(models.import_file(registry, source, self.dest)[1], "installed")
        self.assertEqual(models.install(local, self.dest), "present")
        self.assertEqual(self.server.requests, [])
        local["source_url"] = "https://example.com/model.task"
        with self.assertRaisesRegex(models.RegistryError, "local-only"):
            models.validate(registry)

    def test_install_all_skips_absent_local_only_entries(self):
        local = dict(entry("local", OTHER, None), distribution="local-only")
        registry = models.validate({"registry_version": "test", "artifacts": [self.good(), local]})
        out = io.StringIO()
        with mock.patch.object(models, "load", return_value=registry), contextlib.redirect_stdout(out):
            code = models.main(["install", "--dest", str(self.dest)])
        self.assertEqual(code, 0)
        self.assertIn("local: local-only, not downloaded", out.getvalue())
        self.assertEqual([p for p, _ in self.server.requests], ["/good"])
        self.assertEqual(self.leftovers(), ["good.task"])
        with mock.patch.object(models, "load", return_value=registry), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(models.main(["install", "local", "--dest", str(self.dest)]), 1)  # an explicit id still refuses to download
        self.assertEqual([p for p, _ in self.server.requests], ["/good"])
        (self.dest / "local.task").write_bytes(b"corrupt")  # a corrupt local file is quarantined and the user is told
        out = io.StringIO()
        with mock.patch.object(models, "load", return_value=registry), contextlib.redirect_stdout(out):
            self.assertEqual(models.main(["install", "--dest", str(self.dest)]), 0)
        self.assertIn("failed verification and was quarantined", out.getvalue())
        self.assertFalse((self.dest / "local.task").exists())
        (self.dest / "local.task").write_bytes(b"corrupt")  # an explicit id fails and says so too
        err = io.StringIO()
        with mock.patch.object(models, "load", return_value=registry), contextlib.redirect_stderr(err):
            self.assertEqual(models.main(["install", "local", "--dest", str(self.dest)]), 1)
        self.assertIn("failed verification and was quarantined", err.getvalue())

    def test_validation_rejects_unsafe_approvals(self):
        base = self.good()
        cases = {"spdx": ("license", {"spdx": "CC-BY-NC-4.0", "evidence": ["x"]}),
                 "hash": ("sha256", "ABC"), "size": ("size", 0),
                 "path": ("filename", "../escape.bin"),
                 "http": ("source_url", "http://example.com/model.bin"),
                 "revision": ("revision", "")}
        for name, (key, value) in cases.items():
            bad = copy.deepcopy(base)
            bad[key] = value
            with self.subTest(name), self.assertRaises(models.RegistryError):
                models.validate({"registry_version": "test", "artifacts": [bad]})
        with self.assertRaises(models.RegistryError):
            models.validate({"registry_version": "test", "artifacts": [base, base]})


class CommittedRegistryTests(unittest.TestCase):
    def setUp(self):
        self.registry = models.load()

    def test_every_section_3_artifact_is_audited(self):
        ids = {e["id"] for e in self.registry["artifacts"]}
        for aid in ("mediapipe-face-landmarker", "mediapipe-hand-landmarker", "flame-2023-open",
                    "sam2.1-hiera-small", "depth-anything-v2-small", "raft-small-c-t-v2",
                    "raft-large-c-t-skht-v2", "birefnet-dis", "cotracker3", "vggt-1b",
                    "vggt-1b-commercial", "adaface", "realesrgan-x4plus", "groundingdino-swint-ogc",
                    "vitmatte"):
            self.assertIn(aid, ids)

    def test_noncommercial_and_unknown_never_approved(self):
        for e in self.registry["artifacts"]:
            spdx = e["license"].get("spdx") or ""
            if "NC" in spdx or spdx in ("", "NOASSERTION", "LicenseRef-unknown") or spdx.startswith("LicenseRef"):
                self.assertNotEqual(e["status"], "approved", e["id"])
        approved = {e["id"] for e in models.approved(self.registry)}
        self.assertTrue(approved.isdisjoint({"cotracker3", "vggt-1b", "adaface", "flame-2023-open",
                                            "sam2.1-hiera-small"}))

    def test_generated_sbom_and_notices_are_current(self):
        sbom = json.loads((ROOT / "registry" / "sbom.cdx.json").read_text(encoding="utf-8"))
        self.assertEqual(sbom, models.sbom(self.registry))
        self.assertEqual({c["bom-ref"] for c in sbom["components"]},
                         {e["id"] for e in models.approved(self.registry)})
        notices = (ROOT / "THIRD_PARTY_NOTICES.md").read_text(encoding="utf-8")
        self.assertEqual(notices.strip(), models.notices(self.registry).strip())
        for e in models.approved(self.registry):
            self.assertTrue((ROOT / "LICENSES" / f"{e['license']['spdx']}.txt").is_file())


if __name__ == "__main__":
    unittest.main()
