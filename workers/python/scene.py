"""Stages 23-25: License-clean scene occlusion, non-target protection, transparent objects, and contact deformation.

Note: SAM 2.1, Depth Anything V2, and BiRefNet remain quarantined in registry/models.json; this module implements
the approved MediaPipe-hand + classical OpenCV/NumPy guided-filter + manual-matte path with explicit warnings.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Literal, Sequence

import cv2
import numpy as np

import calibration as cal

TransparentKind = Literal["glasses", "cup", "reflective"]
VALID_TRANSPARENT_KINDS = ("glasses", "cup", "reflective")


class SceneError(ValueError):
    """Raised on invalid scene masks, coordinates, or contact geometry."""


def _ensure_finite(arr: object, name: str) -> np.ndarray:
    try:
        return cal.ensure_finite(np.asarray(arr, dtype=np.float64), name)
    except (cal.CalibrationError, TypeError, ValueError) as exc:
        raise SceneError(f"{name} invalid or non-finite: {exc}") from exc


def _clip_int32_coords(pts: np.ndarray, w: int, h: int) -> np.ndarray:
    bound = float(max(w, h, 1) * 8)
    clipped = np.clip(pts, -bound, bound)
    return np.round(clipped).astype(np.int32)


@dataclass(frozen=True)
class SceneProtectionInput:
    """Scene-aware masks and cues for one frame (H, W)."""

    height: int
    width: int
    non_target_boxes_xywh: tuple[tuple[float, float, float, float], ...] = ()
    hand_landmarks_px: tuple[np.ndarray, ...] = ()
    hand_depths_m: tuple[float, ...] = ()
    manual_protect_mask: np.ndarray | None = None
    manual_transparent_mask: np.ndarray | None = None
    transparent_boxes_xywh: tuple[tuple[TransparentKind, tuple[float, float, float, float]], ...] = ()

    def __post_init__(self) -> None:
        if type(self.height) is not int or type(self.width) is not int or self.height <= 0 or self.width <= 0:
            raise SceneError("SceneProtectionInput height and width must be positive integers")
        if self.hand_depths_m and len(self.hand_depths_m) != len(self.hand_landmarks_px):
            raise SceneError("hand_depths_m must be empty or match hand_landmarks_px length")
        for kind, _ in self.transparent_boxes_xywh:
            if kind not in VALID_TRANSPARENT_KINDS:
                raise SceneError(f"Unsupported transparent object kind: {kind!r}")


@dataclass(frozen=True)
class SceneProtectionResult:
    """Resolved composite mask and diagnostic warnings before rendering/compositing."""

    composite_alpha: np.ndarray
    protected_hard_mask: np.ndarray
    occlusion_mask: np.ndarray
    transparent_mask: np.ndarray
    transparency_warning: bool
    refraction_unsupported: bool
    warnings: tuple[str, ...]


def polygon_to_mask(height: int, width: int, points_xy: Sequence[tuple[float, float]]) -> np.ndarray:
    """Rasterize a manual polygon prompt into a float32 mask in [0, 1]."""
    if type(height) is not int or type(width) is not int or height <= 0 or width <= 0:
        raise SceneError("Image dimensions must be positive integers")
    pts = _ensure_finite(points_xy, "polygon_points")
    if pts.ndim != 2 or pts.shape[0] < 3 or pts.shape[1] != 2:
        raise SceneError("Polygon requires at least 3 (x, y) points")
    canvas = np.zeros((height, width), dtype=np.uint8)
    cv2.fillPoly(canvas, [_clip_int32_coords(pts, width, height)], 255)
    return canvas.astype(np.float32) / 255.0


def _box_to_pixels(box_xywh: tuple[float, float, float, float], w: int, h: int, pad: float = 0.0) -> tuple[int, int, int, int]:
    if len(box_xywh) != 4:
        raise SceneError("Bounding box must have 4 values (x, y, w, h)")
    bx, by, bw, bh = box_xywh
    if not all(math.isfinite(v) for v in (bx, by, bw, bh)):
        raise SceneError("Bounding box coordinates must be finite")
    if bw <= 0.0 or bh <= 0.0:
        raise SceneError("Bounding box width and height must be positive")
    x0 = max(0, int(math.floor((bx - pad * bw) * w)))
    y0 = max(0, int(math.floor((by - pad * bh) * h)))
    x1 = min(w, int(math.ceil((bx + (1.0 + pad) * bw) * w)))
    y1 = min(h, int(math.ceil((by + (1.0 + pad) * bh) * h)))
    return x0, y0, x1, y1


def _validate_uint8_guide(guide_rgb_u8: np.ndarray, h: int, w: int) -> np.ndarray:
    g = np.asarray(guide_rgb_u8)
    if g.dtype != np.uint8 or g.shape != (h, w, 3):
        raise SceneError("guide_rgb_u8 must be uint8 with shape (H, W, 3)")
    return g


def guided_alpha_refine(alpha: np.ndarray, guide_rgb_u8: np.ndarray, radius: int = 4, eps: float = 1e-3) -> np.ndarray:
    """Classical edge-aware guided filter (He et al.) without quarantined neural matting weights."""
    a = _ensure_finite(alpha, "alpha").astype(np.float32)
    if a.ndim != 2 or a.shape[0] <= 0 or a.shape[1] <= 0:
        raise SceneError("alpha must be a non-empty 2D array")
    g_arr = _validate_uint8_guide(guide_rgb_u8, a.shape[0], a.shape[1])
    if not (math.isfinite(eps) and eps > 0) or type(radius) is not int or radius < 1:
        raise SceneError("Guided filter radius >= 1 (int) and finite eps > 0 required")
    guide = cv2.cvtColor(g_arr, cv2.COLOR_RGB2GRAY).astype(np.float32) / 255.0
    k = (2 * radius + 1, 2 * radius + 1)
    mean_i = cv2.boxFilter(guide, -1, k)
    mean_p = cv2.boxFilter(a, -1, k)
    corr_i = cv2.boxFilter(guide * guide, -1, k)
    corr_ip = cv2.boxFilter(guide * a, -1, k)
    var_i = corr_i - mean_i * mean_i
    cov_ip = corr_ip - mean_i * mean_p
    ak = cov_ip / (var_i + eps)
    bk = mean_p - ak * mean_i
    q = cv2.boxFilter(ak, -1, k) * guide + cv2.boxFilter(bk, -1, k)
    return np.clip(q, 0.0, 1.0).astype(np.float64)


def resolve_scene_protection(
    head_alpha: np.ndarray,
    head_depth: np.ndarray,
    guide_rgb_u8: np.ndarray,
    scene: SceneProtectionInput,
    *,
    refine_edges: bool = True,
) -> SceneProtectionResult:
    """Enforce non-target person protection, hand depth occlusion, manual mattes, and transparent object handling."""
    h, w = scene.height, scene.width
    ha = np.clip(_ensure_finite(head_alpha, "head_alpha"), 0.0, 1.0).copy()
    hd = _ensure_finite(head_depth, "head_depth")
    g_u8 = _validate_uint8_guide(guide_rgb_u8, h, w)
    if ha.shape != (h, w) or hd.shape != (h, w):
        raise SceneError("Input mask/depth shapes do not match scene dimensions")

    if refine_edges and ha.any():
        refined = guided_alpha_refine(ha, g_u8)
        dilated = cv2.dilate((ha > 0).astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
        ha = np.where(dilated, refined, 0.0)

    hard_protect = np.zeros((h, w), dtype=bool)
    occ_mask = np.zeros((h, w), dtype=np.float64)
    trans_mask = np.zeros((h, w), dtype=np.float64)
    warnings: list[str] = []

    for box in scene.non_target_boxes_xywh:
        x0, y0, x1, y1 = _box_to_pixels(box, w, h, pad=0.08)
        if x1 > x0 and y1 > y0:
            hard_protect[y0:y1, x0:x1] = True

    for idx, hand in enumerate(scene.hand_landmarks_px):
        pts = _ensure_finite(hand, "hand_landmarks_px")
        if pts.ndim != 2 or pts.shape[1] != 2 or len(pts) < 2:
            raise SceneError("Hand landmarks must be (N>=2, 2)")
        clipped_pts = _clip_int32_coords(pts, w, h)
        hand_canvas = np.zeros((h, w), dtype=np.uint8)
        hull = cv2.convexHull(clipped_pts)
        cv2.fillConvexPoly(hand_canvas, hull, 255)
        for px_i, py_i in clipped_pts:
            if -20 <= px_i < w + 20 and -20 <= py_i < h + 20:
                cv2.circle(hand_canvas, (int(px_i), int(py_i)), 10, 255, -1)
        h_mask = hand_canvas.astype(np.float64) / 255.0

        if scene.hand_depths_m:
            hz = float(scene.hand_depths_m[idx])
            if not (math.isfinite(hz) and hz > 0.0):
                raise SceneError("hand_depths_m must be finite and positive")
            in_front = (hd == 0.0) | (hz <= hd + 0.015)
            h_mask = np.where(in_front, h_mask, 0.0)
        occ_mask = np.maximum(occ_mask, h_mask)

    if scene.manual_protect_mask is not None:
        mm = np.clip(_ensure_finite(scene.manual_protect_mask, "manual_protect_mask"), 0.0, 1.0)
        if mm.shape != (h, w):
            raise SceneError("manual_protect_mask shape mismatch")
        occ_mask = np.maximum(occ_mask, mm)

    transparency_warning = False
    refraction_unsupported = False
    if scene.manual_transparent_mask is not None:
        tm = np.clip(_ensure_finite(scene.manual_transparent_mask, "manual_transparent_mask"), 0.0, 1.0)
        if tm.shape != (h, w):
            raise SceneError("manual_transparent_mask shape mismatch")
        if tm.any():
            transparency_warning = True
            refraction_unsupported = True
            trans_mask = np.maximum(trans_mask, tm)
            warnings.append("Manual transparent matte active; optical refraction unsupported.")

    if scene.transparent_boxes_xywh:
        hsv = cv2.cvtColor(g_u8, cv2.COLOR_RGB2HSV).astype(np.float64) / 255.0
        spec_cue = np.clip(hsv[..., 2] * (1.0 - hsv[..., 1]), 0.0, 1.0)
        for kind, box in scene.transparent_boxes_xywh:
            x0, y0, x1, y1 = _box_to_pixels(box, w, h, pad=0.02)
            if x1 > x0 and y1 > y0:
                transparency_warning = True
                refraction_unsupported = True
                local_preserve = np.clip(0.30 + 0.65 * spec_cue[y0:y1, x0:x1], 0.25, 0.95)
                trans_mask[y0:y1, x0:x1] = np.maximum(trans_mask[y0:y1, x0:x1], local_preserve)
                warnings.append(f"Transparent/reflective object ({kind}): partial alpha active; optical refraction unsupported.")

    effective_protect = np.clip(np.maximum(occ_mask, trans_mask), 0.0, 1.0)
    composite_alpha = np.where(hard_protect, 0.0, ha * (1.0 - effective_protect))
    hard_protect = hard_protect | (composite_alpha <= 1e-6)

    return SceneProtectionResult(
        composite_alpha=composite_alpha,
        protected_hard_mask=hard_protect,
        occlusion_mask=occ_mask,
        transparent_mask=trans_mask,
        transparency_warning=transparency_warning,
        refraction_unsupported=refraction_unsupported,
        warnings=tuple(warnings),
    )


def evaluate_occlusion_metrics(pred_mask: np.ndarray, gt_mask: np.ndarray, boundary_tol_px: int = 2) -> dict[str, float]:
    """Compute IoU and boundary F-score for annotated occlusion benchmarks."""
    if type(boundary_tol_px) is not int or boundary_tol_px < 0:
        raise SceneError("boundary_tol_px must be a non-negative integer")
    p_arr = _ensure_finite(pred_mask, "pred_mask")
    g_arr = _ensure_finite(gt_mask, "gt_mask")
    if p_arr.ndim != 2 or g_arr.ndim != 2 or p_arr.shape != g_arr.shape or p_arr.size == 0:
        raise SceneError("Predicted and ground-truth masks must be non-empty 2D arrays of identical shape")
    p = p_arr > 0.5
    g = g_arr > 0.5
    inter = int((p & g).sum())
    union = int((p | g).sum())
    iou = inter / union if union > 0 else 1.0

    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
    p_u8 = p.astype(np.uint8)
    g_u8 = g.astype(np.uint8)
    p_b = (p_u8 - cv2.erode(p_u8, k)) > 0
    g_b = (g_u8 - cv2.erode(g_u8, k)) > 0
    tol_k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * boundary_tol_px + 1, 2 * boundary_tol_px + 1))
    p_dil = cv2.dilate(p_b.astype(np.uint8), tol_k) > 0
    g_dil = cv2.dilate(g_b.astype(np.uint8), tol_k) > 0

    prec = float((p_b & g_dil).sum()) / max(int(p_b.sum()), 1)
    rec = float((g_b & p_dil).sum()) / max(int(g_b.sum()), 1)
    f_score = (2.0 * prec * rec / (prec + rec)) if (prec + rec) > 0 else (1.0 if not p_b.any() and not g_b.any() else 0.0)
    return {"iou": round(iou, 4), "boundary_f_score": round(f_score, 4)}


# ------------------------------------------------------------------ Stage 25: Physical interaction & contact


@dataclass(frozen=True)
class ContactResult:
    deformed_vertices: np.ndarray
    applied_displacement: np.ndarray
    min_signed_distance_m: float
    in_contact: bool
    max_applied_displacement_m: float
    physically_exact: bool = False
    ambiguous_force_unsupported: bool = True


def apply_contact_deformation(
    vertices: np.ndarray,
    faces: np.ndarray,
    contact_points_world: np.ndarray,
    *,
    contact_radius_m: float = 0.025,
    max_displacement_m: float = 0.006,
    prev_displacement: np.ndarray | None = None,
    temporal_blend: float = 0.5,
) -> ContactResult:
    """Conservative signed-distance soft-tissue contact deformation (explicitly not physically exact)."""
    verts = _ensure_finite(vertices, "vertices").copy()
    if verts.ndim != 2 or verts.shape[0] == 0 or verts.shape[1] != 3:
        raise SceneError("vertices must be non-empty (N, 3)")
    f_arr = np.asarray(faces)
    if f_arr.ndim != 2 or f_arr.shape[0] == 0 or f_arr.shape[1] != 3 or f_arr.dtype.kind not in ("i", "u"):
        raise SceneError("faces must be non-empty integer (F, 3)")
    if int(f_arr.min()) < 0 or int(f_arr.max()) >= len(verts):
        raise SceneError("face vertex index out of range")
    if not (math.isfinite(contact_radius_m) and contact_radius_m > 0 and math.isfinite(max_displacement_m) and max_displacement_m >= 0):
        raise SceneError("contact_radius_m > 0 and max_displacement_m >= 0 must be finite")
    if not (math.isfinite(temporal_blend) and 0.0 <= temporal_blend <= 1.0):
        raise SceneError("temporal_blend must be in [0, 1]")

    prev_d = None
    if prev_displacement is not None:
        prev_d = _ensure_finite(prev_displacement, "prev_displacement")
        if prev_d.shape != verts.shape:
            raise SceneError("prev_displacement shape mismatch")

    pts = _ensure_finite(contact_points_world, "contact_points_world")
    if pts.ndim != 2 or pts.shape[1] != 3:
        raise SceneError("contact_points_world must be (M, 3)")

    if pts.shape[0] == 0:
        disp = np.zeros_like(verts)
        min_signed = float("inf")
        in_contact = False
    else:
        v_normals = cal.compute_vertex_normals(verts, f_arr)
        dists = np.linalg.norm(verts[:, None, :] - pts[None, :, :], axis=-1)
        signed_d = dists.min(axis=1) - contact_radius_m
        min_signed = float(signed_d.min())
        in_contact = bool(min_signed < 0.0)
        penetration = np.maximum(-signed_d, 0.0)
        disp_mag = np.minimum(penetration * 0.5, max_displacement_m)
        disp = -disp_mag[:, None] * v_normals

    if prev_d is not None:
        disp = temporal_blend * disp + (1.0 - temporal_blend) * prev_d

    # Always enforce <= max_displacement_m AFTER temporal blending so stale prev_d cannot violate the cap.
    mags = np.linalg.norm(disp, axis=1)
    over = mags > max_displacement_m
    if over.any():
        disp[over] *= (max_displacement_m / np.maximum(mags[over], 1e-12))[:, None]

    max_disp = float(np.linalg.norm(disp, axis=1).max()) if len(disp) else 0.0
    return ContactResult(
        deformed_vertices=verts + disp,
        applied_displacement=disp,
        min_signed_distance_m=round(min_signed, 6) if math.isfinite(min_signed) else min_signed,
        in_contact=in_contact,
        max_applied_displacement_m=round(max_disp, 6),
    )
