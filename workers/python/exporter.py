"""Stages 31 & 34: Resumable FFmpeg/FFprobe video export, VFR/PTS handling, NVENC probe, batch queue, and recovery."""

from __future__ import annotations

import hashlib
import json
import math
import os
import shutil
import subprocess
import tempfile
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterator, Literal, Sequence

import numpy as np

ExportCodec = Literal["h264-mp4", "hevc-mp4", "prores-mov"]
VALID_CODECS = ("h264-mp4", "hevc-mp4", "prores-mov")


class ExportError(RuntimeError):
    """Raised on invalid export config, disk shortage, cancellation, or ffprobe verification failure."""


class ExportCancelled(ExportError):
    """Raised when an export job is cancelled cleanly at a segment boundary."""


def _is_link(path: Path) -> bool:
    return os.path.islink(path) or (hasattr(os, "isjunction") and os.isjunction(path))


def _reject_links(path: Path) -> None:
    for p in (path, *path.parents):
        if _is_link(p):
            raise ExportError("Refusing to access linked path during export")
    if path.exists():
        res = path.resolve()
        for p in (res, *res.parents):
            if _is_link(p):
                raise ExportError("Refusing to access resolved linked path during export")


def _sha256_file(path: Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def _segment_frames_hash(frames: Sequence[np.ndarray]) -> str:
    h = hashlib.sha256()
    for fr in frames:
        arr = np.asarray(fr)
        h.update(arr.shape.__repr__().encode("ascii"))
        h.update(memoryview(np.ascontiguousarray(arr)))
    return h.hexdigest()


@dataclass(frozen=True)
class ExportConfig:
    output_path: Path
    codec: ExportCodec = "h264-mp4"
    width: int = 640
    height: int = 480
    fps: float = 24.0
    vfr_pts_s: tuple[float, ...] = ()
    audio_source: Path | None = None
    preview_mode: bool = False
    prefer_nvenc: bool = False
    segment_frames: int = 60
    min_free_bytes: int = 32 * 1024 * 1024

    def __post_init__(self) -> None:
        if self.codec not in VALID_CODECS:
            raise ExportError(f"Unsupported codec: {self.codec!r}")
        if type(self.width) is not int or type(self.height) is not int or self.width <= 0 or self.height <= 0:
            raise ExportError("Export dimensions must be positive integers")
        if self.width % 2 != 0 or self.height % 2 != 0:
            raise ExportError("Export width and height must be even for YUV420 encoding")
        if not (math.isfinite(self.fps) and self.fps > 0.0):
            raise ExportError("fps must be finite and positive")
        if type(self.segment_frames) is not int or self.segment_frames < 1:
            raise ExportError("segment_frames must be >= 1")
        if type(self.min_free_bytes) is not int or self.min_free_bytes < 0:
            raise ExportError("min_free_bytes must be non-negative")
        if self.vfr_pts_s:
            if (any(not math.isfinite(t) for t in self.vfr_pts_s) or self.vfr_pts_s[0] < 0.0
                    or any(b <= a for a, b in zip(self.vfr_pts_s, self.vfr_pts_s[1:]))):
                raise ExportError("vfr_pts_s must be finite, non-negative, and strictly increasing")


@dataclass(frozen=True)
class ExportProbeResult:
    ffmpeg_available: bool
    ffprobe_available: bool
    gpl_build: bool
    nvenc_h264_usable: bool
    nvenc_hevc_usable: bool
    software_h264_usable: bool
    software_hevc_usable: bool
    prores_usable: bool


@dataclass(frozen=True)
class ExportResult:
    output_path: Path
    encoder_used: str
    frame_count: int
    duration_s: float
    has_audio: bool
    resumed_segments: int
    total_segments: int
    ffprobe_verified: bool
    sha256: str


def probe_export_capabilities(*, ffmpeg_bin: str = "ffmpeg", ffprobe_bin: str = "ffprobe") -> ExportProbeResult:
    """Detect FFmpeg/FFprobe build flags and verify NVENC vs software encoder usability."""
    try:
        ver = subprocess.run([ffmpeg_bin, "-version"], capture_output=True, text=True, timeout=10)
        enc = subprocess.run([ffmpeg_bin, "-hide_banner", "-encoders"], capture_output=True, text=True, timeout=10)
        prb = subprocess.run([ffprobe_bin, "-version"], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return ExportProbeResult(False, False, False, False, False, False, False, False)

    ffmpeg_ok = ver.returncode == 0
    ffprobe_ok = prb.returncode == 0
    gpl = "--enable-gpl" in ver.stdout
    enc_text = enc.stdout if enc.returncode == 0 else ""

    def _smoke_encoder(name: str, extra: list[str] = ()) -> bool:
        if name not in enc_text:
            return False
        cmd = [
            ffmpeg_bin, "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "256x256", "-r", "24",
            "-i", "pipe:0", "-frames:v", "2", "-c:v", name, *extra, "-f", "null", "-",
        ]
        try:
            res = subprocess.run(cmd, input=b"\x80" * (256 * 256 * 3 * 2), capture_output=True, timeout=15)
            return res.returncode == 0
        except (OSError, subprocess.SubprocessError):
            return False

    return ExportProbeResult(
        ffmpeg_available=ffmpeg_ok,
        ffprobe_available=ffprobe_ok,
        gpl_build=gpl,
        nvenc_h264_usable=_smoke_encoder("h264_nvenc") if ffmpeg_ok else False,
        nvenc_hevc_usable=_smoke_encoder("hevc_nvenc") if ffmpeg_ok else False,
        software_h264_usable=_smoke_encoder("libx264") if ffmpeg_ok else False,
        software_hevc_usable=_smoke_encoder("libx265") if ffmpeg_ok else False,
        prores_usable=_smoke_encoder("prores_ks", ["-pix_fmt", "yuv422p10le"]) if ffmpeg_ok else False,
    )


def verify_exported_video(
    video_path: Path,
    *,
    expected_frames: int,
    expected_width: int | None = None,
    expected_height: int | None = None,
    expect_audio: bool = False,
    expected_vfr_pts_s: Sequence[float] = (),
    ffprobe_bin: str = "ffprobe",
) -> dict[str, object]:
    """Verify exported media container, dimensions, stream count, strict monotonic PTS, and audio via ffprobe."""
    p = Path(video_path)
    _reject_links(p)
    if not p.is_file() or p.stat().st_size == 0:
        raise ExportError("Exported video file is missing or empty")
    safe_p = str(p.resolve())

    try:
        proc = subprocess.run(
            [ffprobe_bin, "-v", "error", "-show_entries", "stream=codec_type,codec_name,width,height:format=duration",
             "-of", "json", safe_p],
            capture_output=True, text=True, timeout=30,
        )
        if proc.returncode != 0:
            raise ExportError(f"ffprobe failed (exit {proc.returncode})")
        data = json.loads(proc.stdout or "{}")
        streams = data.get("streams", [])
        v_streams = [s for s in streams if s.get("codec_type") == "video"]
        a_streams = [s for s in streams if s.get("codec_type") == "audio"]
        if not v_streams:
            raise ExportError("Exported file has no video stream")
        if expect_audio and not a_streams:
            raise ExportError("Expected audio stream missing in exported file")
        vw = v_streams[0].get("width")
        vh = v_streams[0].get("height")
        if expected_width is not None and vw != expected_width:
            raise ExportError(f"Video width {vw} != expected {expected_width}")
        if expected_height is not None and vh != expected_height:
            raise ExportError(f"Video height {vh} != expected {expected_height}")

        c_proc = subprocess.run(
            [ffprobe_bin, "-v", "error", "-select_streams", "v:0",
             "-show_entries", "frame=pts_time", "-of", "json", safe_p],
            capture_output=True, text=True, timeout=30,
        )
        if c_proc.returncode != 0:
            raise ExportError("ffprobe frame PTS check failed")
        c_data = json.loads(c_proc.stdout or "{}")
        frames_meta = c_data.get("frames", [])
        if len(frames_meta) != expected_frames:
            raise ExportError(f"Exported frame count {len(frames_meta)} != expected {expected_frames}")
        pts: list[float] = []
        for f in frames_meta:
            raw = f.get("pts_time")
            if raw is None or str(raw).strip().upper() == "N/A":
                raise ExportError("Exported frame missing valid pts_time")
            t = float(raw)
            if not math.isfinite(t):
                raise ExportError("Non-finite PTS in exported video")
            if pts and t <= pts[-1]:
                raise ExportError("Non-strictly-increasing PTS in exported video")
            pts.append(t)

        if expected_vfr_pts_s:
            if len(pts) != len(expected_vfr_pts_s):
                raise ExportError("VFR PTS count mismatch")
            base_pts = pts[0] - expected_vfr_pts_s[0]
            for obs_t, exp_t in zip(pts, expected_vfr_pts_s):
                if abs((obs_t - base_pts) - exp_t) > 0.02:
                    raise ExportError(f"VFR timestamp drift: observed {obs_t - base_pts:.4f}s vs {exp_t:.4f}s")

        raw_dur = data.get("format", {}).get("duration")
        dur = float(raw_dur) if (raw_dur is not None and str(raw_dur).upper() != "N/A") else (pts[-1] - pts[0] if len(pts) >= 2 else 0.0)
    except ExportError:
        raise
    except (OSError, subprocess.SubprocessError, json.JSONDecodeError, TypeError, ValueError, KeyError) as exc:
        raise ExportError(f"ffprobe verification failed: {exc}") from exc

    return {
        "frame_count": len(pts),
        "duration_s": round(dur, 4),
        "has_audio": bool(a_streams),
        "video_codec": v_streams[0].get("codec_name"),
    }


def decode_video_frames(video_path: Path, *, max_frames: int = 300, ffmpeg_bin: str = "ffmpeg", ffprobe_bin: str = "ffprobe") -> tuple[list[np.ndarray], list[float]]:
    """Decode video frames via FFmpeg pipe together with ffprobe PTS timestamps."""
    if type(max_frames) is not int or max_frames < 1:
        raise ExportError("max_frames must be >= 1")
    p = Path(video_path)
    _reject_links(p)
    if not p.is_file():
        raise ExportError("Input video does not exist")
    safe_p = str(p.resolve())
    try:
        prb = subprocess.run(
            [ffprobe_bin, "-v", "error", "-select_streams", "v:0",
             "-read_intervals", f"%+#{max_frames}",
             "-show_entries", "stream=width,height:frame=best_effort_timestamp_time,pts_time", "-of", "json", safe_p],
            capture_output=True, text=True, timeout=30,
        )
        if prb.returncode != 0:
            raise ExportError(f"ffprobe failed on input video (exit {prb.returncode})")
        info = json.loads(prb.stdout or "{}")
        v_streams = info.get("streams", [])
        if not v_streams:
            raise ExportError("Input video has no video stream")
        w, h = int(v_streams[0]["width"]), int(v_streams[0]["height"])
        if w <= 0 or h <= 0 or w * h > 33_177_600:
            raise ExportError("Input video dimensions exceed safe decode limits")
        pts: list[float] = []
        for f in info.get("frames", [])[:max_frames]:
            raw = f.get("best_effort_timestamp_time")
            if raw is None or str(raw).strip().upper() == "N/A":
                raw = f.get("pts_time")
            if raw is None or str(raw).strip().upper() == "N/A":
                raise ExportError("Input video frame missing valid timestamp")
            t = float(raw)
            if not math.isfinite(t):
                raise ExportError("Input video has non-finite timestamp")
            pts.append(t)
        if not pts:
            raise ExportError("Input video contains no decodable frames")
    except ExportError:
        raise
    except (OSError, subprocess.SubprocessError, json.JSONDecodeError, TypeError, ValueError, KeyError) as exc:
        raise ExportError(f"Failed to probe input video: {exc}") from exc

    frame_bytes = w * h * 3
    proc = subprocess.Popen(
        [ffmpeg_bin, "-v", "error", "-i", safe_p, "-frames:v", str(len(pts)), "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1"],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    )
    out_frames: list[np.ndarray] = []
    try:
        assert proc.stdout is not None
        while len(out_frames) < len(pts):
            buf = proc.stdout.read(frame_bytes)
            if len(buf) < frame_bytes:
                break
            out_frames.append(np.frombuffer(buf, dtype=np.uint8).reshape(h, w, 3).copy())
        _, stderr = proc.communicate(timeout=30)
    except Exception as exc:
        proc.kill()
        proc.wait()
        raise ExportError(f"FFmpeg decode interrupted: {exc}") from exc
    if proc.returncode != 0 or len(out_frames) != len(pts):
        raise ExportError(f"FFmpeg decode failed: {stderr.decode('utf-8', 'replace')[-200:]}")
    return out_frames, pts


def iter_video_frames(video_path: Path, width: int, height: int, *, ffmpeg_bin: str = "ffmpeg") -> Iterator[np.ndarray]:
    """Stream every decoded frame scaled to width x height; passthrough keeps one output frame per source frame (VFR)."""
    if type(width) is not int or type(height) is not int or width <= 0 or height <= 0:
        raise ExportError("Decode dimensions must be positive integers")
    p = Path(video_path)
    _reject_links(p)
    if not p.is_file():
        raise ExportError("Input video does not exist")
    proc = subprocess.Popen(
        [ffmpeg_bin, "-nostdin", "-v", "error", "-i", str(p.resolve()), "-map", "0:v:0", "-an",
         "-vf", f"scale={width}:{height}", "-fps_mode", "passthrough", "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1"],
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
    )
    n = width * height * 3
    try:
        assert proc.stdout is not None
        while len(buf := proc.stdout.read(n)) == n:
            yield np.frombuffer(buf, dtype=np.uint8).reshape(height, width, 3)
    finally:
        proc.kill()
        proc.wait()
        proc.stdout.close()  # type: ignore[union-attr]


def _probe_audio_source(audio_path: Path, ffprobe_bin: str) -> str:
    """Validate audio_source upfront and return its codec_name."""
    _reject_links(audio_path)
    if not audio_path.is_file():
        raise ExportError("audio_source file does not exist")
    try:
        proc = subprocess.run(
            [ffprobe_bin, "-v", "error", "-select_streams", "a:0",
             "-show_entries", "stream=codec_name", "-of", "json", str(audio_path.resolve())],
            capture_output=True, text=True, timeout=15,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise ExportError(f"audio_source probe failed: {exc}") from exc
    if proc.returncode != 0:
        raise ExportError("audio_source is unreadable or corrupt")
    try:
        streams = json.loads(proc.stdout or "{}").get("streams", [])
    except json.JSONDecodeError as exc:
        raise ExportError("Invalid ffprobe JSON for audio_source") from exc
    if not streams or not streams[0].get("codec_name"):
        raise ExportError("audio_source contains no valid audio stream")
    return str(streams[0]["codec_name"])


def _select_encoder(cfg: ExportConfig, caps: ExportProbeResult) -> tuple[str, list[str]]:
    nvenc_size_ok = cfg.width >= 256 and cfg.height >= 256
    if cfg.codec == "prores-mov":
        if not caps.prores_usable:
            raise ExportError("prores_ks encoder is unavailable")
        prof = "0" if cfg.preview_mode else "3"
        return "prores_ks", ["-c:v", "prores_ks", "-profile:v", prof, "-pix_fmt", "yuv422p10le"]
    if cfg.codec == "hevc-mp4":
        if cfg.prefer_nvenc and caps.nvenc_hevc_usable and nvenc_size_ok:
            return "hevc_nvenc", ["-c:v", "hevc_nvenc", "-preset", ("p1" if cfg.preview_mode else "p5"), "-pix_fmt", "yuv420p"]
        if not caps.software_hevc_usable:
            raise ExportError("Neither hevc_nvenc nor libx265 is usable")
        return "libx265", ["-c:v", "libx265", "-preset", ("ultrafast" if cfg.preview_mode else "medium"),
                           "-x265-params", "bframes=0", "-crf", ("24" if cfg.preview_mode else "18"), "-pix_fmt", "yuv420p"]
    if cfg.prefer_nvenc and caps.nvenc_h264_usable and nvenc_size_ok:
        return "h264_nvenc", ["-c:v", "h264_nvenc", "-preset", ("p1" if cfg.preview_mode else "p5"), "-pix_fmt", "yuv420p"]
    if not caps.software_h264_usable:
        raise ExportError("Neither h264_nvenc nor libx264 is usable")
    # Intra-only / low-latency GOP in export segments prevents concat edit-list B-frame PTS shifts.
    return "libx264", ["-c:v", "libx264", "-preset", ("ultrafast" if cfg.preview_mode else "medium"),
                       "-bf", "0", "-crf", ("24" if cfg.preview_mode else "18"), "-pix_fmt", "yuv420p"]


def _encode_segment(
    frames: Sequence[np.ndarray],
    seg_path: Path,
    cfg: ExportConfig,
    enc_args: list[str],
    ffmpeg_bin: str,
    seg_pts_s: Sequence[float] | None = None,
) -> None:
    if not frames:
        raise ExportError("Cannot encode empty segment")
    tmp_seg = seg_path.with_name(f"tmp_{seg_path.name}")
    vf_parts = ["scale=in_range=full:out_range=tv:out_color_matrix=bt709"]
    input_rate = f"{cfg.fps}"
    extra_rate_args: list[str] = []

    if seg_pts_s:
        # Express per-frame PTS in millisecond timebase relative to segment start.
        # At input rate 1000 fps, N == 0, 1, ... and TB == 0.001s; escape commas inside eq().
        input_rate = "1000"
        base_t = seg_pts_s[0]
        terms = "+".join(f"eq(N\\,{k})*{int(round((t - base_t) * 1000.0))}" for k, t in enumerate(seg_pts_s))
        vf_parts.insert(0, f"setpts=({terms})")
        extra_rate_args = ["-fps_mode", "passthrough", "-video_track_timescale", "1000"] if cfg.codec != "prores-mov" else ["-fps_mode", "passthrough"]

    cmd = [
        # -loglevel error keeps unread stderr small; encoder chatter (x265) otherwise fills the pipe and deadlocks stdin writes.
        ffmpeg_bin, "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
        "-s", f"{cfg.width}x{cfg.height}", "-r", input_rate,
        "-i", "pipe:0",
        "-vf", ",".join(vf_parts),
        *extra_rate_args,
        *enc_args,
        "-color_primaries", "bt709", "-color_trc", "iec61966-2-1", "-colorspace", "bt709",
        str(tmp_seg),
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    try:
        assert proc.stdin is not None
        for fr in frames:
            arr = np.asarray(fr)
            if arr.dtype != np.uint8 or arr.shape != (cfg.height, cfg.width, 3):
                raise ExportError(f"Frame shape/dtype mismatch: expected ({cfg.height}, {cfg.width}, 3) uint8")
            proc.stdin.write(np.ascontiguousarray(arr).tobytes())
        proc.stdin.close()
        _, stderr = proc.communicate(timeout=120)
    except Exception as exc:
        proc.kill()
        proc.wait()
        tmp_seg.unlink(missing_ok=True)
        if isinstance(exc, ExportError):
            raise
        raise ExportError(f"Segment streaming failed: {exc}") from exc
    if proc.returncode != 0:
        tmp_seg.unlink(missing_ok=True)
        raise ExportError(f"Segment encode failed (exit {proc.returncode}): {stderr.decode('utf-8', 'replace')[-240:]}")
    os.replace(tmp_seg, seg_path)


def _concat_escape(path: Path) -> str:
    s = path.resolve().as_posix()
    if "\n" in s or "\r" in s:
        raise ExportError("Newline characters in file paths are forbidden")
    return s.replace("'", "'\\''")


def export_video_atomic(
    frames: Sequence[np.ndarray],
    cfg: ExportConfig,
    *,
    checkpoint_dir: Path | None = None,
    cancel_event: threading.Event | None = None,
    progress_cb: Callable[[int, int], None] | None = None,
    on_segment_done: Callable[[int], None] | None = None,
    ffmpeg_bin: str = "ffmpeg",
    ffprobe_bin: str = "ffprobe",
) -> ExportResult:
    """Encode frames in resumable segments, attach optional audio, verify with ffprobe, and publish atomically."""
    if not frames:
        raise ExportError("Export requires at least one frame")
    total = len(frames)
    if cfg.vfr_pts_s and len(cfg.vfr_pts_s) != total:
        raise ExportError(f"vfr_pts_s length ({len(cfg.vfr_pts_s)}) != frames length ({total})")

    if not str(cfg.output_path).strip():
        raise ExportError("output_path cannot be empty")
    out_path = Path(cfg.output_path)
    _reject_links(out_path)
    if out_path.is_dir():
        raise ExportError("output_path cannot be an existing directory")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    _reject_links(out_path)

    free = shutil.disk_usage(out_path.parent).free
    if free < cfg.min_free_bytes:
        raise ExportError(f"Insufficient disk space ({free} B free < {cfg.min_free_bytes} B required)")

    audio_codec: str | None = None
    if cfg.audio_source is not None:
        audio_codec = _probe_audio_source(Path(cfg.audio_source), ffprobe_bin)

    caps = probe_export_capabilities(ffmpeg_bin=ffmpeg_bin, ffprobe_bin=ffprobe_bin)
    if not caps.ffmpeg_available or not caps.ffprobe_available:
        raise ExportError("FFmpeg or FFprobe unavailable")

    enc_name, enc_args = _select_encoder(cfg, caps)
    ext = ".mov" if cfg.codec == "prores-mov" else ".mp4"
    ranges = [(i, min(i + cfg.segment_frames, total)) for i in range(0, total, cfg.segment_frames)]

    own_tmp = checkpoint_dir is None
    ckpt = Path(tempfile.mkdtemp(dir=out_path.parent, prefix=".chehra_export_")) if own_tmp else Path(checkpoint_dir)
    _reject_links(ckpt)
    ckpt.mkdir(parents=True, exist_ok=True)
    _reject_links(ckpt)
    state_file = ckpt / "export_state.json"

    try:
        sig_cfg = {
            "codec": cfg.codec, "width": cfg.width, "height": cfg.height, "fps": cfg.fps,
            "preview_mode": cfg.preview_mode, "prefer_nvenc": cfg.prefer_nvenc,
            "segment_frames": cfg.segment_frames, "total_frames": total,
            "vfr_pts_s": list(cfg.vfr_pts_s),
        }
        completed: dict[str, dict[str, str]] = {}
        if state_file.is_file():
            _reject_links(state_file)
            try:
                state = json.loads(state_file.read_text(encoding="utf-8"))
                if isinstance(state, dict) and state.get("config") == sig_cfg and isinstance(state.get("completed"), dict):
                    completed = dict(state["completed"])
            except (json.JSONDecodeError, OSError, TypeError, ValueError):
                completed = {}

        resumed_count = 0
        seg_paths: list[Path] = []
        done_frames = 0
        for seg_idx, (s0, s1) in enumerate(ranges):
            if cancel_event is not None and cancel_event.is_set():
                raise ExportCancelled("Export cancelled before segment start")
            seg_name = f"seg_{seg_idx:04d}{ext}"
            seg_path = ckpt / seg_name
            _reject_links(seg_path)
            seg_paths.append(seg_path)
            seg_slice = frames[s0:s1]
            in_hash = _segment_frames_hash(seg_slice)
            meta = completed.get(seg_name)
            if (isinstance(meta, dict) and meta.get("input_hash") == in_hash and seg_path.is_file()
                    and _sha256_file(seg_path) == meta.get("file_hash")):
                resumed_count += 1
                done_frames += (s1 - s0)
                if progress_cb:
                    progress_cb(done_frames, total)
                continue

            if shutil.disk_usage(ckpt).free < cfg.min_free_bytes:
                raise ExportError("Disk space dropped below safety threshold during export")

            seg_pts = cfg.vfr_pts_s[s0:s1] if cfg.vfr_pts_s else None
            _encode_segment(seg_slice, seg_path, cfg, enc_args, ffmpeg_bin, seg_pts_s=seg_pts)
            completed[seg_name] = {"input_hash": in_hash, "file_hash": _sha256_file(seg_path)}
            tmp_state = state_file.with_suffix(".json.tmp")
            _reject_links(tmp_state)
            tmp_state.write_text(json.dumps({"config": sig_cfg, "completed": completed}, indent=2), encoding="utf-8")
            os.replace(tmp_state, state_file)

            done_frames += (s1 - s0)
            if progress_cb:
                progress_cb(done_frames, total)
            if on_segment_done:
                on_segment_done(seg_idx)

        if cancel_event is not None and cancel_event.is_set():
            raise ExportCancelled("Export cancelled before final mux")
        if shutil.disk_usage(out_path.parent).free < cfg.min_free_bytes:
            raise ExportError("Insufficient disk space at destination before final mux")

        concat_lines: list[str] = []
        for idx, p in enumerate(seg_paths):
            concat_lines.append(f"file '{_concat_escape(p)}'")
            if cfg.vfr_pts_s:
                s0, s1 = ranges[idx]
                next_t = cfg.vfr_pts_s[s1] if s1 < total else (cfg.vfr_pts_s[-1] + 1.0 / cfg.fps)
                concat_lines.append(f"duration {max(0.001, next_t - cfg.vfr_pts_s[s0]):.6f}")
        concat_list = ckpt / "concat.txt"
        _reject_links(concat_list)
        concat_list.write_text("\n".join(concat_lines) + "\n", encoding="utf-8")

        tmp_out = out_path.with_name(f".tmp_{out_path.stem}{ext}")
        _reject_links(tmp_out)
        try:
            mux_cmd = [ffmpeg_bin, "-y", "-f", "concat", "-safe", "0", "-i", str(concat_list.resolve())]
            if audio_codec is not None and cfg.audio_source is not None:
                passthrough_ok = (cfg.codec != "prores-mov" and audio_codec in ("aac", "mp3")) or (
                    cfg.codec == "prores-mov" and (audio_codec.startswith("pcm_") or audio_codec == "aac")
                )
                a_enc = "copy" if passthrough_ok else "aac"
                mux_cmd += ["-i", str(Path(cfg.audio_source).resolve()), "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", a_enc]
            else:
                mux_cmd += ["-c", "copy"]
            mux_cmd.append(str(tmp_out.resolve()))
            mux_proc = subprocess.run(mux_cmd, capture_output=True, timeout=120)
            if mux_proc.returncode != 0:
                raise ExportError(f"Mux failed (exit {mux_proc.returncode}): {mux_proc.stderr.decode('utf-8', 'replace')[:200]}")

            verified = verify_exported_video(
                tmp_out,
                expected_frames=total,
                expected_width=cfg.width,
                expected_height=cfg.height,
                expect_audio=(audio_codec is not None),
                expected_vfr_pts_s=cfg.vfr_pts_s,
                ffprobe_bin=ffprobe_bin,
            )
            if cancel_event is not None and cancel_event.is_set():
                raise ExportCancelled("Export cancelled before atomic publish")
            digest = _sha256_file(tmp_out)
            os.replace(tmp_out, out_path)
        finally:
            tmp_out.unlink(missing_ok=True)

        return ExportResult(
            output_path=out_path,
            encoder_used=enc_name,
            frame_count=int(verified["frame_count"]),
            duration_s=float(verified["duration_s"]),
            has_audio=bool(verified["has_audio"]),
            resumed_segments=resumed_count,
            total_segments=len(ranges),
            ffprobe_verified=True,
            sha256=digest,
        )
    finally:
        if own_tmp:
            shutil.rmtree(ckpt, ignore_errors=True)


class ExportBatchQueue:
    """Persistent batch export queue supporting reboot/crash recovery without duplicate execution."""

    def __init__(self, state_path: Path) -> None:
        self.state_path = Path(state_path)
        _reject_links(self.state_path)
        self.jobs: list[dict] = []
        if self.state_path.is_file():
            try:
                loaded = json.loads(self.state_path.read_text(encoding="utf-8"))
                if not isinstance(loaded, list) or not all(
                    isinstance(j, dict) and isinstance(j.get("job_id"), str) and isinstance(j.get("status"), str)
                    for j in loaded
                ):
                    raise ValueError("Invalid batch queue schema")
                self.jobs = loaded
            except (json.JSONDecodeError, OSError, ValueError) as exc:
                backup = self.state_path.with_name(f"{self.state_path.stem}.corrupt{self.state_path.suffix}")
                try:
                    os.replace(self.state_path, backup)
                except OSError:
                    pass
                raise ExportError(f"Batch queue state is corrupt (preserved as {backup.name}): {exc}") from exc

    def _save(self) -> None:
        _reject_links(self.state_path)
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.state_path.with_suffix(".json.tmp")
        _reject_links(tmp)
        tmp.write_text(json.dumps(self.jobs, indent=2), encoding="utf-8")
        os.replace(tmp, self.state_path)

    def enqueue(self, job_id: str, output_path: str, codec: ExportCodec) -> None:
        if any(j["job_id"] == job_id for j in self.jobs):
            raise ExportError(f"Duplicate job_id: {job_id}")
        self.jobs.append({"job_id": job_id, "output_path": output_path, "codec": codec, "status": "queued"})
        self._save()

    def mark_done(self, job_id: str, sha256: str) -> None:
        for j in self.jobs:
            if j["job_id"] == job_id:
                j["status"] = "completed"
                j["sha256"] = sha256
                self._save()
                return
        raise ExportError(f"Unknown job_id: {job_id}")

    def pending_jobs(self) -> list[dict]:
        return [j for j in self.jobs if j["status"] != "completed"]
