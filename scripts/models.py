"""Model allowlist verifier: install, offline import, SBOM and notices.

Only `approved` registry entries with an exact SHA-256 and size can reach the
install directory. Files land under a temporary name and are renamed only after
size and hash match, so a failed or interrupted transfer never looks installed.
"""

import argparse
import hashlib
import http.client
import json
import os
import re
import shutil
import sys
import urllib.parse
import urllib.request
from pathlib import Path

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


class RegistryError(Exception):
    pass


class VerificationError(Exception):
    pass


def validate(registry):
    """Reject malformed or unsafe registry data before any network or disk use."""
    seen = set()
    for entry in registry["artifacts"]:
        aid = entry.get("id")
        if not aid or aid in seen:
            raise RegistryError(f"missing or duplicate id: {aid!r}")
        seen.add(aid)
        if entry.get("status") not in STATUSES:
            raise RegistryError(f"{aid}: bad status {entry.get('status')!r}")
        if not entry.get("reason") or not entry.get("license", {}).get("evidence"):
            raise RegistryError(f"{aid}: reason and license evidence are required")
        if entry["status"] != "approved":
            continue
        for key in ("source_url", "revision", "sha256", "size", "filename", "format", "backend", "fallback"):
            if not entry.get(key):
                raise RegistryError(f"{aid}: approved entry missing {key}")
        if not re.fullmatch(r"[0-9a-f]{64}", entry["sha256"]):
            raise RegistryError(f"{aid}: sha256 must be 64 lowercase hex characters")
        if not isinstance(entry["size"], int) or entry["size"] <= 0:
            raise RegistryError(f"{aid}: size must be a positive integer")
        if entry["license"].get("spdx") not in APPROVABLE_SPDX:
            raise RegistryError(f"{aid}: license {entry['license'].get('spdx')!r} is not approvable")
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", entry["filename"]):
            raise RegistryError(f"{aid}: unsafe filename")
        url = urllib.parse.urlparse(entry["source_url"])
        if url.scheme != "https" and not (url.scheme == "http" and url.hostname in LOOPBACK):
            raise RegistryError(f"{aid}: source must be https")
    return registry


def load(path=REGISTRY):
    with open(path, encoding="utf-8") as handle:
        return validate(json.load(handle))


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


def file_sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(CHUNK), b""):
            digest.update(block)
    return digest.hexdigest()


def is_installed(entry, dest):
    target = Path(dest) / entry["filename"]
    return target.is_file() and target.stat().st_size == entry["size"] and file_sha256(target) == entry["sha256"]


def _check_space(dest, needed):
    free = shutil.disk_usage(dest).free
    if free < needed + SPACE_MARGIN:
        raise VerificationError(f"insufficient disk space in {dest}: need {needed + SPACE_MARGIN} bytes, {free} free")


def _commit(part, entry, dest):
    """Verify the temporary file and atomically move it into place, or delete it."""
    size = part.stat().st_size
    digest = file_sha256(part)
    if size != entry["size"] or digest != entry["sha256"]:
        part.unlink()
        raise VerificationError(f"{entry['id']}: checksum failed (size {size}, sha256 {digest}); file discarded")
    os.replace(part, Path(dest) / entry["filename"])


def install(entry, dest, opener=urllib.request.urlopen):
    """Download one approved entry with resume. Returns 'present' or 'installed'."""
    if entry["status"] != "approved":
        raise VerificationError(f"{entry['id']}: not approved")
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    if is_installed(entry, dest):
        return "present"
    part = dest / f".{entry['filename']}.part"
    have = part.stat().st_size if part.exists() else 0
    if have > entry["size"]:
        part.unlink()
        have = 0
    if have == entry["size"]:
        try:
            _commit(part, entry, dest)
            return "installed"
        except VerificationError:
            have = 0  # complete but corrupt leftover was discarded; download afresh
    _check_space(dest, entry["size"] - have)
    request = urllib.request.Request(entry["source_url"], headers={"User-Agent": "chehra-model-verifier"})
    if have:
        request.add_header("Range", f"bytes={have}-")
    with opener(request, timeout=TIMEOUT) as response:
        if have and response.status != 206:
            have = 0  # server ignored the range: restart from zero
        with open(part, "ab" if have else "wb") as out:
            written = have
            for block in iter(lambda: response.read(CHUNK), b""):
                written += len(block)
                if written > entry["size"]:
                    raise VerificationError(f"{entry['id']}: server sent more than {entry['size']} bytes")
                out.write(block)
    if written < entry["size"]:
        # http.client returns short reads on a dropped connection; keep the part file for resume.
        raise VerificationError(f"{entry['id']}: transfer stopped at {written} of {entry['size']} bytes; rerun to resume")
    _commit(part, entry, dest)
    return "installed"


def import_file(registry, source, dest):
    """Offline import: accept a local file only if its hash matches an approved entry."""
    source = Path(source)
    digest = file_sha256(source)
    matches = [e for e in registry["artifacts"] if e.get("sha256") == digest]
    entry = next((e for e in matches if e["status"] == "approved"), None)
    if entry is None:
        status = f"registered as {matches[0]['status']} ({matches[0]['id']})" if matches else "not in the registry"
        raise VerificationError(f"{source.name}: sha256 {digest} {status}; import refused")
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    if is_installed(entry, dest):
        return entry, "present"
    _check_space(dest, entry["size"])
    part = dest / f".{entry['filename']}.part"
    shutil.copyfile(source, part)
    _commit(part, entry, dest)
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
            "externalReferences": [{"type": "distribution", "url": e["source_url"]}]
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
             "Lists only approved artifacts that an install may download. Chehra's own code is MIT; "
             "these artifacts keep their own terms.", ""]
    for e in approved(registry):
        lines += [f"## {e['name']}", "",
                  f"- File: `{e['filename']}` ({e['size']} bytes), SHA-256 `{e['sha256']}`",
                  f"- Source: {e['source_url']}",
                  f"- Revision: {e['revision']}",
                  f"- License: {e['license']['spdx']}; full text in [LICENSES/{e['license']['spdx']}.txt]"
                  f"(LICENSES/{e['license']['spdx']}.txt)",
                  f"- Attribution: {e['attribution']}",
                  f"- Evidence: {', '.join(e['license']['evidence'])}", ""]
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--registry", default=REGISTRY, type=Path)
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_install = sub.add_parser("install", help="download approved artifacts (all when no id given)")
    p_install.add_argument("ids", nargs="*")
    p_install.add_argument("--dest", default=DEFAULT_DEST, type=Path)
    p_import = sub.add_parser("import", help="verify and install local files offline")
    p_import.add_argument("files", nargs="+", type=Path)
    p_import.add_argument("--dest", default=DEFAULT_DEST, type=Path)
    sub.add_parser("check", help="validate the registry")
    sub.add_parser("sbom", help="print the CycloneDX SBOM")
    sub.add_parser("notices", help="print third-party notices")
    args = parser.parse_args(argv)
    try:
        registry = load(args.registry)
        if args.cmd == "install":
            for entry in pick(registry, args.ids):
                print(f"{entry['id']}: {install(entry, args.dest)}")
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
    except (RegistryError, VerificationError, OSError, http.client.HTTPException) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
