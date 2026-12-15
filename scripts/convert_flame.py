"""Convert the exact, hash-pinned FLAME 2023 Open pickle to safetensors without running pickle code.

usage: python -I scripts/convert_flame.py SOURCE.pkl OUT.safetensors

Only the bytes whose SHA-256 and size match registry entry flame-2023-open["source_artifact"] are accepted.
The non-commercial FLAME 2020/2023 files are named in "rejected_sources" and refused with their reason.
The restricted unpickler resolves three globals (array rebuild, dtype, sparse-matrix stub) and nothing else.
Output is deterministic, so a reviewer can reproduce the pinned hash. It holds geometry only:
landmark and contour vertex ids come from a separate reviewed embedding, never from this script.
"""

import hashlib
import io
import json
import os
import pickle
import sys
import tempfile
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from model_security import VerificationError, bounded_read, inspect_artifact  # noqa: E402

REGISTRY = Path(__file__).resolve().parents[1] / "registry" / "models.json"
ENTRY_ID = "flame-2023-open"
SOURCE_LIMIT = 64 * 1024 * 1024
N_VERTS, N_SHAPE, N_EXPR = 5023, 300, 100


class ConversionError(Exception):
    pass


class _SparseStub:
    """Stands in for scipy's csc_matrix so scipy is never imported; its state is discarded."""

    def __setstate__(self, state):
        self.state = state


def _frombuffer(buf, dtype, shape, order):
    dtype = np.dtype(dtype)
    if dtype.kind not in "fiu":
        raise pickle.UnpicklingError("only numeric array dtypes are allowed")
    return np.frombuffer(buf, dtype=dtype).reshape(shape, order=order)


_ALLOWED = {
    ("numpy.core.numeric", "_frombuffer"): _frombuffer,
    ("numpy._core.numeric", "_frombuffer"): _frombuffer,
    ("numpy", "dtype"): np.dtype,
    ("scipy.sparse._csc", "csc_matrix"): _SparseStub,
}


class _RestrictedUnpickler(pickle.Unpickler):
    def find_class(self, module, name):
        try:
            return _ALLOWED[(module, name)]
        except KeyError:
            raise pickle.UnpicklingError(f"blocked pickle global {module}.{name}") from None


def _source_pin(registry_path):
    entry = next((a for a in json.loads(Path(registry_path).read_text(encoding="utf-8"))["artifacts"] if a["id"] == ENTRY_ID), None)
    pin = entry and entry.get("source_artifact")
    if not pin or not pin.get("sha256") or not pin.get("size"):
        raise ConversionError("registry has no pinned FLAME 2023 Open source")
    return pin, entry.get("rejected_sources", [])


def load_geometry(data, pin, rejected):
    digest = hashlib.sha256(data).hexdigest()
    for item in rejected:
        if digest == item["sha256"]:
            raise ConversionError(f"{item['filename']} is refused: {item['reason']}")
    if digest != pin["sha256"] or len(data) != pin["size"]:
        raise ConversionError("source bytes do not match the pinned FLAME 2023 Open pickle")
    try:
        model = _RestrictedUnpickler(io.BytesIO(data)).load()
        v, shapedirs, faces = model["v_template"], model["shapedirs"], model["f"]
    except (pickle.UnpicklingError, KeyError, TypeError, ValueError, EOFError, AttributeError) as exc:
        raise ConversionError(f"pickle did not match the expected FLAME layout: {exc}") from exc
    if (v.shape != (N_VERTS, 3) or shapedirs.shape != (N_VERTS, 3, N_SHAPE + N_EXPR)
            or faces.ndim != 2 or faces.shape[1] != 3 or faces.dtype.kind not in "iu"):
        raise ConversionError("unexpected FLAME array shapes")
    if not (np.isfinite(v).all() and np.isfinite(shapedirs).all()):
        raise ConversionError("FLAME arrays contain non-finite values")
    if faces.min() < 0 or faces.max() >= N_VERTS:
        raise ConversionError("FLAME faces reference missing vertices")
    v64 = np.asarray(v, dtype=np.float64)
    corners = v64[faces.astype(np.int64)]
    if np.einsum("ij,ij->i", corners[:, 0], np.cross(corners[:, 1], corners[:, 2])).sum() <= 0:
        raise ConversionError("mesh winding is inside-out or mirrored (signed volume is not positive)")
    return {
        "v_template": np.ascontiguousarray(v, dtype="<f8"),
        "shapedirs": np.ascontiguousarray(shapedirs[:, :, :N_SHAPE], dtype="<f8"),
        "exprdirs": np.ascontiguousarray(shapedirs[:, :, N_SHAPE:], dtype="<f8"),
        "faces": np.ascontiguousarray(faces, dtype="<i4"),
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


def convert(source, out, registry_path=REGISTRY):
    source, out = Path(source), Path(out)
    if out.suffix != ".safetensors" or out.exists():
        raise ConversionError("output must be a new .safetensors path")
    pin, rejected = _source_pin(registry_path)
    try:
        data = bounded_read(source, SOURCE_LIMIT)
    except VerificationError as exc:
        raise ConversionError(str(exc)) from exc
    blob = encode_safetensors(load_geometry(data, pin, rejected))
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
    if len(argv) != 3:
        print(__doc__)
        return 2
    try:
        print(json.dumps(convert(argv[1], argv[2]), indent=2))
    except (ConversionError, VerificationError, OSError) as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
