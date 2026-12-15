"""Local-only Stage 12 evaluation: fuse a mesh texture from training views, score held-out views, render a 360
preview and confidence overlay, and save and reload the identity. Images stay in the private output folder."""
import argparse
import hashlib
import json
import math
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "workers/python"))
import numpy as np
import calibration as cal
import evaluate_multiview as ev
import texture as tx
import re
from model_security import VerificationError, bounded_read, unique_json

COMPONENTS = (10, 6)  # fixed before any texture result: the 50x10 shape is implausible (Stage 10 and 11 evidence)
MIN_CONFIDENCE = 0.3  # held-out pixels are scored only where training views saw the surface well


REQUIRED_OPERATION = "persistent_texture_identity"


def subject_authorization(config):
    """The subject's own recorded authorization (docs/consent.md step 2), bound to the video hash.

    It is still a file the operator supplies and cannot prove identity; it makes the scope explicit and refuses
    owner-only declarations. Checked before any media is decoded."""
    cfg = unique_json(bounded_read(config, 16384))
    auth = cfg.get("subject_authorization")
    if not isinstance(auth, dict):
        raise ValueError("a recorded subject authorization is required for a persistent texture identity")
    if auth.get("authorized_by") != "subject":
        raise ValueError("the authorization must come from the depicted subject, not only the operator")
    for key in ("subject_reference", "purpose"):
        if not isinstance(auth.get(key), str) or not auth[key].strip():
            raise ValueError(f"subject authorization needs a non-empty {key}")
    if not isinstance(auth.get("date"), str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", auth["date"]):
        raise ValueError("subject authorization needs a YYYY-MM-DD date")
    ops = auth.get("permitted_operations")
    if not isinstance(ops, list) or REQUIRED_OPERATION not in ops:
        raise ValueError(f"subject authorization does not permit {REQUIRED_OPERATION}")
    if not re.fullmatch(r"[0-9a-f]{64}", str(auth.get("video_sha256"))) or auth["video_sha256"] != cfg.get("video_sha256"):
        raise ValueError("subject authorization is not bound to this video")
    return auth


def private_output(out):
    """Images and identities hold a likeness: write them outside the repository or under its ignored .cache."""
    resolved = out.resolve()
    if resolved.is_relative_to(ROOT.resolve()) and not resolved.is_relative_to((ROOT / ".cache").resolve()):
        raise ValueError("output must be outside the repository or under .cache")
    return resolved


def fusion_views(intr, fit, frames, train):
    """Training frames only, so a held-out frame never reaches the texture."""
    return [tx.FusionView(frames[s[0]], intr, ext, expr)
            for s, ext, expr in zip(train, fit.extrinsics, fit.expressions, strict=True)]


def flat_like(texture):
    """Same atlas and confidence, one median color: the baseline a texture must beat."""
    seen = texture.source == tx.SOURCE_GENUINE
    color = np.broadcast_to(np.median(texture.color[seen], axis=0), texture.color.shape).copy()
    return tx.Texture(texture.atlas, color, texture.confidence, texture.source, texture.gains)


def score(render, frame, mask):
    d = tx.linear_to_srgb(render["rgb"]).astype(np.float64)[mask] - frame.astype(np.float64)[mask]
    return {"psnr_db": round(10 * math.log10(255.0**2 / max(float(np.mean(d**2)), 1e-12)), 2),
            "mean_abs_error_8bit": round(float(np.mean(np.abs(d))), 2)}


def held_out_view(asset, intr, shape, texture, sample, frame):
    """Pose and expression from the held-out landmarks (shape frozen), then a photometric comparison."""
    fit = cal.fit_multiview(asset, [sample[4]], intr, [ev.initial_camera(asset, sample, intr)], init_shape=shape,
                            freeze_shape=True, optimize_intrinsics=False, max_iters=35)
    ext, expr = fit.extrinsics[0], fit.expressions[0]
    start = time.perf_counter()
    fused = tx.render(asset, shape, expr, texture, intr, ext)
    seconds = time.perf_counter() - start
    flat = tx.render(asset, shape, expr, flat_like(texture), intr, ext)
    mask = (fused["alpha"] > 0) & (fused["confidence"] >= MIN_CONFIDENCE)
    if mask.sum() < 500:
        raise ValueError("too few confidently textured pixels in a held-out view")
    images = np.concatenate([frame, tx.linear_to_srgb(fused["rgb"]),
                             tx.confidence_overlay(fused["rgb"], fused["alpha"], fused["confidence"])], axis=1)
    return ({"sample_index": sample[0], "yaw_deg": round(sample[1], 1), "scored_pixels": int(mask.sum()),
             "fused": score(fused, frame, mask), "flat_color_baseline": score(flat, frame, mask),
             "render_seconds": round(seconds, 2), "pose_termination": fit.termination}, images, (ext, expr))


def orbit(asset, shape, texture, intr, count=12):
    """Neutral-expression renders around the vertical axis through the head's centre."""
    centre = cal.deform_vertices(asset, shape, np.zeros(asset.exprdirs.shape[2])).mean(axis=0)
    distance = intr.fx * 0.30 / min(intr.width, intr.height)  # about 0.3 m of world fills the short side
    frames, overlays = [], []
    for yaw in np.linspace(-180.0, 180.0, count, endpoint=False):
        rot = np.diag([1.0, -1.0, -1.0]) @ cal.rodrigues_to_matrix(np.array([0.0, math.radians(-yaw), 0.0]))
        ext = cal.CameraExtrinsics(cal.matrix_to_rodrigues(rot), np.array([0.0, 0.0, distance]) - rot @ centre)
        r = tx.render(asset, shape, np.zeros(asset.exprdirs.shape[2]), texture, intr, ext)
        frames.append(tx.linear_to_srgb(r["rgb"] * r["alpha"][..., None]))
        overlays.append(tx.confidence_overlay(r["rgb"], r["alpha"], r["confidence"]))
    sheet = lambda tiles: np.concatenate([np.concatenate(tiles[i:i + 4], axis=1) for i in range(0, count, 4)])
    return sheet(frames), sheet(overlays)


def save_png(path, rgb):
    from PIL import Image
    Image.fromarray(rgb).save(path)
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(config, head, task, signature, signers, out):
    out = private_output(out)
    auth = subject_authorization(config)
    cfg, pin, full, frames, samples, train, held, intr = ev.prepare(config, head, task, signature, signers)
    asset = full.with_components(*COMPONENTS)
    out.mkdir(parents=True, exist_ok=True)
    head_sha = ev.sha256(head)
    start = time.perf_counter()
    fit = cal.fit_multiview(asset, [s[4] for s in train], intr, [ev.initial_camera(asset, s, intr) for s in train],
                            optimize_intrinsics=False, max_iters=35)
    fit_seconds = time.perf_counter() - start
    start = time.perf_counter()
    texture = tx.fuse_texture(asset, fit.shape, fusion_views(intr, fit, frames, train))
    fuse_seconds = time.perf_counter() - start
    used = texture.atlas.texels()[0] >= 0
    results, outputs, poses = [], {}, []
    for n, s in enumerate(held):
        result, images, pose = held_out_view(asset, intr, fit.shape, texture, s, frames[s[0]])
        poses.append(pose)
        outputs[f"held_out_{n}.png"] = save_png(out / f"held_out_{n}.png", images)
        results.append(result)
    preview, overlay = orbit(asset, fit.shape, texture, intr)
    outputs["preview_360.png"] = save_png(out / "preview_360.png", preview)
    outputs["preview_360_confidence.png"] = save_png(out / "preview_360_confidence.png", overlay)

    tx.save_identity(out / "identity", head_sha256=head_sha, shape=fit.shape, texture=texture, provenance={
        "components": list(COMPONENTS), "train_sample_indices": [s[0] for s in train],
        "genuine_views_only": True, "subject_reference": auth["subject_reference"], "authorization_date": auth["date"],
        "video_hash_record": "Retained in private local consent record"})
    shape2, texture2, _ = tx.load_identity(out / "identity", asset, head_sha)
    ext, expr = poses[0]
    a = tx.render(asset, fit.shape, expr, texture, intr, ext)
    b = tx.render(asset, shape2, expr, texture2, intr, ext)
    reload_identical = all(np.array_equal(a[k], b[k]) for k in a)
    return {"components": {"shape": COMPONENTS[0], "expression": COMPONENTS[1]},
            "train_sample_indices": [s[0] for s in train], "held_out_sample_indices": [s[0] for s in held],
            "frame_size": [intr.width, intr.height], "atlas_size": texture.atlas.size,
            "texels": {"genuine": int(np.sum(used & (texture.source == tx.SOURCE_GENUINE))),
                       "synthetic": int(np.sum(used & (texture.source == tx.SOURCE_SYNTHETIC))),
                       "unobserved": int(np.sum(used & (texture.source == tx.SOURCE_UNOBSERVED)))},
            "mean_genuine_confidence": round(float(texture.confidence[texture.source == tx.SOURCE_GENUINE].mean()), 3),
            "exposure_gains": np.round(texture.gains, 3).tolist(),
            "timing_seconds": {"fit": round(fit_seconds, 2), "fuse": round(fuse_seconds, 2)},
            "held_out": results, "min_scored_confidence": MIN_CONFIDENCE,
            "identity": {"reload_render_identical": reload_identical,
                         "data_sha256": json.loads((out / "identity/identity.json").read_text())["data_sha256"]},
            "private_output_sha256": outputs, "gaussian_avatar": "BLOCKED: PyTorch and gsplat not approved or installed",
            "head_sha256": head_sha, "task_sha256": pin["sha256"],
            "consent": {"authorized_by": "subject", "date": auth["date"], "operations": auth["permitted_operations"]}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("config", "head", "task", "signature", "signers", "out"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    try:
        print(json.dumps(run(args.config, args.head, args.task, args.signature, args.signers, args.out),
                         indent=2, allow_nan=False))
    except (OSError, ValueError, KeyError, IndexError, VerificationError, subprocess.SubprocessError) as exc:
        print(f"Evaluation refused: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
