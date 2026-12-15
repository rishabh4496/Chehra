"""Model allowlist verifier: install, offline import, SBOM and notices.

Only `approved` registry entries with an exact SHA-256 and size can reach the
install directory. Files land under a temporary name and are renamed only after
size, hash and format checks pass, so a failed or interrupted transfer never looks installed.
"""

import argparse
import hashlib
import http.client
import json
import os
import re
import shutil
import stat
import sys
import tempfile
import urllib.parse
import urllib.request
from contextlib import contextmanager
from pathlib import Path

from model_security import (
    FORMAT_LIMITS, MANIFEST_LIMIT, VerificationError, bounded_read,
    inspect_artifact, regular_stat, unique_json, verified_manifest,
)

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = ROOT / "registry" / "models.json"
DEFAULT_DEST = ROOT / "models" / "weights"
STATUSES = {"approved", "quarantined", "rejected"}
# Permissive licenses that allow commercial use and redistribution. Anything else is never approvable.
APPROVABLE_SPDX = {"Apache-2.0", "MIT", "BSD-2-Clause", "BSD-3-Clause", "CC-BY-4.0"}
LOOPBACK = {"127.0.0.1", "localhost", "::1"}
SPACE_MARGIN = 64 * 1024 * 1024
CHUNK = 1024 * 1024
TIMEOUT = 60
WINDOWS_DEVICE = re.compile(r"(?:CON|PRN|AUX|NUL|COM[0-9]|LPT[0-9])(?:\.|$)", re.IGNORECASE)


class RegistryError(Exception):
    pass


def validate(registry):
    """Reject malformed or unsafe registry data before any network or disk use."""
    if (not isinstance(registry, dict) or not isinstance(registry.get("registry_version"), str)
            or not isinstance(registry.get("artifacts"), list)):
        raise RegistryError("expected a versioned artifacts list")
    ids, filenames, hashes, restricted_hashes = set(), set(), set(), set()
    for entry in registry["artifacts"]:
        if not isinstance(entry, dict):
            raise RegistryError("artifact must be an object")
        aid = entry.get("id")
        if not isinstance(aid, str) or not aid or aid in ids:
            raise RegistryError("missing or duplicate artifact id")
        ids.add(aid)
        status = entry.get("status")
        if not isinstance(status, str) or status not in STATUSES:
            raise RegistryError(f"{aid}: invalid status")
        license_info = entry.get("license")
        evidence = license_info.get("evidence") if isinstance(license_info, dict) else None
        if (not isinstance(entry.get("reason"), str) or not entry["reason"]
                or not isinstance(evidence, list) or not evidence
                or any(not isinstance(item, str) or not item for item in evidence)):
            raise RegistryError(f"{aid}: reason and license evidence are required")
        if status != "approved":
            if isinstance(entry.get("sha256"), str):
                restricted_hashes.add(entry["sha256"].lower())
            continue
        local_only = entry.get("distribution") == "local-only"
        if entry.get("distribution") not in (None, "local-only"):
            raise RegistryError(f"{aid}: invalid distribution mode")
        if local_only and entry.get("source_url") is not None:
            raise RegistryError(f"{aid}: local-only artifacts cannot have a download URL")
        for key in ("revision", "sha256", "filename", "format", "backend",
                    "fallback", "name", "supplier", "attribution"):
            if not isinstance(entry.get(key), str) or not entry[key]:
                raise RegistryError(f"{aid}: approved entry missing {key}")
        sha = entry["sha256"]
        if not re.fullmatch(r"[0-9a-f]{64}", sha) or sha in hashes:
            raise RegistryError(f"{aid}: expected a unique lowercase SHA-256 pin")
        hashes.add(sha)
        spdx = license_info.get("spdx")
        if not isinstance(spdx, str) or spdx not in APPROVABLE_SPDX:
            raise RegistryError(f"{aid}: license is not approvable")
        filename = entry["filename"]
        if (not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,119}", filename)
                or WINDOWS_DEVICE.match(filename) or filename.casefold() in filenames):
            raise RegistryError(f"{aid}: unsafe or duplicate filename")
        filenames.add(filename.casefold())
        limit = FORMAT_LIMITS.get(Path(filename).suffix)
        if not limit:
            raise RegistryError(f"{aid}: unsupported artifact type; pickle is forbidden")
        size = entry.get("size")
        if type(size) is not int or not 0 < size <= limit:
            raise RegistryError(f"{aid}: size exceeds format limits or is invalid")
        if not local_only:
            if not isinstance(entry.get("source_url"), str):
                raise RegistryError(f"{aid}: approved entry missing source_url")
            url = urllib.parse.urlsplit(entry["source_url"])
            if (not url.hostname or url.username is not None or url.password is not None or url.fragment
                    or (url.scheme != "https" and not (url.scheme == "http" and url.hostname in LOOPBACK))):
                raise RegistryError(f"{aid}: source must be https without credentials or fragments")
    if hashes & restricted_hashes:
        raise RegistryError("approved hash also appears on a restricted artifact")
    return registry


def load(path=REGISTRY, *, signature=None, allowed_signers=None, require_signature=False):
    path = Path(path)
    if require_signature or signature is not None or allowed_signers is not None:
        data = verified_manifest(path, signature, allowed_signers)
    else:
        data = bounded_read(path, MANIFEST_LIMIT)
    return validate(unique_json(data))


def approved(registry):
    return [e for e in registry["artifacts"] if e["status"] == "approved"]


def pick(registry, ids):
    """Return approved entries for ids (all approved when ids is empty); refuse anything else."""
    by_id = {e["id"]: e for e in registry["artifacts"]}
    if not ids:
        return approved(registry)
    chosen = []
    for aid in ids:
        entry = by_id.get(aid)
        if entry is None:
            raise VerificationError(f"{aid}: not in the registry")
        if entry["status"] != "approved":
            raise VerificationError(f"{aid}: {entry['status']}, not approved: {entry['reason']}")
        chosen.append(entry)
    return chosen


def file_sha256(handle, size):
    digest = hashlib.sha256()
    remaining = size
    while remaining:
        block = handle.read(min(CHUNK, remaining))
        if not block:
            raise VerificationError("artifact was truncated")
        digest.update(block)
        remaining -= len(block)
    if handle.read(1):
        raise VerificationError("artifact exceeds its pinned size")
    return digest.hexdigest()


def _check_space(dest, needed):
    free = shutil.disk_usage(dest).free
    if free < needed + SPACE_MARGIN:
        raise VerificationError(f"insufficient disk space in {dest}: need {needed + SPACE_MARGIN} bytes, {free} free")


@contextmanager
def destination_lock(dest, filename):
    dest.mkdir(parents=True, exist_ok=True)
    info = dest.lstat()
    if not stat.S_ISDIR(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise VerificationError("install destination must be a regular directory")
    lock = dest / f".{filename}.lock"
    try:
        lock.mkdir()
    except FileExistsError as exc:
        raise VerificationError(f"{filename}: another install is active or left a stale lock") from exc
    try:
        yield
    finally:
        lock.rmdir()


def _verify(path, entry):
    info = regular_stat(path)
    if info is None or info.st_size != entry["size"]:
        raise VerificationError(f"{entry['id']}: pinned size differs")
    with path.open("rb") as handle:
        if file_sha256(handle, entry["size"]) != entry["sha256"]:
            raise VerificationError(f"{entry['id']}: checksum failed")
        inspect_artifact(handle, entry["filename"], entry["size"])


def _quarantine(path, dest, filename):
    held = dest / f".{filename}.quarantine"
    # Replace the prior incident for this artifact to keep storage bounded.
    # Replacing the directory entry never writes through an existing link.
    os.replace(path, held)


def _present(entry, dest):
    target = dest / entry["filename"]
    if regular_stat(target) is None:
        return False
    try:
        _verify(target, entry)
    except VerificationError:
        _quarantine(target, dest, entry["filename"])
        return False
    return True


def _commit(part, entry, dest):
    try:
        _verify(part, entry)
    except VerificationError as exc:
        _quarantine(part, dest, entry["filename"])
        raise VerificationError(f"{exc}; file quarantined") from exc
    os.replace(part, dest / entry["filename"])


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise VerificationError(f"download redirect refused (HTTP {code})")


def install(entry, dest, skip_local_only=False):
    """Download one validated registry entry with strict range and hash checks."""
    if entry["status"] != "approved":
        raise VerificationError(f"{entry['id']}: not approved")
    dest = Path(dest)
    filename, size = entry["filename"], entry["size"]
    with destination_lock(dest, filename):
        existed = regular_stat(dest / filename) is not None
        if _present(entry, dest):
            return "present"
        note = "; the existing file failed verification and was quarantined" if existed else ""
        if entry.get("distribution") == "local-only":
            if skip_local_only:  # install-all must not fail on a file that can only be imported offline
                return f"local-only, not downloaded; import it offline{note}"
            raise VerificationError(f"{entry['id']}: import the approved local file offline{note}")
        part = dest / f".{filename}.{entry['sha256']}.part"
        info = regular_stat(part)
        have = info.st_size if info else 0
        if have >= size:
            try:
                _commit(part, entry, dest)
                return "installed"
            except VerificationError:
                have = 0  # The invalid complete partial was quarantined.
        _check_space(dest, size - have)
        request = urllib.request.Request(entry["source_url"], headers={
            "User-Agent": "chehra-model-verifier", "Accept-Encoding": "identity"})
        if have:
            request.add_header("Range", f"bytes={have}-")
        opener = urllib.request.build_opener(NoRedirect())
        with opener.open(request, timeout=TIMEOUT) as response:
            if response.status == 200:
                have = 0  # A full response replaces the previous partial.
                if response.headers.get_all("Content-Range"):
                    raise VerificationError("unexpected Content-Range on full response")
            elif (response.status != 206 or not have
                    or response.headers.get_all("Content-Range") != [f"bytes {have}-{size - 1}/{size}"]):
                raise VerificationError("invalid download status or Content-Range")
            encoding = response.headers.get_all("Content-Encoding", [])
            if encoding not in ([], ["identity"]):
                raise VerificationError("unexpected download Content-Encoding")
            lengths = response.headers.get_all("Content-Length", [])
            if lengths and lengths != [str(size - have)]:
                raise VerificationError("download Content-Length differs from pinned range")
            written = have
            with part.open("ab" if have else "wb") as out:
                while block := response.read(min(CHUNK, size - written + 1)):
                    if len(block) > size - written:
                        raise VerificationError(f"{entry['id']}: server exceeded pinned size")
                    out.write(block)
                    written += len(block)
        if written < size:
            raise VerificationError(f"{entry['id']}: transfer stopped at {written} of {size} bytes; rerun to resume")
        _commit(part, entry, dest)
        return "installed"


def import_file(registry, source, dest):
    """Offline import from a validated registry. Do not copy unknown or held bytes."""
    source, dest = Path(source), Path(dest)
    info = regular_stat(source)
    if info is None:
        raise VerificationError(f"{source.name}: file does not exist")
    candidates = [e for e in registry["artifacts"] if e.get("sha256") and e.get("size") == info.st_size]
    if not candidates:
        raise VerificationError(f"{source.name}: size not in the registry; import refused")
    with source.open("rb") as handle:
        digest = file_sha256(handle, info.st_size)
        matches = [e for e in candidates if e["sha256"] == digest]
        entry = next((e for e in matches if e["status"] == "approved"), None)
        if entry is None:
            status = f"registered as {matches[0]['status']}" if matches else "not in the registry"
            raise VerificationError(f"{source.name}: {status}; import refused")
        with destination_lock(dest, entry["filename"]):
            if _present(entry, dest):
                return entry, "present"
            _check_space(dest, entry["size"])
            handle.seek(0)
            with tempfile.NamedTemporaryFile(dir=dest, prefix=".offline-", delete=False) as out:
                part = Path(out.name)
                try:
                    remaining = entry["size"]
                    while remaining and (block := handle.read(min(CHUNK, remaining))):
                        out.write(block)
                        remaining -= len(block)
                    if handle.read(1):
                        raise VerificationError("local artifact grew during import")
                except (OSError, VerificationError):
                    out.close()
                    part.unlink(missing_ok=True)
                    raise
            try:
                _commit(part, entry, dest)
            finally:
                part.unlink(missing_ok=True)
        return entry, "installed"


def sbom(registry):
    """CycloneDX 1.5 BOM of the approved artifacts (what an install may contain)."""
    components = []
    for e in approved(registry):
        components.append({
            "type": "machine-learning-model" if e.get("kind") == "model" else "data",
            "bom-ref": e["id"],
            "name": e["name"],
            "version": e["revision"],
            "supplier": {"name": e["supplier"]},
            "hashes": [{"alg": "SHA-256", "content": e["sha256"]}],
            "licenses": [{"license": {"id": e["license"]["spdx"]}}],
            "externalReferences": ([{"type": "distribution", "url": e["source_url"]}] if e.get("source_url") else [])
            + [{"type": "license", "url": u} for u in e["license"]["evidence"]],
            "properties": [
                {"name": "chehra:filename", "value": e["filename"]},
                {"name": "chehra:size", "value": str(e["size"])},
                {"name": "chehra:format", "value": e["format"]},
                {"name": "chehra:backend", "value": e["backend"]},
            ],
        })
    return {"bomFormat": "CycloneDX", "specVersion": "1.5", "version": 1,
            "metadata": {"component": {"type": "application", "name": "Chehra model allowlist",
                                       "version": registry["registry_version"]}},
            "components": components}


def notices(registry):
    lines = ["# Third-party notices", "",
             "Generated by `python scripts/models.py notices` from [registry/models.json](registry/models.json). "
             "Lists approved artifacts, including offline-only imports. Chehra's own code is MIT; "
             "these artifacts keep their own terms.", ""]
    for e in approved(registry):
        lines += [f"## {e['name']}", "",
                  f"- File: `{e['filename']}` ({e['size']} bytes), SHA-256 `{e['sha256']}`",
                  f"- Source: {e.get('source_url') or 'Local offline import only'}",
                  f"- Revision: {e['revision']}",
                  f"- License: {e['license']['spdx']}; full text in [LICENSES/{e['license']['spdx']}.txt]"
                  f"(LICENSES/{e['license']['spdx']}.txt)",
                  f"- Attribution: {e['attribution']}",
                  f"- Evidence: {', '.join(e['license']['evidence'])}", ""]
        if e.get("distribution") == "local-only":
            lines += [f"- Terms and changes: {e.get('data_terms', '')}", ""]
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--registry", default=REGISTRY, type=Path)
    parser.add_argument("--signature", type=Path, help="detached OpenSSH manifest signature")
    parser.add_argument("--allowed-signers", type=Path, help="operator-provisioned trusted signers file")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_install = sub.add_parser("install", help="download approved artifacts (all when no id given)")
    p_install.add_argument("ids", nargs="*")
    p_install.add_argument("--dest", default=DEFAULT_DEST, type=Path)
    p_import = sub.add_parser("import", help="verify and install local files offline")
    p_import.add_argument("files", nargs="+", type=Path)
    p_import.add_argument("--dest", default=DEFAULT_DEST, type=Path)
    sub.add_parser("check", help="validate the registry schema (and signature if supplied)")
    sub.add_parser("sbom", help="print the CycloneDX SBOM")
    sub.add_parser("notices", help="print third-party notices")
    args = parser.parse_args(argv)
    try:
        registry = load(args.registry, signature=args.signature, allowed_signers=args.allowed_signers,
                        require_signature=args.cmd in {"install", "import"})
        if args.cmd == "install":
            for entry in pick(registry, args.ids):
                print(f"{entry['id']}: {install(entry, args.dest, skip_local_only=not args.ids)}")
        elif args.cmd == "import":
            for path in args.files:
                entry, result = import_file(registry, path, args.dest)
                print(f"{entry['id']}: {result}")
        elif args.cmd == "check":
            print(f"{len(approved(registry))} approved of {len(registry['artifacts'])} audited")
        elif args.cmd == "sbom":
            print(json.dumps(sbom(registry), indent=2))
        else:
            print(notices(registry))
    except (RegistryError, VerificationError, OSError, ValueError, http.client.HTTPException) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
