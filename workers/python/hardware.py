"""Run with python -m workers.python.hardware from the repository root."""

import argparse
import json
import os
import platform
import re
import shutil
import subprocess
import tempfile
from contextlib import contextmanager
from pathlib import Path

from scripts.probe_environment import windows_memory

from .cuda_driver import CudaDevice
from .scheduler import CudaOutOfMemory, Scheduler, Stage

VIDEO_CODECS = {"h264", "hevc", "av1", "vp9", "libx264", "libx265", "libaom-av1",
                "h264_nvenc", "hevc_nvenc", "av1_nvenc", "h264_qsv", "hevc_qsv", "av1_qsv"}
SAMPLE = bytes([165]) * 16


def command(program: str, *args: str) -> tuple[int | None, str]:
    executable = shutil.which(program)
    if not executable:
        return None, "not_found"
    try:
        result = subprocess.run([executable, *args], capture_output=True, text=True,
                                errors="replace", timeout=15, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return None, type(exc).__name__
    return result.returncode, result.stdout


def processor_name() -> str:
    if os.name == "nt":
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                                r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as key:
                return str(winreg.QueryValueEx(key, "ProcessorNameString")[0]).strip()
        except OSError:
            pass
    return platform.processor() or platform.machine()


def codec_capabilities() -> dict:
    report = {}
    for flag in ("encoders", "decoders", "hwaccels"):
        status, output = command("ffmpeg", "-hide_banner", f"-{flag}")
        if flag == "hwaccels":
            values = [v.strip() for v in output.splitlines() if re.fullmatch(r"[a-z0-9_]+", v.strip())]
        else:
            values = [name for name in re.findall(r"^\s*V\S{5}\s+(\S+)", output, re.MULTILINE)
                      if name in VIDEO_CODECS]
        report[flag] = {"exit_code": status, "advertised": sorted(set(values)) if status == 0 else []}
    return report


def scheduler_probe() -> dict:
    device = None
    cuda = {"status": "unavailable", "reason": None, "device": None,
            "free_bytes": None, "total_bytes": None}
    try:
        device = CudaDevice()
        cuda["device"] = device.name()
        cuda["free_bytes"], cuda["total_bytes"] = device.memory()
    except (OSError, CudaOutOfMemory) as exc:
        cuda["reason"] = str(exc)
        device = None

    @contextmanager
    def load_cpu():
        def work(path, checkpoint):
            checkpoint()
            path.write_bytes(SAMPLE)
        yield work

    @contextmanager
    def load_cuda():
        assert device is not None
        with device.context():
            def work(path, checkpoint):
                checkpoint()
                data = device.transfer_sample()
                if data != SAMPLE:
                    raise OSError("CUDA sample copy mismatch")
                path.write_bytes(data)
            yield work

    with tempfile.TemporaryDirectory(prefix="chehra-hardware-") as raw:
        path = Path(raw) / "sample.bin"
        scheduler = Scheduler(1, cuda_free_bytes=lambda: cuda["free_bytes"],
                              vram_limit_bytes=1024**2, reserve_bytes=64 * 1024**2)
        job = scheduler.submit(Stage(load_cpu, load_cuda, len(SAMPLE)), path)
        scheduler.run_next()
        verified = path.is_file() and path.read_bytes() == SAMPLE
        if job.backend == "cuda":
            cuda["status"] = "driver_sample_verified" if verified else "driver_sample_failed"
        return {"cuda": cuda, "cpu": "available", "backend": job.backend, "status": job.status,
                "downgrade": job.downgrade, "failure": job.failure, "sample_verified": verified,
                "pinned_memory": "not_measured", "async_transfer": "not_measured"}


def probe(disk_path: Path) -> dict:
    disk = shutil.disk_usage(disk_path)
    code, output = command("nvidia-smi", "--query-gpu=name,driver_version,memory.total,memory.free",
                           "--format=csv,noheader,nounits")
    return {
        "system": platform.system(),
        "cpu": {"model": processor_name(), "logical_processors": os.cpu_count()},
        "installed_ram_bytes": windows_memory(),
        "disk_bytes": {"total": disk.total, "free": disk.free},
        "nvidia_smi": {"exit_code": code, "rows_name_driver_total_free_mib": output.strip().splitlines()
                       if code == 0 else []},
        "ffmpeg_advertised": codec_capabilities(),
        "scheduler_sample": scheduler_probe(),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--disk-path", type=Path, default=Path.cwd(), help="probe storage at this path")
    args = parser.parse_args()
    try:
        report = probe(args.disk_path)
    except OSError as exc:
        parser.exit(1, f"hardware probe failed: {type(exc).__name__}\n")
    print(json.dumps(report, indent=2))
    return 0 if report["scheduler_sample"]["sample_verified"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
