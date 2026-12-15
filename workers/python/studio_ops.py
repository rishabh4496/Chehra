"""Stages 29-30 & 35: Worker-backed studio operations exposed over authenticated IPC."""

from __future__ import annotations

import base64
import hashlib
import io
import json
import math
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import calibration as cal
import expansion as ex
import exporter as exp
import faceset3d as fs
import project as p
import texture as tx
from workers.python import hardware as hw

_STUDIO_CACHE: dict[str, object] = {}


def _canonical_studio_rig() -> tuple[cal.ParametricHeadAsset, np.ndarray, tx.Texture]:
    """Deterministic calibration rig for live mesh-texture viewport rendering when no .faceset3d is loaded."""
    if "rig" in _STUDIO_CACHE:
        return _STUDIO_CACHE["rig"]  # type: ignore[return-value]

    # Build a clean right-handed parametric head surface (no fabricated personal likeness).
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
            faces.append([a, b, e])
            faces.append([a, e, d])
    faces_arr = np.array(faces, dtype=np.int32)
    shapedirs = np.zeros((len(verts), 3, 2), dtype=np.float64)
    exprdirs = np.zeros((len(verts), 3, 2), dtype=np.float64)
    # Channel 0 = jaw drop on lower front vertices; Channel 1 = eye blink compression
    lower = verts[:, 1] < -0.015
    exprdirs[lower, 1, 0] = -0.016
    eyes = (verts[:, 1] > 0.01) & (verts[:, 1] < 0.045) & (verts[:, 2] > 0.05)
    exprdirs[eyes, 1, 1] = -0.008
    lm = np.arange(min(24, len(verts)), dtype=np.int32)
    asset = cal.ParametricHeadAsset("chehra-calibration-rig", verts, shapedirs, exprdirs, faces_arr, lm, lm[:8], (0, 5))

    atlas = tx.Atlas.for_faces(len(faces_arr), 192)
    f_map, bary = atlas.texels()
    used = f_map >= 0
    pts = np.einsum("nk,nkd->nd", bary[used], verts[faces_arr[f_map[used]]])
    color = np.zeros(f_map.shape + (3,), dtype=np.float64)
    # Neutral metric calibration grid shading (clearly geometric, not a fake human face)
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


def hardware_probe(home: Path) -> dict:
    home.mkdir(parents=True, exist_ok=True)
    probe = hw.probe(home)
    exp_caps = exp.probe_export_capabilities()
    return {
        "hardware": probe,
        "export_capabilities": exp_caps.__dict__,
        "gaussian_supported": False,
        "gaussian_reason": "Stage 12 PyTorch 2.14.1+cu126 / gsplat qualification failed; mesh-texture active.",
    }


def models_status() -> dict:
    reg = json.loads((ROOT / "registry" / "models.json").read_text(encoding="utf-8"))
    dl_dir = ROOT / ".cache" / "downloads"
    items = []
    for art in reg.get("artifacts", []):
        fn = art.get("filename")
        installed = False
        verified = False
        if fn and (dl_dir / fn).is_file():
            installed = True
            if art.get("sha256"):
                verified = hashlib.sha256((dl_dir / fn).read_bytes()).hexdigest() == art["sha256"]
        items.append({
            "id": art["id"],
            "name": art["name"],
            "status": art["status"],
            "license": (art.get("license") or {}).get("spdx") or "Unrecorded",
            "size": art.get("size"),
            "sha256_prefix": (art.get("sha256") or "")[:12] or "none",
            "installed_in_cache": installed,
            "hash_verified": verified,
            "reason": art.get("reason", ""),
        })
    return {"registry_version": reg.get("registry_version"), "items": items}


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
) -> dict:
    """Render a real mesh-texture frame from the Python worker inside the 64 KiB IPC budget."""
    valid_passes = ("rgb", "depth", "normals", "motion", "confidence", "ab")
    if pass_id not in valid_passes:
        raise p.ProjectError("invalid_argument", f"pass_id must be one of {valid_passes}.")
    if type(width) is not int or type(height) is not int:
        raise p.ProjectError("invalid_argument", "width and height must be integers.")
    for name, v in (("yaw_deg", yaw_deg), ("pitch_deg", pitch_deg), ("zoom", zoom), ("jaw_open", jaw_open), ("blink", blink)):
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(float(v)):
            raise p.ProjectError("invalid_argument", f"{name} must be finite.")
    w = max(96, min(256, int(width)))
    h = max(72, min(192, int(height)))
    z_clamped = max(0.5, min(2.0, float(zoom)))

    t0 = time.perf_counter()
    asset, shape, tex = _canonical_studio_rig()
    expr = np.array([float(np.clip(jaw_open, 0.0, 1.0)), float(np.clip(blink, 0.0, 1.0))], dtype=np.float64)
    intr = cal.CameraIntrinsics(280.0 * z_clamped, 280.0 * z_clamped, w * 0.5, h * 0.5, w, h)
    yaw_r = math.radians(float(yaw_deg))
    pitch_r = math.radians(float(pitch_deg))
    dist = 0.45
    eye = np.array([dist * math.cos(pitch_r) * math.sin(yaw_r), dist * math.sin(pitch_r), dist * math.cos(pitch_r) * math.cos(yaw_r)])
    fwd = -eye / np.linalg.norm(eye)
    right = np.cross(fwd, np.array([0.0, 1.0, 0.0]))
    if np.linalg.norm(right) < 1e-6:
        right = np.array([1.0, 0.0, 0.0])
    right /= np.linalg.norm(right)
    down = np.cross(fwd, right)
    rot_wc = np.vstack([right, down / np.linalg.norm(down), fwd])
    ext = cal.CameraExtrinsics(cal.matrix_to_rodrigues(rot_wc), -rot_wc @ eye)

    ren = tx.render(asset, shape, expr, tex, intr, ext)
    hit = ren["alpha"] > 0.5
    if pass_id == "depth":
        d = ren["depth"]
        d_norm = np.where(hit, np.clip(1.0 - (d - 0.30) / 0.30, 0.0, 1.0), 0.0)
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
        neutral_ren = tx.render(asset, shape, np.zeros(2, dtype=np.float64), tex, intr, ext)
        delta = np.linalg.norm(ren["rgb"] - neutral_ren["rgb"], axis=2)
        mag = np.clip(delta * 4.0, 0.0, 1.0)
        img_u8 = np.zeros((h, w, 3), dtype=np.uint8)
        img_u8[..., 0] = np.clip(mag * 255.0, 0, 255).astype(np.uint8)
        img_u8[..., 1] = np.clip((1.0 - np.abs(mag - 0.5) * 2.0) * 180.0 * hit, 0, 255).astype(np.uint8)
        img_u8[..., 2] = np.where(hit, 48, 0).astype(np.uint8)
    elif pass_id == "ab":
        clay = np.repeat((np.clip(ren["alpha"], 0.0, 1.0) * 0.65 * 255.0).astype(np.uint8)[..., None], 3, axis=2)
        shaded = tx.linear_to_srgb(ren["rgb"])
        img_u8 = shaded.copy()
        img_u8[:, : w // 2] = clay[:, : w // 2]
        img_u8[:, w // 2 : w // 2 + 1] = [45, 212, 191]
    else:
        img_u8 = tx.linear_to_srgb(ren["rgb"])

    buf = io.BytesIO()
    Image.fromarray(img_u8, mode="RGB").save(buf, format="JPEG", quality=85)
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    ms = round((time.perf_counter() - t0) * 1000.0, 2)
    return {
        "data_url": f"data:image/jpeg;base64,{b64}",
        "render_ms": ms,
        "width": w,
        "height": h,
        "backend": "mesh-texture",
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
    caps = []
    for pid, cap in ex.PROVIDER_CAPABILITIES.items():
        caps.append({
            "provider": pid,
            "model_id": cap.model_id,
            "estimated_cost_usd": cap.estimated_cost_usd,
            "supports_guide": cap.supports_guide_image,
            "terms_url": cap.terms_url,
        })
    return {"offline_default": True, "providers": caps}


def faceset_list(proj: p.Project) -> dict:
    ident_dir = proj.root / "identities"
    items = []
    if ident_dir.is_dir() and not p.is_link(ident_dir):
        for f in sorted(ident_dir.glob("*.faceset3d")):
            if not p.is_link(f) and f.is_file():
                items.append({"name": f.stem, "filename": f.name, "size": f.stat().st_size})
    return {"identities": items}


def faceset_export_demo(proj: p.Project, name: str) -> dict:
    safe = p.safe_name(name)
    ident_dir = proj.root / "identities"
    ident_dir.mkdir(parents=True, exist_ok=True)
    out = ident_dir / f"{safe}.faceset3d"
    asset, shape, tex = _canonical_studio_rig()
    intr = cal.CameraIntrinsics(280.0, 280.0, 64.0, 64.0, 128, 128)
    ext = cal.CameraExtrinsics(np.array([math.pi, 0.0, 0.0]), np.array([0.0, 0.0, 0.45]))
    img = tx.linear_to_srgb(tx.render(asset, shape, np.zeros(2), tex, intr, ext)["rgb"])
    view = tx.FusionView(img, intr, ext, np.zeros(2), genuine=True)
    head_sha = "0" * 64
    fs.export_faceset(
        out, asset=asset, head_sha256=head_sha, shape=shape, texture=tex,
        views=[view], provenance={"project_id": proj.status()["project_id"], "mode": "calibration-rig"},
    )
    return {"exported": out.name, "size": out.stat().st_size}


def faceset_delete(proj: p.Project, name: str, confirmed: bool) -> dict:
    safe = p.safe_name(name)
    target = proj.root / "identities" / f"{safe}.faceset3d"
    try:
        fs.delete_faceset(target, confirmed=confirmed)
    except fs.FacesetError as exc:
        raise p.ProjectError("faceset_error", str(exc)) from None
    return faceset_list(proj)


def export_run(proj: p.Project, *, rel_path: str, codec: str, width: int, height: int, preview_mode: bool = True) -> dict:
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

    if type(width) is not int or type(height) is not int:
        raise p.ProjectError("invalid_argument", "width and height must be integers.")
    w = max(256, min(1920, width))
    h = max(256, min(1080, height))
    if w % 2:
        w -= 1
    if h % 2:
        h -= 1
    asset, shape, tex = _canonical_studio_rig()
    intr = cal.CameraIntrinsics(float(w), float(w), w * 0.5, h * 0.5, w, h)
    frames = []
    for i in range(6):
        yaw = math.radians(-15.0 + 6.0 * i)
        eye = np.array([0.45 * math.sin(yaw), 0.0, 0.45 * math.cos(yaw)])
        fwd = -eye / np.linalg.norm(eye)
        right = np.cross(fwd, np.array([0.0, 1.0, 0.0]))
        right /= np.linalg.norm(right)
        down = np.cross(fwd, right)
        rot_wc = np.vstack([right, down / np.linalg.norm(down), fwd])
        ext = cal.CameraExtrinsics(cal.matrix_to_rodrigues(rot_wc), -rot_wc @ eye)
        frames.append(tx.linear_to_srgb(tx.render(asset, shape, np.zeros(2), tex, intr, ext)["rgb"]))

    try:
        cfg = exp.ExportConfig(out_file, codec=codec, width=w, height=h, fps=24.0, preview_mode=bool(preview_mode), segment_frames=6)  # type: ignore[arg-type]
        res = exp.export_video_atomic(frames, cfg)
    except exp.ExportError as exc:
        raise p.ProjectError("export_failed", str(exc)) from None
    return {
        "output": out_file.relative_to(proj.root).as_posix(),
        "encoder": res.encoder_used,
        "frame_count": res.frame_count,
        "duration_s": res.duration_s,
        "ffprobe_verified": res.ffprobe_verified,
        "sha256": res.sha256,
    }


def diagnostics_bundle(home: Path, proj: p.Project | None) -> dict:
    """Redacted support bundle excluding API keys, personal images, and external absolute paths."""
    hw_info = hardware_probe(home)
    bundle = {
        "schema": "chehra-support-bundle-v1",
        "redacted_secrets": True,
        "system": hw_info["hardware"]["system"],
        "cpu": hw_info["hardware"]["cpu"],
        "gpu_rows": hw_info["hardware"]["nvidia_smi"]["rows_name_driver_total_free_mib"],
        "export_capabilities": hw_info["export_capabilities"],
        "gaussian_supported": False,
        "project": ({"project_id": proj.status()["project_id"], "media_count": proj.status()["media_count"]} if proj else None),
    }
    return bundle
