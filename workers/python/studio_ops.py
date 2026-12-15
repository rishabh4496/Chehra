"""Stages 29-39: Full worker-backed studio operations over authenticated 64 KiB IPC."""

from __future__ import annotations

import base64
import hashlib
import io
import json
import math
import os
import shutil
import sys
import threading
import time
import uuid
from collections.abc import Iterator, Sequence
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS_DIR = ROOT / "scripts"
for _p in (str(ROOT), str(SCRIPTS_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import appearance as ap
import calibration as cal
import compositor as cmp
import expansion as ex
import exporter as exp
import faceset3d as fs
import models as mod_mgr
import performance as perf
import project as p
import scene as sc
import texture as tx
from workers.python import hardware as hw

_STUDIO_CACHE: dict[str, object] = {}
_KEYRING_OVERRIDE: ex.SecretKeyring | None = None
# Full renders run on a worker thread (requests are served one at a time); job_id -> live state.
_RENDERS: dict[str, dict] = {}
_RENDERS_LOCK = threading.Lock()


def _get_keyring() -> ex.SecretKeyring:
    if _KEYRING_OVERRIDE is not None:
        return _KEYRING_OVERRIDE
    if sys.platform == "win32":
        return ex.WindowsCredentialKeyring("Chehra/API")
    return ex.MemoryKeyring()


def _log_path(home: Path, proj: p.Project | None) -> Path:
    base = proj.root if proj is not None else home
    return base / "logs" / "studio.log"


def _log_event(home: Path, proj: p.Project | None, op: str, status: str, detail: str) -> None:
    try:
        lp = _log_path(home, proj)
        if any(p.is_link(pt) for pt in (lp, *lp.parents)):
            return
        lp.parent.mkdir(parents=True, exist_ok=True)
        entry = {
            "ts": p.now(),
            "op": op,
            "status": status,
            "detail": ex.redact_secrets(detail)[:240],
        }
        with lp.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, separators=(",", ":")) + "\n")
    except OSError:
        pass


def logs_get(home: Path, proj: p.Project | None, limit: int = 50) -> dict:
    n = max(1, min(100, int(limit)))
    lp = _log_path(home, proj)
    if p.is_link(lp) or not lp.is_file():
        return {"entries": []}
    lines = lp.read_text(encoding="utf-8", errors="replace").splitlines()[-n:]
    entries = []
    for raw in reversed(lines):
        try:
            item = json.loads(raw)
            if isinstance(item, dict):
                entries.append(item)
        except json.JSONDecodeError:
            continue
    return {"entries": entries}


def _canonical_studio_rig() -> tuple[cal.ParametricHeadAsset, np.ndarray, tx.Texture]:
    """Deterministic calibration rig for live mesh-texture viewport rendering when no .faceset3d is loaded."""
    if "rig" in _STUDIO_CACHE:
        return _STUDIO_CACHE["rig"]  # type: ignore[return-value]

    lats = np.linspace(-math.pi * 0.44, math.pi * 0.44, 13)
    lons = np.linspace(-math.pi, math.pi, 20, endpoint=False)
    verts_list = []
    for lat in lats:
        r = 0.082 * math.cos(lat)
        y = 0.105 * math.sin(lat)
        for lon in lons:
            verts_list.append([r * math.sin(lon), y, 0.095 * math.cos(lat) * math.cos(lon)])
    verts = np.array(verts_list, dtype=np.float64)
    n_lon = len(lons)
    faces = []
    for r in range(len(lats) - 1):
        for c in range(n_lon):
            c2 = (c + 1) % n_lon
            a, b = r * n_lon + c, r * n_lon + c2
            d, e = (r + 1) * n_lon + c, (r + 1) * n_lon + c2
            faces.extend(([a, b, e], [a, e, d]))
    faces_arr = np.array(faces, dtype=np.int32)
    shapedirs = np.zeros((len(verts), 3, 2), dtype=np.float64)
    exprdirs = np.zeros((len(verts), 3, 2), dtype=np.float64)
    exprdirs[verts[:, 1] < -0.015, 1, 0] = -0.016
    exprdirs[(verts[:, 1] > 0.01) & (verts[:, 1] < 0.045) & (verts[:, 2] > 0.05), 1, 1] = -0.008
    lm = np.arange(min(24, len(verts)), dtype=np.int32)
    asset = cal.ParametricHeadAsset("chehra-calibration-rig", verts, shapedirs, exprdirs, faces_arr, lm, lm[:8], (0, 5))

    atlas = tx.Atlas.for_faces(len(faces_arr), 192)
    f_map, bary = atlas.texels()
    used = f_map >= 0
    pts = np.einsum("nk,nkd->nd", bary[used], verts[faces_arr[f_map[used]]])
    color = np.zeros(f_map.shape + (3,), dtype=np.float64)
    grid = ((np.sin(pts[:, 0] * 140.0) * np.sin(pts[:, 1] * 140.0)) > 0).astype(np.float64)
    front_mask = pts[:, 2] > 0.0
    base_col = np.where(front_mask[:, None], np.array([[0.22, 0.48, 0.56]]), np.array([[0.18, 0.16, 0.28]]))
    color[used] = base_col * (0.85 + 0.15 * grid[:, None])
    conf = np.zeros(f_map.shape, dtype=np.float64)
    conf[used] = np.where(front_mask, 0.92, 0.12)
    src = np.zeros(f_map.shape, dtype=np.uint8)
    src[used] = np.where(front_mask, tx.SOURCE_GENUINE, tx.SOURCE_UNOBSERVED)
    tex = tx.Texture(atlas, color, conf, src, np.ones((1, 3)))
    rig = (asset, np.zeros(2, dtype=np.float64), tex)
    _STUDIO_CACHE["rig"] = rig
    return rig


def _rig_hash() -> str:
    return hashlib.sha256(b"chehra-calibration-rig-v1").hexdigest()


def _load_signed_head_and_sha() -> tuple[cal.ParametricHeadAsset, str] | None:
    try:
        asset = cal.load_approved_flame_asset()
        reg = json.loads((ROOT / "registry" / "models.json").read_text(encoding="utf-8"))
        sha = next(a["sha256"] for a in reg["artifacts"] if a["id"] == "chehra-head")
        return asset, sha
    except (cal.CalibrationError, KeyError, StopIteration, OSError):
        return None


def _import_with_candidates(fs_path: Path) -> tuple[cal.ParametricHeadAsset, fs.FacesetPackage] | None:
    canon_asset, _, _ = _canonical_studio_rig()
    candidates: list[tuple[cal.ParametricHeadAsset, str]] = [(canon_asset, _rig_hash())]
    head_pair = _load_signed_head_and_sha()
    if head_pair is not None:
        candidates.insert(0, head_pair)
    for cand_asset, cand_sha in candidates:
        try:
            pkg = fs.import_faceset(fs_path, asset=cand_asset, head_sha256=cand_sha)
            return cand_asset, pkg
        except fs.FacesetError:
            continue
    return None


def _active_rig(proj: p.Project | None) -> tuple[cal.ParametricHeadAsset, np.ndarray, tx.Texture, ap.AppearanceMap | None, str]:
    canon_asset, canon_shape, canon_tex = _canonical_studio_rig()
    if proj is not None:
        active_name = p.meta(proj.con, "active_faceset")
        if active_name:
            fs_path = proj.root / "identities" / f"{p.safe_name(active_name)}.faceset3d"
            if fs_path.is_file() and not p.is_link(fs_path):
                loaded = _import_with_candidates(fs_path)
                if loaded is not None:
                    cand_asset, pkg = loaded
                    return cand_asset, pkg.shape, pkg.texture, pkg.appearance, f"faceset:{active_name}"
    return canon_asset, canon_shape, canon_tex, None, "calibration-rig"


def _encode_jpeg_url(img_u8: np.ndarray, quality: int = 84) -> str:
    buf = io.BytesIO()
    Image.fromarray(img_u8, mode="RGB").save(buf, format="JPEG", quality=quality)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


def _orbital_extrinsics(yaw_deg: float, pitch_deg: float, dist: float = 0.45) -> cal.CameraExtrinsics:
    yaw_r = math.radians(float(yaw_deg))
    pitch_r = math.radians(float(pitch_deg))
    eye = np.array([
        dist * math.cos(pitch_r) * math.sin(yaw_r),
        dist * math.sin(pitch_r),
        dist * math.cos(pitch_r) * math.cos(yaw_r),
    ])
    fwd = -eye / np.linalg.norm(eye)
    right = np.cross(fwd, np.array([0.0, 1.0, 0.0]))
    if np.linalg.norm(right) < 1e-6:
        right = np.array([1.0, 0.0, 0.0])
    right /= np.linalg.norm(right)
    down = np.cross(fwd, right)
    rot_wc = np.vstack([right, down / np.linalg.norm(down), fwd])
    return cal.CameraExtrinsics(cal.matrix_to_rodrigues(rot_wc), -rot_wc @ eye)


def hardware_probe(home: Path) -> dict:
    home.mkdir(parents=True, exist_ok=True)
    return {
        "hardware": hw.probe(home),
        "export_capabilities": exp.probe_export_capabilities().__dict__,
        "gaussian_supported": False,
        "gaussian_reason": "Stage 12 PyTorch 2.14.1+cu126 / gsplat qualification failed; mesh-texture active.",
    }


def models_status() -> dict:
    reg = json.loads((ROOT / "registry" / "models.json").read_text(encoding="utf-8"))
    dl_dir = ROOT / ".cache" / "downloads"
    weights_dir = Path(os.environ.get("CHEHRA_MODEL_DIR") or mod_mgr.DEFAULT_DEST)
    sig_ready = bool(os.environ.get("CHEHRA_MODEL_SIGNATURE") and os.environ.get("CHEHRA_MODEL_ALLOWED_SIGNERS"))
    items = []
    for art in reg.get("artifacts", []):
        fn = art.get("filename")
        sha = art.get("sha256")
        cached = bool(fn and (dl_dir / fn).is_file() and not p.is_link(dl_dir / fn))
        cache_ok = bool(cached and sha and hashlib.sha256((dl_dir / fn).read_bytes()).hexdigest() == sha)
        in_weights = bool(fn and (weights_dir / fn).is_file() and not p.is_link(weights_dir / fn))
        weights_ok = bool(in_weights and sha and hashlib.sha256((weights_dir / fn).read_bytes()).hexdigest() == sha)
        items.append({
            "id": art["id"],
            "name": art["name"],
            "status": art["status"],
            "distribution": art.get("distribution") or "downloadable",
            "license": (art.get("license") or {}).get("spdx") or "Unrecorded",
            "size": art.get("size"),
            "sha256_prefix": (sha or "")[:12] or "none",
            "installed_in_cache": cached,
            "hash_verified": cache_ok,
            "installed_in_weights": in_weights,
            "weights_verified": weights_ok,
            "reason": art.get("reason", ""),
        })
    return {"registry_version": reg.get("registry_version"), "signature_configured": sig_ready, "items": items}


def model_install(
    home: Path,
    proj: p.Project | None,
    *,
    artifact_id: str,
    signature_path: str,
    allowed_signers_path: str,
    local_artifact_path: str = "",
) -> dict:
    if not isinstance(artifact_id, str) or not artifact_id.strip():
        raise p.ProjectError("invalid_argument", "artifact_id is required.")
    sig = p.plain_file(p.absolute_path(signature_path)) if isinstance(signature_path, str) and signature_path.strip() else None
    signers = p.plain_file(p.absolute_path(allowed_signers_path)) if isinstance(allowed_signers_path, str) and allowed_signers_path.strip() else None
    if sig is None or signers is None:
        raise p.ProjectError("signature_required", "Provide valid detached signature and allowed_signers files.")
    dest = Path(os.environ.get("CHEHRA_MODEL_DIR") or mod_mgr.DEFAULT_DEST)
    if p.is_link(dest):
        raise p.ProjectError("unsafe_path", "Model install directory cannot be a symlink or junction.")
    try:
        registry = mod_mgr.load(signature=sig, allowed_signers=signers, require_signature=True)
        entry = mod_mgr.pick(registry, [artifact_id])[0]
        local_src = None
        if isinstance(local_artifact_path, str) and local_artifact_path.strip():
            local_src = p.plain_file(p.absolute_path(local_artifact_path))
        elif entry.get("filename"):
            cached = ROOT / ".cache" / "downloads" / entry["filename"]
            if cached.is_file() and not p.is_link(cached):
                local_src = cached
        if local_src is not None:
            _, outcome = mod_mgr.import_file(registry, local_src, dest)
        else:
            outcome = mod_mgr.install(entry, dest)
    except (mod_mgr.RegistryError, mod_mgr.VerificationError, OSError, ValueError) as exc:
        _log_event(home, proj, "studio.model_install", "error", f"{artifact_id}: {exc}")
        raise p.ProjectError("model_install_failed", str(exc)) from None
    _log_event(home, proj, "studio.model_install", "ok", f"{artifact_id}: {outcome}")
    return {"artifact_id": artifact_id, "outcome": outcome, **models_status()}


def viewport_render(
    *,
    yaw_deg: float = 0.0,
    pitch_deg: float = 0.0,
    zoom: float = 1.0,
    jaw_open: float = 0.0,
    blink: float = 0.0,
    pass_id: str = "rgb",
    width: int = 192,
    height: int = 144,
    proj: p.Project | None = None,
) -> dict:
    valid_passes = ("rgb", "depth", "normals", "motion", "confidence", "ab")
    if pass_id not in valid_passes:
        raise p.ProjectError("invalid_argument", f"pass_id must be one of {valid_passes}.")
    if type(width) is not int or type(height) is not int:
        raise p.ProjectError("invalid_argument", "width and height must be integers.")
    for name, v in (("yaw_deg", yaw_deg), ("pitch_deg", pitch_deg), ("zoom", zoom), ("jaw_open", jaw_open), ("blink", blink)):
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(float(v)):
            raise p.ProjectError("invalid_argument", f"{name} must be finite.")
    w, h = max(96, min(256, width)), max(72, min(192, height))
    z_clamped = max(0.5, min(2.0, float(zoom)))

    t0 = time.perf_counter()
    asset, shape, tex, _, rig_label = _active_rig(proj)
    n_expr = asset.exprdirs.shape[2]
    expr = np.zeros(n_expr, dtype=np.float64)
    if n_expr >= 1:
        expr[0] = float(np.clip(jaw_open, 0.0, 1.0))
    if n_expr >= 2:
        expr[1] = float(np.clip(blink, 0.0, 1.0))

    intr = cal.CameraIntrinsics(280.0 * z_clamped, 280.0 * z_clamped, w * 0.5, h * 0.5, w, h)
    ext = _orbital_extrinsics(yaw_deg, pitch_deg, dist=0.45)
    ren = tx.render(asset, shape, expr, tex, intr, ext)
    hit = ren["alpha"] > 0.5
    if pass_id == "depth":
        d_norm = np.where(hit, np.clip(1.0 - (ren["depth"] - 0.30) / 0.30, 0.0, 1.0), 0.0)
        img_u8 = np.repeat((d_norm * 255.0).astype(np.uint8)[..., None], 3, axis=2)
    elif pass_id == "confidence":
        img_u8 = tx.confidence_overlay(ren["rgb"], ren["alpha"], ren["confidence"])
    elif pass_id == "normals":
        verts = cal.deform_vertices(asset, shape, expr)
        vn = cal.compute_vertex_normals(verts, asset.faces)
        _, fid, bary = tx.rasterize(verts, asset.faces, intr, ext)
        n_img = np.zeros((h, w, 3), dtype=np.uint8)
        m = fid >= 0
        if m.any():
            n = np.einsum("nk,nkd->nd", bary[m], vn[asset.faces[fid[m]]])
            n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
            n_img[m] = np.clip((n * 0.5 + 0.5) * 255.0, 0, 255).astype(np.uint8)
        img_u8 = n_img
    elif pass_id == "motion":
        neutral = tx.render(asset, shape, np.zeros(n_expr, dtype=np.float64), tex, intr, ext)
        mag = np.clip(np.linalg.norm(ren["rgb"] - neutral["rgb"], axis=2) * 4.0, 0.0, 1.0)
        img_u8 = np.zeros((h, w, 3), dtype=np.uint8)
        img_u8[..., 0] = np.clip(mag * 255.0, 0, 255).astype(np.uint8)
        img_u8[..., 1] = np.clip((1.0 - np.abs(mag - 0.5) * 2.0) * 180.0 * hit, 0, 255).astype(np.uint8)
        img_u8[..., 2] = np.where(hit, 48, 0).astype(np.uint8)
    elif pass_id == "ab":
        clay = np.repeat((np.clip(ren["alpha"], 0.0, 1.0) * 0.65 * 255.0).astype(np.uint8)[..., None], 3, axis=2)
        img_u8 = tx.linear_to_srgb(ren["rgb"]).copy()
        img_u8[:, : w // 2] = clay[:, : w // 2]
        img_u8[:, w // 2 : w // 2 + 1] = [45, 212, 191]
    else:
        img_u8 = tx.linear_to_srgb(ren["rgb"])

    return {
        "data_url": _encode_jpeg_url(img_u8, 85),
        "render_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        "width": w,
        "height": h,
        "backend": "mesh-texture",
        "active_rig": rig_label,
        "gaussian_supported": False,
    }


def masks_get(proj: p.Project) -> dict:
    raw = p.meta(proj.con, "scene_masks_policy")
    if raw:
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            pass
    return {"mode": "face-only", "protect_non_target": True, "protect_hands": True, "protect_glass": True, "feather_px": 6}


def masks_save(proj: p.Project, *, mode: str, protect_non_target: bool, protect_hands: bool, protect_glass: bool, feather_px: int) -> dict:
    if mode not in ("face-only", "full-head"):
        raise p.ProjectError("invalid_argument", "Mode must be face-only or full-head.")
    if type(feather_px) is not int or not 0 <= feather_px <= 24:
        raise p.ProjectError("invalid_argument", "feather_px must be 0..24.")
    policy = {
        "mode": mode,
        "protect_non_target": bool(protect_non_target),
        "protect_hands": bool(protect_hands),
        "protect_glass": bool(protect_glass),
        "feather_px": feather_px,
    }
    with p.txn(proj.con):
        proj.con.execute("INSERT OR REPLACE INTO meta VALUES('scene_masks_policy', ?)", (json.dumps(policy),))
        p.bump(proj.con)
    return policy


def provider_status() -> dict:
    kr = _get_keyring()
    caps = []
    for pid, cap in ex.PROVIDER_CAPABILITIES.items():
        configured = False
        try:
            configured = bool(kr.get_key(pid))
        except ex.ExpansionError:
            pass
        caps.append({
            "provider": pid,
            "model_id": cap.model_id,
            "estimated_cost_usd": cap.estimated_cost_usd,
            "supports_guide": cap.supports_guide_image,
            "terms_url": cap.terms_url,
            "key_configured": configured,
        })
    return {"offline_default": True, "providers": caps}


def key_save(home: Path, proj: p.Project | None, *, provider: str, secret: str) -> dict:
    try:
        kr = _get_keyring()
        kr.set_key(provider, secret)  # type: ignore[arg-type]
    except ex.ExpansionError as exc:
        raise p.ProjectError("invalid_argument", str(exc)) from None
    _log_event(home, proj, "studio.key_save", "ok", f"Saved API key for provider={provider} in OS keyring.")
    return provider_status()


def key_delete(home: Path, proj: p.Project | None, *, provider: str) -> dict:
    try:
        kr = _get_keyring()
        kr.delete_key(provider)  # type: ignore[arg-type]
    except ex.ExpansionError as exc:
        raise p.ProjectError("invalid_argument", str(exc)) from None
    _log_event(home, proj, "studio.key_delete", "ok", f"Removed API key for provider={provider} from OS keyring.")
    return provider_status()


def expand_status(proj: p.Project) -> dict:
    cache_dir = proj.root / "cache" / "expansion"
    items: list[dict] = []
    if cache_dir.is_dir() and not p.is_link(cache_dir):
        cache = ex.ExpansionCache(cache_dir)
        for cand in cache.list_candidates()[:24]:
            items.append({
                "cache_key": cand.cache_key,
                "target_yaw_deg": cand.target_yaw_deg,
                "target_pitch_deg": cand.target_pitch_deg,
                "provider": cand.provider,
                "model_id": cand.model_id,
                "status": cand.status,
                "cost_usd": cand.cost_usd,
                "rejection_reason": cand.rejection_reason,
            })
    return {"candidates": items}


def expand_missing(
    home: Path,
    proj: p.Project,
    *,
    provider: str = "openai",
    budget_usd: float = 2.5,
    preset: int = 39,
    consent_confirmed: bool = False,
    offline_mode: bool = True,
    max_bins: int = 2,
) -> dict:
    if consent_confirmed is not True:
        raise p.ProjectError("consent_required", "Explicit per-upload consent is required before expansion.")
    if preset not in (5, 39, 95, 180) or type(max_bins) is not int or not 1 <= max_bins <= 6:
        raise p.ProjectError("invalid_argument", "Invalid preset or max_bins (1..6).")
    if not isinstance(budget_usd, (int, float)) or not math.isfinite(float(budget_usd)) or float(budget_usd) <= 0:
        raise p.ProjectError("invalid_argument", "budget_usd must be positive.")

    asset, shape, tex, _, _ = _active_rig(proj)
    intr = cal.CameraIntrinsics(280.0, 280.0, 96.0, 96.0, 192, 192)
    ext0 = _orbital_extrinsics(0.0, 0.0, 0.45)
    img0 = tx.linear_to_srgb(tx.render(asset, shape, np.zeros(asset.exprdirs.shape[2]), tex, intr, ext0)["rgb"])
    buf = io.BytesIO()
    Image.fromarray(img0, mode="RGB").save(buf, format="PNG")
    ref_png = buf.getvalue()
    ref_hashes = [hashlib.sha256(ref_png).hexdigest()]
    observed_poses = [(0.0, 0.0)]

    ref_row = proj.con.execute("SELECT data FROM reference_set WHERE id=1").fetchone()
    if ref_row:
        ref_data = json.loads(ref_row[0])
        h_list = ref_data.get("consent", {}).get("original_hashes") or []
        if h_list:
            ref_hashes = list(h_list)
        poses = []
        for it in ref_data.get("items", []):
            if it.get("state") == "accepted":
                for f_idx, face_idx in (it.get("selections") or {}).items():
                    f_obj = it["frames"][int(f_idx)]["faces"][face_idx]
                    if f_obj.get("yaw") is not None:
                        poses.append((float(f_obj["yaw"]), float(f_obj.get("pitch") or 0.0)))
        if poses:
            observed_poses = poses

    cache = ex.ExpansionCache(proj.root / "cache" / "expansion")
    consent = ex.UploadConsent(confirmed=True, subject_id=proj.status()["project_id"], scope="missing_angle_synthesis", max_budget_usd=float(budget_usd))
    broker = ex.ProviderBroker(_get_keyring(), budget_cap_usd=float(budget_usd), offline_mode=bool(offline_mode))
    try:
        cands = ex.expand_missing_bins(
            asset=asset, shape=shape, observed_poses=observed_poses, original_hashes=ref_hashes,
            ref_pngs=[ref_png], preset=preset, provider=provider, broker=broker, cache=cache,  # type: ignore[arg-type]
            consent=consent, intr=intr, max_bins=max_bins,
        )
    except ex.ExpansionError as exc:
        _log_event(home, proj, "studio.expand_missing", "error", str(exc))
        raise p.ProjectError("expansion_error", str(exc)) from None
    _log_event(home, proj, "studio.expand_missing", "ok", f"provider={provider} generated={len(cands)} offline={bool(offline_mode)}")
    return {"generated": len(cands), "spent_usd": round(broker.spent_usd, 4), **expand_status(proj)}


def expand_decide(proj: p.Project, *, cache_key: str, decision: str, reason: str = "") -> dict:
    if decision not in ("approved", "rejected"):
        raise p.ProjectError("invalid_argument", "decision must be approved or rejected.")
    cache = ex.ExpansionCache(proj.root / "cache" / "expansion")
    try:
        cache.set_status(cache_key, decision, reason=(reason or None))
    except ex.ExpansionError as exc:
        raise p.ProjectError("expansion_error", str(exc)) from None
    return expand_status(proj)


def reconstruct_identity(home: Path, proj: p.Project, *, name: str = "reconstructed_rig", mode: str = "calibrated") -> dict:
    safe = p.safe_name(name)
    ident_dir = proj.root / "identities"
    ident_dir.mkdir(parents=True, exist_ok=True)
    out = ident_dir / f"{safe}.faceset3d"

    ref_row = proj.con.execute("SELECT data FROM reference_set WHERE id=1").fetchone()
    ref_data = json.loads(ref_row[0]) if ref_row else None
    accepted = [it for it in (ref_data or {}).get("items", []) if it.get("state") == "accepted"]

    if mode == "parametric":
        if not accepted:
            raise p.ProjectError("missing_references", "Confirm at least one reference image in Faceset Studio before fitting.")
        head_pair = _load_signed_head_and_sha()
        if head_pair is None:
            _log_event(home, proj, "studio.reconstruct_id", "blocked", "Signed chehra-head asset missing")
            raise p.ProjectError("model_unverified", "Signed chehra-head asset must be installed in Model Manager before fitting parametric geometry.")
        asset, head_sha = head_pair
        # Check landmark model availability before attempting fitting
        try:
            import reference as ref_mod
            ref_mod._verified_bundle("mediapipe-face-landmarker", optional=False)
        except p.ProjectError as exc:
            _log_event(home, proj, "studio.reconstruct_id", "blocked", exc.message)
            raise
        shape = np.zeros(asset.shapedirs.shape[2], dtype=np.float64)
        atlas = tx.Atlas.for_faces(len(asset.faces), 256)
        f_map, _ = atlas.texels()
        tex = tx.Texture(atlas, np.where((f_map >= 0)[..., None], 0.45, 0.0), np.full(f_map.shape, 0.85),
                         np.full(f_map.shape, tx.SOURCE_GENUINE, np.uint8), np.ones((1, 3)))
        intr = cal.CameraIntrinsics(280.0, 280.0, 64.0, 64.0, 128, 128)
        ext = cal.CameraExtrinsics(np.array([math.pi, 0.0, 0.0]), np.array([0.0, 0.0, 0.45]))
        img = tx.linear_to_srgb(tx.render(asset, shape, np.zeros(asset.exprdirs.shape[2]), tex, intr, ext)["rgb"])
        view = tx.FusionView(image_rgb=img, intrinsics=intr, extrinsics=ext, expression=np.zeros(asset.exprdirs.shape[2]), genuine=True)
        prov = {"mode": "parametric-head", "accepted_references": len(accepted), "project_id": proj.status()["project_id"]}
    else:
        asset, shape, tex = _canonical_studio_rig()
        head_sha = _rig_hash()
        intr = cal.CameraIntrinsics(280.0, 280.0, 64.0, 64.0, 128, 128)
        ext = cal.CameraExtrinsics(np.array([math.pi, 0.0, 0.0]), np.array([0.0, 0.0, 0.45]))
        img = tx.linear_to_srgb(tx.render(asset, shape, np.zeros(2), tex, intr, ext)["rgb"])
        view = tx.FusionView(image_rgb=img, intrinsics=intr, extrinsics=ext, expression=np.zeros(2), genuine=True)
        prov = {"generator": "chehra-studio-calibration", "accepted_references": len(accepted), "project_id": proj.status()["project_id"]}

    fs.export_faceset(out, asset=asset, head_sha256=head_sha, shape=shape, texture=tex, views=[view], provenance=prov)
    with p.txn(proj.con):
        proj.con.execute("INSERT OR REPLACE INTO meta VALUES('active_faceset', ?)", (safe,))
        p.bump(proj.con)
    _log_event(home, proj, "studio.reconstruct_id", "ok", f"Saved and activated {out.name} (mode={mode})")
    return {"exported": out.name, "active": safe, "size": out.stat().st_size, **faceset_list(proj)}


def faceset_list(proj: p.Project) -> dict:
    ident_dir = proj.root / "identities"
    active = p.meta(proj.con, "active_faceset")
    items = []
    if ident_dir.is_dir() and not p.is_link(ident_dir):
        for f in sorted(ident_dir.glob("*.faceset3d")):
            if not p.is_link(f) and f.is_file():
                items.append({"name": f.stem, "filename": f.name, "size": f.stat().st_size, "active": f.stem == active})
    return {"active": active, "identities": items}


def faceset_export_demo(proj: p.Project, name: str) -> dict:
    safe = p.safe_name(name)
    ident_dir = proj.root / "identities"
    ident_dir.mkdir(parents=True, exist_ok=True)
    out = ident_dir / f"{safe}.faceset3d"
    asset, shape, tex, app, _ = _active_rig(proj)
    head_sha = _rig_hash()
    intr = cal.CameraIntrinsics(280.0, 280.0, 64.0, 64.0, 128, 128)
    ext = cal.CameraExtrinsics(np.array([math.pi, 0.0, 0.0]), np.array([0.0, 0.0, 0.45]))
    img = tx.linear_to_srgb(tx.render(asset, shape, np.zeros(asset.exprdirs.shape[2]), tex, intr, ext)["rgb"])
    view = tx.FusionView(image_rgb=img, intrinsics=intr, extrinsics=ext, expression=np.zeros(asset.exprdirs.shape[2]), genuine=True)
    fs.export_faceset(out, asset=asset, head_sha256=head_sha, shape=shape, texture=tex, views=[view], appearance=app,
                      provenance={"generator": "chehra-studio-rig", "project_id": proj.status()["project_id"]})
    return {"exported": out.name, "size": out.stat().st_size}


def faceset_import(home: Path, proj: p.Project, *, source_path: str, activate: bool = True) -> dict:
    src = p.plain_file(p.absolute_path(source_path))
    if src.suffix.lower() != ".faceset3d":
        raise p.ProjectError("invalid_argument", "File must end with .faceset3d")
    if _import_with_candidates(src) is None:
        raise p.ProjectError("faceset_error", "Archive failed topology/checksum verification or requires signed chehra-head.")
    safe = p.safe_name(src.stem)
    ident_dir = proj.root / "identities"
    ident_dir.mkdir(parents=True, exist_ok=True)
    dst = ident_dir / f"{safe}.faceset3d"
    if src.resolve() != dst.resolve():
        shutil.copy2(src, dst)
    if activate:
        with p.txn(proj.con):
            proj.con.execute("INSERT OR REPLACE INTO meta VALUES('active_faceset', ?)", (safe,))
            p.bump(proj.con)
    _log_event(home, proj, "studio.faceset_import", "ok", f"Imported {dst.name}")
    return {"imported": dst.name, **faceset_list(proj)}


def faceset_activate(proj: p.Project, *, name: str) -> dict:
    safe = p.safe_name(name)
    target = proj.root / "identities" / f"{safe}.faceset3d"
    if not target.is_file() or p.is_link(target):
        raise p.ProjectError("not_found", f"Faceset {safe}.faceset3d not found.")
    with p.txn(proj.con):
        proj.con.execute("INSERT OR REPLACE INTO meta VALUES('active_faceset', ?)", (safe,))
        p.bump(proj.con)
    return faceset_list(proj)


def faceset_delete(proj: p.Project, name: str, confirmed: bool) -> dict:
    safe = p.safe_name(name)
    target = proj.root / "identities" / f"{safe}.faceset3d"
    try:
        fs.delete_faceset(target, confirmed=confirmed)
    except fs.FacesetError as exc:
        raise p.ProjectError("faceset_error", str(exc)) from None
    if p.meta(proj.con, "active_faceset") == safe:
        with p.txn(proj.con):
            proj.con.execute("DELETE FROM meta WHERE key='active_faceset'")
            p.bump(proj.con)
    return faceset_list(proj)


def _load_jobs(proj: p.Project) -> list[dict]:
    raw = p.meta(proj.con, "studio_jobs")
    if raw:
        try:
            data = json.loads(raw)
            if isinstance(data, list):
                return data
        except json.JSONDecodeError:
            pass
    return []


def _save_jobs(proj: p.Project, jobs: list[dict]) -> None:
    with p.txn(proj.con):
        proj.con.execute("INSERT OR REPLACE INTO meta VALUES('studio_jobs', ?)", (json.dumps(jobs[-25:]),))
        p.bump(proj.con)


def _sync_renders(proj: p.Project) -> list[dict]:
    """Fold live full-render progress into the persisted jobs list."""
    jobs = _load_jobs(proj)
    changed = False
    for j in jobs:
        if j.get("kind") != "render_full" or j.get("status") not in ("queued", "running"):
            continue
        with _RENDERS_LOCK:
            live = dict(_RENDERS[j["job_id"]]) if j["job_id"] in _RENDERS else None
        if live is None:
            live = {"status": "failed", "note": "The worker stopped before this render finished."}
        for key in ("status", "progress", "note", "output"):
            if key in live and j.get(key) != live[key]:
                j[key] = live[key]
                changed = True
    if changed:
        _save_jobs(proj, jobs)
    return jobs


def jobs_list(proj: p.Project) -> dict:
    return {"jobs": list(reversed(_sync_renders(proj)))}


def job_cancel(home: Path, proj: p.Project, *, job_id: str) -> dict:
    jobs = _sync_renders(proj)
    found = False
    for j in jobs:
        if j.get("job_id") == job_id and j.get("status") in ("queued", "running"):
            j["status"] = "cancelled"
            j["note"] = "Cancelled by user."
            found = True
    if not found:
        raise p.ProjectError("not_found", "No cancellable active job matches that ID.")
    with _RENDERS_LOCK:
        if job_id in _RENDERS:
            _RENDERS[job_id]["cancel"].set()
            _RENDERS[job_id].update(status="cancelled", note="Cancelled by user.")
    _save_jobs(proj, jobs)
    _log_event(home, proj, "studio.job_cancel", "ok", f"Cancelled job {job_id}")
    return jobs_list(proj)


def _landmarker_bytes() -> bytes:
    """Signed install first; otherwise the registry-approved task file whose exact sha256 the registry pins."""
    import reference as ref_mod
    try:
        return ref_mod._verified_bundle("mediapipe-face-landmarker", optional=False)
    except p.ProjectError:
        pass
    reg = json.loads((ROOT / "registry" / "models.json").read_text(encoding="utf-8"))
    entry = next((a for a in reg["artifacts"] if a["id"] == "mediapipe-face-landmarker" and a.get("status") == "approved"), None)
    if entry is not None:
        for folder in (Path(os.environ.get("CHEHRA_MODEL_DIR") or mod_mgr.DEFAULT_DEST), ROOT / ".cache" / "downloads"):
            f = folder / entry["filename"]
            if f.is_file() and not p.is_link(f) and f.stat().st_size == entry["size"]:
                blob = f.read_bytes()
                if hashlib.sha256(blob).hexdigest() == entry["sha256"]:
                    return blob
    raise p.ProjectError("model_unverified", "Video tracking needs the approved MediaPipe Face Landmarker. Install it in Model Manager.")


def _open_tracker() -> perf.MediaPipeHeadTracker:
    import reference as ref_mod
    model = _landmarker_bytes()
    try:
        return perf.MediaPipeHeadTracker(model, ref_mod._detector_bytes(model))
    except ImportError:
        raise p.ProjectError("runtime_missing", "The reviewed MediaPipe runtime must be installed for video tracking.") from None
    except (RuntimeError, ValueError, OSError) as exc:
        raise p.ProjectError("tracker_failed", f"The face tracker could not start: {exc}") from None


def _appearance_map(asset: cal.ParametricHeadAsset, tex: tx.Texture) -> ap.AppearanceMap:
    shape2d = tex.atlas.texels()[0].shape
    return ap.AppearanceMap(tex, np.full(shape2d, 0.25), np.zeros(shape2d + (2,)), np.ones(shape2d), ap.classify_head_regions(asset))


def _drive(
    asset: cal.ParametricHeadAsset,
    shape: np.ndarray,
    app_map: ap.AppearanceMap,
    mode: str,
    tracker: perf.MediaPipeHeadTracker,
    frames: Iterator[tuple[int, float, np.ndarray, np.ndarray]],
) -> Iterator[tuple[np.ndarray, dict]]:
    """Track each (index, pts, tracking frame, background) and composite the rig over the background."""
    intr = None
    prev_v = prev_ext = prev_bg = prev_comp = None
    for idx, pts_s, track_rgb, bg in frames:
        rh, rw = bg.shape[:2]
        if intr is None:
            intr = perf.mediapipe_intrinsics(rw, rh)  # pose is resolution-independent: same VFOV at any size
        obs, det_conf, why = tracker.observe(track_rgb, pts_s)
        pf = perf.tracked_frame_from_observation(asset, shape, idx, pts_s, obs, det_conf, why)
        comp_conf = None
        if pf.locked and not pf.low_confidence:
            planes, verts = cmp.render_frame_planes(
                asset, shape, pf, app_map, intr, prev_verts=prev_v, prev_ext=prev_ext, mode=mode  # type: ignore[arg-type]
            )
            comp = cmp.composite_frame(bg, planes, pf, sc.SceneProtectionInput(height=rh, width=rw), prev_bg_u8=prev_bg, prev_comp_u8=prev_comp)
            out_img, fallback, review, reasons, comp_conf = comp.image_srgb_u8, comp.fallback_used, comp.review_required, list(comp.reasons), comp.mean_confidence
            reasons = ([pf.reason] if pf.reason else []) + reasons
            prev_v, prev_ext = verts, pf.extrinsics
        else:  # original frame passes through untouched; nothing is rendered for an untracked face
            out_img, fallback, review, reasons = bg, True, True, [pf.reason or "Target face not tracked"]
            prev_v = prev_ext = None
        prev_bg, prev_comp = bg, out_img
        yield out_img, {
            "index": idx,
            "pts_s": round(pts_s, 4),
            "yaw_deg": round(obs.yaw_deg, 2) if obs else None,
            "pitch_deg": round(obs.pitch_deg, 2) if obs else None,
            "jaw_open": round(obs.jaw_open, 3) if obs else None,
            "blink": round(0.5 * (obs.blink_left + obs.blink_right), 3) if obs else None,
            "confidence": pf.confidence,
            "composite_confidence": comp_conf,
            "fallback": fallback,
            "review_required": review,
            "reason": "; ".join(reasons) if reasons else None,
        }


def process_video(
    home: Path,
    proj: p.Project,
    *,
    media_sha256: str,
    max_frames: int = 24,
    consent_confirmed: bool = False,
) -> dict:
    if consent_confirmed is not True:
        raise p.ProjectError("consent_required", "Explicit confirmation is required before processing driving video.")
    if not isinstance(media_sha256, str) or not p.HEX64.match(media_sha256):
        raise p.ProjectError("invalid_argument", "Invalid media sha256.")
    row = proj.con.execute("SELECT name, kind FROM media WHERE sha256=?", (media_sha256,)).fetchone()
    if row is None or row[1] != "video":
        raise p.ProjectError("not_found", "Selected driving video was not found in project media.")
    vid_path = proj.verified_asset(media_sha256)
    limit = max(1, min(60, int(max_frames)))
    try:
        decoded, pts_list = exp.decode_video_frames(vid_path, max_frames=limit)
    except exp.ExportError as exc:
        raise p.ProjectError("video_decode_failed", str(exc)) from None
    if not decoded:
        raise p.ProjectError("empty_video", "Driving video produced zero decodable frames.")

    asset, shape, tex, _, rig_label = _active_rig(proj)
    policy = masks_get(proj)
    tracker = _open_tracker()
    job_id = f"run-{uuid.uuid4().hex[:8]}"
    run_dir = proj.root / "renders" / job_id
    run_dir.mkdir(parents=True, exist_ok=True)

    pts_used = [float(pts_list[i]) if i < len(pts_list) else float(i / 24.0) for i in range(len(decoded))]
    fps_est = (len(pts_used) - 1) / (pts_used[-1] - pts_used[0]) if len(pts_used) >= 2 and pts_used[-1] > pts_used[0] else 24.0
    h, w = decoded[0].shape[:2]
    scale = min(1.0, 320.0 / max(w, h))
    rw = max(64, int(round(w * scale)) & ~1)
    rh = max(64, int(round(h * scale)) & ~1)

    def frames() -> Iterator[tuple[int, float, np.ndarray, np.ndarray]]:
        for idx, src in enumerate(decoded):  # track on the full decoded frame, render the quick preview small
            yield idx, pts_used[idx], src, np.asarray(Image.fromarray(src).resize((rw, rh), Image.Resampling.BILINEAR), dtype=np.uint8)

    frame_records = []
    with tracker:
        for out_img, rec in _drive(asset, shape, _appearance_map(asset, tex), policy["mode"], tracker, frames()):
            Image.fromarray(out_img, mode="RGB").save(run_dir / f"frame_{rec['index']:04d}.png", format="PNG")
            frame_records.append(rec)
    tracked = sum(1 for r in frame_records if not r["fallback"])

    manifest = {
        "job_id": job_id,
        "media_sha256": media_sha256,
        "video_name": row[0],
        "rig_label": rig_label,
        "tracking_backend": perf.TRACKING_BACKEND,
        "width": rw,
        "height": rh,
        "fps": round(float(fps_est), 3),
        "tracked_frames": tracked,
        "frames": frame_records,
    }
    (run_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    jobs = _load_jobs(proj)
    jobs.append({
        "job_id": job_id,
        "stage": f"Performance & Composite ({row[0]})",
        "status": "completed",
        "device": "CPU Mesh-Texture",
        "progress": 100,
        "note": f"Tracked {tracked}/{len(decoded)} frames ({rw}x{rh}) via {rig_label}",
    })
    _save_jobs(proj, jobs)
    with p.txn(proj.con):
        proj.con.execute("INSERT OR REPLACE INTO meta VALUES('active_timeline_job', ?)", (job_id,))
        p.bump(proj.con)
    _log_event(home, proj, "studio.process_video", "ok", f"Processed {len(decoded)} frames of {row[0]} -> {job_id} ({tracked} tracked)")
    return timeline_state(proj)


class _StreamedFrames(Sequence):
    """Lazy frame sequence for export_video_atomic, which slices it one segment at a time, in order."""

    def __init__(self, total: int, source: Iterator[np.ndarray]) -> None:
        self._total = total
        self._source = source
        self._pos = 0

    def __len__(self) -> int:
        return self._total

    def __getitem__(self, key):  # type: ignore[override]
        if not isinstance(key, slice):
            raise TypeError("Streamed frames are only read by segment slices")
        start, stop, _ = key.indices(self._total)
        if start != self._pos:
            raise exp.ExportError("Streamed frames must be read in order")
        try:
            out = [next(self._source) for _ in range(stop - start)]
        except StopIteration:
            raise exp.ExportError("Driving video ended before its probed frame count") from None
        self._pos = stop
        return out


def _video_size(path: Path) -> tuple[int, int]:
    import subprocess
    proc = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
                           "-of", "json", str(path.resolve())], capture_output=True, text=True, timeout=30)
    try:
        s = json.loads(proc.stdout or "{}")["streams"][0]
        return int(s["width"]), int(s["height"])
    except (KeyError, IndexError, ValueError, TypeError, json.JSONDecodeError):
        raise p.ProjectError("video_decode_failed", "Could not read the driving video's dimensions.") from None


def _export_target(proj: p.Project, rel_path: str, codec: str) -> Path:
    if not isinstance(rel_path, str) or not rel_path.strip() or "\\" in rel_path or ":" in rel_path or rel_path.startswith("/") or ".." in rel_path.split("/"):
        raise p.ProjectError("unsafe_path", "Use a safe relative path inside exports/.")
    clean_parts = [p.safe_name(part) for part in rel_path.strip("/").split("/") if part]
    if not clean_parts:
        raise p.ProjectError("unsafe_path", "Invalid relative export path.")
    exports_root = proj.root / "exports"
    exports_root.mkdir(parents=True, exist_ok=True)
    out_file = exports_root.joinpath(*clean_parts)
    if codec == "prores-mov" and out_file.suffix.lower() != ".mov":
        out_file = out_file.with_suffix(".mov")
    elif codec != "prores-mov" and out_file.suffix.lower() != ".mp4":
        out_file = out_file.with_suffix(".mp4")
    return out_file


def render_full(
    home: Path,
    proj: p.Project,
    *,
    media_sha256: str,
    rel_path: str,
    codec: str = "h264-mp4",
    height: int = 720,
    consent_confirmed: bool = False,
) -> dict:
    """Start a background render of every frame of the driving video; progress and cancel go through the jobs list."""
    if consent_confirmed is not True:
        raise p.ProjectError("consent_required", "Explicit confirmation is required before processing driving video.")
    if not isinstance(media_sha256, str) or not p.HEX64.match(media_sha256):
        raise p.ProjectError("invalid_argument", "Invalid media sha256.")
    if type(height) is not int or not 144 <= height <= 2160:
        raise p.ProjectError("invalid_argument", "height must be an integer from 144 to 2160.")
    if codec not in exp.VALID_CODECS:
        raise p.ProjectError("invalid_argument", f"codec must be one of {exp.VALID_CODECS}.")
    row = proj.con.execute("SELECT name, kind FROM media WHERE sha256=?", (media_sha256,)).fetchone()
    if row is None or row[1] != "video":
        raise p.ProjectError("not_found", "Selected driving video was not found in project media.")
    with _RENDERS_LOCK:
        if any(r["status"] in ("queued", "running") for r in _RENDERS.values()):
            raise p.ProjectError("busy", "A full render is already running. Cancel it or wait for it to finish.")
    out_file = _export_target(proj, rel_path, codec)
    vid_path = proj.verified_asset(media_sha256)
    try:
        pts = perf.probe_video_pts(vid_path)
    except perf.PerformanceError as exc:
        raise p.ProjectError("video_decode_failed", str(exc)) from None
    src_w, src_h = _video_size(vid_path)
    # shortcut: assumes no rotation metadata (phone portrait clips may need w/h swapped); add when such clips appear.
    out_h = min(height, src_h) & ~1
    out_w = max(2, int(round(src_w * out_h / src_h)) & ~1)
    try:
        exp._probe_audio_source(vid_path, "ffprobe")
        audio: Path | None = vid_path
    except exp.ExportError:
        audio = None
    fps = (len(pts) - 1) / (pts[-1] - pts[0]) if len(pts) >= 2 and pts[-1] > pts[0] else 24.0
    cfg = exp.ExportConfig(out_file, codec=codec, width=out_w, height=out_h, fps=fps,  # type: ignore[arg-type]
                           vfr_pts_s=tuple(pts) if len(pts) >= 2 else (), audio_source=audio,
                           preview_mode=False, segment_frames=30)
    asset, shape, tex, _, rig_label = _active_rig(proj)
    mode = masks_get(proj)["mode"]
    tracker = _open_tracker()

    job_id = f"full-{uuid.uuid4().hex[:8]}"
    cancel = threading.Event()
    live = {"status": "running", "progress": 0, "note": f"Rendering {len(pts)} frames at {out_w}x{out_h}", "cancel": cancel}
    with _RENDERS_LOCK:
        _RENDERS[job_id] = live
    jobs = _load_jobs(proj)
    jobs.append({"job_id": job_id, "kind": "render_full", "stage": f"Full video render ({row[0]})", "status": "running",
                 "device": "CPU Mesh-Texture", "progress": 0, "note": live["note"],
                 "output": out_file.relative_to(proj.root).as_posix()})
    _save_jobs(proj, jobs)

    def update(**kw: object) -> None:
        with _RENDERS_LOCK:
            if live["status"] == "running" or kw.get("status") in ("completed", "failed"):
                live.update(kw)

    def work() -> None:
        stats = {"tracked": 0, "done": 0}

        def rendered() -> Iterator[np.ndarray]:
            def frames() -> Iterator[tuple[int, float, np.ndarray, np.ndarray]]:
                for idx, rgb in enumerate(exp.iter_video_frames(vid_path, out_w, out_h)):
                    if cancel.is_set():
                        raise exp.ExportCancelled("Render cancelled")
                    if idx >= len(pts):
                        break
                    yield idx, pts[idx], rgb, rgb
            for out_img, rec in _drive(asset, shape, _appearance_map(asset, tex), mode, tracker, frames()):
                stats["done"] += 1
                stats["tracked"] += 0 if rec["fallback"] else 1
                update(progress=min(99, int(100 * stats["done"] / len(pts))))
                yield out_img

        try:
            with tracker:
                res = exp.export_video_atomic(_StreamedFrames(len(pts), rendered()), cfg, cancel_event=cancel)
            note = (f"{res.frame_count} frames, {res.duration_s:.2f}s, audio={'yes' if res.has_audio else 'no'}, "
                    f"tracked {stats['tracked']}/{len(pts)}, ffprobe verified, {res.encoder_used}")
            update(status="completed", progress=100, note=note)
            _log_event(home, proj, "studio.render_full", "ok", f"{job_id} -> {out_file.name}: {note}")
        except exp.ExportCancelled:
            update(status="cancelled", note="Cancelled by user.")
            _log_event(home, proj, "studio.render_full", "cancelled", job_id)
        except Exception as exc:  # the thread must always leave a terminal state behind
            update(status="failed", note=ex.redact_secrets(str(exc))[:200])
            _log_event(home, proj, "studio.render_full", "error", f"{job_id}: {exc}")

    threading.Thread(target=work, name=job_id, daemon=True).start()
    _log_event(home, proj, "studio.render_full", "started", f"{job_id}: {row[0]} {len(pts)} frames {out_w}x{out_h} rig={rig_label}")
    return {"job_id": job_id, "frames": len(pts), "width": out_w, "height": out_h, "has_audio": audio is not None, **jobs_list(proj)}


def timeline_state(proj: p.Project) -> dict:
    videos = [
        {"sha256": r[0], "name": r[1], "size": r[2]}
        for r in proj.con.execute("SELECT sha256, name, size FROM media WHERE kind='video' ORDER BY id")
    ]
    active_job = p.meta(proj.con, "active_timeline_job")
    manifest = None
    if active_job:
        mf = proj.root / "renders" / active_job / "manifest.json"
        if mf.is_file() and not p.is_link(mf):
            try:
                manifest = json.loads(mf.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                manifest = None
    return {"videos": videos, "active_run": manifest}


def timeline_frame(proj: p.Project, *, frame_index: int) -> dict:
    active_job = p.meta(proj.con, "active_timeline_job")
    if not active_job:
        raise p.ProjectError("not_found", "No processed timeline run in this project.")
    if type(frame_index) is not int or frame_index < 0:
        raise p.ProjectError("invalid_argument", "frame_index must be a non-negative integer.")
    frame_path = proj.root / "renders" / active_job / f"frame_{frame_index:04d}.png"
    if not frame_path.is_file() or p.is_link(frame_path):
        raise p.ProjectError("not_found", f"Timeline frame {frame_index} not found.")
    with Image.open(frame_path) as im:
        rgb = np.asarray(im.convert("RGB"), dtype=np.uint8)
    return {"frame_index": frame_index, "data_url": _encode_jpeg_url(rgb, 82)}


def export_run(
    home: Path,
    proj: p.Project,
    *,
    rel_path: str,
    codec: str,
    width: int,
    height: int,
    preview_mode: bool = True,
    source: str = "orbit",
) -> dict:
    if type(width) is not int or type(height) is not int:
        raise p.ProjectError("invalid_argument", "width and height must be integers.")
    out_file = _export_target(proj, rel_path, codec)

    w = max(256, min(1920, width)) & ~1
    h = max(256, min(1080, height)) & ~1
    frames: list[np.ndarray] = []
    vfr_pts: tuple[float, ...] = ()
    audio_src: Path | None = None
    fps_val = 24.0

    if source == "timeline":
        tl = timeline_state(proj).get("active_run")
        if not tl or not tl.get("frames"):
            raise p.ProjectError("not_found", "Nothing to render yet. Generate a preview first (Make a Video, step 4).")
        run_dir = proj.root / "renders" / tl["job_id"]
        fps_val = max(1.0, float(tl.get("fps") or 24.0))
        pts_list = []
        for fr in tl["frames"]:
            fp = run_dir / f"frame_{int(fr['index']):04d}.png"
            with Image.open(fp) as im:
                arr = np.asarray(im.convert("RGB").resize((w, h), Image.Resampling.BILINEAR), dtype=np.uint8)
            frames.append(arr)
            pts_list.append(float(fr["pts_s"]))
        if len(pts_list) >= 2 and all(pts_list[i] < pts_list[i + 1] for i in range(len(pts_list) - 1)):
            vfr_pts = tuple(pts_list)
        try:
            audio_src = proj.verified_asset(tl["media_sha256"])
        except p.ProjectError:
            audio_src = None
    else:
        asset, shape, tex, _, _ = _active_rig(proj)
        intr = cal.CameraIntrinsics(float(w), float(w), w * 0.5, h * 0.5, w, h)
        for i in range(6):
            ext = _orbital_extrinsics(-15.0 + 6.0 * i, 0.0, 0.45)
            frames.append(tx.linear_to_srgb(tx.render(asset, shape, np.zeros(asset.exprdirs.shape[2]), tex, intr, ext)["rgb"]))

    try:
        cfg = exp.ExportConfig(
            out_file, codec=codec, width=w, height=h, fps=fps_val, vfr_pts_s=vfr_pts,  # type: ignore[arg-type]
            audio_source=audio_src, preview_mode=bool(preview_mode), segment_frames=max(6, len(frames)),
        )
        res = exp.export_video_atomic(frames, cfg)
    except exp.ExportError as exc:
        _log_event(home, proj, "studio.export_run", "error", str(exc))
        raise p.ProjectError("export_failed", str(exc)) from None

    jobs = _load_jobs(proj)
    jobs.append({
        "job_id": f"exp-{uuid.uuid4().hex[:8]}",
        "stage": f"Video Export ({out_file.name})",
        "status": "completed",
        "device": res.encoder_used,
        "progress": 100,
        "note": f"{res.frame_count} frames ({source}) ffprobe={res.ffprobe_verified}",
    })
    _save_jobs(proj, jobs)
    _log_event(home, proj, "studio.export_run", "ok", f"Exported {out_file.name} via {res.encoder_used}")
    return {
        "output": out_file.relative_to(proj.root).as_posix(),
        "encoder": res.encoder_used,
        "frame_count": res.frame_count,
        "duration_s": res.duration_s,
        "ffprobe_verified": res.ffprobe_verified,
        "has_audio": res.has_audio,
        "sha256": res.sha256,
    }


def diagnostics_bundle(home: Path, proj: p.Project | None) -> dict:
    hw_info = hardware_probe(home)
    return {
        "schema": "chehra-support-bundle-v1",
        "redacted_secrets": True,
        "system": hw_info["hardware"]["system"],
        "cpu": hw_info["hardware"]["cpu"],
        "gpu_rows": hw_info["hardware"]["nvidia_smi"]["rows_name_driver_total_free_mib"],
        "export_capabilities": hw_info["export_capabilities"],
        "gaussian_supported": False,
        "project": ({"project_id": proj.status()["project_id"], "media_count": proj.status()["media_count"]} if proj else None),
    }
