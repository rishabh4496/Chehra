# Stage 08 runtime dependency qualification (review finding 3, plus finding 5 and 9 notes)

Done by the reviewer at the owner's request, 2026-12-15. The implementer should look it over.

## What was pinned

`pip download mediapipe==1.4.0 numpy==2.5.5 pillow==13.0.0 --only-binary=:all:` resolved **19 wheels** (137 MB) for CPython 3.15 on Windows x64 into the git-ignored `.cache/wheels/`. `scripts/runtime_lock.py generate` recorded each wheel's size, SHA-256, reviewed SPDX licence and licence files into `registry/python-runtime.json`. All 19 SHA-256 values matched the digests PyPI publishes for those filenames (checked in the same session). `registry/python-runtime-requirements.txt` is the pip `--require-hashes` form; `registry/python-runtime.sbom.cdx.json` and `THIRD_PARTY_RUNTIME_NOTICES.md` are generated from the lock.

Install from the lock: `python -m pip install --require-hashes --only-binary=:all: -r registry/python-runtime-requirements.txt` (pip refuses any wheel whose hash is not listed). Nothing was installed this stage; `pip install --dry-run --require-hashes --no-index --find-links .cache/wheels` resolved all 19.

## Findings to act on

- `mediapipe 1.4.0` hard-depends on `opencv-contrib-python`, `matplotlib` and `sounddevice` (and their dependencies), which the reference code never uses. The opencv wheel bundles an FFmpeg build and libraries under LGPL terms (its `LICENSE-3RD-PARTY.txt` shows LGPL, no GPL component). That is permissive enough to redistribute dynamically linked with notices, but it widens the attack surface and carries codec-patent exposure. Trimming it (a vetted `--no-deps` set, if mediapipe imports without them) or packaging it is a Stage 36 decision. `certifi` is MPL-2.0 (file-level copyleft). `flatbuffers` ships no licence file in its wheel; its metadata says Apache-2.0.
- The lock covers `cp315 win_amd64` only. Other platforms need their own lock.
- `scripts/scan_dependencies.py` now also queries OSV for these PyPI pins: 459 locked packages scanned, 0 findings (today's snapshot).
- The wheels were not imported or run. Loading `mediapipe` against the signed Face Landmarker model, and the yaw and confidence behaviour, still need the real run on authorized fixtures.

## Other review findings

- **5 (near duplicates):** sampled frames are now compared with a 64-bit difference hash and flagged within 3 bits (`NEAR_DUPLICATE_BITS`, uncalibrated, marked as a shortcut). Blur and exposure thresholds are still uncalibrated.
- **9 (partial ingest):** withdrawn. Each imported file and its consent entry are written together after the import commits, so the record only ever lists originals that really are bound. An interrupted run leaves a truthful partial set the user can continue reviewing or clear.
- **8 (UI through Analyze):** not done. It would need a fake detector inside the worker process, which means a test hook in production code. Left for the real-runtime run.
- **7 (offer to delete originals):** not done. The project store has no remove-media operation yet.
- **1, 4, 6:** still need authorized fixtures and a real MediaPipe run.
