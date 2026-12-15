"""Stage 12: UV texture fusion, mesh-texture rendering and saved identities, NumPy only.

The approved head has no UV layout, so each triangle gets its own square in a generated atlas: no third-party
layout is used and no two surfaces share texels. Every texel maps to a real point on its triangle, so fusion
samples genuine geometry everywhere. Colors are fused and rendered in linear light.
"""

from __future__ import annotations

import hashlib
import io
import json
import math
import os
import sys
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

import numpy as np

import calibration as cal

SOURCE_UNOBSERVED, SOURCE_SYNTHETIC, SOURCE_GENUINE = 0, 1, 2
IDENTITY_FORMAT = "chehra-identity-mesh-texture"
IDENTITY_VERSION = 1
MAX_CELL = 64  # texels per face side; saving and loading share this limit
MAX_MANIFEST_BYTES = 64 * 1024
MAX_IDENTITY_BYTES = 256 * 1024 * 1024  # a 2048 atlas in float64 is about 135 MB


_SRGB_C = np.arange(256, dtype=np.float64) / 255.0
_SRGB_TO_LINEAR_LUT = np.where(_SRGB_C <= 0.04045, _SRGB_C / 12.92, ((_SRGB_C + 0.055) / 1.055) ** 2.4)


def srgb_to_linear(rgb_u8: np.ndarray) -> np.ndarray:
    arr = np.asarray(rgb_u8)
    if arr.dtype == np.uint8:
        return _SRGB_TO_LINEAR_LUT[arr]
    c = arr.astype(np.float64) / 255.0
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def linear_to_srgb(lin: np.ndarray) -> np.ndarray:
    c = np.clip(lin, 0.0, 1.0)
    s = np.where(c <= 0.0031308, c * 12.92, 1.055 * c ** (1 / 2.4) - 0.055)
    return np.round(s * 255.0).astype(np.uint8)


@dataclass(frozen=True)
class Atlas:
    """One square of cell x cell texels per face; texel (i, j) of face f sits at local (s, t) = (i, j) / (cell - 1)."""

    n_faces: int
    cols: int
    cell: int

    @classmethod
    def for_faces(cls, n_faces: int, size: int) -> "Atlas":
        cols = math.ceil(math.sqrt(max(n_faces, 1)))
        if n_faces < 1 or size // cols < 4:
            raise cal.CalibrationError(f"atlas size {size} is too small for {n_faces} faces")
        if size // cols > MAX_CELL:
            raise cal.CalibrationError(f"atlas size {size} gives over {MAX_CELL} texels per face; use a smaller atlas")
        return cls(n_faces, cols, size // cols)

    @property
    def size(self) -> int:
        return self.cols * self.cell

    def texels(self) -> tuple[np.ndarray, np.ndarray]:
        """Face id (-1 unused) and barycentrics for every texel; texels past the hypotenuse clamp onto the triangle."""
        n = self.cell
        s, t = np.meshgrid(np.arange(n) / (n - 1), np.arange(n) / (n - 1), indexing="xy")
        bary = np.stack([1.0 - s - t, s, t], axis=-1)
        bary = np.maximum(bary, 0.0)
        bary /= bary.sum(axis=-1, keepdims=True)
        face = np.full((self.size, self.size), -1, dtype=np.int64)
        tile = np.zeros((self.size, self.size, 3))
        for f in range(self.n_faces):
            r, c = divmod(f, self.cols)
            face[r * n:(r + 1) * n, c * n:(c + 1) * n] = f
            tile[r * n:(r + 1) * n, c * n:(c + 1) * n] = bary
        return face, tile

    def lookup(self, face: np.ndarray, bary: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Texel coordinates (x, y) for points given by face id and barycentrics."""
        r, c = np.divmod(face, self.cols)
        return c * self.cell + bary[..., 1] * (self.cell - 1), r * self.cell + bary[..., 2] * (self.cell - 1)


def rasterize(verts: np.ndarray, faces: np.ndarray, intr: cal.CameraIntrinsics, ext: cal.CameraExtrinsics):
    """Z-buffered rasterization at integer pixel centers with perspective-correct barycentrics.

    Returns depth (inf where empty), face id (-1 where empty) and barycentrics, each per pixel."""
    h, w = intr.height, intr.width
    uv, z, valid = cal.project_points(verts, intr, ext)
    depth = np.full((h, w), np.inf)
    face_id = np.full((h, w), -1, dtype=np.int64)
    bary = np.zeros((h, w, 3))
    cam = verts @ ext.rotation_matrix().T + ext.tvec
    normal = np.cross(cam[faces[:, 1]] - cam[faces[:, 0]], cam[faces[:, 2]] - cam[faces[:, 0]])
    front = np.sum(normal * -cam[faces[:, 0]], axis=1) > 0  # outward winding: front faces point at the camera
    inv_z_verts = 1.0 / np.where(valid, z, 1.0)
    for f in np.flatnonzero(front & valid[faces].all(axis=1)):
        f_idx = faces[f]
        p = uv[f_idx]
        x0, x1 = max(math.ceil(p[:, 0].min()), 0), min(math.floor(p[:, 0].max()), w - 1)
        y0, y1 = max(math.ceil(p[:, 1].min()), 0), min(math.floor(p[:, 1].max()), h - 1)
        if x0 > x1 or y0 > y1:
            continue
        p0x, p0y = float(p[0, 0]), float(p[0, 1])
        p1x, p1y = float(p[1, 0]), float(p[1, 1])
        p2x, p2y = float(p[2, 0]), float(p[2, 1])
        area = (p1x - p0x) * (p2y - p0y) - (p2x - p0x) * (p1y - p0y)
        if abs(area) < 1e-12:
            continue
        inv_area = 1.0 / area
        xs = np.arange(x0, x1 + 1, dtype=np.float64)[None, :]
        ys = np.arange(y0, y1 + 1, dtype=np.float64)[:, None]
        b1 = ((xs - p0x) * (p2y - p0y) - (p2x - p0x) * (ys - p0y)) * inv_area
        b2 = ((p1x - p0x) * (ys - p0y) - (xs - p0x) * (p1y - p0y)) * inv_area
        b0 = 1.0 - b1 - b2
        inside = (b0 >= -1e-9) & (b1 >= -1e-9) & (b2 >= -1e-9)
        if not inside.any():
            continue
        iz0, iz1, iz2 = float(inv_z_verts[f_idx[0]]), float(inv_z_verts[f_idx[1]]), float(inv_z_verts[f_idx[2]])
        d = 1.0 / (b0 * iz0 + b1 * iz1 + b2 * iz2)
        win = depth[y0:y1 + 1, x0:x1 + 1]
        hit = inside & (d < win)
        if not hit.any():
            continue
        win[hit] = d[hit]
        face_id[y0:y1 + 1, x0:x1 + 1][hit] = f
        d_hit = d[hit]
        bary[y0:y1 + 1, x0:x1 + 1][hit] = np.column_stack((
            b0[hit] * iz0 * d_hit,
            b1[hit] * iz1 * d_hit,
            b2[hit] * iz2 * d_hit,
        ))
    return depth, face_id, bary


def bilinear(img: np.ndarray, x: np.ndarray, y: np.ndarray) -> np.ndarray:
    h, w = img.shape[:2]
    x = np.clip(x, 0.0, w - 1.0)
    y = np.clip(y, 0.0, h - 1.0)
    x0, y0 = np.minimum(np.floor(x).astype(np.int64), w - 2), np.minimum(np.floor(y).astype(np.int64), h - 2)
    fx, fy = (x - x0)[..., None], (y - y0)[..., None]
    return ((img[y0, x0] * (1 - fx) + img[y0, x0 + 1] * fx) * (1 - fy)
            + (img[y0 + 1, x0] * (1 - fx) + img[y0 + 1, x0 + 1] * fx) * fy)


@dataclass(frozen=True)
class FusionView:
    image_rgb: np.ndarray            # (H, W, 3) uint8 sRGB
    intrinsics: cal.CameraIntrinsics
    extrinsics: cal.CameraExtrinsics
    expression: np.ndarray
    genuine: bool = True             # False for synthesized views; they only fill texels no genuine view saw


@dataclass(frozen=True)
class Texture:
    atlas: Atlas
    color: np.ndarray        # (S, S, 3) linear RGB
    confidence: np.ndarray   # (S, S) in [0, 1]: genuine coverage weight; 0 where only synthetic or nothing saw it
    source: np.ndarray       # (S, S) uint8: SOURCE_UNOBSERVED / SOURCE_SYNTHETIC / SOURCE_GENUINE
    gains: np.ndarray        # (V, 3) exposure gain applied to each view, relative to the best-covered genuine view


def sample_views_on_atlas(
    asset: cal.ParametricHeadAsset,
    shape: np.ndarray,
    views: Sequence[FusionView],
    atlas: Atlas,
    tf: np.ndarray,
    tb: np.ndarray,
    depth_tolerance_m: float = 0.002,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Sample views onto atlas texels; returns (samples, weights, world_view_dirs)."""
    if not views:
        raise cal.CalibrationError("View sampling needs at least one view")
    samples, weights, view_dirs = [], [], []
    for view in views:
        img = np.asarray(view.image_rgb)
        if img.shape != (view.intrinsics.height, view.intrinsics.width, 3) or img.dtype != np.uint8:
            raise cal.CalibrationError("Each view image must be uint8 (H, W, 3) matching its intrinsics")
        verts = cal.deform_vertices(asset, shape, view.expression)
        depth, face_id, _ = rasterize(verts, asset.faces, view.intrinsics, view.extrinsics)
        tri = verts[asset.faces[tf]]
        points = np.einsum("nk,nkd->nd", tb, tri)
        rot = view.extrinsics.rotation_matrix()
        cam = points @ rot.T + view.extrinsics.tvec
        uv, z, ok = cal.project_points(points, view.intrinsics, view.extrinsics)
        normal = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]) @ rot.T
        n_norm = np.maximum(np.linalg.norm(normal, axis=1, keepdims=True), 1e-12)
        c_norm = np.maximum(np.linalg.norm(cam, axis=1, keepdims=True), 1e-12)
        cos = np.sum((normal / n_norm) * (-cam / c_norm), axis=1)
        cam_pos_world = -rot.T @ view.extrinsics.tvec
        w_dir = cam_pos_world[None, :] - points
        w_unit = w_dir / np.maximum(np.linalg.norm(w_dir, axis=1, keepdims=True), 1e-12)
        px, py = np.round(uv[:, 0]).astype(np.int64), np.round(uv[:, 1]).astype(np.int64)
        inb = ok & (px >= 0) & (px < view.intrinsics.width) & (py >= 0) & (py < view.intrinsics.height)
        vis = np.zeros(len(tf), dtype=bool)
        nearest = (py[inb], px[inb])
        winner = face_id[nearest]
        vis[inb] = (winner >= 0) & (z[inb] <= depth[nearest] + depth_tolerance_m)
        covered = face_id >= 0
        masked = np.dstack((srgb_to_linear(img) * covered[..., None], covered))
        sample = bilinear(masked, uv[:, 0], uv[:, 1])
        coverage = sample[:, 3]
        # Ignore background corners of the bilinear footprint and downweight partial coverage.
        samples.append((sample[:, :3] / np.maximum(coverage, 1e-12)[:, None]).astype(np.float32))
        weights.append(np.where(vis & (cos > cal.MIN_VISIBLE_COS), cos * coverage, 0.0))
        view_dirs.append(w_unit.astype(np.float32))
    return np.stack(samples), np.stack(weights), np.stack(view_dirs)


def estimate_exposure_gains(samples: np.ndarray, weights: np.ndarray, genuine: np.ndarray) -> np.ndarray:
    """Scale each view to the best-covered genuine view by median ratio over shared texels."""
    ref = int(np.argmax(np.where(genuine, weights.sum(axis=1), -1.0)))
    gains = np.ones((len(samples), 3))
    for i in range(len(samples)):
        both = (weights[i] > 0) & (weights[ref] > 0) & (samples[i] > 1e-4).all(axis=1)  # shortcut: one global gain per view, upgrade to spatial gain if lighting varies across the face
        if i != ref and both.sum() >= 50:
            gains[i] = np.clip(np.median(samples[ref][both] / samples[i][both], axis=0), 0.25, 4.0)
    return gains


def clamped_atlas_coords(atlas: Atlas, face_ids: np.ndarray, bary: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Clamped texel coordinates inside each face's square so bilinear lookup never bleeds neighbors."""
    x, y = atlas.lookup(face_ids, bary)
    r, c = np.divmod(face_ids, atlas.cols)
    cell = atlas.cell
    return np.clip(x, c * cell, c * cell + cell - 1), np.clip(y, r * cell, r * cell + cell - 1)


def fuse_texture(asset: cal.ParametricHeadAsset, shape: np.ndarray, views: Sequence[FusionView],
                 atlas_size: int = 1024, depth_tolerance_m: float = 0.002,
                 view_weights: Sequence[float] | None = None) -> Texture:
    """Fuse views into the atlas with z-buffer visibility, foreshortening weights and per-view exposure gains."""
    if not views:
        raise cal.CalibrationError("Texture fusion needs at least one view")
    if not any(v.genuine for v in views):
        raise cal.CalibrationError("Texture fusion needs at least one genuine view")
    if view_weights is not None:
        vw = cal.ensure_finite(np.asarray(view_weights, dtype=np.float64), "view_weights").reshape(-1)
        if len(vw) != len(views) or np.any(vw < 0):
            raise cal.CalibrationError("view_weights must match views and be non-negative")
    else:
        vw = np.ones(len(views), dtype=np.float64)
    atlas = Atlas.for_faces(len(asset.faces), atlas_size)
    texel_face, texel_bary = atlas.texels()
    used = texel_face >= 0
    tf, tb = texel_face[used], texel_bary[used]
    samples, weights, _ = sample_views_on_atlas(asset, shape, views, atlas, tf, tb, depth_tolerance_m)
    weights = weights * vw[:, None]
    genuine = np.array([v.genuine for v in views])
    gains = estimate_exposure_gains(samples, weights, genuine)
    samples = samples * gains[:, None, :]

    def blend(mask):
        w = weights * mask[:, None]
        total = w.sum(axis=0)
        return np.einsum("vt,vtc->tc", w, samples) / np.maximum(total, 1e-12)[:, None], total

    g_color, g_total = blend(genuine)
    s_color, s_total = blend(~genuine)
    color = np.where((g_total > 0)[:, None], g_color, s_color)
    source = np.where(g_total > 0, SOURCE_GENUINE, np.where(s_total > 0, SOURCE_SYNTHETIC, SOURCE_UNOBSERVED))
    seen = source != SOURCE_UNOBSERVED
    if not seen.any():
        raise cal.CalibrationError("No texel was visible in any view")
    color[~seen] = np.median(color[seen], axis=0)  # inferred fill, marked unobserved with zero confidence

    out_color = np.zeros((atlas.size, atlas.size, 3))
    out_conf = np.zeros((atlas.size, atlas.size))
    out_src = np.zeros((atlas.size, atlas.size), dtype=np.uint8)
    out_color[used], out_conf[used], out_src[used] = color, np.clip(g_total, 0.0, 1.0), source
    return Texture(atlas, out_color, out_conf, out_src, gains)


def render(asset: cal.ParametricHeadAsset, shape: np.ndarray, expression: np.ndarray, texture: Texture,
           intr: cal.CameraIntrinsics, ext: cal.CameraExtrinsics) -> dict[str, np.ndarray]:
    """Mesh-texture render: linear RGB, coverage alpha, depth and per-pixel texture confidence."""
    if texture.atlas.n_faces != len(asset.faces):
        raise cal.CalibrationError("Texture atlas does not match the head topology")
    verts = cal.deform_vertices(asset, shape, expression)
    depth, face_id, bary = rasterize(verts, asset.faces, intr, ext)
    hit = face_id >= 0
    rgb = np.zeros((intr.height, intr.width, 3))
    conf = np.zeros((intr.height, intr.width))
    x, y = clamped_atlas_coords(texture.atlas, face_id[hit], bary[hit])
    rgb[hit] = bilinear(texture.color, x, y)
    conf[hit] = bilinear(texture.confidence[..., None], x, y)[:, 0]
    return {"rgb": rgb, "alpha": hit.astype(np.float64), "depth": np.where(hit, depth, 0.0), "confidence": conf}


def confidence_overlay(rgb_linear: np.ndarray, alpha: np.ndarray, confidence: np.ndarray) -> np.ndarray:
    """sRGB image where low-confidence surface is tinted magenta in proportion to its uncertainty."""
    tint = np.array([1.0, 0.0, 1.0])
    k = (alpha * (1.0 - np.clip(confidence, 0.0, 1.0)) * 0.7)[..., None]
    return linear_to_srgb(rgb_linear * (1 - k) + tint * k)


def save_identity(directory: Path, *, head_sha256: str, shape: np.ndarray, texture: Texture,
                  provenance: dict) -> Path:
    """Write identity.npz (no pickle) and identity.json, which pins the npz by SHA-256."""
    if not 4 <= texture.atlas.cell <= MAX_CELL:
        raise cal.CalibrationError(f"Atlas cell must be 4..{MAX_CELL} texels to be reloadable")
    directory.mkdir(parents=True, exist_ok=True)
    data = directory / "identity.npz"
    tmp = directory / "identity.npz.tmp"
    with tmp.open("wb") as f:
        np.savez(f, shape=np.asarray(shape, dtype=np.float64), color=np.asarray(texture.color, dtype=np.float64),
                 confidence=np.asarray(texture.confidence, dtype=np.float64), source=texture.source,
                 gains=texture.gains, atlas=np.array([texture.atlas.n_faces, texture.atlas.cols, texture.atlas.cell]))
    manifest = {"format": IDENTITY_FORMAT, "version": IDENTITY_VERSION, "head_sha256": head_sha256,
                "data_sha256": hashlib.sha256(tmp.read_bytes()).hexdigest(), "provenance": provenance}
    path = directory / "identity.json"
    path.with_suffix(".json.tmp").write_text(json.dumps(manifest, indent=2, sort_keys=True), encoding="utf-8")
    # The data lands before its manifest, so a crash never leaves a manifest pinning missing or partial data.
    os.replace(tmp, data)
    os.replace(path.with_suffix(".json.tmp"), path)
    return path


def load_identity(directory: Path, asset: cal.ParametricHeadAsset, head_sha256: str) -> tuple[np.ndarray, Texture, dict]:
    """Load a saved identity after checking its format, head pin, data hash, shapes and values.

    The hashed bytes are the bytes parsed, both files must be plain bounded files, and pickle is refused."""
    scripts = str(cal.ROOT / "scripts")
    if scripts not in sys.path:
        sys.path.insert(0, scripts)
    from model_security import VerificationError, bounded_read
    try:
        manifest = json.loads(bounded_read(directory / "identity.json", MAX_MANIFEST_BYTES))
        raw = bounded_read(directory / "identity.npz", MAX_IDENTITY_BYTES)
    except (VerificationError, OSError, ValueError) as exc:
        raise cal.CalibrationError(f"Identity files are unreadable: {exc}") from exc
    if not isinstance(manifest, dict):
        raise cal.CalibrationError("Identity manifest must be a JSON object")
    if manifest.get("format") != IDENTITY_FORMAT or manifest.get("version") != IDENTITY_VERSION:
        raise cal.CalibrationError("Unsupported identity format or version")
    if manifest.get("head_sha256") != head_sha256:
        raise cal.CalibrationError("Identity was built for a different head")
    if hashlib.sha256(raw).hexdigest() != manifest.get("data_sha256"):
        raise cal.CalibrationError("Identity data does not match its manifest hash")
    try:
        with np.load(io.BytesIO(raw), allow_pickle=False) as z:
            n_faces, cols, cell = (int(v) for v in z["atlas"])
            shape = cal.ensure_finite(z["shape"], "shape")
            color = cal.ensure_finite(z["color"], "color")
            conf = cal.ensure_finite(z["confidence"], "confidence")
            source, gains = z["source"], cal.ensure_finite(z["gains"], "gains")
    except (ValueError, TypeError, OverflowError, KeyError, OSError, zipfile.BadZipFile) as exc:
        raise cal.CalibrationError(f"Identity data is unreadable: {exc}") from exc
    if n_faces != len(asset.faces) or cols != math.ceil(math.sqrt(max(n_faces, 1))) or not 4 <= cell <= MAX_CELL:
        raise cal.CalibrationError("Identity atlas does not match the head")
    atlas = Atlas(n_faces, cols, cell)
    s = atlas.size
    if (shape.shape != (asset.shapedirs.shape[2],) or color.shape != (s, s, 3) or conf.shape != (s, s)
            or source.shape != (s, s) or source.dtype != np.uint8 or source.max() > SOURCE_GENUINE
            or gains.ndim != 2 or gains.shape[1] != 3 or conf.min() < 0 or conf.max() > 1 or color.min() < 0):
        raise cal.CalibrationError("Identity arrays do not match the head or the atlas")
    provenance = manifest.get("provenance")
    if not isinstance(provenance, dict):
        raise cal.CalibrationError("Identity provenance is missing")
    return shape, Texture(atlas, color, conf, source, gains), provenance
