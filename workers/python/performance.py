"""Stages 19-22: Driving video performance capture, eye/corneal rendering, and mouth/oral-cavity rig."""

from __future__ import annotations

import json
import math
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

import cv2
import numpy as np

import appearance as ap
import calibration as cal


class PerformanceError(ValueError):
    """Raised on invalid driving video, timestamp, tracking, or rig parameters."""


@dataclass(frozen=True)
class FrameObservation:
    """Per-frame observation of one detected face at timestamp pts_s."""

    track_hint_id: str | None
    bbox_xywh: tuple[float, float, float, float]
    landmarks_2d: np.ndarray
    identity_descriptor: np.ndarray
    eye_blink_left: float = 0.0
    eye_blink_right: float = 0.0
    gaze_yaw_rad: float = 0.0
    gaze_pitch_rad: float = 0.0
    jaw_open: float = 0.0
    mouth_smile: float = 0.0
    detection_confidence: float = 1.0
    occlusion_fraction: float = 0.0

    def __post_init__(self) -> None:
        if len(self.bbox_xywh) != 4 or not all(math.isfinite(float(v)) for v in self.bbox_xywh):
            raise PerformanceError("bbox_xywh must be 4 finite floats")
        if self.bbox_xywh[2] < 0 or self.bbox_xywh[3] < 0:
            raise PerformanceError("bbox width/height must be non-negative")
        for name, val in (
            ("eye_blink_left", self.eye_blink_left),
            ("eye_blink_right", self.eye_blink_right),
            ("gaze_yaw_rad", self.gaze_yaw_rad),
            ("gaze_pitch_rad", self.gaze_pitch_rad),
            ("jaw_open", self.jaw_open),
            ("mouth_smile", self.mouth_smile),
            ("detection_confidence", self.detection_confidence),
            ("occlusion_fraction", self.occlusion_fraction),
        ):
            if not math.isfinite(val):
                raise PerformanceError(f"{name} must be finite")
        if not (0.0 <= self.detection_confidence <= 1.0 and 0.0 <= self.occlusion_fraction <= 1.0):
            raise PerformanceError("detection_confidence and occlusion_fraction must be in [0, 1]")


@dataclass(frozen=True)
class DrivingFrame:
    frame_index: int
    pts_s: float
    image_rgb: np.ndarray | None
    faces: tuple[FrameObservation, ...]


@dataclass(frozen=True)
class EyeState:
    gaze_yaw_rad: float
    gaze_pitch_rad: float
    blink_left: float
    blink_right: float
    uncertainty: float
    manual_corrected: bool = False


@dataclass(frozen=True)
class OralCavityState:
    jaw_open: float
    lip_contact: bool
    inner_mouth_observed: bool
    dental_detail_inferred: bool
    teeth_visibility_confidence: float
    lip_clearance_m: float


@dataclass(frozen=True)
class TrackedPerformanceFrame:
    frame_index: int
    pts_s: float
    shot_id: int
    locked: bool
    identity_ambiguous: bool
    low_confidence: bool
    confidence: float
    extrinsics: cal.CameraExtrinsics
    expression: np.ndarray
    eye: EyeState
    oral: OralCavityState
    reason: str | None = None


def probe_video_pts(video_path: Path, *, ffprobe_bin: str = "ffprobe") -> list[float]:
    """Extract exact presentation timestamps (seconds, supporting VFR) via ffprobe."""
    p = Path(video_path)
    if not p.is_file():
        raise PerformanceError("Video file does not exist")
    cmd = [
        ffprobe_bin, "-v", "error", "-select_streams", "v:0",
        "-show_entries", "frame=best_effort_timestamp_time,pts_time",
        "-of", "json", str(p),
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError) as exc:
        raise PerformanceError(f"ffprobe invocation failed: {exc}") from exc
    if proc.returncode != 0:
        raise PerformanceError(f"ffprobe failed (exit {proc.returncode})")
    try:
        data = json.loads(proc.stdout or "{}")
    except json.JSONDecodeError as exc:
        raise PerformanceError("ffprobe returned invalid JSON") from exc
    pts: list[float] = []
    for f in data.get("frames", ()):
        if not isinstance(f, dict):
            continue
        raw = f.get("best_effort_timestamp_time") or f.get("pts_time")
        if raw is None or str(raw).strip().upper() == "N/A":
            continue
        try:
            t = float(raw)
        except (TypeError, ValueError) as exc:
            raise PerformanceError("Non-numeric video timestamp") from exc
        if not math.isfinite(t):
            raise PerformanceError("Non-finite video timestamp")
        if pts and t <= pts[-1]:
            raise PerformanceError("Non-monotonic video PTS detected")
        pts.append(t)
    if not pts:
        raise PerformanceError("No valid video frame timestamps found")
    return pts


class OneEuroFilter:
    """Adaptive low-pass filter preserving rapid blinks/speech transients while smoothing jitter."""

    def __init__(self, min_cutoff: float = 1.2, beta: float = 0.08, d_cutoff: float = 1.0) -> None:
        if not (math.isfinite(min_cutoff) and min_cutoff > 0 and math.isfinite(beta) and beta >= 0 and math.isfinite(d_cutoff) and d_cutoff > 0):
            raise PerformanceError("Invalid OneEuroFilter parameters")
        self.min_cutoff = min_cutoff
        self.beta = beta
        self.d_cutoff = d_cutoff
        self._x_prev: np.ndarray | None = None
        self._dx_prev: np.ndarray | None = None
        self._t_prev: float | None = None

    def reset(self) -> None:
        self._x_prev = None
        self._dx_prev = None
        self._t_prev = None

    @staticmethod
    def _alpha(dt: float, cutoff: float) -> float:
        tau = 1.0 / (2.0 * math.pi * cutoff)
        return 1.0 / (1.0 + tau / max(dt, 1e-4))

    def __call__(self, t_s: float, x: np.ndarray) -> np.ndarray:
        if not math.isfinite(t_s):
            raise PerformanceError("Filter timestamp t_s must be finite")
        val = cal.ensure_finite(x, "filter_input").copy()
        if self._x_prev is None or self._t_prev is None or t_s <= self._t_prev:
            self._x_prev = val
            self._dx_prev = np.zeros_like(val)
            self._t_prev = float(t_s)
            return val
        if val.shape != self._x_prev.shape:
            raise PerformanceError("OneEuroFilter input shape changed between calls")
        dt = float(t_s - self._t_prev)
        dx = (val - self._x_prev) / max(dt, 1e-4)
        a_d = self._alpha(dt, self.d_cutoff)
        dx_hat = a_d * dx + (1.0 - a_d) * self._dx_prev  # type: ignore[operator]
        cutoff = self.min_cutoff + self.beta * np.abs(dx_hat)
        tau = 1.0 / (2.0 * math.pi * cutoff)
        alpha = 1.0 / (1.0 + tau / max(dt, 1e-4))
        x_hat = alpha * val + (1.0 - alpha) * self._x_prev
        self._x_prev = x_hat
        self._dx_prev = dx_hat
        self._t_prev = float(t_s)
        return x_hat


def _cosine_similarity(a: np.ndarray, b: np.ndarray) -> float:
    va = cal.ensure_finite(a, "descriptor_a").reshape(-1)
    vb = cal.ensure_finite(b, "descriptor_b").reshape(-1)
    if va.shape != vb.shape or len(va) == 0:
        raise PerformanceError("Identity descriptor dimension mismatch")
    na = float(np.linalg.norm(va))
    nb = float(np.linalg.norm(vb))
    if na < 1e-12 or nb < 1e-12:
        return 0.0
    return float(np.dot(va, vb) / (na * nb))


def _bbox_iou(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> float:
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    x0, y0 = max(ax, bx), max(ay, by)
    x1, y1 = min(ax + aw, bx + bw), min(ay + ah, by + bh)
    inter = max(0.0, x1 - x0) * max(0.0, y1 - y0)
    union = max(0.0, aw * ah) + max(0.0, bw * bh) - inter
    return inter / union if union > 1e-12 else 0.0


def _detect_shot_cut(prev_img: np.ndarray | None, cur_img: np.ndarray | None, prev_pts: float | None, cur_pts: float, hist_thresh: float = 0.45) -> bool:
    if prev_pts is not None and (cur_pts - prev_pts) > 0.75:
        return True
    if prev_img is None or cur_img is None:
        return False
    p_arr = np.asarray(prev_img)
    c_arr = np.asarray(cur_img)
    if p_arr.size == 0 or c_arr.size == 0:
        return False
    p = p_arr.mean(axis=2) if p_arr.ndim == 3 else p_arr.astype(np.float32)
    c = c_arr.mean(axis=2) if c_arr.ndim == 3 else c_arr.astype(np.float32)
    if p_arr.dtype.kind == "f" and float(p.max()) <= 1.0 + 1e-6:
        p = p * 255.0
    if c_arr.dtype.kind == "f" and float(c.max()) <= 1.0 + 1e-6:
        c = c * 255.0
    hp, _ = np.histogram(np.clip(p, 0.0, 255.0), bins=16, range=(0.0, 255.0), density=True)
    hc, _ = np.histogram(np.clip(c, 0.0, 255.0), bins=16, range=(0.0, 255.0), density=True)
    l1 = float(np.abs(hp - hc).sum()) * (255.0 / 16.0)
    return l1 > hist_thresh


def clamp_anatomy_and_expression(
    asset: cal.ParametricHeadAsset,
    shape: np.ndarray,
    expr: np.ndarray,
    *,
    jaw_open: float,
    blink_left: float,
    blink_right: float,
    gaze_yaw_rad: float,
    gaze_pitch_rad: float,
) -> tuple[np.ndarray, EyeState, OralCavityState]:
    """Stages 20-22: Enforce lip/jaw non-penetration along mesh expression gradient and map eye/oral state."""
    for name, v in (("jaw_open", jaw_open), ("blink_left", blink_left), ("blink_right", blink_right),
                    ("gaze_yaw_rad", gaze_yaw_rad), ("gaze_pitch_rad", gaze_pitch_rad)):
        if not math.isfinite(v):
            raise PerformanceError(f"{name} must be finite")

    e_out = cal.ensure_finite(expr, "expression").reshape(-1).copy()
    if len(e_out) != asset.exprdirs.shape[2]:
        raise PerformanceError("Expression vector length mismatch")

    jaw_c = float(np.clip(jaw_open, 0.0, 1.0))
    bl_c = float(np.clip(blink_left, 0.0, 1.0))
    br_c = float(np.clip(blink_right, 0.0, 1.0))
    gy_c = float(np.clip(gaze_yaw_rad, -math.radians(35.0), math.radians(35.0)))
    gp_c = float(np.clip(gaze_pitch_rad, -math.radians(25.0), math.radians(25.0)))

    # Project lip non-penetration across inner-lip pairs (61-67, 62-66, 63-65) using actual exprdirs gradient.
    verts = cal.deform_vertices(asset, shape, e_out)
    lip_clearance_m = 0.008 * jaw_c
    if len(asset.landmark_indices) >= 68:
        pairs = ((61, 67), (62, 66), (63, 65))
        for _ in range(3):
            gaps = [float(verts[asset.landmark_indices[u], 1] - verts[asset.landmark_indices[l], 1]) for u, l in pairs]
            min_gap = min(gaps)
            if min_gap >= -0.0005:
                break
            worst_u, worst_l = pairs[gaps.index(min_gap)]
            grad = asset.exprdirs[asset.landmark_indices[worst_u], 1, :] - asset.exprdirs[asset.landmark_indices[worst_l], 1, :]
            g2 = float(np.dot(grad, grad))
            if g2 < 1e-12:
                break
            delta = (-0.0005 - min_gap) / g2 * grad
            e_out = np.clip(e_out + delta, -3.0, 3.0)
            verts = cal.deform_vertices(asset, shape, e_out)
        lip_clearance_m = min(float(verts[asset.landmark_indices[u], 1] - verts[asset.landmark_indices[l], 1]) for u, l in pairs)

    lip_contact = (jaw_c < 0.06) or (lip_clearance_m < 0.001)
    inner_observed = (jaw_c >= 0.22) and (not lip_contact)
    eye_uncert = 0.5 * (bl_c + br_c) * 0.4
    eye = EyeState(gy_c, gp_c, bl_c, br_c, uncertainty=round(eye_uncert, 4))
    oral = OralCavityState(
        jaw_open=jaw_c,
        lip_contact=lip_contact,
        inner_mouth_observed=inner_observed,
        dental_detail_inferred=True,
        teeth_visibility_confidence=round(float(np.clip((jaw_c - 0.15) / 0.5, 0.0, 1.0)), 4) if inner_observed else 0.0,
        lip_clearance_m=round(lip_clearance_m, 6),
    )
    return e_out, eye, oral


def track_driving_performance(
    frames: Sequence[DrivingFrame],
    asset: cal.ParametricHeadAsset,
    shape: np.ndarray,
    intr: cal.CameraIntrinsics,
    target_descriptor: np.ndarray,
    *,
    min_identity_sim: float = 0.80,
    ambiguity_margin: float = 0.05,
    min_confidence: float = 0.55,
    eye_overrides: dict[int, tuple[float, float]] | None = None,
) -> list[TrackedPerformanceFrame]:
    """Track only the selected authorized subject across timestamped driving frames with shot-cut reset."""
    if not frames:
        raise PerformanceError("Driving sequence cannot be empty")
    shape_arr = cal.ensure_finite(shape, "shape").reshape(-1)
    if len(shape_arr) != asset.shapedirs.shape[2]:
        raise PerformanceError("Shape vector length mismatch")
    td = cal.ensure_finite(target_descriptor, "target_descriptor").reshape(-1)
    if len(td) == 0 or float(np.linalg.norm(td)) < 1e-12:
        raise PerformanceError("target_descriptor must be non-empty and non-zero")
    if not (math.isfinite(min_identity_sim) and -1.0 <= min_identity_sim <= 1.0):
        raise PerformanceError("min_identity_sim invalid")
    if not (math.isfinite(ambiguity_margin) and ambiguity_margin >= 0.0 and math.isfinite(min_confidence) and 0.0 <= min_confidence <= 1.0):
        raise PerformanceError("ambiguity_margin and min_confidence must be finite valid bounds")

    pts_list = [f.pts_s for f in frames]
    if any(not math.isfinite(t) for t in pts_list) or any(b <= a for a, b in zip(pts_list, pts_list[1:])):
        raise PerformanceError("Driving frame timestamps pts_s must be finite and strictly increasing")

    pose_filter = OneEuroFilter(min_cutoff=1.5, beta=0.12)
    expr_filter = OneEuroFilter(min_cutoff=2.2, beta=0.35)
    # High beta preserves rapid 1-frame blink impulses & speech onset while smoothing stationary noise.
    rig_filter = OneEuroFilter(min_cutoff=2.0, beta=6.0)

    shot_id = 0
    prev_img: np.ndarray | None = None
    prev_pts: float | None = None
    prev_bbox: tuple[float, float, float, float] | None = None
    prev_ext: cal.CameraExtrinsics | None = None
    prev_expr = np.zeros(asset.exprdirs.shape[2], dtype=np.float64)

    out: list[TrackedPerformanceFrame] = []
    for frame in frames:
        is_cut = _detect_shot_cut(prev_img, frame.image_rgb, prev_pts, frame.pts_s)
        if is_cut:
            shot_id += 1
            pose_filter.reset()
            expr_filter.reset()
            rig_filter.reset()
            prev_bbox = None
            prev_ext = None
            prev_expr = np.zeros(asset.exprdirs.shape[2], dtype=np.float64)

        scored: list[tuple[float, float, FrameObservation]] = []
        for obs in frame.faces:
            sim = _cosine_similarity(td, obs.identity_descriptor)
            iou = _bbox_iou(prev_bbox, obs.bbox_xywh) if prev_bbox is not None else 0.0
            scored.append((sim, iou, obs))
        # Rank primarily by identity similarity, breaking close ties by spatial continuity (IoU).
        scored.sort(key=lambda item: (item[0], item[1]), reverse=True)

        ambiguous = False
        locked = False
        reason: str | None = None
        chosen: FrameObservation | None = None

        if not scored:
            reason = "No face detected in frame"
        else:
            best_sim, _, best_obs = scored[0]
            if best_sim < min_identity_sim:
                reason = f"Selected identity similarity {best_sim:.3f} below {min_identity_sim:.2f}; refusing switch"
            else:
                # Check ambiguity against ALL other candidates close in similarity.
                rivals = [s for s, _, _ in scored[1:] if (best_sim - s) < ambiguity_margin and s >= min_identity_sim * 0.9]
                if rivals:
                    ambiguous = True
                    reason = "Identity ambiguity between multiple candidate faces"
                else:
                    locked = True
                    chosen = best_obs

        if chosen is None:
            prev_bbox = None
            ext = prev_ext or cal.CameraExtrinsics(np.array([math.pi, 0.0, 0.0]), np.array([0.0, 0.0, 0.55]))
            expr_c, eye, oral = clamp_anatomy_and_expression(
                asset, shape_arr, prev_expr, jaw_open=0.0, blink_left=0.0, blink_right=0.0,
                gaze_yaw_rad=0.0, gaze_pitch_rad=0.0,
            )
            eye = EyeState(eye.gaze_yaw_rad, eye.gaze_pitch_rad, eye.blink_left, eye.blink_right, uncertainty=1.0)
            out.append(TrackedPerformanceFrame(
                frame_index=frame.frame_index, pts_s=frame.pts_s, shot_id=shot_id,
                locked=False, identity_ambiguous=ambiguous, low_confidence=True,
                confidence=0.0, extrinsics=ext, expression=expr_c, eye=eye, oral=oral, reason=reason,
            ))
            prev_img = frame.image_rgb
            prev_pts = frame.pts_s
            continue

        obs_2d = cal.ensure_finite(chosen.landmarks_2d, "landmarks_2d")
        if obs_2d.shape != (len(asset.landmark_indices), 2) or len(obs_2d) < 6:
            raise PerformanceError("Observation landmarks_2d shape mismatch against asset landmarks")
        lm_w = np.full(len(obs_2d), max(0.1, chosen.detection_confidence), dtype=np.float64)
        ext_raw = (None if is_cut else prev_ext) or cal.solve_weak_perspective_pose(
            asset.v_template[asset.landmark_indices] + asset.shapedirs[asset.landmark_indices] @ shape_arr,
            obs_2d, intr, lm_w,
        )
        _, ext_fit, expr_fit = _fit_frame_pose_expr(asset, shape_arr, obs_2d, lm_w, intr, ext_raw, prev_expr if not is_cut else None)

        pose_vec = pose_filter(frame.pts_s, np.concatenate([ext_fit.rvec, ext_fit.tvec]))
        ext_smooth = cal.CameraExtrinsics(pose_vec[:3], pose_vec[3:])
        expr_smooth = expr_filter(frame.pts_s, expr_fit)
        rig_smooth = rig_filter(frame.pts_s, np.array([
            chosen.jaw_open, chosen.eye_blink_left, chosen.eye_blink_right, chosen.gaze_yaw_rad, chosen.gaze_pitch_rad
        ], dtype=np.float64))

        jaw_s, bl_s, br_s, gy, gp = (float(v) for v in rig_smooth)
        manual_eye = False
        if eye_overrides and frame.frame_index in eye_overrides:
            gy, gp = eye_overrides[frame.frame_index]
            manual_eye = True

        expr_clamped, eye, oral = clamp_anatomy_and_expression(
            asset, shape_arr, expr_smooth,
            jaw_open=jaw_s, blink_left=bl_s, blink_right=br_s,
            gaze_yaw_rad=gy, gaze_pitch_rad=gp,
        )
        if manual_eye:
            eye = EyeState(eye.gaze_yaw_rad, eye.gaze_pitch_rad, eye.blink_left, eye.blink_right,
                           uncertainty=max(0.0, eye.uncertainty * 0.5), manual_corrected=True)
        elif chosen.occlusion_fraction > 0.25:
            eye = EyeState(eye.gaze_yaw_rad, eye.gaze_pitch_rad, eye.blink_left, eye.blink_right,
                           uncertainty=min(1.0, eye.uncertainty + chosen.occlusion_fraction))

        conf = float(np.clip(chosen.detection_confidence * (1.0 - 0.6 * chosen.occlusion_fraction), 0.0, 1.0))
        low_conf = conf < min_confidence
        out.append(TrackedPerformanceFrame(
            frame_index=frame.frame_index, pts_s=frame.pts_s, shot_id=shot_id,
            locked=locked, identity_ambiguous=False, low_confidence=low_conf,
            confidence=round(conf, 4), extrinsics=ext_smooth, expression=expr_clamped,
            eye=eye, oral=oral, reason=("Low landmark confidence" if low_conf else None),
        ))
        prev_img = frame.image_rgb
        prev_pts = frame.pts_s
        prev_bbox = chosen.bbox_xywh
        prev_ext = ext_smooth
        prev_expr = expr_clamped

    return out


def _fit_frame_pose_expr(
    asset: cal.ParametricHeadAsset,
    shape: np.ndarray,
    obs_2d: np.ndarray,
    lm_w: np.ndarray,
    intr: cal.CameraIntrinsics,
    ext_init: cal.CameraExtrinsics,
    expr_init: np.ndarray | None,
) -> tuple[float, cal.CameraExtrinsics, np.ndarray]:
    """Damped Gauss-Newton solver for (rvec, tvec, expr) with shape frozen and depth-validity checks."""
    n_expr = asset.exprdirs.shape[2]
    expr0 = np.zeros(n_expr, dtype=np.float64) if expr_init is None else expr_init.copy()
    base_lm = asset.v_template[asset.landmark_indices] + asset.shapedirs[asset.landmark_indices] @ shape
    ed_lm = asset.exprdirs[asset.landmark_indices]

    def residual(rv: np.ndarray, tv: np.ndarray, ex_v: np.ndarray) -> tuple[np.ndarray, bool]:
        pts = base_lm + ed_lm @ ex_v
        uv, _, valid = cal.project_points(pts, intr, cal.CameraExtrinsics(rv, tv))
        if not valid.all():
            return np.full(len(obs_2d) * 2 + n_expr, 1e4), False
        res = ((uv - obs_2d) * lm_w[:, None]).ravel()
        return np.concatenate([res, 0.35 * ex_v]), True

    x = np.concatenate([ext_init.rvec, ext_init.tvec, expr0])
    r0, ok = residual(x[:3], x[3:6], x[6:])
    cost = float(np.dot(r0, r0))
    lam = 1e-2
    for _ in range(5):
        if not ok:
            break
        jac = np.zeros((len(r0), len(x)), dtype=np.float64)
        eps = 1e-4
        for j in range(len(x)):
            xp = x.copy()
            xp[j] += eps
            rp, _ = residual(xp[:3], xp[3:6], xp[6:])
            jac[:, j] = (rp - r0) / eps
        lhs = jac.T @ jac + lam * np.eye(len(x))
        step = np.clip(np.linalg.solve(lhs, -jac.T @ r0), -0.35, 0.35)
        cand = x + step
        cand[6:] = np.clip(cand[6:], -3.0, 3.0)
        rc, ok_c = residual(cand[:3], cand[3:6], cand[6:])
        c_cost = float(np.dot(rc, rc))
        if ok_c and c_cost < cost:
            x, r0, cost, ok = cand, rc, c_cost, ok_c
            lam = max(lam * 0.5, 1e-4)
        else:
            lam = min(lam * 4.0, 1e3)
    return cost, cal.CameraExtrinsics(x[:3], x[3:6]), x[6:]


def render_corneal_and_oral_overlay(
    rgb_linear: np.ndarray,
    asset: cal.ParametricHeadAsset,
    shape: np.ndarray,
    frame: TrackedPerformanceFrame,
    intr: cal.CameraIntrinsics,
    light: ap.LightRig | None = None,
) -> np.ndarray:
    """Apply polygon-masked corneal specular highlight and conservative oral-cavity proxy."""
    out = cal.ensure_finite(rgb_linear, "rgb_linear").copy()
    if out.shape != (intr.height, intr.width, 3):
        raise PerformanceError("rgb_linear shape must match intrinsics (H, W, 3)")
    if not frame.locked:
        return out

    h, w = out.shape[:2]
    verts = cal.deform_vertices(asset, shape, frame.expression)
    lm_pts = verts[asset.landmark_indices]
    uv, _, valid = cal.project_points(lm_pts, intr, frame.extrinsics)

    # Rotate world light direction into camera space (+X right, +Y down, +Z forward).
    if light is None:
        lx, ly, front_lit = 0.35, -0.35, True
        l_col = np.ones(3, dtype=np.float64)
    else:
        l_cam = frame.extrinsics.rotation_matrix() @ light.direction
        front_lit = float(l_cam[2]) < 0.1  # light reaches front of eye
        lx, ly = float(l_cam[0]) * 0.35, float(l_cam[1]) * 0.35
        l_col = light.color

    if len(uv) >= 48 and front_lit:
        for eye_slice, blink in ((slice(36, 42), frame.eye.blink_left), (slice(42, 48), frame.eye.blink_right)):
            if blink >= 0.7 or not valid[eye_slice].all():
                continue
            eye_poly = uv[eye_slice]
            center = eye_poly.mean(axis=0)
            rad = max(2.0, float(np.linalg.norm(eye_poly[3] - eye_poly[0])) * 0.22)
            gx = center[0] + math.sin(frame.eye.gaze_yaw_rad) * rad * 0.55
            gy = center[1] - math.sin(frame.eye.gaze_pitch_rad) * rad * 0.55
            hx, hy = gx + rad * lx, gy + rad * ly
            x0, x1 = max(0, int(eye_poly[:, 0].min())), min(w - 1, int(eye_poly[:, 0].max()))
            y0, y1 = max(0, int(eye_poly[:, 1].min())), min(h - 1, int(eye_poly[:, 1].max()))
            if x0 < x1 and y0 < y1:
                mask = np.zeros((y1 - y0 + 1, x1 - x0 + 1), dtype=np.uint8)
                shifted_poly = np.round(eye_poly - np.array([x0, y0])).astype(np.int32)
                cv2.fillPoly(mask, [shifted_poly], 1)
                yy, xx = np.mgrid[y0:y1 + 1, x0:x1 + 1]
                dist2 = ((xx - hx) ** 2 + (yy - hy) ** 2) / max((rad * 0.45) ** 2, 1e-4)
                glint = np.exp(-dist2) * 0.45 * (1.0 - blink) * (mask > 0)
                out[y0:y1 + 1, x0:x1 + 1] = np.clip(out[y0:y1 + 1, x0:x1 + 1] + glint[..., None] * l_col[None, None, :], 0.0, 1.0)

    if len(uv) >= 68 and frame.oral.inner_mouth_observed and valid[60:68].all():
        mouth_poly = uv[60:68]
        mx0, my0 = max(0, int(mouth_poly[:, 0].min())), max(0, int(mouth_poly[:, 1].min()))
        mx1, my1 = min(w - 1, int(mouth_poly[:, 0].max())), min(h - 1, int(mouth_poly[:, 1].max()))
        if mx0 < mx1 and my0 < my1:
            mask = np.zeros((my1 - my0 + 1, mx1 - mx0 + 1), dtype=np.uint8)
            shifted_poly = np.round(mouth_poly - np.array([mx0, my0])).astype(np.int32)
            cv2.fillPoly(mask, [shifted_poly], 1)
            inside = mask > 0
            patch = out[my0:my1 + 1, mx0:mx1 + 1]
            patch[inside] = patch[inside] * 0.35 + np.array([0.04, 0.015, 0.015]) * 0.65
    return out


# ------------------------------------------------------------------ Driving-video head tracking (MediaPipe Face Landmarker)

# MediaPipe's face-geometry pipeline fits its pose matrix against a perspective camera with this vertical FOV
# (checked: the matrix origin projects onto the landmark centroid of a real face to within a few pixels).
MEDIAPIPE_VFOV_DEG = 63.0
_GL_TO_CV = np.diag([1.0, -1.0, -1.0])  # OpenGL camera (+y up, looks down -z) -> OpenCV camera (+y down, +z forward)
TRACKING_BACKEND = "mediapipe-face-landmarker"
MIN_FACE_PRESENCE = 0.5  # landmarker drops faces below this; it is the confidence floor of any returned face


@dataclass(frozen=True)
class HeadObservation:
    """Head pose and expression measured from one video frame."""

    extrinsics: cal.CameraExtrinsics  # rig space (meters, +y up, face toward +z) -> OpenCV camera of mediapipe_intrinsics()
    yaw_deg: float
    pitch_deg: float
    jaw_open: float
    blink_left: float
    blink_right: float
    bbox_xywh: tuple[float, float, float, float]  # normalized image coordinates


def mediapipe_intrinsics(width: int, height: int) -> cal.CameraIntrinsics:
    f = (height * 0.5) / math.tan(math.radians(MEDIAPIPE_VFOV_DEG * 0.5))
    return cal.CameraIntrinsics(f, f, width * 0.5, height * 0.5, width, height)


def head_observation_from_mediapipe(matrix: np.ndarray, blendshapes: dict[str, float], landmarks_xy: np.ndarray) -> HeadObservation:
    """Convert a Face Landmarker result (canonical-face cm -> OpenGL camera matrix, ARKit blendshapes) to rig terms."""
    m = cal.ensure_finite(np.asarray(matrix, dtype=np.float64), "face_matrix")
    xy = cal.ensure_finite(np.asarray(landmarks_xy, dtype=np.float64), "landmarks_xy")
    if m.shape != (4, 4) or xy.ndim != 2 or xy.shape[1] != 2 or len(xy) == 0:
        raise PerformanceError("Face Landmarker result has an unexpected shape")
    u, _, vt = np.linalg.svd(m[:3, :3])
    rot = u @ vt
    if np.linalg.det(rot) <= 0 or m[2, 3] >= 0:
        raise PerformanceError("Face transform is not a proper pose in front of the camera")
    # shortcut: rig origin is taken as MediaPipe's canonical-face origin (no depth offset); calibrate per head asset if parallax shows at large yaw.
    ext = cal.CameraExtrinsics(cal.matrix_to_rodrigues(_GL_TO_CV @ rot), _GL_TO_CV @ m[:3, 3] / 100.0)
    fwd = rot[:, 2]
    yaw = math.degrees(math.atan2(float(fwd[0]), float(fwd[2])))  # positive toward image-right, as capture.pose
    pitch = math.degrees(math.asin(max(-1.0, min(1.0, float(fwd[1])))))
    lo, hi = xy.min(axis=0), xy.max(axis=0)

    def score(name: str) -> float:
        v = float(blendshapes.get(name, 0.0))
        return float(np.clip(v, 0.0, 1.0)) if math.isfinite(v) else 0.0

    return HeadObservation(ext, yaw, pitch, score("jawOpen"), score("eyeBlinkLeft"), score("eyeBlinkRight"),
                           (float(lo[0]), float(lo[1]), float(hi[0] - lo[0]), float(hi[1] - lo[1])))


def tracked_frame_from_observation(
    asset: cal.ParametricHeadAsset,
    shape: np.ndarray,
    frame_index: int,
    pts_s: float,
    obs: HeadObservation | None,
    confidence: float,
    reason: str | None,
    *,
    min_confidence: float = 0.5,
) -> TrackedPerformanceFrame:
    """Measured frame -> TrackedPerformanceFrame. No observation yields an unlocked fallback frame, never invented motion."""
    n_expr = asset.exprdirs.shape[2]
    if obs is None:
        ext = cal.CameraExtrinsics(np.array([math.pi, 0.0, 0.0]), np.array([0.0, 0.0, 0.55]))  # unused: compositor keeps the original frame
        return TrackedPerformanceFrame(
            frame_index, pts_s, 0, False, False, True, 0.0, ext, np.zeros(n_expr, dtype=np.float64),
            EyeState(0.0, 0.0, 0.0, 0.0, uncertainty=1.0), OralCavityState(0.0, True, False, False, 0.0, 0.0),
            reason=reason or "No face detected in frame",
        )
    expr = np.zeros(n_expr, dtype=np.float64)
    if n_expr >= 1:  # same rig convention as viewport_render: [0] jaw open, [1] blink
        expr[0] = obs.jaw_open
    if n_expr >= 2:
        expr[1] = 0.5 * (obs.blink_left + obs.blink_right)
    expr, eye, oral = clamp_anatomy_and_expression(
        asset, shape, expr, jaw_open=obs.jaw_open, blink_left=obs.blink_left, blink_right=obs.blink_right,
        gaze_yaw_rad=0.0, gaze_pitch_rad=0.0,
    )
    conf = float(np.clip(confidence, 0.0, 1.0))
    low = conf < min_confidence
    return TrackedPerformanceFrame(
        frame_index, pts_s, 0, True, False, low, round(conf, 4), obs.extrinsics, expr, eye, oral,
        reason=(reason or f"Face detection confidence {conf:.2f} below {min_confidence:.2f}") if low else reason,
    )


class MediaPipeHeadTracker:
    """Per-frame head pose, jaw and blinks from the approved MediaPipe Face Landmarker, confirmed by its face detector."""

    backend = TRACKING_BACKEND

    def __init__(self, landmarker_model: bytes, detector_model: bytes, *, max_faces: int = 3) -> None:
        import mediapipe as mp

        vis = mp.tasks.vision
        mode = vis.RunningMode.VIDEO
        self._mp = mp
        self._landmarker = vis.FaceLandmarker.create_from_options(vis.FaceLandmarkerOptions(
            base_options=mp.tasks.BaseOptions(model_asset_buffer=landmarker_model), running_mode=mode,
            num_faces=max_faces, min_face_presence_confidence=MIN_FACE_PRESENCE,
            output_facial_transformation_matrixes=True, output_face_blendshapes=True))
        self._detector = vis.FaceDetector.create_from_options(vis.FaceDetectorOptions(
            base_options=mp.tasks.BaseOptions(model_asset_buffer=detector_model), running_mode=mode))
        self._last_ms = -1
        self._prev_box: tuple[float, float, float, float] | None = None
        self._pose_filter = OneEuroFilter(min_cutoff=1.5, beta=0.12)

    def close(self) -> None:
        self._landmarker.close()
        self._detector.close()

    def __enter__(self) -> "MediaPipeHeadTracker":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def observe(self, rgb_u8: np.ndarray, pts_s: float) -> tuple[HeadObservation | None, float, str | None]:
        """Return (observation or None, detection confidence, reason)."""
        ms = max(self._last_ms + 1, int(round(pts_s * 1000.0)))  # VIDEO mode needs strictly increasing timestamps
        self._last_ms = ms
        h, w = rgb_u8.shape[:2]
        image = self._mp.Image(image_format=self._mp.ImageFormat.SRGB, data=np.ascontiguousarray(rgb_u8))
        res = self._landmarker.detect_for_video(image, ms)
        dets = self._detector.detect_for_video(image, ms).detections
        cands: list[HeadObservation] = []
        for i, lms in enumerate(res.face_landmarks):
            if i >= len(res.facial_transformation_matrixes) or i >= len(res.face_blendshapes):
                continue
            try:
                cands.append(head_observation_from_mediapipe(
                    res.facial_transformation_matrixes[i],
                    {c.category_name: c.score for c in res.face_blendshapes[i]},
                    np.array([(pt.x, pt.y) for pt in lms], dtype=np.float64)))
            except (PerformanceError, cal.CalibrationError):
                continue
        if not cands:
            self._prev_box = None
            self._pose_filter.reset()
            return None, 0.0, "No face detected in frame"
        # Keep following the same face; on first lock take the largest one.
        prev = self._prev_box
        if prev is not None and max(_bbox_iou(prev, c.bbox_xywh) for c in cands) > 0.1:
            obs = max(cands, key=lambda c: _bbox_iou(prev, c.bbox_xywh))
        else:
            obs = max(cands, key=lambda c: c.bbox_xywh[2] * c.bbox_xywh[3])
        self._prev_box = obs.bbox_xywh

        conf = 0.0
        for d in dets:
            b = d.bounding_box
            box = (b.origin_x / w, b.origin_y / h, b.width / w, b.height / h)
            if d.categories and math.isfinite(d.categories[0].score) and _bbox_iou(box, obs.bbox_xywh) >= 0.3:
                conf = max(conf, float(d.categories[0].score))
        reason = None
        if conf <= 0.0:  # landmarks still passed the landmarker's own presence check
            conf = MIN_FACE_PRESENCE
            reason = f"Face detector did not confirm; confidence is the landmarker presence floor {MIN_FACE_PRESENCE:.2f}"

        rot_cv = obs.extrinsics.rotation_matrix()
        pose = self._pose_filter(pts_s, np.concatenate([cal.matrix_to_rodrigues(_GL_TO_CV @ rot_cv), obs.extrinsics.tvec]))
        smooth = cal.CameraExtrinsics(cal.matrix_to_rodrigues(_GL_TO_CV @ cal.rodrigues_to_matrix(pose[:3])), pose[3:])
        return HeadObservation(smooth, obs.yaw_deg, obs.pitch_deg, obs.jaw_open, obs.blink_left, obs.blink_right, obs.bbox_xywh), conf, reason
