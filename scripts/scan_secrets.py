"""Scan tracked text for common credential formats without printing matches."""
import re
import subprocess
import sys
from pathlib import Path

PATTERNS = [
    re.compile(rb"-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----"),
    re.compile(rb"\bgh[pousr]_[A-Za-z0-9]{36,255}\b"),
    re.compile(rb"\bgithub_pat_[A-Za-z0-9_]{50,255}\b"),
    re.compile(rb"\bAKIA[0-9A-Z]{16}\b"),
]


def main() -> int:
    paths = subprocess.check_output(["git", "ls-files", "-z"]).split(b"\0")
    found = False
    for raw in paths:
        if not raw:
            continue
        path = Path(raw.decode("utf-8"))
        if not path.is_file() or path.is_symlink():
            continue
        data = path.read_bytes()
        if b"\0" in data:
            continue
        if any(pattern.search(data) for pattern in PATTERNS):
            print(f"Possible credential in {path}", file=sys.stderr)
            found = True
    return int(found)


if __name__ == "__main__":
    sys.exit(main())
