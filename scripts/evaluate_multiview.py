"""Local-only Stage 10-11 evaluation. Requires explicit consent, signed pins and local assets."""
import argparse
import hashlib
import json
import math
import re
import subprocess
import sys
import tempfile
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "workers/python"))
import numpy as np
import calibration as cal
import models
from model_security import VerificationError, bounded_read, regular_stat, unique_json
from capture import pose


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def sample_frames(path):
    """Decode at most 24 seconds into twelve bounded RGB frames, without network protocols."""
    common = ["-protocol_whitelist", "file,pipe", "-format_whitelist", "mov,matroska,webm"]
    probe = subprocess.run(
        ["ffprobe", "-v", "error", *common, "-select_streams", "v:0",
         "-show_entries", "stream=width,height", "-of", "json", str(path)],
        capture_output=True, check=True, timeout=20)
    stream = json.loads(probe.stdout)["streams"][0]
    w, h = stream["width"], stream["height"]
    if not (0 < w <= 7680 and 0 < h <= 4320 and w * h <= 24_000_000):
        raise ValueError("unsupported video dimensions")
    scale = min(1.0, 640 / w, 960 / h)
    w, h = max(2, int(w * scale) // 2 * 2), max(2, int(h * scale) // 2 * 2)
    result = subprocess.run(
        ["ffmpeg", "-nostdin", "-v", "error", *common, "-max_pixels", "24000000",
         "-t", "24", "-i", str(path), "-map", "0:v:0", "-an", "-vf", f"fps=1/2,scale={w}:{h}",
         "-frames:v", "12", "-pix_fmt", "rgb24", "-f", "rawvideo", "pipe:1"],
        capture_output=True, check=True, timeout=60)
    frame_size = w * h * 3
    if len(result.stdout) % frame_size or len(result.stdout) > 12 * frame_size:
        raise ValueError("invalid decoded frame size")
    return np.frombuffer(result.stdout, dtype=np.uint8).reshape(-1, h, w, 3)


def image_hash(rgb):
    # A small difference hash rejects near-identical samples across the split.
    from PIL import Image
    gray = np.asarray(Image.fromarray(rgb).convert("L").resize((9, 8)), dtype=np.int16)
    return (gray[:, 1:] > gray[:, :-1]).ravel()


def collect(frames, task_bytes):
    import mediapipe as mp
    options = mp.tasks.vision.FaceLandmarkerOptions(
        base_options=mp.tasks.BaseOptions(model_asset_buffer=task_bytes, cpu_num_threads=2),
        num_faces=2, output_facial_transformation_matrixes=True)
    selected = []
    with mp.tasks.vision.FaceLandmarker.create_from_options(options) as detector:
        for i, frame in enumerate(frames):
            result = detector.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=frame))
            if len(result.face_landmarks) != 1 or len(result.facial_transformation_matrixes) != 1:
                continue
            digest = image_hash(frame)
            if any(np.count_nonzero(digest != old[3]) <= 3 for old in selected):
                continue
            matrix = result.facial_transformation_matrixes[0]
            yaw, pitch = pose(matrix, np)
            if yaw is None or pitch is None:
                continue
            h, w = frame.shape[:2]
            try:
                obs = cal.chehra_observation_from_mediapipe(
                    np.array([[p.x, p.y] for p in result.face_landmarks[0]]), w, h)
            except cal.CalibrationError:
                continue
            selected.append((i, yaw, pitch, digest, obs))
    return selected


COMPONENTS = ((10, 6), (50, 10))


def initial_camera(asset, sample, intr, use=None):
    """Weak-perspective pose from the `use` landmarks only (default: every usable one); the fit refines it."""
    obs = sample[4]
    if use is None:
        use = np.flatnonzero(obs.landmark_weights > 0)
    world = asset.v_template[asset.landmark_indices[use]]
    px = obs.landmarks_px[use]
    centred = world - world.mean(axis=0)
    affine = np.linalg.lstsq(centred, (px - px.mean(axis=0)) / [intr.fx, intr.fy], rcond=None)[0].T
    u, s, vt = np.linalg.svd(affine, full_matrices=False)  # affine rows = first two rotation rows / depth
    rows = u @ vt
    rot = np.vstack([rows, np.cross(rows[0], rows[1])])
    z = max(1.0 / float(s.mean()), 0.15)
    centre = px.mean(axis=0)
    t = np.array([(centre[0] - intr.cx) * z / intr.fx,
                  (centre[1] - intr.cy) * z / intr.fy, z]) - rot @ world.mean(axis=0)
    return cal.CameraExtrinsics(cal.matrix_to_rodrigues(rot), t)


FITTING_OPERATION = "local_fitting_evaluation"
MAX_VIDEO_BYTES = 4 * 1024**3


def read_consent(config, required_operation):
    """Validate one private config snapshot before opening media. This record cannot authenticate the subject."""
    cfg = unique_json(bounded_read(config, 16384))
    if (not isinstance(cfg, dict) or cfg.get("consent") is not True or cfg.get("scope") != FITTING_OPERATION
            or cfg.get("same_subject_confirmed") is not True):
        raise ValueError("explicit local fitting consent and same-subject confirmation required")
    auth = cfg.get("subject_authorization")
    if not isinstance(auth, dict) or auth.get("authorized_by") != "subject":
        raise ValueError("a recorded subject authorization is required")
    if auth.get("revoked", False) is not False:
        raise ValueError("the recorded subject authorization is revoked")
    for key in ("subject_reference", "purpose"):
        if not isinstance(auth.get(key), str) or not auth[key].strip():
            raise ValueError(f"subject authorization needs a non-empty {key}")
    recorded_date = auth.get("date")
    if not isinstance(recorded_date, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", recorded_date):
        raise ValueError("subject authorization needs a YYYY-MM-DD date")
    date.fromisoformat(recorded_date)
    ops = auth.get("permitted_operations")
    if not isinstance(ops, list) or required_operation not in ops:
        raise ValueError(f"subject authorization does not permit {required_operation}")
    video_hash = cfg.get("video_sha256")
    if (not isinstance(video_hash, str) or not re.fullmatch(r"[0-9a-f]{64}", video_hash)
            or auth.get("video_sha256") != video_hash):
        raise ValueError("subject authorization is not bound to this video")
    if not isinstance(cfg.get("video"), str) or not cfg["video"].strip():
        raise ValueError("the consent record needs a video path")
    return cfg


def snapshot_video(video, snapshot, expected_hash):
    info = regular_stat(video)
    if info is None or not 0 < info.st_size <= MAX_VIDEO_BYTES:
        raise ValueError("video missing, empty or oversized")
    digest = hashlib.sha256()
    size = 0
    with video.open("rb") as source, snapshot.open("xb") as target:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            size += len(chunk)
            if size > MAX_VIDEO_BYTES:
                raise ValueError("video oversized")
            digest.update(chunk)
            target.write(chunk)
    if not size or digest.hexdigest() != expected_hash:
        raise ValueError("video hash mismatch")


def prepare(config, head, task, signature, signers, *, required_operation=FITTING_OPERATION):
    """Read consent and model pins, then sample the same video bytes whose hash was verified."""
    cfg = read_consent(config, required_operation)
    with tempfile.TemporaryDirectory(prefix="chehra-video-") as directory:
        snapshot = Path(directory) / "input.video"
        snapshot_video(Path(cfg["video"]), snapshot, cfg["video_sha256"])
        registry = models.load(signature=signature, allowed_signers=signers, require_signature=True)
        pin = models.pick(registry, ["mediapipe-face-landmarker"])[0]
        task_bytes = bounded_read(task, pin["size"])
        if len(task_bytes) != pin["size"] or hashlib.sha256(task_bytes).hexdigest() != pin["sha256"]:
            raise ValueError("face landmarker does not match signed pin")
        full = cal.load_approved_flame_asset(asset_path=head, signature=signature, allowed_signers=signers)
        frames = sample_frames(snapshot)
    samples = collect(frames, task_bytes)
    if len(samples) < 5:
        raise ValueError(f"need five distinct single-face samples, got {len(samples)}")
    train, held = split_views(samples)
    h, w = frames.shape[1:3]
    focal = 1.2 * max(w, h)  # shortcut: fixed heuristic focal, replace with a calibrated camera when one exists
    intr = cal.CameraIntrinsics(focal, focal, w / 2, h / 2, w, h)
    return cfg, pin, full, frames, samples, train, held, intr


def run(config, head, task, signature, signers):
    cfg, pin, full, frames, samples, train, held, intr = prepare(config, head, task, signature, signers)
    runs = []
    for n_shape, n_expr in COMPONENTS:  # every configuration is reported; none is chosen on the held-out views
        asset = full.with_components(n_shape, n_expr)
        fit = cal.fit_multiview(asset, [s[4] for s in train], intr,
                                [initial_camera(asset, s, intr) for s in train],
                                optimize_intrinsics=False, max_iters=35)
        results = [dict({"sample_index": s[0], "yaw_deg": s[1], "pitch_deg": s[2]},
                        **compare_to_template(asset, intr, s, fit.shape, fit)) for s in held]
        runs.append({"components": {"shape": n_shape, "expression": n_expr},
                     "shape_coefficient_norm": float(np.linalg.norm(fit.shape)),
                     "train_inlier_residual_nme_2d_iod": fit.nme_iod, "train_rejected": fit.rejected_outliers,
                     "train_termination": fit.termination, "train_hidden_landmarks": fit.hidden_landmarks,
                     "train_residual_sigma_px": fit.residual_sigma_px,
                     "shape_std_mean": float(np.sqrt(np.diag(fit.shape_covariance)).mean()),
                     "region_uncertainty": cal.region_uncertainty(asset, fit.vertex_std_m, fit.landmark_inlier_views),
                     "held_out": results,
                     "mean_held_out_nme": float(np.mean([r["held_out_nme"] for r in results])),
                     "mean_template_baseline_nme": float(np.mean([r["template_baseline_nme"] for r in results]))})
    return {"decoded_frames": len(frames), "distinct_single_face_samples": len(samples),
            "train": [{"sample_index": s[0], "yaw_deg": s[1]} for s in train],
            "buffer_views_excluded": len(samples) - len(train) - len(held),
            "train_yaw_span_deg": round(max(s[1] for s in train) - min(s[1] for s in train), 1),
            "runs": runs,
            "protocol": ("Hold out the two most turned views and drop training views within 5 degrees of them. "
                         "Every camera starts from a weak-perspective pose solved from the landmarks it is fitted "
                         "on. For each held-out view, fit pose and expression on half of its landmarks with the "
                         "shape frozen and score the other half, then swap halves, so no scored landmark reaches "
                         "the fit or its initialization. Fitted and template errors share one normalizer per view: "
                         "the template head's eye-corner distance projected at the head origin's depth from the "
                         "template fit, so it does not shrink with yaw and does not depend on the shape scored."),
            "intrinsics": "fixed heuristic",
            "head_sha256": sha256(head), "video_sha256": cfg["video_sha256"],
            "task_sha256": pin["sha256"],
            "consent": {"authorized_by": "subject", "date": cfg["subject_authorization"]["date"],
                        "operation": FITTING_OPERATION}}


def split_views(samples, held_count=2, min_train_span_deg=15.0, min_gap_deg=5.0):
    """Hold out the most turned views; train on views at least min_gap_deg less turned, spanning a yaw range."""
    ordered = sorted(samples, key=lambda s: (abs(s[1]), s[0]))
    held = ordered[-held_count:]
    limit = abs(held[0][1]) - min_gap_deg
    train = [s for s in ordered[:-held_count] if abs(s[1]) <= limit]
    if len(train) < 3:
        raise ValueError("need at least three training views")
    if max(s[1] for s in train) - min(s[1] for s in train) < min_train_span_deg:
        raise ValueError(f"training views span under {min_train_span_deg:g} degrees of yaw")
    return train, held


def pose_invariant_iod_px(asset, intr, ext, shape, expr):
    """Eye-corner distance of the fitted head, projected as if frontal at the head origin's depth (pixels)."""
    verts = cal.deform_vertices(asset, shape, expr)
    a, b = asset.landmark_indices[list(asset.iod_pair)]
    depth = float(ext.tvec[2])  # camera depth of the head origin; unlike the eyes' depth it does not change with yaw
    if depth <= 0:
        raise ValueError("head origin is behind the camera")
    return intr.fx * float(np.linalg.norm(verts[a] - verts[b])) / depth


def compare_to_template(asset, intr, sample, shape, fit=None):
    """Score a fitted shape and the zero-shape template on the same held-out landmarks with one normalizer.

    With the training fit, also check its uncertainty: observed squared error against predicted variance."""
    fitted = held_out_error(asset, intr, sample, shape)
    baseline = held_out_error(asset, intr, sample, np.zeros_like(shape))
    norm = baseline["scale_px"]  # shared, so NME ranks shapes exactly as pixel error does
    return {"held_out_nme": fitted["mean_px"] / norm, "held_out_mean_px": fitted["mean_px"],
            "template_baseline_nme": baseline["mean_px"] / norm, "template_baseline_mean_px": baseline["mean_px"],
            "normalizer_px": norm, "scored_landmarks": fitted["scored"],
            "terminations": fitted["terminations"], "template_terminations": baseline["terminations"],
            **({} if fit is None else {"uncertainty_calibration": calibration(asset, intr, shape, fit, fitted["folds"])})}


def predicted_error_var_px2(asset, intr, fit, shape, lm_ids, ho_fit):
    """Expected squared 2D error at landmarks scored in a held-out view.

    Sums the training fit's landmark noise on two axes, its shape uncertainty, and the uncertainty of the held-out
    pose and expression refit (rescaled to the training noise), each projected to pixels."""
    ext, expr = ho_fit.extrinsics[0], ho_fit.expressions[0]
    vid = asset.landmark_indices[lm_ids]

    def project(dw=np.zeros(3), dt=np.zeros(3), de=None, sh=shape):
        rot = cal.rodrigues_to_matrix(dw) @ ext.rotation_matrix()  # the fit's rotation tangent convention
        pts = cal.deform_vertices(asset, sh, expr if de is None else expr + de)[vid] @ rot.T + ext.tvec + dt
        return np.column_stack([intr.fx * pts[:, 0] / pts[:, 2], intr.fy * pts[:, 1] / pts[:, 2]])

    def jacobian(params, perturb, step=1e-6):
        base = project()
        cols = []
        for j in range(params):
            d = np.zeros(params)
            d[j] = step
            cols.append((perturb(d) - base) / step)
        return np.stack(cols, axis=2)  # (n, 2, params)

    k_expr = asset.exprdirs.shape[2]
    a_shape = jacobian(len(shape), lambda d: project(sh=shape + d))
    a_view = jacobian(6 + k_expr, lambda d: project(d[:3], d[3:6], d[6:]))
    view_cov = ho_fit.parameter_covariance * (fit.residual_sigma_px / ho_fit.residual_sigma_px) ** 2
    return (2.0 * fit.residual_sigma_px ** 2 + np.einsum("nik,kl,nil->n", a_shape, fit.shape_covariance, a_shape)
            + np.einsum("nik,kl,nil->n", a_view, view_cov, a_view))


def calibration(asset, intr, shape, fit, folds):
    """Ratio near 1 and 95% coverage near 0.95 mean calibrated; a larger ratio means the fit is overconfident."""
    err2, pred = [], []
    for fold, ho_fit, err in folds:
        if ho_fit.parameter_covariance is None:
            raise ValueError("held-out refit has too few landmarks to estimate its uncertainty")
        err2.append(err**2)
        pred.append(predicted_error_var_px2(asset, intr, fit, shape, fold, ho_fit))
    err2, pred = np.concatenate(err2), np.concatenate(pred)
    # Isotropic 2D Gaussian with total variance v: P(|e| <= r) = 1 - exp(-r^2 / v), so r95^2 = v ln 20.
    return {"error_to_predicted_ratio": float(err2.mean() / pred.mean()),
            "coverage_95": float(np.mean(err2 <= pred * math.log(20.0))),
            "predicted_rms_px": float(math.sqrt(pred.mean()))}


def held_out_error(asset, intr, sample, shape):
    """Two-fold landmark split: fit pose and expression on one half, score the unseen half."""
    obs = sample[4]
    usable = np.flatnonzero(obs.landmark_weights > 0)
    errors, scale, terminations, folds = [], [], [], []
    for fold in (usable[0::2], usable[1::2]):
        keep = np.setdiff1d(usable, fold)
        fit_w = np.zeros_like(obs.landmark_weights)
        fit_w[keep] = 1.0
        result = cal.fit_multiview(asset, [cal.ViewObservation(obs.landmarks_px, fit_w)], intr,
                                   [initial_camera(asset, sample, intr, use=keep)], init_shape=shape,
                                   freeze_shape=True, optimize_intrinsics=False, max_iters=35)
        verts = cal.deform_vertices(asset, shape, result.expressions[0])
        proj, _, valid = cal.project_points(verts[asset.landmark_indices[fold]], intr, result.extrinsics[0])
        if not valid.all():
            raise ValueError("held-out landmarks project behind the camera")
        errors.append(np.linalg.norm(proj - obs.landmarks_px[fold], axis=1))
        folds.append((fold, result, errors[-1]))
        scale.append(pose_invariant_iod_px(asset, intr, result.extrinsics[0], shape, result.expressions[0]))
        terminations.append(result.termination)
    err = np.concatenate(errors)
    return {"mean_px": float(err.mean()), "scale_px": float(np.mean(scale)), "scored": int(err.size),
            "terminations": terminations, "folds": folds}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("config", "head", "task", "signature", "signers"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    try:
        print(json.dumps(run(args.config, args.head, args.task, args.signature, args.signers), indent=2,
                         allow_nan=False))
    except (OSError, ValueError, KeyError, IndexError, VerificationError, subprocess.SubprocessError) as exc:
        print(f"Evaluation refused: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
