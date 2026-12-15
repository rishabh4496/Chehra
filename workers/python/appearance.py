"""Stages 13-14: Skin microgeometry/appearance separation and semantic head-region boundaries."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Literal, Sequence

import numpy as np

import calibration as cal
import texture as tx

REGION_FACE_CORE = 0
REGION_EARS = 1
REGION_NECK = 2
REGION_SCALP_BACK = 3
REGION_NAMES = ("face_core", "ears", "neck", "scalp_back")

RenderMode = Literal["face-only", "full-head"]


@dataclass(frozen=True)
class HeadRegions:
    """Per-face semantic regions and seam mask for face-only vs full-head mode."""

    face_region: np.ndarray   # (F,) uint8 in 0..3
    seam_faces: np.ndarray    # (F,) bool, faces bordering another region
    bounds: dict[str, float]

    def active_face_mask(self, mode: RenderMode) -> np.ndarray:
        if mode == "face-only":
            return self.face_region == REGION_FACE_CORE
        if mode == "full-head":
            return np.ones(len(self.face_region), dtype=bool)
        raise cal.CalibrationError(f"Unsupported head render mode: {mode}")


def _triangle_tangent_frames(verts: np.ndarray, faces: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Orthonormal per-face tangent basis (t1, t2, n_unit) in world coordinates."""
    v0 = verts[faces[:, 0]]
    e1 = verts[faces[:, 1]] - v0
    e2 = verts[faces[:, 2]] - v0
    t1 = e1 / np.maximum(np.linalg.norm(e1, axis=1, keepdims=True), 1e-12)
    fn = np.cross(e1, e2)
    n_unit = fn / np.maximum(np.linalg.norm(fn, axis=1, keepdims=True), 1e-12)
    t2 = np.cross(n_unit, t1)
    return t1, t2, n_unit


def classify_head_regions(asset: cal.ParametricHeadAsset) -> HeadRegions:
    """Partition template mesh faces into face_core, ears, neck, and scalp_back from geometry & landmarks."""
    verts = asset.v_template
    faces = asset.faces
    lm = verts[asset.landmark_indices[: min(68, len(asset.landmark_indices))]]
    v_min, v_max = verts.min(axis=0), verts.max(axis=0)
    extent = np.maximum(v_max - v_min, 1e-4)

    lm_min, lm_max = lm.min(axis=0), lm.max(axis=0)
    x_mid = 0.5 * float(lm_min[0] + lm_max[0])
    face_x_half = 0.5 * float(lm_max[0] - lm_min[0]) + 0.04 * float(extent[0])
    face_y_min = float(lm_min[1]) - 0.03 * float(extent[1])
    face_y_max = float(lm_max[1]) + 0.14 * float(extent[1])
    face_h = max(face_y_max - face_y_min, 1e-4)
    face_z_cut = float(np.percentile(lm[:, 2], 15)) - 0.08 * float(extent[2])
    ear_z_min = float(v_min[2]) + 0.25 * float(extent[2])

    tri_c = verts[faces].mean(axis=1)
    x, y, z = tri_c[:, 0] - x_mid, tri_c[:, 1], tri_c[:, 2]
    region = np.full(len(faces), REGION_SCALP_BACK, dtype=np.uint8)
    is_neck = y < face_y_min
    is_face = (~is_neck) & (np.abs(x) <= face_x_half) & (y <= face_y_max) & (z >= face_z_cut)
    ear_y_band = (y >= face_y_min + 0.15 * face_h) & (y <= face_y_min + 0.78 * face_h)
    is_ears = (~is_neck) & (~is_face) & (np.abs(x) > face_x_half * 0.95) & ear_y_band & (z >= ear_z_min) & (z < face_z_cut + 0.05 * float(extent[2]))
    region[is_neck] = REGION_NECK
    region[is_ears] = REGION_EARS
    region[is_face] = REGION_FACE_CORE

    edge_map: dict[tuple[int, int], list[int]] = {}
    for f_idx, (a, b, c) in enumerate(faces):
        for u, v in ((a, b), (b, c), (c, a)):
            edge_map.setdefault((int(min(u, v)), int(max(u, v))), []).append(f_idx)
    seam = np.zeros(len(faces), dtype=bool)
    for adj in edge_map.values():
        if len(adj) > 1 and len({int(region[f]) for f in adj}) > 1:
            seam[adj] = True

    return HeadRegions(
        face_region=region,
        seam_faces=seam,
        bounds={"x_mid": x_mid, "face_x_half": face_x_half, "face_y_min": face_y_min,
                "face_y_max": face_y_max, "face_z_cut": face_z_cut},
    )


def view_yaw_degrees(extrinsics: cal.CameraExtrinsics, head_center: np.ndarray | None = None) -> float:
    """Signed camera azimuth relative to head +Z axis in degrees (0=frontal, +-180=rear)."""
    rot = extrinsics.rotation_matrix()
    center = np.zeros(3) if head_center is None else cal.ensure_finite(head_center, "head_center").reshape(3)
    cam_pos = -rot.T @ extrinsics.tvec - center
    return math.degrees(math.atan2(float(cam_pos[0]), float(cam_pos[2])))


def filter_supported_views(
    views: Sequence[tx.FusionView],
    asset: cal.ParametricHeadAsset,
    *,
    max_rear_yaw_deg: float = 110.0,
    reject_unsupported: bool = True,
) -> list[tx.FusionView]:
    """Reject or filter unsupported rear views (|yaw| > max_rear_yaw_deg) where anatomy is uncalibrated."""
    if not (math.isfinite(max_rear_yaw_deg) and 0.0 < max_rear_yaw_deg <= 180.0):
        raise cal.CalibrationError("max_rear_yaw_deg must be finite in (0, 180]")
    center = asset.v_template.mean(axis=0)
    kept: list[tx.FusionView] = []
    for idx, view in enumerate(views):
        yaw = abs(view_yaw_degrees(view.extrinsics, center))
        if yaw > max_rear_yaw_deg:
            if reject_unsupported:
                raise cal.CalibrationError(f"Unsupported rear view #{idx} (|yaw|={yaw:.1f} deg > {max_rear_yaw_deg} deg)")
            continue
        kept.append(view)
    if not kept:
        raise cal.CalibrationError("No supported non-rear views remain")
    return kept


def region_uncertainty_summary(regions: HeadRegions, tex: tx.Texture) -> dict[str, dict[str, float]]:
    """Summarize observed vs inferred texel coverage and mean confidence per semantic region."""
    if len(regions.face_region) != tex.atlas.n_faces or len(regions.seam_faces) != tex.atlas.n_faces:
        raise cal.CalibrationError("HeadRegions face count does not match texture atlas")
    tf, _ = tex.atlas.texels()
    used = tf >= 0
    face_ids = tf[used]
    src = tex.source[used]
    conf = tex.confidence[used]
    f_reg = regions.face_region[face_ids]
    out: dict[str, dict[str, float]] = {}
    for r_id, name in enumerate(REGION_NAMES):
        m = f_reg == r_id
        total = int(m.sum())
        if total == 0:
            out[name] = {"texels": 0.0, "observed_fraction": 0.0, "inferred_fraction": 1.0, "mean_confidence": 0.0}
            continue
        obs = float((src[m] == tx.SOURCE_GENUINE).mean())
        out[name] = {"texels": float(total), "observed_fraction": obs,
                     "inferred_fraction": 1.0 - obs, "mean_confidence": float(conf[m].mean())}
    seam_m = regions.seam_faces[face_ids]
    seam_obs = float((src[seam_m] == tx.SOURCE_GENUINE).mean()) if seam_m.any() else 0.0
    out["seam"] = {
        "texels": float(seam_m.sum()),
        "observed_fraction": seam_obs,
        "inferred_fraction": 1.0 - seam_obs,
        "mean_confidence": float(conf[seam_m].mean()) if seam_m.any() else 0.0,
    }
    return out


@dataclass(frozen=True)
class LightRig:
    """Constrained directional + ambient lighting rig in world space."""

    direction: np.ndarray
    color: np.ndarray
    ambient: float = 0.30
    shininess: float = 28.0
    specular_scale: float = 0.35

    def __post_init__(self) -> None:
        d = cal.ensure_finite(self.direction, "light direction").reshape(3)
        norm = float(np.linalg.norm(d))
        if norm < 1e-9:
            raise cal.CalibrationError("Light direction cannot be zero")
        c = cal.ensure_finite(self.color, "light color").reshape(3)
        if not (math.isfinite(self.ambient) and math.isfinite(self.shininess) and math.isfinite(self.specular_scale)):
            raise cal.CalibrationError("Lighting scalars must be finite")
        if np.any(c < 0) or not (0.0 <= self.ambient <= 1.0) or self.shininess <= 0 or self.specular_scale < 0:
            raise cal.CalibrationError("Lighting parameters out of valid range")
        object.__setattr__(self, "direction", d / norm)
        object.__setattr__(self, "color", c)


@dataclass(frozen=True)
class AppearanceMap:
    """Separated diffuse texture, regularized specular response, and triangle-local detail normal offsets."""

    diffuse: tx.Texture
    specular: np.ndarray           # (S, S) in [0, 1]
    detail_normal: np.ndarray      # (S, S, 2) tangent-frame (du, dv) perturbation (zero where unobservable)
    detail_confidence: np.ndarray  # (S, S) in [0, 1]
    regions: HeadRegions


def _compute_multiview_detail_normals(
    asset: cal.ParametricHeadAsset,
    shape: np.ndarray,
    tf: np.ndarray,
    samples: np.ndarray,
    g_w: np.ndarray,
    g_color: np.ndarray,
    view_dirs: np.ndarray,
    regions: HeadRegions,
    atlas: tx.Atlas,
    used: np.ndarray,
    *,
    min_detail_conf: float = 0.35,
    reg_weight: float = 0.65,
    max_detail_rad: float = math.radians(15.0),
) -> tuple[np.ndarray, np.ndarray]:
    """Estimate tangent-space (du, dv) detail normals from multi-view shading residuals, never diffuse pigment edges."""
    s = atlas.size
    detail = np.zeros((s, s, 2), dtype=np.float64)
    d_conf = np.zeros((s, s), dtype=np.float64)

    verts0 = cal.deform_vertices(asset, shape, np.zeros(asset.exprdirs.shape[2]))
    t1_all, t2_all, _ = _triangle_tangent_frames(verts0, asset.faces)
    t1 = t1_all[tf]
    t2 = t2_all[tf]

    g_vis = g_w > 0
    g_count = g_vis.sum(axis=0)
    conf_used = np.clip(g_w.sum(axis=0), 0.0, 1.0)
    lum_v = 0.2126 * samples[..., 0] + 0.7152 * samples[..., 1] + 0.0722 * samples[..., 2]
    lum_d = 0.2126 * g_color[:, 0] + 0.7152 * g_color[:, 1] + 0.0722 * g_color[:, 2]
    resid = lum_v - lum_d[None, :]  # zero when shading agrees across views (flat diffuse pigment)

    w_sum = np.maximum(g_w.sum(axis=0), 1e-12)
    v_mean = np.einsum("vt,vtd->td", g_w, view_dirs) / w_sum[:, None]
    v_spread = np.where(g_count >= 2, 1.0 - np.linalg.norm(v_mean, axis=1), 0.0)
    dv_dir = view_dirs - v_mean[None, :, :]
    p1 = np.einsum("vtd,td->vt", dv_dir, t1)
    p2 = np.einsum("vtd,td->vt", dv_dir, t2)

    # Regularized 2x2 least squares per texel: (P^T W P + lam I) [du, dv]^T = P^T W r.
    lam = max(reg_weight, 1e-3)
    a11 = np.sum(g_w * p1 * p1, axis=0) + lam
    a12 = np.sum(g_w * p1 * p2, axis=0)
    a22 = np.sum(g_w * p2 * p2, axis=0) + lam
    b1 = np.sum(g_w * p1 * resid, axis=0)
    b2 = np.sum(g_w * p2 * resid, axis=0)
    det = np.maximum(a11 * a22 - a12 * a12, 1e-12)
    du = (a22 * b1 - a12 * b2) / det
    dv = (a11 * b2 - a12 * b1) / det

    in_face = regions.face_region[tf] == REGION_FACE_CORE
    obs = in_face & (g_count >= 2) & (conf_used >= min_detail_conf) & (v_spread > 0.02)
    gate = np.where(
        obs,
        np.clip((conf_used - min_detail_conf) / max(1.0 - min_detail_conf, 1e-6), 0.0, 1.0)
        * np.clip(v_spread * 10.0, 0.0, 1.0),
        0.0,
    )
    du *= gate
    dv *= gate
    max_tan = math.tan(max_detail_rad)
    mag = np.hypot(du, dv)
    clamp = np.where(mag > max_tan, max_tan / np.maximum(mag, 1e-12), 1.0)
    du *= clamp
    dv *= clamp

    # Multi-scale spatial smoothing within each face's cell to suppress single-texel noise.
    raw_uv = np.zeros((s, s, 2), dtype=np.float64)
    raw_uv[used] = np.stack([du, dv], axis=-1)
    cell = atlas.cell
    smoothed = raw_uv.copy()
    for f in np.flatnonzero(regions.face_region == REGION_FACE_CORE):
        r, c = divmod(int(f), atlas.cols)
        y0, x0 = r * cell, c * cell
        p = raw_uv[y0:y0 + cell, x0:x0 + cell]
        if cell >= 3:
            acc = 0.5 * p.copy()
            acc[1:-1, 1:-1] += 0.125 * (p[:-2, 1:-1] + p[2:, 1:-1] + p[1:-1, :-2] + p[1:-1, 2:])
            smoothed[y0:y0 + cell, x0:x0 + cell] = np.where(
                np.hypot(p[..., 0], p[..., 1])[..., None] > 0, acc, 0.0
            )
    d_conf[used] = gate
    return smoothed, d_conf


def estimate_appearance(
    asset: cal.ParametricHeadAsset,
    shape: np.ndarray,
    views: Sequence[tx.FusionView],
    *,
    atlas_size: int = 1024,
    depth_tolerance_m: float = 0.002,
    min_detail_conf: float = 0.35,
    reg_weight: float = 0.65,
    max_rear_yaw_deg: float = 110.0,
) -> AppearanceMap:
    """Separate diffuse albedo, specular response, and observable detail normals without inventing pores."""
    supported = filter_supported_views(views, asset, max_rear_yaw_deg=max_rear_yaw_deg, reject_unsupported=True)
    if not any(v.genuine for v in supported):
        raise cal.CalibrationError("Appearance estimation needs at least one genuine view")
    if not (math.isfinite(min_detail_conf) and 0.0 <= min_detail_conf < 1.0):
        raise cal.CalibrationError("min_detail_conf must be finite in [0, 1)")
    if not (math.isfinite(reg_weight) and reg_weight >= 0.0 and math.isfinite(depth_tolerance_m) and depth_tolerance_m > 0.0):
        raise cal.CalibrationError("reg_weight and depth_tolerance_m must be finite and valid")

    regions = classify_head_regions(asset)
    atlas = tx.Atlas.for_faces(len(asset.faces), atlas_size)
    texel_face, texel_bary = atlas.texels()
    used = texel_face >= 0
    tf, tb = texel_face[used], texel_bary[used]
    samples, weights, view_dirs = tx.sample_views_on_atlas(asset, shape, supported, atlas, tf, tb, depth_tolerance_m)
    genuine = np.array([v.genuine for v in supported])
    gains = tx.estimate_exposure_gains(samples, weights, genuine)
    samples = samples * gains[:, None, :]

    g_w = weights * genuine[:, None]
    g_vis = g_w > 0
    g_count = g_vis.sum(axis=0)
    conf_used = np.clip(g_w.sum(axis=0), 0.0, 1.0)
    lum = 0.2126 * samples[..., 0] + 0.7152 * samples[..., 1] + 0.0722 * samples[..., 2]
    med_lum = np.zeros(len(tf), dtype=np.float64)
    has_g = g_count > 0
    if has_g.any():
        masked_lum = np.where(g_vis[:, has_g], lum[:, has_g], np.nan)
        med_lum[has_g] = np.nanmedian(masked_lum, axis=0)
    excess = np.maximum(lum - med_lum[None, :], 0.0)
    highlight_penalty = np.where((g_count >= 2)[None, :], np.exp(-6.0 * excess), 1.0)
    diff_w = g_w * highlight_penalty
    diff_total = diff_w.sum(axis=0)
    g_color = np.einsum("vt,vtc->tc", diff_w, samples) / np.maximum(diff_total, 1e-12)[:, None]

    # Specular response requires >=2 genuine views, angular spread (>0.02), and confidence >= min_detail_conf.
    v_mean = np.einsum("vt,vtd->td", g_w, view_dirs) / np.maximum(g_w.sum(axis=0), 1e-12)[:, None]
    v_spread = np.where(g_count >= 2, 1.0 - np.linalg.norm(v_mean, axis=1), 0.0)
    spec_raw = np.where(g_vis & (g_count >= 2)[None, :], np.maximum(lum - 1.05 * med_lum[None, :], 0.0), 0.0)
    spec_gate = (g_count >= 2) & (conf_used >= min_detail_conf) & (v_spread > 0.02)
    spec_est = np.where(spec_gate, np.clip(np.max(spec_raw, axis=0) * np.clip(v_spread * 8.0, 0.0, 1.0) * 2.5, 0.0, 1.0), 0.0)

    s_w = weights * (~genuine)[:, None]
    s_total = s_w.sum(axis=0)
    s_color = np.einsum("vt,vtc->tc", s_w, samples) / np.maximum(s_total, 1e-12)[:, None]

    color = np.where((diff_total > 0)[:, None], g_color, s_color)
    source = np.where(diff_total > 0, tx.SOURCE_GENUINE, np.where(s_total > 0, tx.SOURCE_SYNTHETIC, tx.SOURCE_UNOBSERVED))
    seen = source != tx.SOURCE_UNOBSERVED
    if not seen.any():
        raise cal.CalibrationError("No texel was visible in any view")
    color[~seen] = np.median(color[seen], axis=0)

    out_color = np.zeros((atlas.size, atlas.size, 3))
    out_conf = np.zeros((atlas.size, atlas.size))
    out_src = np.zeros((atlas.size, atlas.size), dtype=np.uint8)
    out_spec = np.zeros((atlas.size, atlas.size))
    out_color[used], out_conf[used], out_src[used], out_spec[used] = color, conf_used, source, spec_est

    diffuse_tex = tx.Texture(atlas, out_color, out_conf, out_src, gains)
    detail_normal, detail_conf = _compute_multiview_detail_normals(
        asset, shape, tf, samples, g_w, g_color, view_dirs, regions, atlas, used,
        min_detail_conf=min_detail_conf, reg_weight=reg_weight,
    )
    return AppearanceMap(diffuse_tex, out_spec, detail_normal, detail_conf, regions)


def render_appearance(
    asset: cal.ParametricHeadAsset,
    shape: np.ndarray,
    expression: np.ndarray,
    appearance: AppearanceMap,
    intr: cal.CameraIntrinsics,
    ext: cal.CameraExtrinsics,
    *,
    light: LightRig | None = None,
    mode: RenderMode = "full-head",
) -> dict[str, np.ndarray]:
    """Render diffuse, specular, expression-rotated normals, confidence, and mode-masked composite output."""
    s = appearance.diffuse.atlas.size
    if appearance.diffuse.atlas.n_faces != len(asset.faces) or len(appearance.regions.face_region) != len(asset.faces) or len(appearance.regions.seam_faces) != len(asset.faces):
        raise cal.CalibrationError("Appearance atlas or regions do not match the head topology")
    if appearance.specular.shape != (s, s) or appearance.detail_normal.shape != (s, s, 2) or appearance.detail_confidence.shape != (s, s):
        raise cal.CalibrationError("Appearance specular/detail arrays do not match the atlas size")

    verts = cal.deform_vertices(asset, shape, expression)
    depth, face_id, bary = tx.rasterize(verts, asset.faces, intr, ext)
    active_faces = appearance.regions.active_face_mask(mode)
    hit = (face_id >= 0) & active_faces[np.maximum(face_id, 0)]

    h, w = intr.height, intr.width
    diffuse_rgb = np.zeros((h, w, 3))
    specular_map = np.zeros((h, w))
    conf = np.zeros((h, w))
    normals = np.zeros((h, w, 3))

    if hit.any():
        f_hit = face_id[hit]
        x, y = tx.clamped_atlas_coords(appearance.diffuse.atlas, f_hit, bary[hit])
        diffuse_rgb[hit] = tx.bilinear(appearance.diffuse.color, x, y)
        specular_map[hit] = tx.bilinear(appearance.specular[..., None], x, y)[:, 0]
        conf[hit] = tx.bilinear(appearance.diffuse.confidence[..., None], x, y)[:, 0]
        dn_uv = tx.bilinear(appearance.detail_normal, x, y)

        v_normals = cal.compute_vertex_normals(verts, asset.faces)
        base_n = np.einsum("nk,nkd->nd", bary[hit], v_normals[asset.faces[f_hit]])
        t1_f, t2_f, _ = _triangle_tangent_frames(verts, asset.faces)
        dn_world = dn_uv[:, 0:1] * t1_f[f_hit] + dn_uv[:, 1:2] * t2_f[f_hit]
        n_pert = base_n + dn_world
        normals[hit] = n_pert / np.maximum(np.linalg.norm(n_pert, axis=1, keepdims=True), 1e-12)

    if light is None:
        rgb = diffuse_rgb
    else:
        rgb = np.zeros((h, w, 3))
        if hit.any():
            pts = np.einsum("nk,nkd->nd", bary[hit], verts[asset.faces[face_id[hit]]])
            cam_pos = -ext.rotation_matrix().T @ ext.tvec
            view_dir = cam_pos[None, :] - pts
            view_dir /= np.maximum(np.linalg.norm(view_dir, axis=1, keepdims=True), 1e-12)
            n_hit = normals[hit]
            ndotl = np.maximum(np.sum(n_hit * light.direction[None, :], axis=1), 0.0)
            half_vec = light.direction[None, :] + view_dir
            half_vec /= np.maximum(np.linalg.norm(half_vec, axis=1, keepdims=True), 1e-12)
            ndoth = np.maximum(np.sum(n_hit * half_vec, axis=1), 0.0)
            spec_term = np.where(ndotl > 0.0, specular_map[hit] * light.specular_scale * (ndoth ** light.shininess), 0.0)
            shading = light.ambient + (1.0 - light.ambient) * ndotl[:, None] * light.color[None, :]
            rgb[hit] = diffuse_rgb[hit] * shading + spec_term[:, None] * light.color[None, :]

    return {
        "rgb": rgb,
        "diffuse": diffuse_rgb,
        "specular": specular_map,
        "normals": normals,
        "alpha": hit.astype(np.float64),
        "depth": np.where(hit, depth, 0.0),
        "confidence": conf,
        "seam": np.where(hit, appearance.regions.seam_faces[np.maximum(face_id, 0)], False),
        "face_id": face_id,
        "bary": bary,
    }
