"""Local-only Stage 10 evaluation. Requires explicit consent, signed pins and local assets."""
import argparse
import hashlib
import json
import math
import subprocess
import sys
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
                rot = cal.project_to_so3(np.asarray(matrix)[:3, :3])
            except cal.CalibrationError:
                continue
            selected.append((i, yaw, pitch, digest, obs, rot))
    return selected


def initial_camera(asset, sample, intr, use=None):
    """Initial pose from MediaPipe's rotation; depth and centre from the eye corners, or from `use` landmarks."""
    rot = np.diag([1.0, -1.0, -1.0]) @ sample[5]
    obs = sample[4]
    if use is not None:  # held-out scoring: never look at the scored landmarks
        world = asset.v_template[asset.landmark_indices[use]] @ rot.T
        px = obs.landmarks_px[use]
        spread_m = float(np.sqrt(((world[:, :2] - world[:, :2].mean(0)) ** 2).sum(1).mean()))
        spread_px = float(np.sqrt(((px - px.mean(0)) ** 2).sum(1).mean()))
        z = max(intr.fx * spread_m / max(spread_px, 1.0), 0.15)
        centre = px.mean(axis=0)
        t = np.array([(centre[0] - intr.cx) * z / intr.fx,
                      (centre[1] - intr.cy) * z / intr.fy, z]) - world.mean(axis=0)
        return cal.CameraExtrinsics(cal.matrix_to_rodrigues(rot), t)
    a, b = asset.iod_pair
    eye_world = asset.v_template[asset.landmark_indices[[a, b]]]
    eye_cam = eye_world @ rot.T
    eye_px = obs.landmarks_px[[a, b]]
    distance = np.linalg.norm(eye_world[0] - eye_world[1]) * intr.fx / max(
        float(np.linalg.norm(eye_px[0] - eye_px[1])), 1)
    z = max(float(distance), 0.15)
    centre = eye_px.mean(axis=0)
    t = np.array([(centre[0] - intr.cx) * z / intr.fx,
                  (centre[1] - intr.cy) * z / intr.fy, z]) - eye_cam.mean(axis=0)
    return cal.CameraExtrinsics(cal.matrix_to_rodrigues(rot), t)


def run(config, head, task, signature, signers):
    cfg = unique_json(bounded_read(config, 16384))
    if (cfg.get("consent") is not True or cfg.get("scope") != "local_fitting_evaluation"
            or cfg.get("same_subject_confirmed") is not True):
        raise ValueError("explicit local fitting consent and same-subject confirmation required")
    video = Path(cfg["video"])
    info = regular_stat(video)
    if info is None or info.st_size > 4 * 1024**3 or sha256(video) != cfg.get("video_sha256"):
        raise ValueError("video missing, oversized or hash mismatch")
    registry = models.load(signature=signature, allowed_signers=signers, require_signature=True)
    pin = models.pick(registry, ["mediapipe-face-landmarker"])[0]
    task_bytes = bounded_read(task, pin["size"])
    if len(task_bytes) != pin["size"] or hashlib.sha256(task_bytes).hexdigest() != pin["sha256"]:
        raise ValueError("face landmarker does not match signed pin")
    asset = cal.load_approved_flame_asset(
        asset_path=head, signature=signature, allowed_signers=signers).with_components(10, 6)
    frames = sample_frames(video)
    samples = collect(frames, task_bytes)
    if len(samples) < 5:
        raise ValueError(f"need five distinct single-face samples, got {len(samples)}")
    train, held = split_views(samples)
    h, w = frames.shape[1:3]
    focal = 1.2 * max(w, h)  # fixed heuristic, not a calibrated camera
    intr = cal.CameraIntrinsics(focal, focal, w / 2, h / 2, w, h)
    fit = cal.fit_multiview(asset, [s[4] for s in train], intr,
                            [initial_camera(asset, s, intr) for s in train],
                            optimize_intrinsics=False, max_iters=35)
    results = [dict({"sample_index": s[0], "yaw_deg": s[1], "pitch_deg": s[2]},
                    **compare_to_template(asset, intr, s, fit.shape)) for s in held]
    return {"decoded_frames": len(frames), "distinct_single_face_samples": len(samples),
            "train": [{"sample_index": s[0], "yaw_deg": s[1]} for s in train],
            "buffer_views_excluded": len(samples) - len(train) - len(held),
            "train_yaw_span_deg": round(max(s[1] for s in train) - min(s[1] for s in train), 1),
            "train_inlier_residual_nme_2d_iod": fit.nme_iod, "train_rejected": fit.rejected_outliers,
            "train_termination": fit.termination, "held_out": results,
            "mean_held_out_nme": float(np.mean([r["held_out_nme"] for r in results])),
            "mean_template_baseline_nme": float(np.mean([r["template_baseline_nme"] for r in results])),
            "protocol": ("Hold out the two most turned views and drop training views within 5 degrees of them. "
                         "For each held-out view, fit pose and expression on half of its landmarks with the shape "
                         "frozen and score the other half, then swap halves; initialization uses only the fitted "
                         "half. Fitted and template errors share one normalizer per view: the template head's "
                         "eye-corner distance projected at the head origin's depth from the template fit, so it "
                         "does not shrink with yaw and does not depend on the shape being scored."),
            "components": {"shape": 10, "expression": 6}, "intrinsics": "fixed heuristic",
            "head_sha256": sha256(head), "video_sha256": cfg["video_sha256"],
            "task_sha256": pin["sha256"], "consent": "owner-confirmed local fitting and evaluation"}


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


def compare_to_template(asset, intr, sample, shape):
    """Score a fitted shape and the zero-shape template on the same held-out landmarks with one normalizer."""
    fitted = held_out_error(asset, intr, sample, shape)
    baseline = held_out_error(asset, intr, sample, np.zeros_like(shape))
    norm = baseline["scale_px"]  # shared, so NME ranks shapes exactly as pixel error does
    return {"held_out_nme": fitted["mean_px"] / norm, "held_out_mean_px": fitted["mean_px"],
            "template_baseline_nme": baseline["mean_px"] / norm, "template_baseline_mean_px": baseline["mean_px"],
            "normalizer_px": norm, "scored_landmarks": fitted["scored"],
            "terminations": fitted["terminations"], "template_terminations": baseline["terminations"]}


def held_out_error(asset, intr, sample, shape):
    """Two-fold landmark split: fit pose and expression on one half, score the unseen half."""
    obs = sample[4]
    usable = np.flatnonzero(obs.landmark_weights > 0)
    errors, scale, terminations = [], [], []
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
        scale.append(pose_invariant_iod_px(asset, intr, result.extrinsics[0], shape, result.expressions[0]))
        terminations.append(result.termination)
    err = np.concatenate(errors)
    return {"mean_px": float(err.mean()), "scale_px": float(np.mean(scale)), "scored": int(err.size),
            "terminations": terminations}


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
