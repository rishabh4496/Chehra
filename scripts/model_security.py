"""Verification and bounded readers for signed model artifacts."""

import hashlib
import json
import math
import os
import shutil
import stat
import struct
import subprocess
import tempfile
import zipfile
import zlib
from pathlib import Path

SIGNER = "chehra-model-release"
NAMESPACE = "chehra-model-registry-v1"
MANIFEST_LIMIT = 1024 * 1024
SIGNATURE_LIMIT = 16 * 1024
TASK_LIMIT = 64 * 1024 * 1024
TENSOR_FILE_LIMIT = 4 * 1024**3
TENSOR_LIMIT = 256 * 1024 * 1024
HEADER_LIMIT = 1024 * 1024
ARCHIVE_ENTRIES = 64
ARCHIVE_RATIO = 100
CHUNK = 1024 * 1024
FORMAT_LIMITS = {".task": TASK_LIMIT, ".safetensors": TENSOR_FILE_LIMIT}
DTYPE_BYTES = {
    "BOOL": 1, "U8": 1, "I8": 1, "U16": 2, "I16": 2, "F16": 2, "BF16": 2,
    "U32": 4, "I32": 4, "F32": 4, "U64": 8, "I64": 8, "F64": 8,
}


class VerificationError(Exception):
    pass


def unique_json(data):
    def object_pairs(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise VerificationError(f"duplicate JSON field: {key}")
            result[key] = value
        return result

    def invalid_constant(value):
        raise VerificationError(f"invalid JSON constant: {value}")

    try:
        return json.loads(data.decode("utf-8"), object_pairs_hook=object_pairs,
                          parse_constant=invalid_constant)
    except (ValueError, RecursionError) as exc:
        raise VerificationError("invalid UTF-8 JSON") from exc


def regular_stat(path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
            or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise VerificationError(f"{path.name}: expected a regular file without links")
    return info


def bounded_read(path, maximum):
    info = regular_stat(path)
    if info is None or not 0 < info.st_size <= maximum:
        raise VerificationError(f"{path.name}: missing, empty or exceeds {maximum}-byte limit")
    with path.open("rb") as handle:
        data = handle.read(maximum + 1)
    if len(data) > maximum:
        raise VerificationError(f"{path.name}: exceeds {maximum}-byte limit")
    return data


def ssh_keygen():
    if os.name == "nt":
        executable = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32/OpenSSH/ssh-keygen.exe"
        return str(executable) if executable.is_file() else None
    return shutil.which("ssh-keygen", path=os.defpath)


def verified_manifest(path, signature, allowed_signers):
    """Verify the exact bytes that the caller will parse."""
    if signature is None or allowed_signers is None:
        raise VerificationError("a detached --signature and trusted --allowed-signers are required")
    data = bounded_read(path, MANIFEST_LIMIT)
    sig = bounded_read(signature, SIGNATURE_LIMIT)
    verifier = ssh_keygen()
    if not verifier:
        raise VerificationError("system OpenSSH ssh-keygen is required for manifest verification")
    # OpenSSH reads a signature by filename. Use a bounded private snapshot.
    with tempfile.TemporaryDirectory(prefix="chehra-signature-") as directory:
        snapshot = Path(directory) / "manifest.sig"
        snapshot.write_bytes(sig)
        try:
            result = subprocess.run(
                [verifier, "-Y", "verify", "-I", SIGNER, "-n", NAMESPACE,
                 "-f", str(allowed_signers.resolve()), "-s", str(snapshot)],
                input=data, capture_output=True, timeout=10, check=False)
        except subprocess.TimeoutExpired as exc:
            raise VerificationError("manifest signature verification timed out") from exc
    if result.returncode != 0:
        raise VerificationError("manifest signature verification failed")
    return data


def _task_archive(handle, size):
    """Read flat MediaPipe task bundles in place. Never extract members."""
    try:
        if size < 22:
            raise VerificationError("invalid task ZIP trailer")
        handle.seek(-22, os.SEEK_END)
        magic, disk, directory_disk, here, count, directory_size, offset, comment = struct.unpack(
            "<4s4H2IH", handle.read(22))
        if (magic != b"PK\x05\x06" or disk or directory_disk or comment or here != count
                or not 1 <= count <= ARCHIVE_ENTRIES or directory_size > HEADER_LIMIT
                or offset + directory_size > size - 22):
            raise VerificationError("task ZIP directory exceeds limits or uses unsupported features")
        with zipfile.ZipFile(handle) as bundle:
            members = bundle.infolist()
            if len(members) != count:
                raise VerificationError("task ZIP member count differs from trailer")
            total = 0
            names = set()
            models = 0
            for member in members:
                name = member.orig_filename
                suffix = Path(name).suffix
                mode = stat.S_IFMT(member.external_attr >> 16)
                if (name != member.filename or not name.isascii() or not name[0:1].isalnum()
                        or any(c not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_.-" for c in name)
                        or name.casefold() in names or suffix not in {".tflite", ".binarypb"}
                        or mode not in (0, stat.S_IFREG) or member.flag_bits & 1
                        or member.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)):
                    raise VerificationError("unsupported or unsafe task ZIP member")
                names.add(name.casefold())
                total += member.file_size
                if (total > TASK_LIMIT or member.file_size <= 0
                        or member.file_size > member.compress_size * ARCHIVE_RATIO):
                    raise VerificationError("task ZIP decompression limit exceeded")
                with bundle.open(member) as stream:
                    header = stream.read(8)
                    if suffix == ".tflite":
                        if header[4:] != b"TFL3":
                            raise VerificationError("invalid TFLite member identifier")
                        models += 1
                    while stream.read(CHUNK):
                        pass  # Read to EOF so zipfile verifies the member CRC.
            if not models:
                raise VerificationError("task ZIP has no TFLite member")
    except (zipfile.BadZipFile, RuntimeError, EOFError, struct.error, zlib.error) as exc:
        raise VerificationError("invalid task ZIP") from exc


def _tensor_index(handle, size):
    prefix = handle.read(8)
    length = int.from_bytes(prefix, "little")
    if not 2 <= length <= min(HEADER_LIMIT, size - 8):
        raise VerificationError("invalid safetensors header length")
    header = handle.read(length)
    if not header.startswith(b"{"):
        raise VerificationError("invalid safetensors header")
    index = unique_json(header)
    metadata = index.pop("__metadata__", {})
    if not isinstance(metadata, dict) or any(not isinstance(v, str) for v in metadata.values()):
        raise VerificationError("invalid safetensors metadata")
    ranges = []
    data_size = size - length - 8
    for tensor in index.values():
        if not isinstance(tensor, dict) or tensor.keys() != {"dtype", "shape", "data_offsets"}:
            raise VerificationError("invalid safetensors descriptor")
        dtype, shape, offsets = tensor["dtype"], tensor["shape"], tensor["data_offsets"]
        if (not isinstance(dtype, str) or dtype not in DTYPE_BYTES or not isinstance(shape, list)
                or len(shape) > 32 or any(type(n) is not int or not 0 <= n <= TENSOR_FILE_LIMIT for n in shape)
                or not isinstance(offsets, list) or len(offsets) != 2
                or any(type(n) is not int for n in offsets)):
            raise VerificationError("unsupported safetensors dtype, shape or offsets")
        start, end = offsets
        if not 0 <= start <= end <= data_size or math.prod(shape) * DTYPE_BYTES[dtype] != end - start:
            raise VerificationError("safetensors shape and byte range disagree")
        ranges.append((start, end))
    cursor = 0
    for start, end in sorted(ranges):
        if start != cursor:
            raise VerificationError("safetensors ranges overlap or leave gaps")
        cursor = end
    if cursor != data_size or not index:
        raise VerificationError("safetensors data is empty or incompletely indexed")
    return prefix + header, index


def inspect_artifact(handle, filename, size):
    handle.seek(0)
    suffix = Path(filename).suffix
    if suffix not in FORMAT_LIMITS or not 0 < size <= FORMAT_LIMITS[suffix]:
        raise VerificationError("unsupported artifact type or size")
    if suffix == ".task":
        return _task_archive(handle, size)
    return _tensor_index(handle, size)


def load_tensor(path, entry, name):
    """Read one named tensor as (dtype, shape, little-endian bytes) from a pinned artifact."""
    if entry.get("status") != "approved" or Path(entry["filename"]).suffix != ".safetensors":
        raise VerificationError("tensor loading requires an approved safetensors entry")
    path = Path(path)
    if regular_stat(path) is None:
        raise VerificationError("tensor file does not exist")
    with path.open("rb") as handle:
        size = os.fstat(handle.fileno()).st_size
        if not 0 < size == entry["size"] <= TENSOR_FILE_LIMIT:
            raise VerificationError("tensor file size differs from approved pin")
        header, index = inspect_artifact(handle, entry["filename"], size)
        if name not in index:
            raise VerificationError("tensor name not found")
        tensor = index[name]
        start, end = tensor["data_offsets"]
        if end - start > TENSOR_LIMIT:
            raise VerificationError("tensor exceeds the per-load byte limit")
        digest = hashlib.sha256(header)
        data = bytearray()
        offset = 0
        remaining = size - len(header)
        while remaining:
            block = handle.read(min(CHUNK, remaining))
            if not block:
                raise VerificationError("tensor data was truncated")
            digest.update(block)
            block_end = offset + len(block)
            if offset < end and block_end > start:
                data.extend(block[max(0, start - offset):end - offset])
            offset = block_end
            remaining -= len(block)
        if handle.read(1) or digest.hexdigest() != entry["sha256"]:
            raise VerificationError("tensor checksum failed")
        return tensor["dtype"], tuple(tensor["shape"]), bytes(data)
