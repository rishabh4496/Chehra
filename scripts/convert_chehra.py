"""Convert the owner's Chehra head bundle (an adaptation of FLAME 2023 Open) to one pinned safetensors file.

usage: python -I scripts/convert_chehra.py chehra.npz chehra_landmarks_dense105.json OUT.safetensors

Both inputs must match the SHA-256 and size pinned in registry entry chehra-head ("source_artifact",
"landmark_source"). Pickles are never read: the model is an .npz opened with allow_pickle=False and the
landmarks are JSON. The five academic FLAME files listed under "rejected_sources" are refused with their reason.
Output is deterministic, so a reviewer can reproduce the pinned hash. Landmarks are the embedding's exact
vertex ids (every dense105 point sits on a mesh vertex); anything between vertices is refused.
"""

import hashlib
import io
import json
import os
import sys
import tempfile
import zipfile
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from model_security import VerificationError, bounded_read, inspect_artifact  # noqa: E402

REGISTRY = Path(__file__).resolve().parents[1] / "registry" / "models.json"
ENTRY_ID = "chehra-head"
MODEL_LIMIT, MODEL_UNPACKED_LIMIT, LANDMARK_LIMIT = 96 * 1024**2, 160 * 1024**2, 1024**2
N_VERTS, N_SHAPE, N_EXPR, N_LANDMARKS, N_CONTOUR = 5023, 300, 100, 105, 17
IOD_PAIR = (36, 45)  # iBUG outer eye corners inside the dense105 order


class ConversionError(Exception):
    pass


def _pins(registry_path):
    entry = next((a for a in json.loads(Path(registry_path).read_text(encoding="utf-8"))["artifacts"] if a["id"] == ENTRY_ID), None)
    pins = [entry and entry.get(k) for k in ("source_artifact", "landmark_source")]
    if not all(p and p.get("sha256") and p.get("size") for p in pins):
        raise ConversionError("registry has no pinned Chehra model and landmark sources")
    return pins[0], pins[1], entry.get("rejected_sources", [])


def _checked(data, pin, rejected, label):
    digest = hashlib.sha256(data).hexdigest()
    for item in rejected:
        if digest == item["sha256"]:
            raise ConversionError(f"{item['filename']} is refused: {item['reason']}")
    if digest != pin["sha256"] or len(data) != pin["size"]:
        raise ConversionError(f"{label} bytes do not match the pinned registry entry")


def _model(data):
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            if sum(i.file_size for i in archive.infolist()) > MODEL_UNPACKED_LIMIT:
                raise ConversionError("model archive unpacks beyond the size limit")
        with np.load(io.BytesIO(data), allow_pickle=False) as npz:
            v, f, shapedirs = (npz[k] for k in ("v_template", "f", "shapedirs"))
    except ConversionError:
        raise
    except (zipfile.BadZipFile, KeyError, ValueError, OSError) as exc:
        raise ConversionError(f"model is not a plain numeric .npz with the expected arrays: {exc}") from exc
    if (v.shape != (N_VERTS, 3) or shapedirs.shape != (N_VERTS, 3, N_SHAPE + N_EXPR)
            or f.ndim != 2 or f.shape[1] != 3 or f.dtype.kind not in "iu" or v.dtype.kind != "f"):
        raise ConversionError("unexpected model array shapes or dtypes")
    if not (np.isfinite(v).all() and np.isfinite(shapedirs).all()):
        raise ConversionError("model arrays contain non-finite values")
    if f.min() < 0 or f.max() >= N_VERTS:
        raise ConversionError("faces reference missing vertices")
    corners = v.astype(np.float64)[f.astype(np.int64)]
    if np.einsum("ij,ij->i", corners[:, 0], np.cross(corners[:, 1], corners[:, 2])).sum() <= 0:
        raise ConversionError("mesh winding is inside-out or mirrored (signed volume is not positive)")
    return v, f.astype(np.int64), shapedirs


def _landmark_vertices(data, faces):
    try:
        raw = json.loads(data)
        face_idx, bary = np.asarray(raw["lmk_face_idx"], dtype=np.int64), np.asarray(raw["lmk_b_coords"], dtype=np.float64)
        names = raw["metadata"]["region_names"]
    except (ValueError, KeyError, TypeError) as exc:
        raise ConversionError(f"landmark file is not the expected dense105 JSON: {exc}") from exc
    if (face_idx.shape != (N_LANDMARKS,) or bary.shape != (N_LANDMARKS, 3) or len(names) != N_LANDMARKS
            or names[:N_CONTOUR] != [f"contour_{i:02d}" for i in range(N_CONTOUR)]
            or any(names[i] != f"ibug_inner_{i}" for i in IOD_PAIR)):
        raise ConversionError("landmark order differs from the dense105 layout (contour 0-16, iBUG 17-67, extras)")
    if face_idx.min() < 0 or face_idx.max() >= len(faces) or not np.isfinite(bary).all():
        raise ConversionError("landmark faces or coordinates are invalid")
    if np.abs(bary.sum(1) - 1).max() > 1e-9 or bary.min() < -1e-9 or (bary.max(1) < 1 - 1e-9).any():
        raise ConversionError("landmarks must sit exactly on mesh vertices; barycentric points are not supported")
    return faces[face_idx, bary.argmax(1)]


def load_geometry(model_bytes, landmark_bytes, pins, rejected):
    model_pin, landmark_pin = pins
    _checked(model_bytes, model_pin, rejected, "model")
    _checked(landmark_bytes, landmark_pin, rejected, "landmark")
    v, f, shapedirs = _model(model_bytes)
    ids = _landmark_vertices(landmark_bytes, f)
    return {
        "v_template": np.ascontiguousarray(v, dtype="<f8"),
        "shapedirs": np.ascontiguousarray(shapedirs[:, :, :N_SHAPE], dtype="<f8"),
        "exprdirs": np.ascontiguousarray(shapedirs[:, :, N_SHAPE:], dtype="<f8"),
        "faces": np.ascontiguousarray(f, dtype="<i4"),
        "landmark_indices": ids.astype("<i4"),
        "contour_indices": ids[:N_CONTOUR].astype("<i4"),
        "iod_pair": np.asarray(IOD_PAIR, dtype="<i4"),
    }


def encode_safetensors(tensors):
    tags = {"<f8": "F64", "<i4": "I32"}
    header, payload, cursor = {}, [], 0
    for name in sorted(tensors):
        raw = tensors[name].tobytes()
        header[name] = {"dtype": tags[tensors[name].dtype.str], "shape": list(tensors[name].shape),
                        "data_offsets": [cursor, cursor + len(raw)]}
        payload.append(raw)
        cursor += len(raw)
    blob = json.dumps(header, separators=(",", ":")).encode("ascii")
    blob += b" " * (-len(blob) % 8)
    return len(blob).to_bytes(8, "little") + blob + b"".join(payload)


def convert(model, landmarks, out, registry_path=REGISTRY):
    model, landmarks, out = Path(model), Path(landmarks), Path(out)
    if out.suffix != ".safetensors" or out.exists():
        raise ConversionError("output must be a new .safetensors path")
    model_pin, landmark_pin, rejected = _pins(registry_path)
    try:
        model_bytes, landmark_bytes = bounded_read(model, MODEL_LIMIT), bounded_read(landmarks, LANDMARK_LIMIT)
    except VerificationError as exc:
        raise ConversionError(str(exc)) from exc
    blob = encode_safetensors(load_geometry(model_bytes, landmark_bytes, (model_pin, landmark_pin), rejected))
    fd, tmp = tempfile.mkstemp(dir=out.parent, suffix=".part")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(blob)
        with open(tmp, "rb") as handle:  # the written file must satisfy the same inspector the installer uses
            inspect_artifact(handle, out.name, len(blob))
        os.replace(tmp, out)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
    return {"sha256": hashlib.sha256(blob).hexdigest(), "size": len(blob)}


def main(argv):
    if len(argv) != 4:
        print(__doc__)
        return 2
    try:
        print(json.dumps(convert(*argv[1:]), indent=2))
    except (ConversionError, VerificationError, OSError) as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
