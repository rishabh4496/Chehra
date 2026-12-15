"""Stage 18: Portable, versioned .faceset3d identity package with checksums, migration, and archive hardening."""

from __future__ import annotations

import hashlib
import io
import json
import math
import os
import re
import stat
import tempfile
import time
import zipfile
import zlib
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

import numpy as np
from PIL import Image, UnidentifiedImageError

import appearance as ap
import calibration as cal
import texture as tx

FACESET_FORMAT = "chehra-faceset3d"
CURRENT_VERSION = 2
MAX_ARCHIVE_BYTES = 512 * 1024 * 1024
MAX_MANIFEST_BYTES = 1024 * 1024
MAX_ENTRY_BYTES = 256 * 1024 * 1024
MAX_TOTAL_UNCOMPRESSED = 512 * 1024 * 1024
MAX_ENTRIES = 512
MAX_NPZ_ENTRIES = 32
MAX_COMPRESSION_RATIO = 100.0
MAX_VIEW_PIXELS = 24_000_000
HEX64 = re.compile(r"^[0-9a-f]{64}\Z")


class FacesetError(ValueError):
    """Raised on malformed, tampered, oversized, or path-unsafe .faceset3d packages."""


@dataclass(frozen=True)
class StoredView:
    view_id: str
    origin: str  # "original" | "synthetic"
    genuine: bool
    image_rgb: np.ndarray
    intrinsics: cal.CameraIntrinsics
    extrinsics: cal.CameraExtrinsics
    expression: np.ndarray
    confidence: float


@dataclass(frozen=True)
class FacesetPackage:
    version: int
    head_sha256: str
    shape: np.ndarray
    texture: tx.Texture
    appearance: ap.AppearanceMap | None
    views: tuple[StoredView, ...]
    provenance: dict
    model_versions: dict
    gaussian_state: dict


def _is_link(path: Path) -> bool:
    return os.path.islink(path) or (hasattr(os, "isjunction") and os.isjunction(path))


def _reject_links(path: Path) -> None:
    for p in (path, *path.parents):
        if _is_link(p):
            raise FacesetError("Refusing to access .faceset3d through a symlink or junction")
    if path.exists():
        resolved = path.resolve()
        for p in (resolved, *resolved.parents):
            if _is_link(p):
                raise FacesetError("Refusing to access .faceset3d through a symlink or junction")


def _safe_zip_member_name(name: str) -> bool:
    if not name or "\\" in name or ":" in name or name.startswith("/") or name.endswith("/"):
        return False
    parts = name.split("/")
    return not any(p in ("", ".", "..") for p in parts)


def _strict_json_loads(raw: bytes) -> dict:
    def _reject_const(token: str) -> None:
        raise FacesetError(f"Invalid non-finite JSON constant: {token}")

    def _no_dups(pairs: list[tuple[str, object]]) -> dict[str, object]:
        out: dict[str, object] = {}
        for k, v in pairs:
            if k in out:
                raise FacesetError(f"Duplicate JSON key: {k!r}")
            out[k] = v
        return out

    data = json.loads(raw.decode("utf-8"), parse_constant=_reject_const, object_pairs_hook=_no_dups)
    if not isinstance(data, dict):
        raise FacesetError("Faceset JSON metadata must be an object")
    return data


def _stream_read_zip_entry(zf: zipfile.ZipFile, info: zipfile.ZipInfo, entry_cap: int, remaining_total: int) -> bytes:
    """Decompress a single ZIP entry in bounded chunks so spoofed ZipInfo.file_size cannot bypass limits."""
    if info.flag_bits & 1:
        raise FacesetError(f"Encrypted archive entry forbidden: {info.filename!r}")
    mode_type = (info.external_attr >> 16) & 0o170000
    if mode_type not in (0, stat.S_IFREG):
        raise FacesetError(f"Non-regular archive entry forbidden: {info.filename!r}")
    if info.file_size < 0 or info.file_size > entry_cap or info.file_size > remaining_total:
        raise FacesetError(f"Archive entry exceeds size cap: {info.filename!r}")
    if info.compress_size == 0 and info.file_size > 0:
        raise FacesetError(f"Malformed compressed size in {info.filename!r}")

    chunks: list[bytes] = []
    actual = 0
    hard_cap = min(entry_cap, remaining_total)
    with zf.open(info, "r") as stream:
        while True:
            block = stream.read(65_536)
            if not block:
                break
            actual += len(block)
            if actual > hard_cap or actual > info.file_size:
                raise FacesetError(f"Decompressed stream exceeds limit in {info.filename!r}")
            chunks.append(block)
    if actual != info.file_size:
        raise FacesetError(f"Decompressed size mismatch in {info.filename!r}")
    if info.compress_size > 0 and actual > 65_536 and (actual / info.compress_size) > MAX_COMPRESSION_RATIO:
        raise FacesetError(f"Excessive compression ratio in {info.filename!r}")
    return b"".join(chunks)


def migrate_manifest(manifest: dict) -> dict:
    """Upgrade v1 .faceset3d manifest dictionaries to v2 cleanly."""
    if not isinstance(manifest, dict) or manifest.get("format") != FACESET_FORMAT:
        raise FacesetError("Unsupported .faceset3d format")
    ver = manifest.get("version")
    if type(ver) is not int or ver not in (1, CURRENT_VERSION):
        raise FacesetError(f"Unsupported .faceset3d version: {ver!r}")
    out = dict(manifest)
    if ver == 1:
        out["version"] = CURRENT_VERSION
        out.setdefault("model_versions", {"chehra_head": out.get("head_sha256", "")})
        out.setdefault("gaussian_state", {"supported": False, "reason": "Migrated from v1 mesh-texture package"})
        out.setdefault("has_appearance", False)
        out.setdefault("provenance", {})
    return out


def export_faceset(
    path: Path,
    *,
    asset: cal.ParametricHeadAsset,
    head_sha256: str,
    shape: np.ndarray,
    texture: tx.Texture,
    views: Sequence[tx.FusionView],
    provenance: dict,
    appearance: ap.AppearanceMap | None = None,
    model_versions: dict | None = None,
    gaussian_state: dict | None = None,
) -> Path:
    """Atomically write a checksummed .faceset3d archive."""
    if not HEX64.match(head_sha256):
        raise FacesetError("head_sha256 must be a 64-char hex digest")
    if not isinstance(provenance, dict) or not provenance:
        raise FacesetError("provenance must be a non-empty metadata dictionary")
    g_state = {"supported": False, "reason": "Mesh-texture identity package"} if gaussian_state is None else gaussian_state
    if not isinstance(g_state, dict) or type(g_state.get("supported")) is not bool:
        raise FacesetError("gaussian_state must be a dict with boolean 'supported'")
    m_vers = {"chehra_head": head_sha256} if model_versions is None else model_versions
    if not isinstance(m_vers, dict) or not m_vers:
        raise FacesetError("model_versions must be a non-empty dict")

    out_path = Path(path)
    if out_path.suffix.lower() != ".faceset3d":
        raise FacesetError("Output file must end with .faceset3d")
    _reject_links(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    _reject_links(out_path)
    if not 4 <= texture.atlas.cell <= tx.MAX_CELL or texture.atlas.n_faces != len(asset.faces):
        raise FacesetError("Atlas topology or cell size out of supported bounds")

    try:
        shape_arr = cal.ensure_finite(shape, "shape").reshape(-1)
        color_arr = cal.ensure_finite(texture.color, "color")
        conf_arr = cal.ensure_finite(texture.confidence, "confidence")
        gains_arr = cal.ensure_finite(texture.gains, "gains")
    except cal.CalibrationError as exc:
        raise FacesetError(str(exc)) from exc
    s = texture.atlas.size
    if (shape_arr.shape != (asset.shapedirs.shape[2],) or color_arr.shape != (s, s, 3) or conf_arr.shape != (s, s)
            or texture.source.shape != (s, s) or texture.source.dtype != np.uint8 or int(texture.source.max()) > tx.SOURCE_GENUINE
            or float(color_arr.min()) < 0 or float(conf_arr.min()) < 0 or float(conf_arr.max()) > 1):
        raise FacesetError("Texture arrays invalid for export")

    payload_files: dict[str, bytes] = {}
    npz_buf = io.BytesIO()
    npz_kwargs = dict(
        shape=shape_arr,
        color=color_arr,
        confidence=conf_arr,
        source=np.asarray(texture.source, dtype=np.uint8),
        gains=gains_arr,
        atlas=np.array([texture.atlas.n_faces, texture.atlas.cols, texture.atlas.cell], dtype=np.int64),
    )
    if appearance is not None:
        try:
            spec = cal.ensure_finite(appearance.specular, "specular")
            dn = cal.ensure_finite(appearance.detail_normal, "detail_normal")
            dc = cal.ensure_finite(appearance.detail_confidence, "detail_confidence")
        except cal.CalibrationError as exc:
            raise FacesetError(str(exc)) from exc
        if (spec.shape != (s, s) or dn.shape != (s, s, 2) or dc.shape != (s, s)
                or float(spec.min()) < 0 or float(spec.max()) > 1 or float(dc.min()) < 0 or float(dc.max()) > 1):
            raise FacesetError("Appearance arrays invalid for export")
        npz_kwargs.update(specular=spec, detail_normal=dn, detail_confidence=dc)
    np.savez(npz_buf, **npz_kwargs)
    payload_files["identity/arrays.npz"] = npz_buf.getvalue()

    view_records = []
    for idx, view in enumerate(views):
        img = np.asarray(view.image_rgb)
        if img.dtype != np.uint8 or img.shape != (view.intrinsics.height, view.intrinsics.width, 3):
            raise FacesetError(f"View {idx} image shape/dtype does not match intrinsics")
        try:
            expr = cal.ensure_finite(view.expression, "expression").reshape(-1)
        except cal.CalibrationError as exc:
            raise FacesetError(str(exc)) from exc
        if len(expr) != asset.exprdirs.shape[2]:
            raise FacesetError(f"View {idx} expression length mismatch")
        origin = "original" if view.genuine else "synthetic"
        rel = f"views/{'orig' if view.genuine else 'syn'}_{idx:03d}.png"
        png_buf = io.BytesIO()
        Image.fromarray(img, mode="RGB").save(png_buf, format="PNG")
        png_bytes = png_buf.getvalue()
        payload_files[rel] = png_bytes
        view_records.append({
            "view_id": f"v{idx:03d}",
            "origin": origin,
            "genuine": bool(view.genuine),
            "file": rel,
            "sha256": hashlib.sha256(png_bytes).hexdigest(),
            "intrinsics": {
                "fx": float(view.intrinsics.fx), "fy": float(view.intrinsics.fy),
                "cx": float(view.intrinsics.cx), "cy": float(view.intrinsics.cy),
                "width": int(view.intrinsics.width), "height": int(view.intrinsics.height),
            },
            "extrinsics": {
                "rvec": [float(x) for x in view.extrinsics.rvec],
                "tvec": [float(x) for x in view.extrinsics.tvec],
            },
            "expression": [float(x) for x in expr],
            "confidence": 1.0 if view.genuine else 0.5,
        })

    file_checksums = {
        rel: {"sha256": hashlib.sha256(blob).hexdigest(), "size": len(blob)}
        for rel, blob in payload_files.items()
    }
    manifest = {
        "format": FACESET_FORMAT,
        "version": CURRENT_VERSION,
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "head_sha256": head_sha256,
        "has_appearance": appearance is not None,
        "model_versions": m_vers,
        "gaussian_state": g_state,
        "provenance": provenance,
        "views": view_records,
        "files": file_checksums,
    }

    tmp_fd, tmp_name = tempfile.mkstemp(dir=out_path.parent, prefix=f".{out_path.stem}.", suffix=".faceset3d.tmp")
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(tmp_fd, "wb") as f:
            with zipfile.ZipFile(f, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                zf.writestr("manifest.json", json.dumps(manifest, indent=2, sort_keys=True))
                for rel, blob in payload_files.items():
                    zf.writestr(rel, blob)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_path, out_path)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise
    return out_path


def import_faceset(path: Path, asset: cal.ParametricHeadAsset, head_sha256: str) -> FacesetPackage:
    """Safely validate and import an offline .faceset3d package, rejecting traversal, bombs, pickle, or tampering."""
    if not HEX64.match(head_sha256):
        raise FacesetError("head_sha256 must be a 64-char hex digest")
    in_path = Path(path)
    _reject_links(in_path)
    if not in_path.is_file():
        raise FacesetError("Faceset archive missing or is not a regular file")
    size = in_path.stat().st_size
    if size <= 0 or size > MAX_ARCHIVE_BYTES:
        raise FacesetError("Faceset archive exceeds size limits")

    try:
        with zipfile.ZipFile(in_path, "r") as zf:
            infos = zf.infolist()
            if not (1 <= len(infos) <= MAX_ENTRIES):
                raise FacesetError("Faceset archive entry count invalid")
            by_name: dict[str, zipfile.ZipInfo] = {}
            for info in infos:
                if not _safe_zip_member_name(info.filename) or info.filename in by_name:
                    raise FacesetError(f"Unsafe or duplicate archive entry: {info.filename!r}")
                by_name[info.filename] = info

            if "manifest.json" not in by_name:
                raise FacesetError("Faceset manifest.json missing")
            remaining = MAX_TOTAL_UNCOMPRESSED
            manifest_raw = _stream_read_zip_entry(zf, by_name["manifest.json"], MAX_MANIFEST_BYTES, remaining)
            remaining -= len(manifest_raw)
            manifest = migrate_manifest(_strict_json_loads(manifest_raw))
            if manifest.get("head_sha256") != head_sha256:
                raise FacesetError("Faceset head_sha256 does not match approved head asset")
            for req_dict in ("provenance", "model_versions", "gaussian_state"):
                if not isinstance(manifest.get(req_dict), dict):
                    raise FacesetError(f"Faceset manifest missing dict '{req_dict}'")
            if type(manifest["gaussian_state"].get("supported")) is not bool:
                raise FacesetError("Faceset gaussian_state.supported must be boolean")

            files_meta = manifest.get("files")
            if not isinstance(files_meta, dict) or "identity/arrays.npz" not in files_meta:
                raise FacesetError("Faceset checksum table invalid")
            expected_entries = {"manifest.json"} | set(files_meta.keys())
            if set(by_name.keys()) != expected_entries:
                raise FacesetError("Archive entries do not match manifest file table")

            blobs: dict[str, bytes] = {}
            for rel, meta in files_meta.items():
                if not isinstance(meta, dict) or type(meta.get("size")) is not int or not isinstance(meta.get("sha256"), str):
                    raise FacesetError(f"Invalid checksum metadata for {rel!r}")
                raw = _stream_read_zip_entry(zf, by_name[rel], MAX_ENTRY_BYTES, remaining)
                remaining -= len(raw)
                if len(raw) != meta["size"] or hashlib.sha256(raw).hexdigest() != meta["sha256"]:
                    raise FacesetError(f"Checksum or size mismatch for {rel}")
                blobs[rel] = raw
    except FacesetError:
        raise
    except (zipfile.BadZipFile, RuntimeError, zlib.error, EOFError, UnicodeDecodeError, json.JSONDecodeError, OSError) as exc:
        raise FacesetError(f"Malformed .faceset3d archive: {exc}") from exc

    # Inspect inner NPZ archive entry caps before np.load(allow_pickle=False).
    try:
        with zipfile.ZipFile(io.BytesIO(blobs["identity/arrays.npz"]), "r") as nzf:
            n_infos = nzf.infolist()
            if not (1 <= len(n_infos) <= MAX_NPZ_ENTRIES):
                raise FacesetError("Invalid NPZ entry count")
            n_rem = MAX_ENTRY_BYTES
            for ni in n_infos:
                if not _safe_zip_member_name(ni.filename):
                    raise FacesetError(f"Unsafe NPZ entry {ni.filename!r}")
                n_rem -= len(_stream_read_zip_entry(nzf, ni, MAX_ENTRY_BYTES, n_rem))
        with np.load(io.BytesIO(blobs["identity/arrays.npz"]), allow_pickle=False) as z:
            atlas_arr = z["atlas"]
            if atlas_arr.dtype.kind not in ("i", "u") or atlas_arr.shape != (3,):
                raise FacesetError("Invalid atlas metadata array")
            n_faces, cols, cell = (int(v) for v in atlas_arr)
            shape = cal.ensure_finite(z["shape"], "shape")
            color = cal.ensure_finite(z["color"], "color")
            conf = cal.ensure_finite(z["confidence"], "confidence")
            source = z["source"]
            gains = cal.ensure_finite(z["gains"], "gains")
            has_app = bool(manifest.get("has_appearance"))
            if has_app:
                for key in ("specular", "detail_normal", "detail_confidence"):
                    if key not in z:
                        raise FacesetError(f"Missing appearance array {key!r}")
                spec = cal.ensure_finite(z["specular"], "specular")
                dn = cal.ensure_finite(z["detail_normal"], "detail_normal")
                dc = cal.ensure_finite(z["detail_confidence"], "detail_confidence")
            else:
                spec = dn = dc = None
    except FacesetError:
        raise
    except (ValueError, TypeError, OverflowError, KeyError, OSError, zipfile.BadZipFile, zlib.error, EOFError, cal.CalibrationError) as exc:
        raise FacesetError(f"Unreadable identity arrays: {exc}") from exc

    if n_faces != len(asset.faces) or cols != int(np.ceil(np.sqrt(max(n_faces, 1)))) or not 4 <= cell <= tx.MAX_CELL:
        raise FacesetError("Faceset atlas dimensions do not match head topology")
    atlas = tx.Atlas(n_faces, cols, cell)
    s = atlas.size
    if (shape.shape != (asset.shapedirs.shape[2],) or color.shape != (s, s, 3) or conf.shape != (s, s)
            or source.shape != (s, s) or source.dtype != np.uint8 or int(source.max()) > tx.SOURCE_GENUINE
            or gains.ndim != 2 or gains.shape[1] != 3 or float(conf.min()) < 0 or float(conf.max()) > 1 or float(color.min()) < 0):
        raise FacesetError("Faceset identity array validation failed")

    tex = tx.Texture(atlas, color, conf, source, gains)
    app = None
    if has_app and spec is not None and dn is not None and dc is not None:
        if (spec.shape != (s, s) or dn.shape != (s, s, 2) or dc.shape != (s, s)
                or float(spec.min()) < 0 or float(spec.max()) > 1 or float(dc.min()) < 0 or float(dc.max()) > 1):
            raise FacesetError("Faceset appearance array validation failed")
        app = ap.AppearanceMap(tex, spec, dn, dc, ap.classify_head_regions(asset))

    views_raw = manifest.get("views")
    if not isinstance(views_raw, list):
        raise FacesetError("Faceset manifest 'views' must be a list")

    stored_views: list[StoredView] = []
    for vr in views_raw:
        if not isinstance(vr, dict):
            raise FacesetError("View record must be an object")
        try:
            view_id = vr["view_id"]
            if not isinstance(view_id, str) or not view_id.strip():
                raise FacesetError("view_id must be a non-empty string")
            rel = vr["file"]
            if not isinstance(rel, str) or not rel.startswith("views/") or rel not in blobs:
                raise FacesetError(f"Invalid or missing view file {rel!r}")
            if hashlib.sha256(blobs[rel]).hexdigest() != vr["sha256"]:
                raise FacesetError(f"View file hash mismatch: {rel!r}")
            origin = vr["origin"]
            genuine = vr["genuine"]
            if type(genuine) is not bool or origin not in ("original", "synthetic") or (origin == "original") != genuine:
                raise FacesetError("Inconsistent view provenance")
            conf_val = float(vr["confidence"])
            if not (math.isfinite(conf_val) and 0.0 <= conf_val <= 1.0):
                raise FacesetError("View confidence out of [0, 1]")

            intr_d = vr["intrinsics"]
            if not isinstance(intr_d, dict) or type(intr_d["width"]) is not int or type(intr_d["height"]) is not int:
                raise FacesetError("Invalid view intrinsics")
            intr = cal.CameraIntrinsics(
                float(intr_d["fx"]), float(intr_d["fy"]), float(intr_d["cx"]), float(intr_d["cy"]),
                intr_d["width"], intr_d["height"],
            )
            ext_d = vr["extrinsics"]
            if not isinstance(ext_d, dict):
                raise FacesetError("Invalid view extrinsics")
            ext = cal.CameraExtrinsics(np.array(ext_d["rvec"], dtype=np.float64), np.array(ext_d["tvec"], dtype=np.float64))
            expr = cal.ensure_finite(np.array(vr["expression"], dtype=np.float64), "expression").reshape(-1)
            if len(expr) != asset.exprdirs.shape[2]:
                raise FacesetError("View expression vector length mismatch")

            with Image.open(io.BytesIO(blobs[rel])) as img:
                w, h = img.size
                if w * h > MAX_VIEW_PIXELS or (w, h) != (intr.width, intr.height):
                    raise FacesetError("View image dimensions invalid or mismatch intrinsics")
                rgb = np.asarray(img.convert("RGB"), dtype=np.uint8)
        except FacesetError:
            raise
        except (KeyError, IndexError, TypeError, ValueError, cal.CalibrationError, UnidentifiedImageError,
                Image.DecompressionBombError, OSError) as exc:
            raise FacesetError(f"Invalid view entry in faceset: {exc}") from exc
        stored_views.append(StoredView(view_id, origin, genuine, rgb, intr, ext, expr, conf_val))

    return FacesetPackage(
        version=int(manifest["version"]),
        head_sha256=head_sha256,
        shape=shape,
        texture=tex,
        appearance=app,
        views=tuple(stored_views),
        provenance=manifest["provenance"],
        model_versions=manifest["model_versions"],
        gaussian_state=manifest["gaussian_state"],
    )


def delete_faceset(path: Path, *, confirmed: bool) -> None:
    """Securely delete a local .faceset3d archive after explicit user confirmation."""
    if confirmed is not True:
        raise FacesetError("Explicit confirmation required to delete a faceset package")
    target = Path(path)
    _reject_links(target)
    if target.suffix.lower() != ".faceset3d" or not target.is_file():
        raise FacesetError("Refusing to delete missing, non-faceset3d, or linked path")
    try:
        os.chmod(target, stat.S_IWRITE | stat.S_IREAD)
    except OSError:
        pass
    target.unlink()
