"""Read-only local discovery. Emits a JSON inventory without credentials or paths."""

import ctypes
import json
import os
import platform
import shutil
import subprocess


def command(args):
    try:
        result = subprocess.run(args, capture_output=True, text=True, timeout=15, check=False)
        lines = result.stdout.strip().splitlines()
        return {"exit_code": result.returncode, "output": lines[0] if lines else None}
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"error": type(exc).__name__}


def windows_memory():
    if os.name != "nt":
        return None

    class MemoryStatus(ctypes.Structure):
        _fields_ = [
            ("length", ctypes.c_ulong), ("load", ctypes.c_ulong),
            ("total_physical", ctypes.c_ulonglong), ("available_physical", ctypes.c_ulonglong),
            ("total_pagefile", ctypes.c_ulonglong), ("available_pagefile", ctypes.c_ulonglong),
            ("total_virtual", ctypes.c_ulonglong), ("available_virtual", ctypes.c_ulonglong),
            ("available_extended_virtual", ctypes.c_ulonglong),
        ]

    status = MemoryStatus()
    status.length = ctypes.sizeof(status)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
        return None
    return status.total_physical


def main():
    versions = {
        "codex": ["codex", "--version"], "claude": ["claude", "--version"],
        "agy": ["agy", "--version"], "git": ["git", "--version"],
        "python": ["python", "--version"], "node": ["node", "--version"],
        "rustc": ["rustc", "--version"], "cargo": ["cargo", "--version"],
        "ffmpeg": ["ffmpeg", "-version"], "ffprobe": ["ffprobe", "-version"],
        "nvidia-smi": ["nvidia-smi", "--query-gpu=name,driver_version,memory.total", "--format=csv,noheader"],
    }
    disk = shutil.disk_usage(".")
    report = {
        "os": platform.platform(),
        "processor": platform.processor(),
        "logical_cpus": os.cpu_count(),
        "physical_memory_bytes": windows_memory(),
        "workspace_disk_bytes": {"total": disk.total, "free": disk.free},
        "tools": {name: command(args) for name, args in versions.items()},
        "path_presence": {name: bool(shutil.which(name)) for name in
                          ("py", "npm", "gemini", "playwright", "uv", "cmake", "cl",
                           "msbuild", "nsys", "osv-scanner", "syft")},
    }
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
