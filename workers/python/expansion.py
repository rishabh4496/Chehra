"""Stages 15-17: Opt-in API provider adapters, geometry-guided faceset expansion, and synthetic view validation."""

from __future__ import annotations

import base64
import ctypes
from ctypes import wintypes
import dataclasses
from dataclasses import dataclass
import hashlib
import io
import json
import math
import os
import re
import sys
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from typing import Callable, Literal, Sequence

import numpy as np
from PIL import Image

import calibration as cal
import texture as tx

MAX_RESPONSE_IMAGE_BYTES = 32 * 1024 * 1024
MAX_TRANSPORT_READ_BYTES = 64 * 1024 * 1024
MAX_META_BYTES = 1024 * 1024
MAX_IMAGE_PIXELS = 24_000_000
HEX64 = re.compile(r"^[0-9a-f]{64}\Z")
SECRET_PATTERNS = (
    re.compile(r"\bsk-[A-Za-z0-9_\-]{12,}\b"),
    re.compile(r"\bAIza[0-9A-Za-z_\-]{20,}\b"),
    re.compile(r"\bbfl_[A-Za-z0-9_\-]{12,}\b"),
    re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._\-]{12,}"),
)

ProviderId = Literal["openai", "gemini", "flux"]
CandidateStatus = Literal["pending", "approved", "rejected"]
GridPreset = Literal[5, 39, 95, 180]
VALID_STATUSES = ("pending", "approved", "rejected")


class ExpansionError(RuntimeError):
    """Base error for provider expansion, cache, or validation failures."""


class NetworkDisabledError(ExpansionError):
    """Raised when an outbound request is attempted while offline mode is active."""


class ConsentRequiredError(ExpansionError):
    """Raised when explicit per-job upload consent is missing or invalid."""


class BudgetExceededError(ExpansionError):
    """Raised when an expansion call would exceed the session USD ceiling."""


class ProviderError(ExpansionError):
    """Raised when an external provider rejects a request or returns invalid media."""


@dataclass(frozen=True)
class ProviderCapability:
    provider: ProviderId
    model_id: str
    version: str
    endpoint: str
    max_ref_images: int
    supports_guide_image: bool
    supports_seed: bool
    supports_idempotency_key: bool
    estimated_cost_usd: float
    terms_url: str


PROVIDER_CAPABILITIES: dict[ProviderId, ProviderCapability] = {
    "openai": ProviderCapability(
        provider="openai",
        model_id="gpt-image-1",
        version="2025-04",
        endpoint="https://api.openai.com/v1/images/edits",
        max_ref_images=4,
        supports_guide_image=True,
        supports_seed=False,
        supports_idempotency_key=True,
        estimated_cost_usd=0.04,
        terms_url="https://openai.com/policies/terms-of-use",
    ),
    "gemini": ProviderCapability(
        provider="gemini",
        model_id="gemini-2.5-flash-image",
        version="v1beta",
        endpoint="https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash-image:generateContent",
        max_ref_images=6,
        supports_guide_image=True,
        supports_seed=True,
        supports_idempotency_key=False,
        estimated_cost_usd=0.039,
        terms_url="https://ai.google.dev/gemini-api/terms",
    ),
    "flux": ProviderCapability(
        provider="flux",
        model_id="flux-kontext-pro",
        version="v1",
        endpoint="https://api.bfl.ai/v1/flux-kontext-pro",
        max_ref_images=4,
        supports_guide_image=True,
        supports_seed=True,
        supports_idempotency_key=False,
        estimated_cost_usd=0.04,
        terms_url="https://docs.bfl.ai/",
    ),
}


def redact_secrets(text: str, extra_secrets: Sequence[str] = ()) -> str:
    """Strip API keys and bearer tokens from diagnostic messages or logs."""
    out = str(text)
    for sec in extra_secrets:
        if sec and len(sec) >= 6:
            out = out.replace(sec, "[REDACTED]")
    for pat in SECRET_PATTERNS:
        out = pat.sub(lambda m: f"{m.group(1)}[REDACTED]" if m.lastindex else "[REDACTED]", out)
    return out


# ------------------------------------------------------------------ Keyring


class SecretKeyring:
    def set_key(self, provider: ProviderId, secret: str) -> None:
        raise NotImplementedError

    def get_key(self, provider: ProviderId) -> str | None:
        raise NotImplementedError

    def delete_key(self, provider: ProviderId) -> None:
        raise NotImplementedError


def _validate_provider(provider: str) -> ProviderId:
    if provider not in PROVIDER_CAPABILITIES:
        raise ExpansionError(f"Unsupported provider: {provider!r}")
    return provider  # type: ignore[return-value]


class MemoryKeyring(SecretKeyring):
    def __init__(self) -> None:
        self._keys: dict[str, str] = {}

    def set_key(self, provider: ProviderId, secret: str) -> None:
        p = _validate_provider(provider)
        if not isinstance(secret, str) or not secret.strip():
            raise ExpansionError("API key must be a non-empty string")
        self._keys[p] = secret.strip()

    def get_key(self, provider: ProviderId) -> str | None:
        return self._keys.get(_validate_provider(provider))

    def delete_key(self, provider: ProviderId) -> None:
        self._keys.pop(_validate_provider(provider), None)


class _CREDENTIALW(ctypes.Structure):
    _fields_ = [
        ("Flags", wintypes.DWORD),
        ("Type", wintypes.DWORD),
        ("TargetName", wintypes.LPWSTR),
        ("Comment", wintypes.LPWSTR),
        ("LastWritten", wintypes.FILETIME),
        ("CredentialBlobSize", wintypes.DWORD),
        ("CredentialBlob", ctypes.POINTER(ctypes.c_ubyte)),
        ("Persist", wintypes.DWORD),
        ("AttributeCount", wintypes.DWORD),
        ("Attributes", ctypes.c_void_p),
        ("TargetAlias", wintypes.LPWSTR),
        ("UserName", wintypes.LPWSTR),
    ]


class WindowsCredentialKeyring(SecretKeyring):
    """Stores BYOK API secrets in Windows Credential Manager (never SQLite, JSON, or logs)."""

    _CRED_TYPE_GENERIC = 1
    _CRED_PERSIST_LOCAL_MACHINE = 2
    _ERROR_NOT_FOUND = 1168

    def __init__(self, prefix: str = "Chehra/API") -> None:
        if sys.platform != "win32":
            raise ExpansionError("WindowsCredentialKeyring is only available on Windows")
        self._prefix = prefix
        self._advapi = ctypes.WinDLL("advapi32", use_last_error=True)
        self._advapi.CredWriteW.argtypes = [ctypes.POINTER(_CREDENTIALW), wintypes.DWORD]
        self._advapi.CredWriteW.restype = wintypes.BOOL
        self._advapi.CredReadW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.POINTER(ctypes.POINTER(_CREDENTIALW))]
        self._advapi.CredReadW.restype = wintypes.BOOL
        self._advapi.CredDeleteW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD]
        self._advapi.CredDeleteW.restype = wintypes.BOOL
        self._advapi.CredFree.argtypes = [ctypes.c_void_p]
        self._advapi.CredFree.restype = None

    def _target(self, provider: ProviderId) -> str:
        return f"{self._prefix}/{_validate_provider(provider)}"

    def set_key(self, provider: ProviderId, secret: str) -> None:
        p = _validate_provider(provider)
        if not isinstance(secret, str) or not secret.strip():
            raise ExpansionError("API key must be a non-empty string")
        raw = secret.strip().encode("utf-8")
        buf = (ctypes.c_ubyte * len(raw)).from_buffer_copy(raw)
        cred = _CREDENTIALW(
            Flags=0,
            Type=self._CRED_TYPE_GENERIC,
            TargetName=self._target(p),
            CredentialBlobSize=len(raw),
            CredentialBlob=buf,
            Persist=self._CRED_PERSIST_LOCAL_MACHINE,
            UserName=p,
        )
        if not self._advapi.CredWriteW(ctypes.byref(cred), 0):
            raise ExpansionError(f"Failed to store credential (winerror={ctypes.get_last_error()})")

    def get_key(self, provider: ProviderId) -> str | None:
        ptr = ctypes.POINTER(_CREDENTIALW)()
        if not self._advapi.CredReadW(self._target(provider), self._CRED_TYPE_GENERIC, 0, ctypes.byref(ptr)):
            err = ctypes.get_last_error()
            if err == self._ERROR_NOT_FOUND:
                return None
            raise ExpansionError(f"Failed to read credential (winerror={err})")
        try:
            size = int(ptr.contents.CredentialBlobSize)
            if size <= 0 or not ptr.contents.CredentialBlob:
                return None
            blob = ctypes.string_at(ptr.contents.CredentialBlob, size)
            return blob.decode("utf-8")
        finally:
            self._advapi.CredFree(ptr)

    def delete_key(self, provider: ProviderId) -> None:
        if not self._advapi.CredDeleteW(self._target(provider), self._CRED_TYPE_GENERIC, 0):
            err = ctypes.get_last_error()
            if err != self._ERROR_NOT_FOUND:
                raise ExpansionError(f"Failed to delete credential (winerror={err})")


# ------------------------------------------------------------------ Stage 15: Provider Broker


@dataclass(frozen=True)
class UploadConsent:
    confirmed: bool
    subject_reference: str
    scope: str
    permitted_operations: tuple[str, ...]
    max_budget_usd: float

    def validate(self) -> None:
        if self.confirmed is not True or self.scope != "cloud_faceset_expansion":
            raise ConsentRequiredError("Explicit cloud_faceset_expansion upload consent is required")
        if "cloud_faceset_expansion" not in self.permitted_operations:
            raise ConsentRequiredError("Subject authorization does not permit cloud_faceset_expansion")
        if not self.subject_reference or not self.subject_reference.strip():
            raise ConsentRequiredError("Subject reference is required for upload consent")
        if not (math.isfinite(self.max_budget_usd) and self.max_budget_usd >= 0.0):
            raise BudgetExceededError("max_budget_usd must be finite and non-negative")


TransportFn = Callable[[str, str, dict[str, str], bytes | None, float], tuple[int, bytes]]


def _urllib_transport(method: str, url: str, headers: dict[str, str], body: bytes | None, timeout_s: float) -> tuple[int, bytes]:
    req = urllib.request.Request(url, data=(None if method == "GET" else body), headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            return int(resp.status), resp.read(MAX_TRANSPORT_READ_BYTES + 1)
    except urllib.error.HTTPError as exc:
        return int(exc.code), exc.read(65_536)


def validate_image_bytes(raw: bytes) -> tuple[int, int]:
    """Decode and verify PNG/JPEG/WebP response bytes with pixel-bomb and size protection."""
    if not raw or len(raw) > MAX_RESPONSE_IMAGE_BYTES:
        raise ProviderError("Provider response image missing or exceeds 32 MiB cap")
    try:
        with Image.open(io.BytesIO(raw)) as img:
            w, h = img.size
            if w <= 0 or h <= 0 or w * h > MAX_IMAGE_PIXELS:
                raise ProviderError("Provider response image dimensions exceed pixel limit")
            img.verify()
        with Image.open(io.BytesIO(raw)) as img:
            rgb = img.convert("RGB")
            return rgb.size
    except ProviderError:
        raise
    except Exception as exc:
        raise ProviderError(f"Provider returned invalid image data: {type(exc).__name__}") from exc


def _encode_multipart(fields: dict[str, str], files: Sequence[tuple[str, str, str, bytes]]) -> tuple[str, bytes]:
    boundary = f"chehra-{uuid.uuid4().hex}"
    chunks: list[bytes] = []
    for k, v in fields.items():
        chunks.append(f"--{boundary}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n".encode("utf-8"))
    for field_name, filename, mime, data in files:
        header = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"{field_name}\"; "
                  f"filename=\"{filename}\"\r\nContent-Type: {mime}\r\n\r\n").encode("utf-8")
        chunks.append(header + data + b"\r\n")
    chunks.append(f"--{boundary}--\r\n".encode("utf-8"))
    return f"multipart/form-data; boundary={boundary}", b"".join(chunks)


def _is_raw_image(payload: bytes) -> bool:
    return (
        payload.startswith(b"\x89PNG\r\n\x1a\n")
        or payload.startswith(b"\xff\xd8\xff")
        or (len(payload) >= 12 and payload[:4] == b"RIFF" and payload[8:12] == b"WEBP")
    )


class ProviderBroker:
    """Offline-by-default broker for OpenAI Images, Gemini Image Generation, and FLUX."""

    def __init__(
        self,
        *,
        keyring: SecretKeyring,
        offline_mode: bool = True,
        transport: TransportFn = _urllib_transport,
        timeout_s: float = 30.0,
        max_retries: int = 2,
        max_poll_attempts: int = 10,
    ) -> None:
        if not (math.isfinite(timeout_s) and timeout_s > 0.0):
            raise ExpansionError("timeout_s must be finite and positive")
        if type(max_retries) is not int or max_retries < 0:
            raise ExpansionError("max_retries must be a non-negative integer")
        if type(max_poll_attempts) is not int or max_poll_attempts < 1:
            raise ExpansionError("max_poll_attempts must be a positive integer")
        self.keyring = keyring
        self.offline_mode = offline_mode
        self._transport = transport
        self.timeout_s = timeout_s
        self.max_retries = max_retries
        self.max_poll_attempts = max_poll_attempts
        self.spent_usd = 0.0
        self.api_calls = 0

    def quote(self, provider: ProviderId, count: int = 1) -> float:
        p = _validate_provider(provider)
        if type(count) is not int or count < 0:
            raise ProviderError("Request count must be a non-negative integer")
        return round(PROVIDER_CAPABILITIES[p].estimated_cost_usd * count, 4)

    def _build_request(
        self,
        cap: ProviderCapability,
        api_key: str,
        prompt: str,
        guide_png: bytes,
        ref_pngs: Sequence[bytes],
        seed: int | None,
        idempotency_key: str,
    ) -> tuple[str, dict[str, str], bytes]:
        max_refs = max(0, cap.max_ref_images - 1)
        bounded_refs = list(ref_pngs[:max_refs])
        if cap.provider == "openai":
            files = [("image[]", "guide.png", "image/png", guide_png)]
            for idx, r in enumerate(bounded_refs):
                files.append(("image[]", f"ref_{idx}.png", "image/png", r))
            ctype, body = _encode_multipart({"model": cap.model_id, "prompt": prompt}, files)
            headers = {"Authorization": f"Bearer {api_key}", "Content-Type": ctype,
                       "Idempotency-Key": idempotency_key}
            return cap.endpoint, headers, body
        guide_b64 = base64.b64encode(guide_png).decode("ascii")
        refs_b64 = [base64.b64encode(r).decode("ascii") for r in bounded_refs]
        if cap.provider == "gemini":
            headers = {"x-goog-api-key": api_key, "Content-Type": "application/json"}
            parts = [{"text": prompt}, {"inline_data": {"mime_type": "image/png", "data": guide_b64}}]
            parts.extend({"inline_data": {"mime_type": "image/png", "data": r}} for r in refs_b64)
            body_obj: dict = {"contents": [{"parts": parts}]}
            if seed is not None:
                body_obj["generationConfig"] = {"seed": int(seed)}
            return cap.endpoint, headers, json.dumps(body_obj).encode("utf-8")
        # FLUX Kontext uses input_image, input_image_2, ...
        headers = {"x-key": api_key, "Content-Type": "application/json"}
        body_obj = {"prompt": prompt, "input_image": guide_b64}
        for idx, r_b64 in enumerate(refs_b64, start=2):
            body_obj[f"input_image_{idx}"] = r_b64
        if seed is not None:
            body_obj["seed"] = int(seed)
        return cap.endpoint, headers, json.dumps(body_obj).encode("utf-8")

    def _extract_image_bytes(self, provider: ProviderId, payload: bytes, api_key: str) -> bytes:
        if _is_raw_image(payload):
            return payload
        if len(payload) > MAX_TRANSPORT_READ_BYTES:
            raise ProviderError("Provider JSON payload exceeds read limit")
        try:
            data = json.loads(payload.decode("utf-8"))
        except Exception as exc:
            raise ProviderError("Provider response is neither raw image nor JSON") from exc
        if not isinstance(data, dict):
            raise ProviderError("Provider JSON payload must be an object")
        if provider == "openai":
            b64 = data["data"][0]["b64_json"]
            return base64.b64decode(b64, validate=True)
        if provider == "gemini":
            for part in data["candidates"][0]["content"]["parts"]:
                if isinstance(part, dict):
                    inline = part.get("inlineData") or part.get("inline_data")
                    if isinstance(inline, dict) and isinstance(inline.get("data"), str):
                        return base64.b64decode(inline["data"], validate=True)
            raise ProviderError("Gemini response contained no image part")
        # FLUX: either async polling_url or direct sample_b64/image_b64
        if isinstance(data.get("polling_url"), str):
            return self._poll_flux(data["polling_url"], api_key)
        res = data.get("result")
        b64 = data.get("image_b64") or (res.get("sample_b64") if isinstance(res, dict) else None)
        if not isinstance(b64, str):
            raise ProviderError("FLUX response missing polling_url or sample image")
        return base64.b64decode(b64, validate=True)

    def _poll_flux(self, polling_url: str, api_key: str) -> bytes:
        from urllib.parse import urlparse
        parsed = urlparse(polling_url)
        host = (parsed.hostname or "").lower()
        if parsed.scheme != "https" or not (host == "bfl.ai" or host.endswith(".bfl.ai")):
            raise ProviderError("FLUX polling_url must use https on bfl.ai")
        headers = {"x-key": api_key}
        for _ in range(self.max_poll_attempts):
            self.api_calls += 1
            try:
                status, body = self._transport("GET", polling_url, headers, None, self.timeout_s)
            except Exception as exc:
                raise ProviderError(redact_secrets(f"FLUX poll failed: {type(exc).__name__}: {exc}", (api_key,))) from exc
            if status in (429, 500, 502, 503, 504):
                continue
            if status < 200 or status >= 300:
                raise ProviderError(redact_secrets(f"FLUX poll HTTP {status}", (api_key,)))
            data = json.loads(body.decode("utf-8"))
            if not isinstance(data, dict):
                raise ProviderError("FLUX poll response must be a JSON object")
            job_status = data.get("status")
            if job_status == "Ready":
                res = data.get("result")
                if not isinstance(res, dict):
                    raise ProviderError("FLUX Ready payload missing result")
                if isinstance(res.get("sample_b64"), str):
                    return base64.b64decode(res["sample_b64"], validate=True)
                sample_url = res.get("sample")
                if not isinstance(sample_url, str) or not sample_url.startswith("https://"):
                    raise ProviderError("FLUX sample URL invalid")
                self.api_calls += 1
                try:
                    s_code, s_bytes = self._transport("GET", sample_url, {}, None, self.timeout_s)
                except Exception as exc:
                    raise ProviderError(redact_secrets(f"FLUX sample download failed: {type(exc).__name__}", (api_key,))) from exc
                if s_code < 200 or s_code >= 300:
                    raise ProviderError(f"FLUX sample download HTTP {s_code}")
                return s_bytes
            if job_status in ("Error", "Failed", "Content Moderated", "Request Moderated"):
                raise ProviderError(f"FLUX generation rejected: {job_status}")
        raise ProviderError("FLUX polling timed out before completion")

    def generate(
        self,
        provider: ProviderId,
        consent: UploadConsent,
        *,
        prompt: str,
        guide_png: bytes,
        ref_pngs: Sequence[bytes],
        seed: int | None = None,
        idempotency_key: str | None = None,
    ) -> tuple[bytes, float]:
        """Execute an opt-in, consented, budgeted image generation request."""
        if self.offline_mode:
            raise NetworkDisabledError("Offline mode is active; outbound provider network calls are blocked")
        consent.validate()
        p = _validate_provider(provider)
        cap = PROVIDER_CAPABILITIES[p]
        if not ref_pngs:
            raise ProviderError("At least one genuine reference image is required")
        cost = cap.estimated_cost_usd
        if self.spent_usd + cost > consent.max_budget_usd + 1e-9:
            raise BudgetExceededError(f"Request cost ${cost:.3f} exceeds remaining budget ${max(0.0, consent.max_budget_usd - self.spent_usd):.3f}")
        api_key = self.keyring.get_key(p)
        if not api_key:
            raise ProviderError(f"No API key configured in OS keyring for provider '{p}'")

        idem = idempotency_key or hashlib.sha256(guide_png + prompt.encode("utf-8")).hexdigest()[:32]
        url, headers, body = self._build_request(cap, api_key, prompt, guide_png, ref_pngs, seed, idem)

        last_err = "request failed"
        for _ in range(self.max_retries + 1):
            self.api_calls += 1
            try:
                status, resp = self._transport("POST", url, headers, body, self.timeout_s)
            except Exception as exc:
                last_err = redact_secrets(f"{type(exc).__name__}: {exc}", (api_key,))
                continue
            if status in (429, 500, 502, 503, 504):
                last_err = redact_secrets(f"HTTP {status}", (api_key,))
                continue
            if status < 200 or status >= 300:
                raise ProviderError(redact_secrets(f"Provider HTTP {status}: {resp[:256].decode('utf-8', 'replace')}", (api_key,)))
            try:
                img_bytes = self._extract_image_bytes(p, resp, api_key)
            except ProviderError:
                raise
            except (KeyError, IndexError, ValueError, TypeError, AttributeError) as exc:
                raise ProviderError(redact_secrets(f"Malformed provider payload: {exc}", (api_key,))) from exc
            validate_image_bytes(img_bytes)
            self.spent_usd += cost
            return img_bytes, cost
        raise ProviderError(f"Provider '{p}' failed after retries ({last_err})")


# ------------------------------------------------------------------ Stage 16: Geometry-guided expansion & cache


def pose_grid(preset: GridPreset) -> list[tuple[int, int]]:
    """Return exact (yaw_deg, pitch_deg) bins from Playbook V2 section 7."""
    if preset == 5:
        return [(y, 0) for y in (-90, -45, 0, 45, 90)]
    if preset == 39:
        return [(y, p) for p in (-30, 0, 30) for y in range(-90, 91, 15)]
    if preset == 95:
        return [(y, p) for p in (-30, -15, 0, 15, 30) for y in range(-90, 91, 10)]
    if preset == 180:
        return [(y, p) for p in (-30, -15, 0, 15, 30) for y in range(-180, 180, 10)]
    raise ExpansionError(f"Unsupported pose grid preset: {preset}")


def occupied_pose_bins(
    observed_poses: Sequence[tuple[float, float]],
    grid: Sequence[tuple[int, int]],
    *,
    tol_deg: float = 8.0,
) -> dict[tuple[int, int], int]:
    """Count genuinely occupied bins directly from measured poses (never assumed as total - 5)."""
    if not (math.isfinite(tol_deg) and tol_deg >= 0.0):
        raise ExpansionError("tol_deg must be finite and non-negative")
    counts = {bin_pt: 0 for bin_pt in grid}
    for yaw, pitch in observed_poses:
        if not (math.isfinite(yaw) and math.isfinite(pitch)):
            continue
        best_bin = None
        best_dist = float("inf")
        for gy, gp in grid:
            dy = abs(((yaw - gy + 180.0) % 360.0) - 180.0)
            dp = abs(pitch - gp)
            d = math.hypot(dy, dp)
            if d < best_dist:
                best_dist = d
                best_bin = (gy, gp)
        if best_bin is not None and best_dist <= tol_deg:
            counts[best_bin] += 1
    return counts


def render_geometry_guide(
    asset: cal.ParametricHeadAsset,
    shape: np.ndarray,
    target_yaw_deg: float,
    target_pitch_deg: float,
    intr: cal.CameraIntrinsics,
    distance_m: float = 0.55,
) -> bytes:
    """Render a deterministic world-normal/silhouette geometry guide PNG aimed at the head center."""
    if not (math.isfinite(target_yaw_deg) and math.isfinite(target_pitch_deg) and math.isfinite(distance_m) and distance_m > 0.0):
        raise ExpansionError("target_yaw_deg, target_pitch_deg, and distance_m must be finite with distance_m > 0")
    yaw = math.radians(target_yaw_deg)
    pitch = math.radians(target_pitch_deg)
    offset = np.array([
        distance_m * math.cos(pitch) * math.sin(yaw),
        distance_m * math.sin(pitch),
        distance_m * math.cos(pitch) * math.cos(yaw),
    ])
    center = asset.v_template.mean(axis=0)
    cam_pos = center + offset
    fwd = (center - cam_pos) / np.linalg.norm(center - cam_pos)
    up_hint = np.array([0.0, 1.0, 0.0])
    right = np.cross(fwd, up_hint)
    if np.linalg.norm(right) < 1e-6:
        right = np.array([1.0, 0.0, 0.0])
    right /= np.linalg.norm(right)
    cam_down = np.cross(fwd, right)
    cam_down /= np.linalg.norm(cam_down)
    rot_wc = np.vstack([right, cam_down, fwd])
    ext = cal.CameraExtrinsics(cal.matrix_to_rodrigues(rot_wc), -rot_wc @ cam_pos)

    verts = cal.deform_vertices(asset, shape, np.zeros(asset.exprdirs.shape[2]))
    _, face_id, bary = tx.rasterize(verts, asset.faces, intr, ext)
    hit = face_id >= 0
    guide = np.zeros((intr.height, intr.width, 3), dtype=np.uint8)
    if hit.any():
        vn = cal.compute_vertex_normals(verts, asset.faces)
        n = np.einsum("nk,nkd->nd", bary[hit], vn[asset.faces[face_id[hit]]])
        n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
        guide[hit] = np.clip((n * 0.5 + 0.5) * 255.0, 0, 255).astype(np.uint8)
    buf = io.BytesIO()
    Image.fromarray(guide, mode="RGB").save(buf, format="PNG")
    return buf.getvalue()


def expansion_cache_key(
    *,
    original_hashes: Sequence[str],
    provider: ProviderId,
    model_id: str,
    model_version: str,
    prompt: str,
    guide_sha256: str,
    target_yaw_deg: int,
    target_pitch_deg: int,
    seed: int | None,
    resolution: tuple[int, int],
    consent_scope: str,
) -> str:
    payload = {
        "original_hashes": sorted(original_hashes),
        "provider": provider,
        "model_id": model_id,
        "model_version": model_version,
        "prompt": prompt,
        "guide_sha256": guide_sha256,
        "target_yaw_deg": int(target_yaw_deg),
        "target_pitch_deg": int(target_pitch_deg),
        "seed": None if seed is None else int(seed),
        "resolution": [int(resolution[0]), int(resolution[1])],
        "consent_scope": consent_scope,
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class ExpansionCandidate:
    cache_key: str
    target_yaw_deg: int
    target_pitch_deg: int
    actual_yaw_deg: float | None
    actual_pitch_deg: float | None
    provider: ProviderId
    model_id: str
    guide_sha256: str
    image_sha256: str
    image_path: str
    cost_usd: float
    status: CandidateStatus = "pending"
    confidence: float = 0.0
    reprojection_error: float | None = None
    appearance_drift: float = 0.0
    duplicate: bool = False
    rejection_reason: str | None = None
    origin: str = "synthetic"
    genuine: bool = False

    def __post_init__(self) -> None:
        if self.origin != "synthetic" or self.genuine is not False:
            raise ExpansionError("Synthetic candidates can never be promoted to genuine/original")
        if self.status not in VALID_STATUSES:
            raise ExpansionError(f"Invalid candidate status: {self.status!r}")


def _strict_json_loads(raw: bytes) -> dict:
    def _reject_const(token: str) -> None:
        raise ExpansionError(f"Invalid non-finite JSON constant: {token}")

    def _no_dups(pairs: list[tuple[str, object]]) -> dict[str, object]:
        out: dict[str, object] = {}
        for k, v in pairs:
            if k in out:
                raise ExpansionError(f"Duplicate JSON key: {k!r}")
            out[k] = v
        return out

    data = json.loads(raw.decode("utf-8"), parse_constant=_reject_const, object_pairs_hook=_no_dups)
    if not isinstance(data, dict):
        raise ExpansionError("Cache metadata must be a JSON object")
    return data


def _bounded_plain_read(path: Path, limit: int) -> bytes:
    if os.path.islink(path) or (hasattr(os, "isjunction") and os.path.isjunction(path)):
        raise ExpansionError("Refusing to read linked cache file")
    st = os.lstat(path)
    if st.st_size < 0 or st.st_size > limit:
        raise ExpansionError("Cache file exceeds size limit")
    data = path.read_bytes()
    if len(data) != st.st_size or len(data) > limit:
        raise ExpansionError("Cache file size changed during read")
    return data


class ExpansionCache:
    """Content-addressed local cache for synthetic candidate images and statuses."""

    def __init__(self, root: Path) -> None:
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def _entry_paths(self, cache_key: str) -> tuple[Path, Path]:
        if not HEX64.match(cache_key):
            raise ExpansionError("Invalid cache key")
        return self.root / f"{cache_key}.json", self.root / f"{cache_key}.png"

    def get(self, cache_key: str) -> ExpansionCandidate | None:
        meta_path, img_path = self._entry_paths(cache_key)
        if not meta_path.is_file() or not img_path.is_file():
            return None
        data = _strict_json_loads(_bounded_plain_read(meta_path, MAX_META_BYTES))
        if data.get("cache_key") != cache_key:
            raise ExpansionError("Cached metadata cache_key mismatch")
        img_bytes = _bounded_plain_read(img_path, MAX_RESPONSE_IMAGE_BYTES)
        if hashlib.sha256(img_bytes).hexdigest() != data.get("image_sha256"):
            raise ExpansionError("Cached candidate image hash mismatch")
        # Always bind image_path to the verified local img_path rather than trusting JSON.
        data["image_path"] = str(img_path)
        return ExpansionCandidate(**data)

    def put(self, candidate: ExpansionCandidate, image_png: bytes | None = None) -> ExpansionCandidate:
        meta_path, img_path = self._entry_paths(candidate.cache_key)
        if image_png is not None:
            if hashlib.sha256(image_png).hexdigest() != candidate.image_sha256:
                raise ExpansionError("Candidate image hash mismatch on cache write")
            tmp_img = img_path.with_suffix(".png.tmp")
            tmp_img.write_bytes(image_png)
            os.replace(tmp_img, img_path)
        elif not img_path.is_file():
            raise ExpansionError("Candidate image missing when updating metadata")
        stored = dataclasses.replace(candidate, image_path=str(img_path))
        tmp_meta = meta_path.with_suffix(".json.tmp")
        tmp_meta.write_text(json.dumps(dataclasses.asdict(stored), indent=2, sort_keys=True), encoding="utf-8")
        os.replace(tmp_meta, meta_path)
        return stored

    def set_status(self, cache_key: str, status: CandidateStatus, reason: str | None = None) -> ExpansionCandidate:
        if status not in VALID_STATUSES:
            raise ExpansionError(f"Invalid candidate status: {status!r}")
        cand = self.get(cache_key)
        if cand is None:
            raise ExpansionError("Cached candidate not found")
        if status == "approved" and (cand.duplicate or cand.status == "rejected" or cand.rejection_reason is not None):
            raise ExpansionError("Rejected or duplicate candidate cannot be approved")
        updated = dataclasses.replace(cand, status=status, rejection_reason=(reason if status == "rejected" else None))
        return self.put(updated)


def expand_missing_bins(
    *,
    asset: cal.ParametricHeadAsset,
    shape: np.ndarray,
    observed_poses: Sequence[tuple[float, float]],
    original_hashes: Sequence[str],
    ref_pngs: Sequence[bytes],
    preset: GridPreset,
    provider: ProviderId,
    broker: ProviderBroker,
    cache: ExpansionCache,
    consent: UploadConsent,
    intr: cal.CameraIntrinsics,
    prompt_base: str = "Consistent studio head portrait matching reference identity",
    seed: int | None = 42,
    max_bins: int = 12,
    pose_estimator: Callable[[bytes], tuple[float | None, float | None]] | None = None,
) -> list[ExpansionCandidate]:
    """Generate and cache only missing yaw/pitch bins; identical repeat incurs zero API calls."""
    grid = pose_grid(preset)
    counts = occupied_pose_bins(observed_poses, grid)
    missing = [b for b, c in counts.items() if c == 0][:max_bins]
    cap = PROVIDER_CAPABILITIES[_validate_provider(provider)]
    results: list[ExpansionCandidate] = []
    for target_yaw, target_pitch in missing:
        guide_png = render_geometry_guide(asset, shape, float(target_yaw), float(target_pitch), intr)
        guide_sha = hashlib.sha256(guide_png).hexdigest()
        prompt = f"{prompt_base}; target yaw {target_yaw} deg, pitch {target_pitch} deg"
        key = expansion_cache_key(
            original_hashes=original_hashes,
            provider=provider,
            model_id=cap.model_id,
            model_version=cap.version,
            prompt=prompt,
            guide_sha256=guide_sha,
            target_yaw_deg=target_yaw,
            target_pitch_deg=target_pitch,
            seed=seed,
            resolution=(intr.width, intr.height),
            consent_scope=consent.scope,
        )
        cached = cache.get(key)
        if cached is not None:
            results.append(cached)
            continue
        img_bytes, cost = broker.generate(
            provider,
            consent,
            prompt=prompt,
            guide_png=guide_png,
            ref_pngs=ref_pngs,
            seed=seed,
            idempotency_key=key[:32],
        )
        actual_yaw, actual_pitch = pose_estimator(img_bytes) if pose_estimator else (float(target_yaw), float(target_pitch))
        img_sha = hashlib.sha256(img_bytes).hexdigest()
        cand = ExpansionCandidate(
            cache_key=key,
            target_yaw_deg=target_yaw,
            target_pitch_deg=target_pitch,
            actual_yaw_deg=actual_yaw,
            actual_pitch_deg=actual_pitch,
            provider=provider,
            model_id=cap.model_id,
            guide_sha256=guide_sha,
            image_sha256=img_sha,
            image_path="",
            cost_usd=cost,
            status="pending",
            confidence=0.0,
        )
        results.append(cache.put(cand, img_bytes))
    return results


# ------------------------------------------------------------------ Stage 17: Scoring, weighting & validation


def _dhash64(rgb: np.ndarray) -> int:
    img = Image.fromarray(rgb, mode="RGB").convert("L").resize((9, 8), Image.Resampling.BILINEAR)
    arr = np.asarray(img, dtype=np.int16)
    bits = arr[:, 1:] > arr[:, :-1]
    val = 0
    for b in bits.ravel():
        val = (val << 1) | int(bool(b))
    return val


def validate_candidate(
    candidate: ExpansionCandidate,
    candidate_rgb: np.ndarray,
    genuine_rgbs: Sequence[np.ndarray],
    *,
    reprojection_error: float = 0.0,
    max_pose_error_deg: float = 15.0,
    max_reproj_error: float = 0.08,
    max_appearance_drift: float = 0.35,
    min_dhash_bits: int = 3,
    cache: ExpansionCache | None = None,
) -> ExpansionCandidate:
    """Score candidate pose, reprojection, appearance drift, and duplicates; auto-reject invalid/drifted candidates."""
    def _reject(reason: str, **updates) -> ExpansionCandidate:
        out = dataclasses.replace(candidate, confidence=0.0, status="rejected", rejection_reason=reason, **updates)
        return cache.put(out) if cache is not None else out

    rgb = np.asarray(candidate_rgb)
    if rgb.ndim != 3 or rgb.shape[2] != 3 or rgb.shape[0] < 8 or rgb.shape[1] < 8 or rgb.dtype != np.uint8:
        return _reject("Candidate image must be non-empty uint8 (H, W, 3)")
    if (candidate.actual_yaw_deg is None or candidate.actual_pitch_deg is None
            or not math.isfinite(candidate.actual_yaw_deg) or not math.isfinite(candidate.actual_pitch_deg)):
        return _reject("Pose unavailable or non-finite on candidate")
    if not (math.isfinite(reprojection_error) and reprojection_error >= 0.0):
        return _reject("Reprojection error must be finite and non-negative")

    dy = abs(((candidate.actual_yaw_deg - candidate.target_yaw_deg + 180.0) % 360.0) - 180.0)
    dp = abs(candidate.actual_pitch_deg - candidate.target_pitch_deg)
    pose_err = math.hypot(dy, dp)

    cand_mean = rgb.astype(np.float64).mean(axis=(0, 1)) / 255.0
    gen_means = [g.astype(np.float64).mean(axis=(0, 1)) / 255.0 for g in genuine_rgbs if np.asarray(g).size > 0]
    drift = min(float(np.linalg.norm(cand_mean - gm)) for gm in gen_means) if gen_means else 1.0
    if not math.isfinite(drift):
        return _reject("Appearance drift is non-finite")

    ch = _dhash64(rgb)
    dup = any((ch ^ _dhash64(g)).bit_count() <= min_dhash_bits for g in genuine_rgbs)

    pose_score = max(0.0, 1.0 - pose_err / max(max_pose_error_deg, 1e-6))
    reproj_score = max(0.0, 1.0 - reprojection_error / max(max_reproj_error, 1e-6))
    app_score = max(0.0, 1.0 - drift / max(max_appearance_drift, 1e-6))
    conf = round(0.4 * pose_score + 0.35 * reproj_score + 0.25 * app_score, 4)

    reason = None
    status: CandidateStatus = candidate.status
    if dup:
        status, reason = "rejected", "Duplicate of genuine observation"
    elif pose_err > max_pose_error_deg:
        status, reason = "rejected", f"Pose error {pose_err:.1f} deg exceeds {max_pose_error_deg:.1f} deg"
    elif reprojection_error > max_reproj_error:
        status, reason = "rejected", f"Reprojection error {reprojection_error:.3f} exceeds {max_reproj_error:.3f}"
    elif drift > max_appearance_drift:
        status, reason = "rejected", f"Appearance drift {drift:.3f} exceeds {max_appearance_drift:.3f}"

    out = dataclasses.replace(
        candidate,
        reprojection_error=float(reprojection_error),
        appearance_drift=drift,
        duplicate=dup,
        confidence=(0.0 if status == "rejected" else conf),
        status=status,
        rejection_reason=reason,
    )
    return cache.put(out) if cache is not None else out


def select_training_views(
    genuine_views: Sequence[tx.FusionView],
    synthetic_items: Sequence[tuple[ExpansionCandidate, tx.FusionView]],
    *,
    max_synthetic_ratio: float = 0.5,
) -> tuple[list[tx.FusionView], list[float]]:
    """Combine genuine views with ONLY approved, non-drifted synthetic views, capped below genuine weight."""
    if not genuine_views or any(not v.genuine for v in genuine_views):
        raise ExpansionError("Genuine training views must all have genuine=True")
    if not (math.isfinite(max_synthetic_ratio) and max_synthetic_ratio >= 0.0):
        raise ExpansionError("max_synthetic_ratio must be finite and non-negative")
    approved: list[tuple[ExpansionCandidate, tx.FusionView]] = []
    for cand, view in synthetic_items:
        if cand.status != "approved" or cand.duplicate or cand.rejection_reason is not None:
            continue
        approved.append((cand, tx.FusionView(view.image_rgb, view.intrinsics, view.extrinsics, view.expression, genuine=False)))

    max_syn = max(0, int(math.floor(len(genuine_views) * max_synthetic_ratio)))
    approved.sort(key=lambda pair: pair[0].confidence, reverse=True)
    approved = approved[:max_syn]

    views = list(genuine_views) + [v for _, v in approved]
    weights = [1.0] * len(genuine_views) + [min(0.35, max(0.05, c.confidence * 0.35)) for c, _ in approved]
    return views, weights


def validate_synthetic_ablation(
    asset: cal.ParametricHeadAsset,
    shape: np.ndarray,
    genuine_train: Sequence[tx.FusionView],
    held_out_genuine: Sequence[tx.FusionView],
    approved_synthetic: Sequence[tuple[ExpansionCandidate, tx.FusionView]],
    *,
    atlas_size: int = 256,
    max_regression_db: float = 0.5,
) -> dict[str, object]:
    """Compare held-out genuine PSNR with genuine-only vs genuine+approved-synthetic; flag regression."""
    if not held_out_genuine or any(not hv.genuine for hv in held_out_genuine):
        raise ExpansionError("held_out_genuine must be non-empty with genuine=True")
    if not (math.isfinite(max_regression_db) and max_regression_db >= 0.0):
        raise ExpansionError("max_regression_db must be finite and non-negative")

    tex_gen = tx.fuse_texture(asset, shape, genuine_train, atlas_size=atlas_size)
    combined_views, weights = select_training_views(genuine_train, approved_synthetic)
    tex_comb = tx.fuse_texture(asset, shape, combined_views, atlas_size=atlas_size, view_weights=weights)

    def score_psnr(tex: tx.Texture) -> float:
        vals = []
        for hv in held_out_genuine:
            ren = tx.render(asset, shape, hv.expression, tex, hv.intrinsics, hv.extrinsics)
            mask = ren["alpha"] > 0.5
            if not mask.any():
                raise ExpansionError("Held-out view covers zero foreground pixels")
            pred = tx.linear_to_srgb(ren["rgb"])
            diff = pred.astype(np.float64)[mask] - hv.image_rgb.astype(np.float64)[mask]
            mse = float(np.mean(diff * diff))
            vals.append(10.0 * math.log10(255.0**2 / max(mse, 1e-6)))
        return float(np.mean(vals))

    psnr_gen = score_psnr(tex_gen)
    psnr_comb = score_psnr(tex_comb)
    regressed = (psnr_gen - psnr_comb) > max_regression_db
    return {
        "genuine_only_psnr_db": round(psnr_gen, 3),
        "with_synthetic_psnr_db": round(psnr_comb, 3),
        "delta_db": round(psnr_comb - psnr_gen, 3),
        "regressed": regressed,
        "synthetic_used": len(combined_views) - len(genuine_train),
    }
