"""Consent-bound, local reference ingestion and human review."""

import base64
import contextlib
import hashlib
import io
import json
import math
import os
import subprocess
import sys
import zipfile
from pathlib import Path

import capture
import project as p

ROOT = Path(__file__).resolve().parents[2]
MAX_SOURCES = 40
MAX_IMAGE_PIXELS = 24_000_000
NEAR_DUPLICATE_BITS = 3  # shortcut: uncalibrated on real captures, tune with authorized fixtures
VIDEO_EDGE = 256
VIDEO_FRAMES = 12
ANGLES = ("Left profile", "Left three-quarter", "Front", "Right three-quarter", "Right profile")  # display order, left to right


angle = capture.yaw_bin


def _save(project, data):
    with p.txn(project.con):
        project.con.execute("INSERT OR REPLACE INTO reference_set VALUES(1, ?)", (json.dumps(data),))
        p.bump(project.con)


def _load(project):
    row = project.con.execute("SELECT data FROM reference_set WHERE id=1").fetchone()
    return json.loads(row[0]) if row else None


def summary(project):
    data = _load(project)
    bins = dict.fromkeys(ANGLES, 0)
    if data and data["consent"]["project_id"] != project.status()["project_id"]:
        raise p.ProjectError("consent_required", "Reference consent belongs to another project.")
    samples = []
    if data:
        for item in data["items"]:
            if item["state"] == "accepted":
                for frame, face in item.get("selections", {}).items():
                    seen = item["frames"][int(frame)]["faces"][face]
                    samples.append((seen["yaw"], seen.get("pitch")))
                    label = angle(seen["yaw"])
                    if label:
                        bins[label] += 1
    # Detailed candidate arrays are fetched one image or video frame at a time.
    rows = [{**{k: item[k] for k in ("id", "name", "state", "reason")}, "advice": capture.advice(item["reason"]),
             "video": item.get("video", False), "hand_occlusion_checked": item.get("hand_occlusion_checked")}
            for item in data["items"]] if data else []
    return {"consent": data["consent"] if data else None, "items": rows, "coverage": bins,
            "plan": capture.plan(samples), "duplicates": _duplicates(data),
            "removable_imports": len(data.get("added_media", ())) if data else 0}


def _duplicates(data):
    """Repeated originals and repeated video frames the reviewer will not see as new coverage."""
    if not data:
        return 0
    return sum(item["reason"] == "Duplicate original" for item in data["items"]) + sum(
        frame.get("reason") == "Duplicate sampled frame" for item in data["items"] for frame in item.get("frames", ()))


def ingest(project, source, subject, scope, confirmed):
    if confirmed is not True or scope != "local_reference_analysis":
        raise p.ProjectError("consent_required", "Confirm authorization for local reference analysis.")
    subject = p.safe_name(subject)
    source = p.absolute_path(source)
    for component in [source, *source.parents]:
        if p.is_link(component):
            raise p.ProjectError("unsafe_path", "Choose an original path without links.")
    if source.is_dir():
        paths = []
        for entry in source.iterdir():
            if entry.suffix.lower() not in p.MEDIA_EXTENSIONS:
                continue
            paths.append(entry)
            if len(paths) > MAX_SOURCES:
                raise p.ProjectError("too_many_references", f"Use at most {MAX_SOURCES} files per capture set.")
        paths.sort(key=lambda item: item.name.casefold())
    else:
        paths = [source]
    if not paths:
        raise p.ProjectError("empty_capture", "No supported reference images or clips were found.")
    if _load(project) is not None:
        raise p.ProjectError("capture_exists", "This project already has a reference set.")
    data = {"consent": {"subject": subject, "scope": scope, "date": p.now(),
                        "project_id": project.status()["project_id"], "original_hashes": []}, "items": [], "added_media": []}
    _save(project, data)
    seen = set()
    for path in paths:
        try:
            result = project.import_media(str(path), generate_thumbnail=False)
        except p.ProjectError as exc:
            data["items"].append({"id": len(data["items"]), "name": path.name[:64], "state": "rejected",
                                  "reason": exc.message[:120]})
            continue
        sha = result["sha256"]
        if not result["duplicate"]:
            data["added_media"].append(sha)
        duplicate = sha in seen
        seen.add(sha)
        data["items"].append({"id": len(data["items"]), "name": path.name[:64], "sha": sha,
                              "video": p.MEDIA_EXTENSIONS[path.suffix.lower()] == "video",
                              "state": "rejected" if duplicate else "ready",
                              "reason": "Duplicate original" if duplicate else None})
        if not duplicate:
            data["consent"]["original_hashes"].append(sha)
        _save(project, data)
    _save(project, data)
    return {"reference": summary(project), "project": project.status()}


def clear(project, confirmed, remove_imports=False):
    if confirmed is not True or type(remove_imports) is not bool:
        raise p.ProjectError("confirmation_required", "Confirm removal of the reference set.")
    data = _load(project)
    if data is None:
        raise p.ProjectError("invalid_reference", "This project has no reference set.")
    if data["consent"]["project_id"] != project.status()["project_id"]:
        raise p.ProjectError("consent_required", "Reference consent belongs to another project.")
    # Only unlink rows created by this capture set. Existing project media must survive.
    added = set(data.get("added_media", ())) & set(data["consent"]["original_hashes"])
    with p.txn(project.con):
        project.con.execute("DELETE FROM reference_set")
        if remove_imports:
            project.con.executemany("DELETE FROM media WHERE sha256=?", [(sha,) for sha in added])
        p.bump(project.con)
    return {"reference": summary(project), "project": project.status()}


def _item(project, item_id):
    data = _load(project)
    if data is None or type(item_id) is not int or not 0 <= item_id < len(data["items"]):
        raise p.ProjectError("invalid_reference", "Select a reference from this project.")
    consent = data["consent"]
    item = data["items"][item_id]
    if (consent["scope"] != "local_reference_analysis"
            or consent["project_id"] != project.status()["project_id"]
            or item.get("sha") not in consent["original_hashes"]):
        raise p.ProjectError("consent_required", "No consent record matches this project and original.")
    return data, item


def _frames(path, video, Image, ImageOps):
    if not video:
        with Image.open(path, formats=["PNG", "JPEG", "WEBP"]) as image:
            if image.width * image.height > MAX_IMAGE_PIXELS or getattr(image, "n_frames", 1) != 1:
                raise p.ProjectError("image_limits", "Use a still image of at most 24 megapixels.")
            normalized = ImageOps.exif_transpose(image).convert("RGB")
        normalized.thumbnail((768, 768))
        yield normalized
        return
    try:
        command = ["ffmpeg", "-nostdin", "-v", "error", "-protocol_whitelist", "file,pipe",
                   "-format_whitelist", "mov,matroska,webm", "-max_pixels", str(MAX_IMAGE_PIXELS),
                   "-t", "24", "-i", str(path), "-map", "0:v:0", "-an",
                   "-vf", f"fps=1/2,scale={VIDEO_EDGE}:{VIDEO_EDGE}:force_original_aspect_ratio=decrease,"
                          f"pad={VIDEO_EDGE}:{VIDEO_EDGE}:(ow-iw)/2:(oh-ih)/2",
                   "-frames:v", str(VIDEO_FRAMES), "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1"]
        output = subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, timeout=30, check=True).stdout
    except (OSError, subprocess.SubprocessError) as exc:
        raise p.ProjectError("video_decode", "The local FFmpeg video sample could not be decoded.") from exc
    size = VIDEO_EDGE * VIDEO_EDGE * 3
    if not output or len(output) % size or len(output) > size * VIDEO_FRAMES:
        raise p.ProjectError("video_decode", "The clip yielded no complete sample frames.")
    for offset in range(0, len(output), size):
        yield Image.frombytes("RGB", (VIDEO_EDGE, VIDEO_EDGE), output[offset:offset + size])


def _verified_bundle(artifact_id, *, optional=False):
    # Use the existing installer verifier and a separate operator-provisioned trust anchor.
    scripts = str(ROOT / "scripts")
    if scripts not in sys.path:
        sys.path.insert(0, scripts)
    import models
    try:
        dest = Path(os.environ.get("CHEHRA_MODEL_DIR") or models.DEFAULT_DEST)
        registry = models.load(signature=Path(os.environ["CHEHRA_MODEL_SIGNATURE"]),
                               allowed_signers=Path(os.environ["CHEHRA_MODEL_ALLOWED_SIGNERS"]),
                               require_signature=True)
        entry = models.pick(registry, [artifact_id])[0]
        path = dest / entry["filename"]
        if optional and not path.exists() and not path.is_symlink():
            return None
        if entry["size"] > 16 * 1024 * 1024 or models.regular_stat(path) is None:
            raise ValueError("Missing or oversized model")
        with path.open("rb") as f:
            blob = f.read(entry["size"] + 1)
        if len(blob) != entry["size"] or hashlib.sha256(blob).hexdigest() != entry["sha256"]:
            raise ValueError("Model bytes do not match the signed registry")
        return blob
    except (ValueError, OSError, KeyError, models.RegistryError, models.VerificationError) as exc:
        raise p.ProjectError("model_unverified", "Install the approved Face Landmarker with the signed registry and configured trust file.") from exc


def _model_bytes():
    return _verified_bundle("mediapipe-face-landmarker", optional=False)


def _hand_model_bytes():
    if "CHEHRA_MODEL_SIGNATURE" not in os.environ or "CHEHRA_MODEL_ALLOWED_SIGNERS" not in os.environ:
        return None
    return _verified_bundle("mediapipe-hand-landmarker", optional=True)


def _detector_bytes(model):
    # The detector is part of the same verified, hash-pinned task bundle.
    try:
        with zipfile.ZipFile(io.BytesIO(model)) as bundle:
            entries = [entry for entry in bundle.infolist() if entry.filename == "face_detector.tflite"]
            if len(entries) != 1 or not 0 < entries[0].file_size <= 1024 * 1024:
                raise ValueError("Invalid detector entry")
            return bundle.read(entries[0])
    except (ValueError, OSError, zipfile.BadZipFile, RuntimeError) as exc:
        raise p.ProjectError("model_unverified", "The approved task bundle has no valid face detector.") from exc


def _detection_scores(faces, detections, width, height):
    """Associate detector scores with landmark boxes only when their boxes overlap."""
    scores = [None] * len(faces)
    pairs = []
    for j, detection in enumerate(detections):
        box = detection.bounding_box
        x, y = box.origin_x / width, box.origin_y / height
        right, bottom = x + box.width / width, y + box.height / height
        if not detection.categories or not math.isfinite(detection.categories[0].score):
            continue
        for i, face in enumerate(faces):
            if face["box"] is None:
                continue
            l, t, r, b = face["box"]
            intersection = max(0, min(r, right) - max(l, x)) * max(0, min(b, bottom) - max(t, y))
            union = (r - l) * (b - t) + (right - x) * (bottom - y) - intersection
            if union > 0 and intersection / union >= 0.3:
                pairs.append((intersection / union, i, j, detection.categories[0].score))
    used = set()
    for _, i, j, score in sorted(pairs, reverse=True):
        if scores[i] is None and j not in used:
            scores[i] = round(float(score), 3)
            used.add(j)
    return scores


def _dhash(image, np):
    """64-bit difference hash; frames within NEAR_DUPLICATE_BITS of a seen hash count as repeats."""
    gray = np.asarray(image.convert("L").resize((9, 8)), dtype=np.int16)
    return int("".join("1" if bit else "0" for bit in (gray[:, 1:] > gray[:, :-1]).ravel()), 2)


def _face_item(landmarks, matrix, pixels, np, blend=None):
    h, w = pixels.shape[:2]
    xy = [(point.x, point.y) for point in landmarks if math.isfinite(point.x) and math.isfinite(point.y)]
    if not xy:
        return {"box": None, "yaw": None, "pitch": None, "landmark_confidence": None, "warnings": [],
                "reason": "No finite landmarks", "advice": capture.advice("No finite landmarks")}
    xs, ys = [x for x, _ in xy], [y for _, y in xy]
    left, right = sorted([max(0, min(w, int(v * w))) for v in (min(xs), max(xs))])
    top, bottom = sorted([max(0, min(h, int(v * h))) for v in (min(ys), max(ys))])
    crop = pixels[top:bottom, left:right].mean(axis=2)
    yaw, pitch = capture.pose(matrix, np)
    reason, metrics = None, None
    if min(crop.shape) < 32:
        reason = "Face crop too small"
    else:
        metrics = capture.measure(crop, np)
        if min(xs) < -0.001 or max(xs) > 1.001 or min(ys) < -0.001 or max(ys) > 1.001:
            reason = "Face is cut off by the image edge"
        elif max(metrics["dark"], metrics["bright"]) > 0.45:
            reason = "Face is underexposed or overexposed"
        elif metrics["sharpness"] < 18:
            reason = "Face appears blurred"
    values = [point.presence for point in landmarks if getattr(point, "presence", None) is not None
              and math.isfinite(point.presence)]
    reason = reason or ("Pose unavailable" if yaw is None else None)
    return {"box": [left / w, top / h, right / w, bottom / h], "yaw": yaw, "pitch": pitch, "metrics": metrics,
            "landmark_confidence": round(sum(values) / len(values), 3) if values else None,
            "reason": reason, "advice": capture.advice(reason), "warnings": capture.warnings(yaw, pitch, blend)}


def analyze(project, item_id):
    data, item = _item(project, item_id)
    if item["state"] != "ready":
        raise p.ProjectError("already_processed", "This source is no longer awaiting analysis.")
    try:
        import numpy as np
        import mediapipe as mp
        from PIL import Image, ImageOps
    except ImportError as exc:
        raise p.ProjectError("runtime_missing", "The reviewed MediaPipe, NumPy and Pillow runtime must be installed.") from exc
    model = _model_bytes()
    hand_model = _hand_model_bytes()
    has_hand_api = hasattr(mp.tasks.vision, "HandLandmarker") and hasattr(mp.tasks.vision, "HandLandmarkerOptions")
    if hand_model is not None and not has_hand_api:
        hand_model = None
    path = project.verified_asset(item["sha"])
    frames = []
    seen = set()
    options = mp.tasks.vision.FaceLandmarkerOptions(
        base_options=mp.tasks.BaseOptions(model_asset_buffer=model), num_faces=5,
        output_facial_transformation_matrixes=True, output_face_blendshapes=True)
    detector_options = mp.tasks.vision.FaceDetectorOptions(
        base_options=mp.tasks.BaseOptions(model_asset_buffer=_detector_bytes(model)))
    try:
        with contextlib.ExitStack() as stack:
            engine = stack.enter_context(mp.tasks.vision.FaceLandmarker.create_from_options(options))
            detector = stack.enter_context(mp.tasks.vision.FaceDetector.create_from_options(detector_options))
            hand_engine = None
            if hand_model is not None:
                hand_opts = mp.tasks.vision.HandLandmarkerOptions(
                    base_options=mp.tasks.BaseOptions(model_asset_buffer=hand_model), num_hands=2)
                hand_engine = stack.enter_context(
                    mp.tasks.vision.HandLandmarker.create_from_options(hand_opts))
            for image in _frames(path, item["video"], Image, ImageOps):
                key = _dhash(image, np)
                if any((key ^ other).bit_count() <= NEAR_DUPLICATE_BITS for other in seen):
                    frames.append({"faces": [], "reason": "Duplicate sampled frame"})
                    continue
                seen.add(key)
                pixels = np.asarray(image)
                frame = mp.Image(image_format=mp.ImageFormat.SRGB, data=pixels)
                result = engine.detect(frame)
                matrices = result.facial_transformation_matrixes
                blends = result.face_blendshapes
                hands = hand_engine.detect(frame).hand_landmarks if hand_engine is not None else []
                faces = [_face_item(points, matrices[i] if i < len(matrices) else None, pixels, np,
                                    blends[i] if i < len(blends) else None)
                         for i, points in enumerate(result.face_landmarks)]
                for face in faces:
                    if face["reason"] is None and capture.hand_occluded(face["box"], hands):
                        face["reason"] = "Face is partially occluded by a hand"
                        face["advice"] = capture.advice(face["reason"])
                scores = _detection_scores(faces, detector.detect(frame).detections, image.width, image.height)
                for face, score in zip(faces, scores):
                    face["detection_confidence"] = score
                frames.append({"faces": faces, "reason": None if faces else "No face detected"})
    except (OSError, ValueError, RuntimeError, Image.DecompressionBombError) as exc:
        raise p.ProjectError("analysis_failed", "The original could not be decoded or the approved detector could not run.") from exc
    project.verified_asset(item["sha"])
    item.update(frames=frames, hand_occlusion_checked=hand_model is not None,
                state="review" if any(f["faces"] for f in frames) else "rejected",
                reason=None if any(f["faces"] for f in frames) else "No distinct sample contains a face")
    _save(project, data)
    return {"reference": summary(project), "project": project.status()}


def detail(project, item_id, frame=0):
    _, item = _item(project, item_id)
    if type(frame) is not int or not 0 <= frame < len(item.get("frames", [])):
        raise p.ProjectError("invalid_frame", "Choose an analyzed frame.")
    from PIL import Image, ImageOps
    path = project.verified_asset(item["sha"])
    frames = _frames(path, item["video"], Image, ImageOps)
    try:
        for index, image in enumerate(frames):
            if index == frame:
                break
        else:
            raise p.ProjectError("invalid_frame", "The selected frame is unavailable.")
    finally:
        frames.close()
    image.thumbnail((192, 192))
    preview = io.BytesIO()
    image.save(preview, format="JPEG", quality=65)
    return {**item["frames"][frame], "advice": capture.advice(item["frames"][frame]["reason"]),
            "frame_count": len(item["frames"]),
            "preview": "data:image/jpeg;base64," + base64.b64encode(preview.getvalue()).decode("ascii")}


def review(project, item_id, frame=0, face=None, same_subject=False):
    data, item = _item(project, item_id)
    if (item["state"] != "review" and not (item["state"] == "accepted" and item["video"])) or type(same_subject) is not bool:
        raise p.ProjectError("review_required", "Only pending references can be reviewed.")
    if not same_subject:
        item.update(state="rejected", reason="Reviewer rejected this reference")
    else:
        frames = item["frames"]
        if type(frame) is not int or not 0 <= frame < len(frames):
            raise p.ProjectError("invalid_frame", "Select an analyzed frame.")
        faces = frames[frame]["faces"]
        if type(face) is not int or not 0 <= face < len(faces):
            raise p.ProjectError("face_required", "Select the authorized face explicitly.")
        if faces[face]["reason"]:
            raise p.ProjectError("quality_rejected", faces[face]["reason"])
        item.setdefault("selections", {})[str(frame)] = face
        item.update(state="accepted", reason=None)
    _save(project, data)
    return {"reference": summary(project), "project": project.status()}
