"""Stage 10: Perspective camera calibration, bundle adjustment, and FLAME-Open-compatible fitting.

Coordinate conventions (see docs/decisions/0003-coordinates.md):
- World space: right-handed (+X right, +Y up, +Z out of face), meters, radians internally.
- Camera space: right-handed (+X right, +Y down, +Z optical axis forward), meters.
- World-to-camera transform: X_cam = R @ X_world + t, with det(R) = +1 (mirrored geometry rejected).
"""

from __future__ import annotations

import hashlib
import math
import os
import sys
import dataclasses
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
MIN_DEPTH_M = 1e-4
FOCAL_LOG_BOUND = 1.0  # focal scale is searched within exp(+-1) of the initial value
MIN_VISIBLE_COS = 0.15  # surfaces nearer than about 81 degrees to edge-on count as hidden
# Dense105 positions 0..67 follow iBUG 68; 68..104 are the head's extra points.
IBUG_REGIONS = (("jaw", 0, 17), ("brows", 17, 27), ("nose", 27, 36), ("eyes", 36, 48), ("mouth", 48, 68), ("extra", 68, 105))


class CalibrationError(ValueError):
    """Raised on invalid geometry, NaN/Inf values, mirrored transforms, or blocked assets."""


class AssetBlockedError(CalibrationError):
    """Raised when chehra-head is quarantined, unapproved, unverified, or unsafe."""


def ensure_finite(arr: np.ndarray, name: str) -> np.ndarray:
    out = np.asarray(arr, dtype=np.float64)
    if not np.isfinite(out).all():
        raise CalibrationError(f"{name} contains non-finite values")
    return out


def validate_rotation_matrix(rot: np.ndarray, tol: float = 1e-4) -> np.ndarray:
    """Verify rot is a proper 3x3 right-handed rotation matrix (det == +1, no reflection)."""
    rot = ensure_finite(rot, "rotation matrix")
    if rot.shape != (3, 3):
        raise CalibrationError(f"Expected (3, 3) rotation matrix, got {rot.shape}")
    det = float(np.linalg.det(rot))
    if det <= 0.0 or abs(det - 1.0) > tol:
        raise CalibrationError(f"Mirrored or scaled rotation rejected (det={det:.6f})")
    ortho_err = float(np.max(np.abs(rot.T @ rot - np.eye(3))))
    if ortho_err > tol:
        raise CalibrationError(f"Rotation matrix is not orthogonal (max_err={ortho_err:.6f})")
    return rot


def project_to_so3(rot: np.ndarray) -> np.ndarray:
    """Nearest proper rotation matrix in SO(3); rejects reflections."""
    rot = ensure_finite(rot, "rotation matrix")
    if float(np.linalg.det(rot)) <= 0.0:
        raise CalibrationError("Reflected transform cannot be projected to SO(3)")
    u, _, vt = np.linalg.svd(rot)
    cand = u @ vt
    if float(np.linalg.det(cand)) < 0.0:
        u[:, -1] *= -1.0
        cand = u @ vt
    return validate_rotation_matrix(cand)


def rodrigues_to_matrix(rvec: np.ndarray) -> np.ndarray:
    """Convert 3D axis-angle vector (radians) to proper SO(3) rotation matrix."""
    v = ensure_finite(rvec, "rvec").reshape(3)
    theta = float(np.linalg.norm(v))
    if theta < 1e-12:
        k = np.array([[0.0, -v[2], v[1]], [v[2], 0.0, -v[0]], [-v[1], v[0], 0.0]])
        return np.eye(3) + k
    axis = v / theta
    k = np.array([[0.0, -axis[2], axis[1]], [axis[2], 0.0, -axis[0]], [-axis[1], axis[0], 0.0]])
    return np.eye(3) + math.sin(theta) * k + (1.0 - math.cos(theta)) * (k @ k)


def matrix_to_rodrigues(rot: np.ndarray) -> np.ndarray:
    """Convert proper SO(3) rotation matrix to 3D axis-angle vector (radians), accurate across [0, pi]."""
    rot = validate_rotation_matrix(rot)
    s = 0.5 * np.array([rot[2, 1] - rot[1, 2], rot[0, 2] - rot[2, 0], rot[1, 0] - rot[0, 1]])  # sin(theta) * axis
    theta = math.atan2(float(np.linalg.norm(s)), 0.5 * (float(np.trace(rot)) - 1.0))
    if theta < 1e-9:
        return s
    if math.pi - theta > 1e-3:
        return s * (theta / math.sin(theta))
    # Near pi the antisymmetric part vanishes; the symmetric part is cos(t) I + (1 - cos(t)) n n^T, exact for the axis.
    _, vecs = np.linalg.eigh(0.5 * (rot + rot.T))
    axis = vecs[:, -1]
    return theta * (axis if float(np.dot(axis, s)) >= 0.0 else -axis)


@dataclass(frozen=True)
class CameraIntrinsics:
    fx: float
    fy: float
    cx: float
    cy: float
    width: int
    height: int

    def __post_init__(self) -> None:
        if not (math.isfinite(self.fx) and math.isfinite(self.fy) and self.fx > 0 and self.fy > 0):
            raise CalibrationError("Focal lengths fx, fy must be positive and finite")
        if not (math.isfinite(self.cx) and math.isfinite(self.cy)):
            raise CalibrationError("Principal point cx, cy must be finite")
        if self.width <= 0 or self.height <= 0:
            raise CalibrationError("Image dimensions must be positive")


@dataclass(frozen=True)
class CameraExtrinsics:
    rvec: np.ndarray  # (3,) world-to-camera Rodrigues (radians)
    tvec: np.ndarray  # (3,) world-to-camera translation (meters)

    def __post_init__(self) -> None:
        r = ensure_finite(self.rvec, "rvec").reshape(3)
        t = ensure_finite(self.tvec, "tvec").reshape(3)
        object.__setattr__(self, "rvec", r)
        object.__setattr__(self, "tvec", t)

    def rotation_matrix(self) -> np.ndarray:
        return rodrigues_to_matrix(self.rvec)


@dataclass(frozen=True)
class ParametricHeadAsset:
    """Typed, pickle-free parametric head topology (FLAME-Open-compatible layout)."""

    name: str
    v_template: np.ndarray       # (N, 3) meters, right-handed +Y up
    shapedirs: np.ndarray        # (N, 3, K_shape)
    exprdirs: np.ndarray         # (N, 3, K_expr)
    faces: np.ndarray            # (F, 3) int32
    landmark_indices: np.ndarray # (L,) int32
    contour_indices: np.ndarray  # (C,) int32
    iod_pair: tuple[int, int]    # landmark indices for inter-ocular distance

    def __post_init__(self) -> None:
        vt = ensure_finite(self.v_template, "v_template")
        sd = ensure_finite(self.shapedirs, "shapedirs")
        ed = ensure_finite(self.exprdirs, "exprdirs")
        if vt.ndim != 2 or vt.shape[1] != 3:
            raise CalibrationError("v_template must be (N, 3)")
        n = vt.shape[0]
        if sd.ndim != 3 or sd.shape[:2] != (n, 3) or ed.ndim != 3 or ed.shape[:2] != (n, 3):
            raise CalibrationError("shapedirs/exprdirs shape mismatch against v_template")
        if np.any(self.faces < 0) or np.any(self.faces >= n):
            raise CalibrationError("face indices out of range")
        if np.any(self.landmark_indices < 0) or np.any(self.landmark_indices >= n):
            raise CalibrationError("landmark indices out of range")
        if np.any(self.contour_indices < 0) or np.any(self.contour_indices >= n):
            raise CalibrationError("contour indices out of range")
        if self.faces.ndim != 2 or self.faces.shape[1] != 3:
            raise CalibrationError("faces must be (F, 3)")
        if self.contour_indices.ndim != 1 or len(self.contour_indices) == 0:
            raise CalibrationError("contour_indices must be a non-empty vector")
        if self.landmark_indices.ndim != 1 or len(self.landmark_indices) == 0:
            raise CalibrationError("landmark_indices must be a non-empty vector")
        a, b = self.iod_pair
        if not (0 <= a < len(self.landmark_indices) and 0 <= b < len(self.landmark_indices)) or a == b:
            raise CalibrationError("iod_pair must name two different landmarks")
        object.__setattr__(self, "v_template", vt)
        object.__setattr__(self, "shapedirs", sd)
        object.__setattr__(self, "exprdirs", ed)

    def with_components(self, n_shape: int, n_expr: int) -> "ParametricHeadAsset":
        """Keep the first n_shape/n_expr basis components: fewer components fit faster, more fit finer detail."""
        if not (1 <= n_shape <= self.shapedirs.shape[2] and 1 <= n_expr <= self.exprdirs.shape[2]):
            raise CalibrationError(
                f"n_shape must be 1..{self.shapedirs.shape[2]} and n_expr 1..{self.exprdirs.shape[2]}")
        return dataclasses.replace(self, shapedirs=self.shapedirs[:, :, :n_shape], exprdirs=self.exprdirs[:, :, :n_expr])


def load_approved_flame_asset(
    *,
    asset_path: Path | None = None,
    signature: Path | None = None,
    allowed_signers: Path | None = None,
    registry_path: Path | None = None,
) -> ParametricHeadAsset:
    """Fail-closed loader for the Chehra head (adaptation of FLAME 2023 Open). Refuses quarantined entries and pickle files."""
    scripts = str(ROOT / "scripts")
    if scripts not in sys.path:
        sys.path.insert(0, scripts)
    import models
    from model_security import VerificationError, load_tensor, regular_stat

    reg_path = registry_path or models.REGISTRY
    try:
        registry = models.load(
            reg_path,
            signature=signature,
            allowed_signers=allowed_signers,
            require_signature=True,
        )
        entry = models.pick(registry, ["chehra-head"])[0]
    except (models.RegistryError, VerificationError, OSError, ValueError) as exc:
        raise AssetBlockedError(
            f"Chehra head cannot be enabled until legal review, hash pinning, and signed approval: {exc}"
        ) from exc

    target = asset_path or (Path(os.environ.get("CHEHRA_MODEL_DIR") or models.DEFAULT_DEST) / entry["filename"])
    if target.suffix.lower() == ".pkl":
        raise AssetBlockedError("Unsafe pickle (.pkl) is forbidden; convert the Chehra bundle with scripts/convert_chehra.py")
    try:
        info = regular_stat(target)
    except VerificationError as exc:
        raise AssetBlockedError(f"Chehra head asset is not a plain regular file: {exc}") from exc
    if info is None:
        raise AssetBlockedError(f"Missing verified Chehra head asset at {target}")
    if info.st_size != entry["size"]:
        raise AssetBlockedError("Chehra head file size differs from the signed registry")
    data = target.read_bytes()
    if len(data) != entry["size"] or hashlib.sha256(data).hexdigest() != entry["sha256"]:
        raise AssetBlockedError("Chehra head bytes do not match signed registry SHA-256 and size")

    if target.suffix.lower() == ".safetensors":
        required = ("v_template", "shapedirs", "exprdirs", "faces", "landmark_indices", "contour_indices", "iod_pair")
        dtype_map = {"F64": np.float64, "F32": np.float32, "I32": np.int32, "I64": np.int64}
        tensors: dict[str, np.ndarray] = {}
        try:
            for name in required:
                dtype_tag, shape, raw = load_tensor(target, entry, name)
                if dtype_tag not in dtype_map:
                    raise AssetBlockedError(f"Unsupported tensor dtype {dtype_tag} for {name}")
                tensors[name] = np.frombuffer(raw, dtype=np.dtype(dtype_map[dtype_tag]).newbyteorder("<")).reshape(shape).copy()
        except VerificationError as exc:
            raise AssetBlockedError(f"Chehra head safetensors verification failed: {exc}") from exc
    else:
        raise AssetBlockedError(f"Unsupported safe FLAME Open format: {target.suffix}")

    return ParametricHeadAsset(
        name=entry["id"],
        v_template=tensors["v_template"],
        shapedirs=tensors["shapedirs"],
        exprdirs=tensors["exprdirs"],
        faces=np.asarray(tensors["faces"], dtype=np.int32),
        landmark_indices=np.asarray(tensors["landmark_indices"], dtype=np.int32),
        contour_indices=np.asarray(tensors["contour_indices"], dtype=np.int32),
        iod_pair=(int(tensors["iod_pair"][0]), int(tensors["iod_pair"][1])),
    )


def solve_weak_perspective_pose(
    world_pts: np.ndarray,
    landmarks_px: np.ndarray,
    intr: CameraIntrinsics,
    weights: np.ndarray | None = None,
) -> CameraExtrinsics:
    """Initial weak-perspective SO(3)+translation pose from 3D world landmarks and 2D pixels."""
    w_pts = ensure_finite(world_pts, "world_pts")
    px = ensure_finite(landmarks_px, "landmarks_px")
    if w_pts.ndim != 2 or w_pts.shape[1] != 3 or px.ndim != 2 or px.shape != (len(w_pts), 2):
        raise CalibrationError("world_pts must be (N, 3) and landmarks_px must be (N, 2)")
    if weights is not None:
        w = ensure_finite(weights, "weights").reshape(-1)
        if len(w) != len(w_pts) or np.any(w < 0):
            raise CalibrationError("weights must match landmarks and be non-negative")
        mask = w > 0
        if int(mask.sum()) < 6:
            raise CalibrationError("At least 6 positive-weight landmarks required for weak-perspective pose")
        w_pts = w_pts[mask]
        px = px[mask]
    elif len(w_pts) < 6:
        raise CalibrationError("At least 6 landmarks required for weak-perspective pose")
    centered = w_pts - w_pts.mean(axis=0)
    norm_px = (px - px.mean(axis=0)) / np.array([intr.fx, intr.fy])
    affine = np.linalg.lstsq(centered, norm_px, rcond=None)[0].T
    u, s, vt = np.linalg.svd(affine, full_matrices=False)
    scale = float(s.mean())
    if not math.isfinite(scale) or scale < 1e-6:
        raise CalibrationError("Degenerate landmark configuration for weak-perspective pose")
    rows = u @ vt
    rot = np.vstack([rows, np.cross(rows[0], rows[1])])
    if np.linalg.det(rot) < 0:
        rot[2] *= -1.0
    z = max(1.0 / scale, 0.15)
    c = px.mean(axis=0)
    t = np.array([(c[0] - intr.cx) * z / intr.fx, (c[1] - intr.cy) * z / intr.fy, z]) - rot @ w_pts.mean(axis=0)
    return CameraExtrinsics(matrix_to_rodrigues(rot), t)


def deform_vertices(asset: ParametricHeadAsset, shape: np.ndarray, expr: np.ndarray) -> np.ndarray:
    """Compute v = v_template + shapedirs @ shape + exprdirs @ expr in world meters."""
    s = ensure_finite(shape, "shape").reshape(-1)
    e = ensure_finite(expr, "expr").reshape(-1)
    if s.shape[0] != asset.shapedirs.shape[2] or e.shape[0] != asset.exprdirs.shape[2]:
        raise CalibrationError("Shape or expression vector dimension mismatch")
    return asset.v_template + asset.shapedirs @ s + asset.exprdirs @ e


def project_points(
    points_world: np.ndarray,
    intrinsics: CameraIntrinsics,
    extrinsics: CameraExtrinsics,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Project 3D world points (meters) to 2D pixels; returns (uv, z_cam, valid_mask)."""
    pts = ensure_finite(points_world, "points_world")
    rot = extrinsics.rotation_matrix()
    cam = pts @ rot.T + extrinsics.tvec
    z = cam[:, 2]
    valid = z > MIN_DEPTH_M
    safe_z = np.where(valid, z, 1.0)
    u = intrinsics.fx * (cam[:, 0] / safe_z) + intrinsics.cx
    v = intrinsics.fy * (cam[:, 1] / safe_z) + intrinsics.cy
    return np.column_stack([u, v]), z, valid


def compute_vertex_normals(vertices: np.ndarray, faces: np.ndarray) -> np.ndarray:
    """Area-weighted per-vertex unit normals in world space."""
    v0 = vertices[faces[:, 0]]
    v1 = vertices[faces[:, 1]]
    v2 = vertices[faces[:, 2]]
    fn = np.cross(v1 - v0, v2 - v0)
    normals = np.zeros_like(vertices, dtype=np.float64)
    np.add.at(normals, faces[:, 0], fn)
    np.add.at(normals, faces[:, 1], fn)
    np.add.at(normals, faces[:, 2], fn)
    norms = np.linalg.norm(normals, axis=1, keepdims=True)
    return np.divide(normals, np.maximum(norms, 1e-12))


def huber_sqrt_weights(residuals: np.ndarray, delta: float) -> np.ndarray:
    """Square-root IRLS weights for Huber robust loss with threshold delta (pixels)."""
    abs_r = np.abs(residuals)
    w = np.where(abs_r <= delta, 1.0, np.sqrt(delta / np.maximum(abs_r, 1e-12)))
    return w


@dataclass(frozen=True)
class ViewObservation:
    """2D observations for one calibrated or uncalibrated view."""

    landmarks_px: np.ndarray           # (L, 2) pixels
    landmark_weights: np.ndarray       # (L,) >= 0
    silhouette_px: np.ndarray | None = None  # (M, 2) observed contour pixels

    def __post_init__(self) -> None:
        lm = ensure_finite(self.landmarks_px, "landmarks_px")
        w = ensure_finite(self.landmark_weights, "landmark_weights")
        if lm.ndim != 2 or lm.shape[1] != 2 or w.shape != (lm.shape[0],):
            raise CalibrationError("landmarks_px must be (L, 2) with one weight per landmark")
        if np.any(w < 0):
            raise CalibrationError("landmark_weights must be non-negative")
        if self.silhouette_px is not None:
            sil = ensure_finite(self.silhouette_px, "silhouette_px")
            if sil.ndim != 2 or sil.shape[1] != 2:
                raise CalibrationError("silhouette_px must be (M, 2)")


# Dense105 positions 17..67 follow iBUG 17..67. The jaw and extra points are
# intentionally unobserved. MediaPipe contour definitions are pinned in the mapping note.
MEDIAPIPE_IBUG_INNER = (
    70, 63, 105, 66, 107, 336, 296, 334, 293, 300,
    168, 6, 197, 1, 98, 97, 2, 326, 327,
    33, 160, 158, 133, 153, 144, 362, 385, 387, 263, 373, 380,
    61, 40, 37, 0, 267, 270, 291, 321, 314, 17, 84, 91,
    78, 81, 13, 311, 308, 402, 14, 178,
)


def chehra_observation_from_mediapipe(points: np.ndarray, width: int, height: int) -> ViewObservation:
    """Map normalized MediaPipe XY to dense105. Unmapped or off-image points have zero weight."""
    xy = np.asarray(points, dtype=np.float64)
    if xy.ndim != 2 or xy.shape[0] not in (468, 478) or xy.shape[1] != 2:
        raise CalibrationError("MediaPipe landmarks must be (468 or 478, 2)")
    if type(width) is not int or type(height) is not int or min(width, height) <= 0:
        raise CalibrationError("Image dimensions must be positive integers")
    selected = xy[list(MEDIAPIPE_IBUG_INNER)]
    valid = np.isfinite(selected).all(axis=1) & (selected >= 0).all(axis=1) & (selected <= 1).all(axis=1)
    if not (valid[36 - 17] and valid[45 - 17]):
        raise CalibrationError("Both outer eye corners are required for normalized error")
    pixels, weights = np.zeros((105, 2)), np.zeros(105)
    pixels[17:68][valid] = selected[valid] * [width, height]
    weights[17:68] = valid  # Availability weights, not detector confidence.
    return ViewObservation(pixels, weights)


@dataclass(frozen=True)
class BundleAdjustmentResult:
    intrinsics: CameraIntrinsics
    extrinsics: list[CameraExtrinsics]
    shape: np.ndarray
    expressions: list[np.ndarray]
    nme_iod: float
    mean_px_error: float
    median_px_error: float
    max_px_error: float
    rejected_outliers: int
    confidence_atlas: np.ndarray
    observed_vertex_counts: np.ndarray
    iterations: int
    termination: str
    hidden_landmarks: int                    # usable landmarks on surfaces facing away from their camera
    landmark_inlier_views: np.ndarray        # (L,) number of views in which each landmark was a fitted inlier
    residual_sigma_px: float | None          # per-axis landmark noise estimated from the fit; None if not estimable
    # Laplace covariance in fit-parameter order: [log focal scale if optimized, shape if fitted, then per view
    # (rotation tangent of R = exp([w]_x) @ R_fit, translation, expression)]; None if not estimable.
    parameter_covariance: np.ndarray | None
    shape_covariance: np.ndarray | None      # (K, K) Laplace posterior over shape; None if shape frozen
    vertex_std_m: np.ndarray | None          # (N,) RMS 3D position std from shape uncertainty; None if shape frozen


def _soft_silhouette_residuals(
    proj_contour: np.ndarray,
    observed_contour: np.ndarray,
) -> np.ndarray:
    """Nearest observed boundary point residual (dx, dy) for each projected contour vertex."""
    diff = proj_contour[:, None, :] - observed_contour[None, :, :]
    dist2 = np.sum(diff * diff, axis=2)
    nearest = np.argmin(dist2, axis=1)
    return (proj_contour - observed_contour[nearest]).ravel()


def evaluate_reprojection(
    asset: ParametricHeadAsset,
    intrinsics: CameraIntrinsics,
    extrinsics: CameraExtrinsics,
    shape: np.ndarray,
    expr: np.ndarray,
    obs: ViewObservation,
    outlier_mask: np.ndarray | None = None,
) -> dict[str, float]:
    """Compute pixel and inter-ocular-normalized landmark errors without NaNs."""
    verts = deform_vertices(asset, shape, expr)
    lm_3d = verts[asset.landmark_indices]
    proj, _, valid = project_points(lm_3d, intrinsics, extrinsics)
    if not np.all(valid):
        raise CalibrationError("Landmarks behind camera during reprojection evaluation")
    err = np.linalg.norm(proj - obs.landmarks_px, axis=1)
    keep = obs.landmark_weights > 0
    if outlier_mask is not None:
        keep = keep & (~outlier_mask)
    if not np.any(keep):
        raise CalibrationError("No inlier landmarks remain for evaluation")
    kept_err = err[keep]
    p_a = obs.landmarks_px[asset.iod_pair[0]]
    p_b = obs.landmarks_px[asset.iod_pair[1]]
    iod = max(float(np.linalg.norm(p_a - p_b)), 1.0)
    mean_px = float(np.mean(kept_err))
    return {
        "nme_iod": mean_px / iod,
        "mean_px_error": mean_px,
        "median_px_error": float(np.median(kept_err)),
        "max_px_error": float(np.max(kept_err)),
    }


def compute_confidence_atlas(
    asset: ParametricHeadAsset,
    intrinsics: CameraIntrinsics,
    extrinsics_list: Sequence[CameraExtrinsics],
    shape: np.ndarray,
    expressions: Sequence[np.ndarray],
    per_view_nme: Sequence[float],
) -> tuple[np.ndarray, np.ndarray]:
    """Per-vertex geometric confidence in [0, 1]; unobserved/back-facing vertices stay 0.0."""
    n_verts = asset.v_template.shape[0]
    conf = np.zeros(n_verts, dtype=np.float64)
    counts = np.zeros(n_verts, dtype=np.int32)

    for ext, expr, nme in zip(extrinsics_list, expressions, per_view_nme, strict=True):
        verts = deform_vertices(asset, shape, expr)
        normals = compute_vertex_normals(verts, asset.faces)
        rot = ext.rotation_matrix()
        cam = verts @ rot.T + ext.tvec
        normals_cam = normals @ rot.T
        proj, z, valid = project_points(verts, intrinsics, ext)
        in_bounds = (
            valid
            & (proj[:, 0] >= 0.0)
            & (proj[:, 0] < intrinsics.width)
            & (proj[:, 1] >= 0.0)
            & (proj[:, 1] < intrinsics.height)
        )
        # Camera looks along +Z_cam, so visible surfaces have view_dir = -cam/||cam|| with dot(n, view_dir) > 0.
        view_dir = -cam / np.maximum(np.linalg.norm(cam, axis=1, keepdims=True), 1e-12)
        cos_theta = np.sum(normals_cam * view_dir, axis=1)
        vis = in_bounds & (z > MIN_DEPTH_M) & (cos_theta > MIN_VISIBLE_COS)
        quality = math.exp(-min(nme, 0.5) * 8.0)
        counts[vis] += 1
        conf[vis] += np.clip(cos_theta[vis], 0.0, 1.0) * quality

    nonzero = counts > 0
    conf[nonzero] = np.clip(conf[nonzero] / np.maximum(counts[nonzero], 1), 0.0, 1.0)
    return conf, counts


def fit_multiview(
    asset: ParametricHeadAsset,
    observations: Sequence[ViewObservation],
    init_intrinsics: CameraIntrinsics,
    init_extrinsics: Sequence[CameraExtrinsics],
    init_shape: np.ndarray | None = None,
    init_expressions: Sequence[np.ndarray] | None = None,
    *,
    optimize_intrinsics: bool = True,
    freeze_shape: bool = False,
    huber_delta_px: float = 4.0,
    outlier_threshold_px: float = 12.0,
    silhouette_weight: float = 0.2,
    shape_reg: float = 0.05,
    expr_reg: float = 0.05,
    max_iters: int = 35,
) -> BundleAdjustmentResult:
    """Joint multi-view Levenberg-Marquardt bundle adjustment with IRLS outlier rejection."""
    n_views = len(observations)
    if n_views == 0 or len(init_extrinsics) != n_views:
        raise CalibrationError("Provide at least one view with matching initial extrinsics")
    n_landmarks = len(asset.landmark_indices)
    if any(len(o.landmarks_px) != n_landmarks for o in observations):
        raise CalibrationError(f"Every view needs exactly {n_landmarks} landmarks, one per asset landmark")
    if any(np.count_nonzero(o.landmark_weights > 0) < 6 for o in observations):
        raise CalibrationError("Each view needs at least six usable landmarks")
    if n_views < 2 and not freeze_shape:
        raise CalibrationError("Shared shape fitting needs at least two views")
    if type(max_iters) is not int or max_iters < 2:
        raise CalibrationError("max_iters must be an integer of at least two")
    for name, value in (("huber_delta_px", huber_delta_px), ("outlier_threshold_px", outlier_threshold_px)):
        if not math.isfinite(value) or value <= 0:
            raise CalibrationError(f"{name} must be positive and finite")
    for name, value in (("silhouette_weight", silhouette_weight), ("shape_reg", shape_reg), ("expr_reg", expr_reg)):
        if not math.isfinite(value) or value < 0:
            raise CalibrationError(f"{name} must be non-negative and finite")

    k_shape = asset.shapedirs.shape[2]
    k_expr = asset.exprdirs.shape[2]
    def coefficients(value, size, name):
        arr = ensure_finite(value, name).reshape(-1)
        if arr.size != size:
            raise CalibrationError(f"{name} dimension mismatch")
        return arr

    shape0 = np.zeros(k_shape) if init_shape is None else coefficients(init_shape, k_shape, "init_shape")
    exprs0 = (
        [np.zeros(k_expr) for _ in range(n_views)]
        if init_expressions is None
        else [coefficients(e, k_expr, "init_expr") for e in init_expressions]
    )
    if len(exprs0) != n_views:
        raise CalibrationError("init_expressions length mismatch")

    # Parameter vector: [optional log_f_scale, optional shape(K_s), view_0(delta_omega3, tvec3, exprK_e), ...]
    # Rotations use SO(3) manifold tangent retraction R_i = exp([delta_omega_i]_x) @ R_base[i]
    # to stay singularity-free across all angles (including theta == pi).
    f_offset = 1 if optimize_intrinsics else 0
    s_dim = 0 if freeze_shape else k_shape
    view_stride = 6 + k_expr
    base_rots = [validate_rotation_matrix(ext.rotation_matrix()) for ext in init_extrinsics]
    params = np.zeros(f_offset + s_dim + n_views * view_stride, dtype=np.float64)
    if not freeze_shape:
        params[f_offset:f_offset + s_dim] = shape0
    for i, (ext, exp) in enumerate(zip(init_extrinsics, exprs0, strict=True)):
        base = f_offset + s_dim + i * view_stride
        params[base + 3:base + 6] = ext.tvec
        params[base + 6:base + view_stride] = exp

    usable_masks = [obs.landmark_weights > 0 for obs in observations]
    # shortcut: template normals ignore shape and expression; recompute per fit if deformations grow large.
    lm_normals = compute_vertex_normals(asset.v_template, asset.faces)[asset.landmark_indices]
    # Finite differences need only landmark and contour vertices. Keep full-mesh
    # deformation for the final surface confidence calculation.
    indices, inverse = np.unique(
        np.concatenate((asset.landmark_indices, asset.contour_indices)), return_inverse=True
    )
    lm_indices = inverse[:n_landmarks]
    contour_indices = inverse[n_landmarks:]
    template = asset.v_template[indices]
    shape_dirs = asset.shapedirs[indices]
    expr_dirs = asset.exprdirs[indices]

    def fitting_vertices(sh, exp):
        return template + shape_dirs @ sh + expr_dirs @ exp

    def unpack(
        vec: np.ndarray,
        rots: Sequence[np.ndarray],
    ) -> tuple[CameraIntrinsics, np.ndarray, list[np.ndarray], list[np.ndarray], list[np.ndarray]]:
        if optimize_intrinsics:
            scale = math.exp(max(-FOCAL_LOG_BOUND, min(FOCAL_LOG_BOUND, float(vec[0]))))
            intr = CameraIntrinsics(
                fx=init_intrinsics.fx * scale,
                fy=init_intrinsics.fy * scale,
                cx=init_intrinsics.cx,
                cy=init_intrinsics.cy,
                width=init_intrinsics.width,
                height=init_intrinsics.height,
            )
        else:
            intr = init_intrinsics
        sh = shape0 if freeze_shape else vec[f_offset:f_offset + s_dim]
        rot_list, tvec_list, exp_list = [], [], []
        for i in range(n_views):
            base = f_offset + s_dim + i * view_stride
            rot_list.append(rodrigues_to_matrix(vec[base:base + 3]) @ rots[i])
            tvec_list.append(vec[base + 3:base + 6])
            exp_list.append(vec[base + 6:base + view_stride])
        return intr, sh, rot_list, tvec_list, exp_list

    def _visible_masks(vec: np.ndarray, rots: Sequence[np.ndarray]) -> list[np.ndarray]:
        """Landmarks whose surface faces their camera; hidden ones are detector guesses, not observations."""
        _, sh, rot_list, tvec_list, exp_list = unpack(vec, rots)
        out = []
        for rot, tvec, exp in zip(rot_list, tvec_list, exp_list, strict=True):
            lm_cam = fitting_vertices(sh, exp)[lm_indices] @ rot.T + tvec
            view_dir = -lm_cam / np.maximum(np.linalg.norm(lm_cam, axis=1, keepdims=True), 1e-12)
            out.append(np.sum((lm_normals @ rot.T) * view_dir, axis=1) > MIN_VISIBLE_COS)
        return out

    def _compute_huber_weights(
        vec: np.ndarray,
        rots: Sequence[np.ndarray],
        masks: list[np.ndarray],
    ) -> tuple[list[np.ndarray], list[np.ndarray | None]]:
        intr, sh, rot_list, tvec_list, exp_list = unpack(vec, rots)
        lm_weights_list, sil_weights_list = [], []
        for obs, rot, tvec, exp, mask in zip(observations, rot_list, tvec_list, exp_list, masks, strict=True):
            verts = fitting_vertices(sh, exp)
            lm_cam = verts[lm_indices] @ rot.T + tvec
            z = np.maximum(lm_cam[:, 2], MIN_DEPTH_M)
            lm_proj = np.column_stack([
                intr.fx * (lm_cam[:, 0] / z) + intr.cx,
                intr.fy * (lm_cam[:, 1] / z) + intr.cy,
            ])
            err_2d = np.linalg.norm(lm_proj - obs.landmarks_px, axis=1)
            w = np.where(mask, huber_sqrt_weights(err_2d, huber_delta_px) * np.sqrt(obs.landmark_weights), 0.0)
            lm_weights_list.append(w)
            if obs.silhouette_px is not None and len(obs.silhouette_px) > 0 and silhouette_weight > 0:
                c_cam = verts[contour_indices] @ rot.T + tvec
                cz = np.maximum(c_cam[:, 2], MIN_DEPTH_M)
                c_proj = np.column_stack([
                    intr.fx * (c_cam[:, 0] / cz) + intr.cx,
                    intr.fy * (c_cam[:, 1] / cz) + intr.cy,
                ])
                sil_res = _soft_silhouette_residuals(c_proj, obs.silhouette_px)
                sil_weights_list.append(silhouette_weight * huber_sqrt_weights(sil_res, huber_delta_px * 2.0))
            else:
                sil_weights_list.append(None)
        return lm_weights_list, sil_weights_list

    def residual_vector(
        vec: np.ndarray,
        rots: Sequence[np.ndarray],
        lm_weights_list: list[np.ndarray],
        sil_weights_list: list[np.ndarray | None],
    ) -> np.ndarray:
        intr, sh, rot_list, tvec_list, exp_list = unpack(vec, rots)
        parts = []
        for obs, rot, tvec, exp, lm_w, sil_w in zip(
            observations, rot_list, tvec_list, exp_list, lm_weights_list, sil_weights_list, strict=True
        ):
            verts = fitting_vertices(sh, exp)
            lm_cam = verts[lm_indices] @ rot.T + tvec
            z = lm_cam[:, 2]
            if not np.all(z > MIN_DEPTH_M):
                raise CalibrationError("Invalid camera depth during optimization")
            lm_proj = np.column_stack([
                intr.fx * (lm_cam[:, 0] / z) + intr.cx,
                intr.fy * (lm_cam[:, 1] / z) + intr.cy,
            ])
            diff = (lm_proj - obs.landmarks_px) * lm_w[:, None]
            parts.append(diff.ravel())
            if sil_w is not None and obs.silhouette_px is not None:
                c_cam = verts[contour_indices] @ rot.T + tvec
                cz = c_cam[:, 2]
                if np.all(cz > MIN_DEPTH_M):
                    c_proj = np.column_stack([
                        intr.fx * (c_cam[:, 0] / cz) + intr.cx,
                        intr.fy * (c_cam[:, 1] / cz) + intr.cy,
                    ])
                    sil_res = _soft_silhouette_residuals(c_proj, obs.silhouette_px)
                    parts.append(sil_w * sil_res)
            parts.append(math.sqrt(expr_reg) * exp)
        if not freeze_shape:
            parts.append(math.sqrt(shape_reg) * sh)
        if optimize_intrinsics:
            parts.append(np.array([0.5 * vec[0]]))
        return ensure_finite(np.concatenate(parts), "residual_vector")

    def _jacobian(vec, rots, lm_w, sil_w, r0) -> np.ndarray:
        jac = np.zeros((r0.shape[0], vec.shape[0]), dtype=np.float64)
        for j in range(vec.shape[0]):
            step = 1e-5 * max(1.0, abs(float(vec[j])))
            cand = vec.copy()
            cand[j] += step
            jac[:, j] = (residual_vector(cand, rots, lm_w, sil_w) - r0) / step
        return jac

    def _run_lm(
        vec_init: np.ndarray,
        rots_init: Sequence[np.ndarray],
        masks: list[np.ndarray],
        step_limit: int,
    ) -> tuple[np.ndarray, list[np.ndarray], int, str]:
        vec = vec_init.copy()
        rots = [r.copy() for r in rots_init]
        damping = 1e-2
        iters_done = 0
        for it in range(step_limit):
            iters_done = it + 1
            lm_w, sil_w = _compute_huber_weights(vec, rots, masks)
            r0 = residual_vector(vec, rots, lm_w, sil_w)
            cost0 = 0.5 * float(np.dot(r0, r0))

            jac = _jacobian(vec, rots, lm_w, sil_w, r0)
            jtj = jac.T @ jac
            jtr = jac.T @ r0
            diag = np.maximum(np.diag(jtj), 1e-6)
            accepted = False
            converged = False
            for _ in range(7):
                lhs = jtj + damping * np.diag(diag)
                try:
                    delta = np.linalg.solve(lhs, -jtr)
                except np.linalg.LinAlgError:
                    damping *= 10.0
                    continue
                cand = vec + delta
                try:
                    r_cand = residual_vector(cand, rots, lm_w, sil_w)
                except CalibrationError:
                    damping *= 10.0
                    continue
                cost_cand = 0.5 * float(np.dot(r_cand, r_cand))
                if cost_cand < cost0:
                    rel = (cost0 - cost_cand) / max(cost0, 1e-12)
                    for i in range(n_views):
                        base = f_offset + s_dim + i * view_stride
                        rots[i] = project_to_so3(rodrigues_to_matrix(cand[base:base + 3]) @ rots[i])
                        cand[base:base + 3] = 0.0
                    vec = cand
                    damping = max(1e-6, damping * 0.4)
                    accepted = True
                    converged = rel < 1e-7 or float(np.linalg.norm(delta)) < 1e-6
                    break
                damping *= 5.0
            if converged:
                return vec, rots, iters_done, "converged"
            if not accepted:
                return vec, rots, iters_done, "no_descent"
        return vec, rots, iters_done, "iteration_limit"

    def _update_inlier_masks(vec: np.ndarray, rots: Sequence[np.ndarray]) -> None:
        intr, sh, rot_list, tvec_list, exp_list = unpack(vec, rots)
        visible_masks[:] = [u & v for u, v in zip(usable_masks, _visible_masks(vec, rots), strict=True)]
        for idx, (obs, rot, tvec, exp) in enumerate(zip(observations, rot_list, tvec_list, exp_list, strict=True)):
            verts = fitting_vertices(sh, exp)
            lm_cam = verts[lm_indices] @ rot.T + tvec
            z = np.maximum(lm_cam[:, 2], MIN_DEPTH_M)
            lm_proj = np.column_stack([
                intr.fx * (lm_cam[:, 0] / z) + intr.cx,
                intr.fy * (lm_cam[:, 1] / z) + intr.cy,
            ])
            err = np.linalg.norm(lm_proj - obs.landmarks_px, axis=1)
            candidate_inliers = visible_masks[idx] & (err <= outlier_threshold_px)
            if np.sum(candidate_inliers) < 6:
                raise CalibrationError("Too few landmarks within the outlier threshold")
            inlier_masks[idx] = candidate_inliers

    visible_masks = [u & v for u, v in zip(usable_masks, _visible_masks(params, base_rots), strict=True)]
    if any(np.count_nonzero(m) < 6 for m in visible_masks):
        raise CalibrationError("Each view needs at least six usable landmarks on surfaces facing its camera")
    inlier_masks = [m.copy() for m in visible_masks]

    # Phase 1: IRLS Huber-robust fit on all visible landmarks so gross outliers cannot hijack alignment.
    phase1_iters = max(1, (max_iters * 2) // 3)
    params, base_rots, it1, _ = _run_lm(params, base_rots, inlier_masks, phase1_iters)
    _update_inlier_masks(params, base_rots)

    # Phase 2: Polish on inliers and re-verify inlier set cleanly.
    phase2_iters = max_iters - it1
    params, base_rots, it2, termination = _run_lm(params, base_rots, inlier_masks, phase2_iters)
    _update_inlier_masks(params, base_rots)
    if any(2 * np.count_nonzero(mask) <= np.count_nonzero(vis)
           for mask, vis in zip(inlier_masks, visible_masks, strict=True)):
        raise CalibrationError("A majority of visible usable landmarks must be inliers in every view")
    iters_done = it1 + it2

    if optimize_intrinsics and abs(float(params[0])) > FOCAL_LOG_BOUND - 0.02:
        raise CalibrationError("Focal length reached its search bound; supply an initial focal within about 2.5x of the truth")
    intr, sh, rot_list, tvec_list, exps = unpack(params, base_rots)
    canon_exts = [CameraExtrinsics(matrix_to_rodrigues(project_to_so3(rot)), tvec) for rot, tvec in zip(rot_list, tvec_list, strict=True)]
    view_metrics = [
        evaluate_reprojection(asset, intr, ext, sh, exp, obs, outlier_mask=~mask)
        for ext, exp, obs, mask in zip(canon_exts, exps, observations, inlier_masks, strict=True)
    ]
    rejected_outliers = int(sum(int(np.sum(vis & ~mask)) for vis, mask in zip(visible_masks, inlier_masks, strict=True)))
    hidden = int(sum(int(np.sum(u & ~vis)) for u, vis in zip(usable_masks, visible_masks, strict=True)))

    # Laplace approximation: cov = sigma^2 (J^T J)^-1 at the optimum, with IRLS weights held fixed. The
    # regularizers act as a Gaussian prior of variance sigma^2 / reg, so unobserved directions stay uncertain.
    sigma = param_cov = shape_cov = vertex_std = None
    lm_w, sil_w = _compute_huber_weights(params, base_rots, inlier_masks)
    r_final = residual_vector(params, base_rots, lm_w, sil_w)
    prior_ss = expr_reg * sum(float(e @ e) for e in exps) + (0.0 if freeze_shape else shape_reg * float(sh @ sh))
    if optimize_intrinsics:
        prior_ss += 0.25 * float(params[0]) ** 2
    rows = 2 * sum(int(np.count_nonzero(m)) for m in inlier_masks)
    rows += sum(2 * len(contour_indices) for w in sil_w if w is not None)
    dof = rows - params.size
    try:
        if dof < 1:
            raise CalibrationError("Too few inlier observations to estimate uncertainty")
        sigma = math.sqrt(max(float(r_final @ r_final) - prior_ss, 0.0) / dof)
        jac = _jacobian(params, base_rots, lm_w, sil_w, r_final)
        try:
            param_cov = ensure_finite(sigma ** 2 * np.linalg.inv(jac.T @ jac), "parameter covariance")
        except np.linalg.LinAlgError as exc:
            raise CalibrationError("Uncertainty is undefined: the normal equations are singular") from exc
        param_cov = 0.5 * (param_cov + param_cov.T)
    except CalibrationError:
        if not freeze_shape:
            raise  # a shared identity without uncertainty must not be returned
        sigma = param_cov = None  # a frozen-shape pose refit can still be used without it
    if not freeze_shape:
        shape_cov = param_cov[f_offset:f_offset + s_dim, f_offset:f_offset + s_dim]
        vertex_var = np.einsum("nik,kl,nil->n", asset.shapedirs, shape_cov, asset.shapedirs)
        vertex_std = np.sqrt(np.maximum(vertex_var, 0.0))
    mean_nme = float(np.mean([m["nme_iod"] for m in view_metrics]))
    mean_px = float(np.mean([m["mean_px_error"] for m in view_metrics]))
    median_px = float(np.median([m["median_px_error"] for m in view_metrics]))
    max_px = float(np.max([m["max_px_error"] for m in view_metrics]))
    atlas, obs_counts = compute_confidence_atlas(
        asset, intr, canon_exts, sh, exps, [m["nme_iod"] for m in view_metrics]
    )
    return BundleAdjustmentResult(
        intrinsics=intr,
        extrinsics=canon_exts,
        shape=sh,
        expressions=exps,
        nme_iod=mean_nme,
        mean_px_error=mean_px,
        median_px_error=median_px,
        max_px_error=max_px,
        rejected_outliers=rejected_outliers,
        confidence_atlas=atlas,
        observed_vertex_counts=obs_counts,
        iterations=iters_done,
        termination=termination,
        hidden_landmarks=hidden,
        landmark_inlier_views=np.sum(inlier_masks, axis=0).astype(np.int32),
        residual_sigma_px=sigma,
        parameter_covariance=param_cov,
        shape_covariance=shape_cov,
        vertex_std_m=vertex_std,
    )


def region_uncertainty(
    asset: ParametricHeadAsset,
    vertex_std_m: np.ndarray,
    landmark_inlier_views: np.ndarray,
    radius_m: float = 0.03,
) -> dict[str, dict[str, float]]:
    """Summarize vertex std (mm) by the region of the nearest fitted landmark on the template.

    Vertices farther than radius_m from every fitted landmark are 'unconstrained': only the prior holds them.
    """
    std = ensure_finite(vertex_std_m, "vertex_std_m").reshape(-1)
    counts = np.asarray(landmark_inlier_views).reshape(-1)
    n_lm = len(asset.landmark_indices)
    if std.shape[0] != asset.v_template.shape[0] or counts.shape[0] != n_lm:
        raise CalibrationError("vertex_std_m and landmark_inlier_views must match the asset")
    names = np.array(["landmarks"] * n_lm, dtype=object)
    if n_lm == 105:
        for name, start, stop in IBUG_REGIONS:
            names[start:stop] = name
    fitted = np.flatnonzero(counts > 0)
    if fitted.size == 0:
        raise CalibrationError("No landmark was fitted in any view")
    dist = np.linalg.norm(asset.v_template[:, None, :] - asset.v_template[asset.landmark_indices[fitted]][None], axis=2)
    nearest = np.argmin(dist, axis=1)
    labels = np.where(dist[np.arange(len(std)), nearest] <= radius_m, names[fitted][nearest], "unconstrained")
    return {
        str(name): {
            "vertices": int(np.count_nonzero(labels == name)),
            "mean_std_mm": round(1000.0 * float(np.mean(std[labels == name])), 3),
            "p95_std_mm": round(1000.0 * float(np.percentile(std[labels == name], 95)), 3),
        }
        for name in sorted(set(labels.tolist()))
    }
