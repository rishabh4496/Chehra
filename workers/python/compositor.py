"""Stages 26-28: Multi-pass renderer/relighting, linear-light temporal compositing, and anti-hallucination gate.

Note: Mesh-bound Gaussian rendering stays disabled until a qualified PyTorch/gsplat runtime exists (Stage 12 blocker);
deterministic mesh-texture rendering provides RGB, premultiplied alpha, depth, normals, motion, and confidence.
"""

from __future__ import annotations

import dataclasses
import math
from dataclasses import dataclass
from typing import Literal, Sequence

import cv2
import numpy as np

import appearance as ap
import calibration as cal
import performance as perf
import scene as sc
import texture as tx


class CompositorError(ValueError):
    """Raised on invalid render, composite, or anti-hallucination gate inputs."""


def _ensure_finite(arr: object, name: str) -> np.ndarray:
    try:
        return cal.ensure_finite(np.asarray(arr, dtype=np.float64), name)
    except (cal.CalibrationError, TypeError, ValueError) as exc:
        raise CompositorError(f"{name} invalid or non-finite: {exc}") from exc


@dataclass(frozen=True)
class RenderPlanes:
    """Six diagnostic & composite planes plus Gaussian support metadata."""

    rgb_linear: np.ndarray       # (H, W, 3) linear RGB (premultiplied by alpha)
    alpha: np.ndarray            # (H, W) in [0, 1]
    depth: np.ndarray            # (H, W) meters
    normals: np.ndarray          # (H, W, 3) world unit normals
    motion: np.ndarray           # (H, W, 2) 2D screen-space flow (du, dv) px from previous frame
    confidence: np.ndarray       # (H, W) in [0, 1]
    backend: Literal["mesh-texture"] = "mesh-texture"
    gaussian_supported: bool = False


def estimate_constrained_lighting(
    bg_srgb_u8: np.ndarray,
    render_diffuse: np.ndarray,
    render_alpha: np.ndarray,
    base_light: ap.LightRig | None = None,
) -> ap.LightRig:
    """Estimate conservative exposure/tint alignment from observed face brightness without unbounded edits."""
    bg = np.asarray(bg_srgb_u8)
    diff = _ensure_finite(render_diffuse, "render_diffuse")
    alpha = _ensure_finite(render_alpha, "render_alpha")
    if bg.dtype != np.uint8 or bg.ndim != 3 or bg.shape[2] != 3:
        raise CompositorError("bg_srgb_u8 must be uint8 (H, W, 3)")
    h, w = bg.shape[:2]
    if diff.shape != (h, w, 3) or alpha.shape != (h, w):
        raise CompositorError("render_diffuse and render_alpha must match bg_srgb_u8 dimensions")

    base = base_light or ap.LightRig(direction=np.array([0.0, 0.2, 1.0]), color=np.array([1.0, 1.0, 1.0]), ambient=0.35)
    mask = alpha > 0.5
    if int(mask.sum()) < 50:
        return base
    bg_lin = tx.srgb_to_linear(bg)
    bg_mean = np.maximum(bg_lin[mask].mean(axis=0), 1e-4)
    ren_mean = np.maximum(diff[mask].mean(axis=0), 1e-4)
    ratio = np.clip(bg_mean / ren_mean, 0.65, 1.45)
    return ap.LightRig(
        direction=base.direction,
        color=np.clip(base.color * ratio, 0.4, 1.6),
        ambient=base.ambient,
        shininess=base.shininess,
        specular_scale=base.specular_scale,
    )


def render_frame_planes(
    asset: cal.ParametricHeadAsset,
    shape: np.ndarray,
    frame: perf.TrackedPerformanceFrame,
    appearance_map: ap.AppearanceMap,
    intr: cal.CameraIntrinsics,
    *,
    prev_verts: np.ndarray | None = None,
    prev_ext: cal.CameraExtrinsics | None = None,
    same_shot: bool = True,
    light: ap.LightRig | None = None,
    mode: ap.RenderMode = "full-head",
    contact_points_world: Sequence[Sequence[float]] | np.ndarray | None = None,
) -> tuple[RenderPlanes, np.ndarray]:
    """Render deterministic 6-plane output with optional corneal/oral proxy and contact deformation."""
    try:
        shape_arr = _ensure_finite(shape, "shape").reshape(-1)
        verts = cal.deform_vertices(asset, shape_arr, frame.expression)
    except cal.CalibrationError as exc:
        raise CompositorError(str(exc)) from exc

    c_pts = None if contact_points_world is None else _ensure_finite(contact_points_world, "contact_points_world")
    if c_pts is not None and c_pts.size > 0:
        c_res = sc.apply_contact_deformation(verts, asset.faces, c_pts)
        verts = c_res.deformed_vertices
        deformed_asset = cal.ParametricHeadAsset(
            asset.name, verts, asset.shapedirs, asset.exprdirs,
            asset.faces, asset.landmark_indices, asset.contour_indices, asset.iod_pair,
        )
        zero_shape = np.zeros_like(shape_arr)
        zero_expr = np.zeros_like(frame.expression)
        raw = ap.render_appearance(deformed_asset, zero_shape, zero_expr, appearance_map, intr, frame.extrinsics, light=light, mode=mode)
        zero_frame = dataclasses.replace(frame, expression=zero_expr)
        rgb = perf.render_corneal_and_oral_overlay(raw["rgb"], deformed_asset, zero_shape, zero_frame, intr, light=light)
    else:
        raw = ap.render_appearance(asset, shape_arr, frame.expression, appearance_map, intr, frame.extrinsics, light=light, mode=mode)
        rgb = perf.render_corneal_and_oral_overlay(raw["rgb"], asset, shape_arr, frame, intr, light=light)

    alpha = raw["alpha"]
    rgb_premult = rgb * alpha[..., None]

    h, w = intr.height, intr.width
    motion = np.zeros((h, w, 2), dtype=np.float64)
    if same_shot and prev_verts is not None and prev_ext is not None:
        pv = _ensure_finite(prev_verts, "prev_verts")
        if pv.shape != verts.shape:
            raise CompositorError("prev_verts shape mismatch against head vertices")
        uv_cur, _, ok_c = cal.project_points(verts, intr, frame.extrinsics)
        uv_prev, _, ok_p = cal.project_points(pv, intr, prev_ext)
        v_flow = np.where((ok_c & ok_p)[:, None], uv_cur - uv_prev, 0.0)
        face_id = raw["face_id"]
        bary = raw["bary"]
        hit = (face_id >= 0) & (alpha > 0.0)
        if hit.any():
            motion[hit] = np.einsum("nk,nkd->nd", bary[hit], v_flow[asset.faces[face_id[hit]]])

    return RenderPlanes(
        rgb_linear=rgb_premult,
        alpha=alpha,
        depth=raw["depth"],
        normals=raw["normals"],
        motion=motion,
        confidence=raw["confidence"],
    ), verts


# ------------------------------------------------------------------ Stage 27: Linear-light compositing & QA


@dataclass(frozen=True)
class CompositeResult:
    image_srgb_u8: np.ndarray
    effective_alpha: np.ndarray
    protected_hard_mask: np.ndarray
    temporal_warp_error: float | None
    mean_confidence: float
    fallback_used: bool
    review_required: bool
    reasons: tuple[str, ...]


def _optical_flow_dis(prev_u8: np.ndarray, cur_u8: np.ndarray) -> np.ndarray:
    g0 = cv2.cvtColor(prev_u8, cv2.COLOR_RGB2GRAY)
    g1 = cv2.cvtColor(cur_u8, cv2.COLOR_RGB2GRAY)
    dis = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
    return dis.calc(g0, g1, None)


def composite_frame(
    bg_srgb_u8: np.ndarray,
    planes: RenderPlanes,
    perf_frame: perf.TrackedPerformanceFrame,
    scene_input: sc.SceneProtectionInput | None = None,
    *,
    prev_bg_u8: np.ndarray | None = None,
    prev_comp_u8: np.ndarray | None = None,
    prev_shot_id: int | None = None,
    min_confidence: float = 0.35,
    max_temporal_error: float = 0.18,
    allow_original_fallback: bool = True,
    restoration_enabled: bool = False,
) -> CompositeResult:
    """Linear-light premultiplied compositing with exact protected-pixel invariance and QA gating."""
    if restoration_enabled:
        raise CompositorError("Identity-altering restoration is disabled by policy (Stage 27)")
    if not (math.isfinite(min_confidence) and 0.0 <= min_confidence <= 1.0):
        raise CompositorError("min_confidence must be finite in [0, 1]")
    if not (math.isfinite(max_temporal_error) and max_temporal_error > 0.0):
        raise CompositorError("max_temporal_error must be finite and positive")

    alpha_in = _ensure_finite(planes.alpha, "planes.alpha")
    if alpha_in.ndim != 2 or alpha_in.shape[0] <= 0 or alpha_in.shape[1] <= 0:
        raise CompositorError("planes.alpha must be non-empty 2D")
    h, w = alpha_in.shape
    rgb_lin = _ensure_finite(planes.rgb_linear, "planes.rgb_linear")
    depth_in = _ensure_finite(planes.depth, "planes.depth")
    conf_in = _ensure_finite(planes.confidence, "planes.confidence")
    if rgb_lin.shape != (h, w, 3) or depth_in.shape != (h, w) or conf_in.shape != (h, w):
        raise CompositorError("RenderPlanes channel shapes do not match alpha dimensions")

    bg = np.asarray(bg_srgb_u8)
    if bg.dtype != np.uint8 or bg.shape != (h, w, 3):
        raise CompositorError("Background frame must be uint8 matching render dimensions")
    if prev_bg_u8 is not None:
        pb = np.asarray(prev_bg_u8)
        if pb.dtype != np.uint8 or pb.shape != (h, w, 3):
            raise CompositorError("prev_bg_u8 must be uint8 matching render dimensions")
    if prev_comp_u8 is not None:
        pc = np.asarray(prev_comp_u8)
        if pc.dtype != np.uint8 or pc.shape != (h, w, 3):
            raise CompositorError("prev_comp_u8 must be uint8 matching render dimensions")

    s_in = scene_input or sc.SceneProtectionInput(height=h, width=w)
    prot = sc.resolve_scene_protection(alpha_in, depth_in, bg, s_in)

    # Prevent guided-filter boundary dilation from darkening pixels outside the rendered mesh silhouette.
    effective_alpha = np.where(alpha_in > 1e-6, prot.composite_alpha, 0.0)
    hard_mask = prot.protected_hard_mask | (effective_alpha <= 1e-6)

    reasons: list[str] = list(prot.warnings)
    hit = effective_alpha > 0.05
    mean_conf = float(conf_in[hit].mean()) if hit.any() else 0.0

    needs_fallback = False
    if not perf_frame.locked or perf_frame.identity_ambiguous:
        needs_fallback = True
        reasons.append(perf_frame.reason or "Target subject not locked")
    if perf_frame.low_confidence or mean_conf < min_confidence:
        needs_fallback = True
        reasons.append(f"Low composite confidence ({mean_conf:.2f} < {min_confidence:.2f})")

    if needs_fallback and allow_original_fallback:
        return CompositeResult(
            image_srgb_u8=bg.copy(),
            effective_alpha=np.zeros((h, w), dtype=np.float64),
            protected_hard_mask=np.ones((h, w), dtype=bool),
            temporal_warp_error=None,
            mean_confidence=round(mean_conf, 4),
            fallback_used=True,
            review_required=True,
            reasons=tuple(reasons),
        )

    bg_lin = tx.srgb_to_linear(bg)
    ratio = np.where(alpha_in > 1e-6, effective_alpha / np.maximum(alpha_in, 1e-6), 0.0)
    fg_premult = rgb_lin * ratio[..., None]
    comp_lin = fg_premult + (1.0 - effective_alpha[..., None]) * bg_lin
    comp_u8 = tx.linear_to_srgb(comp_lin)
    comp_u8 = np.where(hard_mask[..., None], bg, comp_u8)

    warp_err: float | None = None
    review_req = needs_fallback or prot.transparency_warning
    if prev_comp_u8 is not None and prev_bg_u8 is not None and prev_shot_id == perf_frame.shot_id and hit.any():
        flow = _optical_flow_dis(prev_bg_u8, bg)
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
        warped_prev = cv2.remap(prev_comp_u8, xx - flow[..., 0], yy - flow[..., 1], cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        diff = np.abs(comp_u8.astype(np.float64) - warped_prev.astype(np.float64)) / 255.0
        warp_err = round(float(diff[hit].mean()), 4)
        if warp_err > max_temporal_error:
            review_req = True
            reasons.append(f"Temporal warp residual {warp_err:.3f} exceeds {max_temporal_error:.3f}")

    return CompositeResult(
        image_srgb_u8=comp_u8,
        effective_alpha=effective_alpha,
        protected_hard_mask=hard_mask,
        temporal_warp_error=warp_err,
        mean_confidence=round(mean_conf, 4),
        fallback_used=False,
        review_required=review_req,
        reasons=tuple(reasons),
    )


# ------------------------------------------------------------------ Stage 28: Independent anti-hallucination gate


@dataclass(frozen=True)
class GateVerdict:
    passed: bool
    action: Literal["accept", "review", "reject"]
    reprojection_nme: float
    protected_bytes_exact: bool
    identity_locked: bool
    temporal_ok: bool
    failures: tuple[str, ...]


class AntiHallucinationGate:
    """Independent post-composite validator rejecting pose drift, identity swap, mask breach, or temporal flicker."""

    def __init__(
        self,
        *,
        max_reproj_nme: float = 0.12,
        max_temporal_error: float = 0.18,
        min_confidence: float = 0.35,
    ) -> None:
        if not (math.isfinite(max_reproj_nme) and max_reproj_nme > 0
                and math.isfinite(max_temporal_error) and max_temporal_error > 0
                and math.isfinite(min_confidence) and 0.0 <= min_confidence <= 1.0):
            raise CompositorError("Invalid AntiHallucinationGate thresholds")
        self.max_reproj_nme = max_reproj_nme
        self.max_temporal_error = max_temporal_error
        self.min_confidence = min_confidence

    def verify_frame(
        self,
        asset: cal.ParametricHeadAsset,
        shape: np.ndarray,
        perf_frame: perf.TrackedPerformanceFrame,
        obs_landmarks_2d: np.ndarray | None,
        intr: cal.CameraIntrinsics,
        bg_srgb_u8: np.ndarray,
        comp: CompositeResult,
        *,
        selected_descriptor: np.ndarray | None = None,
        observed_descriptor: np.ndarray | None = None,
        min_identity_sim: float = 0.80,
    ) -> GateVerdict:
        if not (math.isfinite(min_identity_sim) and -1.0 <= min_identity_sim <= 1.0):
            raise CompositorError("min_identity_sim must be finite in [-1, 1]")
        bg = np.asarray(bg_srgb_u8)
        out_img = np.asarray(comp.image_srgb_u8)
        mask = np.asarray(comp.protected_hard_mask)
        if bg.dtype != np.uint8 or out_img.dtype != np.uint8 or bg.ndim != 3 or out_img.shape != bg.shape or bg.shape[2] != 3:
            raise CompositorError("Background and composite images must be uint8 (H, W, 3)")
        if mask.dtype != bool or mask.shape != bg.shape[:2]:
            raise CompositorError("protected_hard_mask must be boolean (H, W)")
        if not math.isfinite(comp.mean_confidence):
            raise CompositorError("Composite mean_confidence must be finite")
        if comp.temporal_warp_error is not None and (not math.isfinite(comp.temporal_warp_error) or comp.temporal_warp_error < 0.0):
            raise CompositorError("temporal_warp_error must be finite and non-negative")

        failures: list[str] = []

        # 1. Exact protected-pixel invariance before encoding
        prot_exact = bool(np.array_equal(out_img[mask], bg[mask]))
        if not prot_exact:
            failures.append("protected_pixel_breach")

        # 2. Identity lock & wrong-person check
        id_ok = perf_frame.locked and not perf_frame.identity_ambiguous
        if not id_ok:
            failures.append("identity_not_locked")
        if (selected_descriptor is None) != (observed_descriptor is None):
            raise CompositorError("Provide both selected_descriptor and observed_descriptor together")
        if selected_descriptor is not None and observed_descriptor is not None:
            va = _ensure_finite(selected_descriptor, "selected_descriptor").reshape(-1)
            vb = _ensure_finite(observed_descriptor, "observed_descriptor").reshape(-1)
            if va.shape != vb.shape or len(va) == 0:
                raise CompositorError("Descriptor dimension mismatch")
            na, nb = float(np.linalg.norm(va)), float(np.linalg.norm(vb))
            sim = float(np.dot(va, vb) / (na * nb)) if (na > 1e-12 and nb > 1e-12) else -1.0
            if sim < min_identity_sim:
                id_ok = False
                failures.append("wrong_person_detected")

        # 3. Geometry & landmark reprojection check
        nme = 0.0
        if obs_landmarks_2d is not None:
            obs_lm = _ensure_finite(obs_landmarks_2d, "obs_landmarks_2d")
            if obs_lm.shape != (len(asset.landmark_indices), 2):
                raise CompositorError("obs_landmarks_2d shape mismatch against asset landmarks")
            verts = cal.deform_vertices(asset, _ensure_finite(shape, "shape"), perf_frame.expression)
            uv, _, valid = cal.project_points(verts[asset.landmark_indices], intr, perf_frame.extrinsics)
            if not valid.all():
                nme = float("inf")
                failures.append("geometry_behind_camera")
            else:
                a, b = asset.iod_pair
                iod = max(float(np.linalg.norm(obs_lm[a] - obs_lm[b])), 1.0)
                nme = float(np.linalg.norm(uv - obs_lm, axis=1).mean() / iod)
                if not math.isfinite(nme) or nme > self.max_reproj_nme:
                    failures.append("pose_or_geometry_drift")

        # 4. Temporal consistency check
        temporal_ok = comp.temporal_warp_error is None or comp.temporal_warp_error <= self.max_temporal_error
        if not temporal_ok:
            failures.append("temporal_drift")

        # 5. Confidence check
        if not comp.fallback_used and comp.mean_confidence < self.min_confidence:
            failures.append("low_confidence")

        if "protected_pixel_breach" in failures or "wrong_person_detected" in failures or "geometry_behind_camera" in failures:
            action: Literal["accept", "review", "reject"] = "reject"
        elif failures or comp.review_required:
            action = "review"
        else:
            action = "accept"

        return GateVerdict(
            passed=(action == "accept"),
            action=action,
            reprojection_nme=round(nme, 5) if math.isfinite(nme) else nme,
            protected_bytes_exact=prot_exact,
            identity_locked=id_ok,
            temporal_ok=temporal_ok,
            failures=tuple(failures),
        )


def summarize_sequence_qa(
    composites: Sequence[CompositeResult],
    verdicts: Sequence[GateVerdict],
) -> dict[str, object]:
    """Aggregate per-frame QA results into a sequence report and review queue."""
    if len(composites) != len(verdicts):
        raise CompositorError("composites and verdicts lengths must match")
    review_queue = [idx for idx, (c, v) in enumerate(zip(composites, verdicts)) if c.review_required or not v.passed]
    rejected = [idx for idx, v in enumerate(verdicts) if v.action == "reject"]
    fallbacks = [idx for idx, c in enumerate(composites) if c.fallback_used]
    return {
        "total_frames": len(verdicts),
        "accepted_frames": sum(1 for v in verdicts if v.passed),
        "review_queue": review_queue,
        "rejected_frames": rejected,
        "fallback_frames": fallbacks,
        "protected_invariance_ok": all(v.protected_bytes_exact for v in verdicts),
    }
