"""Capture quality, pose bins and coverage planning. Pure functions: no detector, no files.

Observed means a reviewer-accepted photo of that real view. Inferred means only that the mirrored side
was observed; it is never counted as coverage and a real capture is still requested.
"""

import math

# Priority order for asking the user to capture views.
ANGLES = ("Front", "Left three-quarter", "Right three-quarter", "Left profile", "Right profile")
MIRROR = {"Left three-quarter": "Right three-quarter", "Right three-quarter": "Left three-quarter",
          "Left profile": "Right profile", "Right profile": "Left profile"}
TILT_VIEW = "Front, moderate tilt"
ENOUGH = 3  # shortcut: uncalibrated, tune with authorized captures
BLEND_LIMIT = 0.5  # shortcut: MediaPipe blendshape score cutoff, uncalibrated across subjects
EXPRESSIONS = {"jawOpen": "mouth open", "mouthSmileLeft": "smiling", "mouthSmileRight": "smiling",
               "eyeBlinkLeft": "eyes closed", "eyeBlinkRight": "eyes closed"}

DEFAULT_ADVICE = "Replace this file with an unmodified, supported image or video (PNG, JPEG, WebP, MP4, MOV or MKV)."
REASONS = {
    "No finite landmarks": "The face could not be located; retake it facing the camera in even light.",
    "Face crop too small": "Move closer or use a higher-resolution image; the face needs at least 32 pixels across.",
    "Face is cut off by the image edge": "Re-frame so the whole face, from forehead to chin and both ears, is inside the picture.",
    "Face is partially occluded by a hand": "Move hands or objects away from the face and retake in even light.",
    "Face is underexposed or overexposed": "Retake in even, diffuse light and avoid backlight or direct flash.",
    "Face appears blurred": "Hold the camera steady and refocus on the face, or use a sharper frame.",
    "Pose unavailable": "The head pose could not be measured; retake with the face clearly visible and unobstructed.",
    "Duplicate original": "This file repeats one already imported; capture a new angle instead.",
    "Duplicate sampled frame": "This video frame repeats an earlier one; turn the head further between frames.",
    "No face detected": "No face was found; make sure it is visible and not covered.",
    "No distinct sample contains a face": "No face was found in this file; retake with the face visible and unobstructed.",
    "Reviewer rejected this reference": "Rejected in review; replace it with a clear photo of the authorized subject.",
}


def advice(reason):
    return None if reason is None else REASONS.get(reason, DEFAULT_ADVICE)


def pose(matrix, np):
    """(yaw, pitch) in degrees from the face transform's forward axis, or (None, None).

    Yaw is positive toward image-right (checked against image geometry in Stage 08). Pitch is positive when the
    forward axis points toward +y of the matrix frame; its on-screen direction is not verified, so bins use magnitude.
    """
    try:
        r = np.asarray(matrix, dtype=float)[:3, :3]
    except (TypeError, ValueError, IndexError):
        return None, None
    if r.shape != (3, 3) or not np.isfinite(r).all():
        return None, None
    f = r[:, 2]
    length = float(np.linalg.norm(f))
    if length == 0:
        return None, None
    return (round(math.degrees(math.atan2(float(f[0]), float(f[2]))), 1),
            round(math.degrees(math.asin(max(-1.0, min(1.0, float(f[1]) / length)))), 1))


def yaw_bin(yaw):
    if yaw is None:
        return None
    return ("Left profile" if yaw <= -50 else "Left three-quarter" if yaw < -15 else "Front" if yaw <= 15
            else "Right three-quarter" if yaw < 50 else "Right profile")


def pitch_bin(pitch):
    if pitch is None:
        return None
    return "Level" if abs(pitch) <= 15 else "Moderate tilt" if abs(pitch) <= 35 else "Steep tilt"


def measure(crop, np):
    """Numbers behind the blur and exposure checks, for a grayscale face crop."""
    lap = 4 * crop[1:-1, 1:-1] - crop[:-2, 1:-1] - crop[2:, 1:-1] - crop[1:-1, :-2] - crop[1:-1, 2:]
    return {"sharpness": round(float(lap.var()), 1), "dark": round(float((crop <= 16).mean()), 3),
            "bright": round(float((crop >= 240).mean()), 3)}


def hand_occluded(box, hands):
    """True when at least two finite landmarks of a detected hand fall inside the face box."""
    if not box or not hands:
        return False
    left, top, right, bottom = box
    for hand in hands:
        inside = sum(
            1 for pt in hand
            if math.isfinite(pt.x) and math.isfinite(pt.y)
            and left <= pt.x <= right and top <= pt.y <= bottom
        )
        if inside >= 2:
            return True
    return False


def warnings(yaw, pitch, blend):
    """Non-blocking notes: the face is usable but not ideal for reconstruction."""
    notes = []
    if blend:
        found = sorted({EXPRESSIONS[c.category_name] for c in blend
                        if c.category_name in EXPRESSIONS and c.score > BLEND_LIMIT})
        notes += [f"Expression is not neutral: {what}" for what in found]
    if (yaw is not None and abs(yaw) > 80) or (pitch is not None and abs(pitch) > 45):
        notes.append("Pose is extreme; landmarks are less reliable at this angle")
    return notes


def plan(samples):
    """samples: (yaw, pitch) of reviewer-accepted faces. Returns coverage by view and what to capture next."""
    counts, unmeasured = {}, 0
    for yaw, pitch in samples:
        if yaw is None:
            continue
        if pitch is None:
            unmeasured += 1
            continue
        key = (yaw_bin(yaw), pitch_bin(pitch))
        counts[key] = counts.get(key, 0) + 1
    seen = lambda view: counts.get((view, "Level"), 0)
    views, missing, inferred = [], [], []
    for view in ANGLES:
        n = seen(view)
        mirrored = n == 0 and seen(MIRROR.get(view)) > 0
        status = "observed" if n else "inferred" if mirrored else "missing"
        views.append({"view": view, "count": n, "status": status})
        if status == "missing":
            missing.append({"view": view, "status": status, "kind": "required", "note": None,
                            "action": f"Capture a real {view.lower()} view: neutral expression, even light, whole face in frame."})
        elif status == "inferred":
            inferred.append({"view": view, "status": status, "kind": "required",
                             "note": "Inferred by mirroring the opposite side: not evidence of this side's anatomy, so a real capture is still needed.",
                             "action": f"Capture a real {view.lower()} view to replace the mirrored estimate."})
    tilt = counts.get(("Front", "Moderate tilt"), 0)
    optional = [] if tilt else [{"view": TILT_VIEW, "status": "missing", "kind": "optional", "note": None,
                                "action": "Optionally capture the face tilted up or down by about 15 to 35 degrees."}]
    redundant = [v["view"] for v in views if v["count"] >= ENOUGH] + ([TILT_VIEW] if tilt >= ENOUGH else [])
    return {"views": views, "observed_views": sum(v["count"] > 0 for v in views), "next": missing + inferred + optional,
            "redundant": redundant, "unmeasured": unmeasured}
