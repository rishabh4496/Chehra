# Stage 08 independent review

Reviewer: Claude Sonnet 5.5 (effort level unverified), working in a separate checkout of `0c6c2e9`. Preferred reviewer per playbook: Sonnet High; no fallback needed. Implementer: Sol 6.2 High. Date 2026-12-15.

## Verdict: CHANGES REQUIRED. The stage cannot be unblocked and stays BLOCKED.

The acceptance gate is "real authorized fixtures; angle coverage and image rejection visible; originals hash unchanged". The implementer correctly marked it BLOCKED, and the blockers still hold: there are no authorized fixtures, and MediaPipe is not installed in either Python interpreter on this machine (`ModuleNotFoundError`). Approving would claim a detector run that nobody made, so `advance_allowed` stays false.

## Reproduced (all exit 0, checkout `0c6c2e9`)

| Check | Result |
| --- | --- |
| `tests/reference` / `project` / `ipc` / `registry` / `scheduler` / `charter` | 5 / 36 (1 skipped) / 12 / 27 / 9 / 9 OK |
| `npm ci` + `npm run build` | 24 packages, build OK |
| Playwright `test_project_ui` + `test_design_system` | 5 tests OK |
| `scan_secrets.py`, `scan_dependencies.py`, `cargo fmt --check` | exit 0; 440 packages, 0 findings |

Own probes (synthetic files only, no real faces):
- **Video decode:** a generated 7 s MP4 gave 4 frames at 256x256, including from a path with spaces. A junk "mp4" gave `video_decode`, not a crash.
- **Ingest:** a junction named `*.png` was refused ("regular files only"), a `.txt` was skipped, and a second ingest was refused (`capture_exists`).
- **Consent gate:** `confirmed` of 1, "yes" or None, and a wrong scope all gave `consent_required`. A consent hash list emptied in the DB made `analyze` refuse.
- **Item ids:** -1, 99, "0", True and 1.5 all gave `invalid_reference`.
- **Image limits:** an EXIF-rotated 36x24 JPEG became 24x36. A 36 MP PNG gave `image_limits`.
- **Model gate:** with no trust files, or bad ones, `_model_bytes` gave `model_unverified`. The `models` API it calls exists.
- **Fail-closed analyze:** with no runtime, `analyze` gave `runtime_missing`.

Strengths: ffmpeg is called with a protocol and format whitelist, no stdin, a timeout, and an argument list. Originals go through the existing hash-verified store and are re-verified after analysis. Save As drops the consent record. Yaw bins count only faces a human explicitly confirmed.

## Blocking findings

1. **Gate not met.** No authorized fixtures, no consent document for them, and no detector run. Yaw accuracy, the sign of the left/right mapping, landmark confidence, and the blur and exposure thresholds have never touched a real face.
2. **The live path has no test at all.** `analyze`, `_face_item`, `detail` on analyzed frames and the success path of `_model_bytes` run only after `import mediapipe`, so they are never executed. The unit test fabricates `frames` by hand. `_face_item` takes plain arguments and can be tested today with synthetic landmarks, a known rotation matrix and crafted pixels. Add those tests (yaw sign, thresholds, non-finite landmarks, empty crops) and a fake-`mp` test for `analyze`.
3. **New runtime dependencies bypass the supply-chain contract.** mediapipe, NumPy and Pillow are not pinned, hashed, licence-checked or listed in the SBOM or notices from Stages 02-03, and the dependency scan does not see them. Stage 08's own evidence says qualification is outstanding. FFmpeg (a GPL build here) is only launched as an external program; record that it must not be bundled.

## Non-blocking findings

4. The left/right yaw convention (`atan2(r[0,2], r[2,2])`, bins at -50/-15/15/50) is unverified. A mirrored mapping would label views wrongly with no error. Verify on a fixture with a known orientation.
5. "Duplicate detection" is exact only (identical file hash or identical sampled frame). Near-duplicates are not flagged. The blur (Laplacian variance 18) and exposure (45%) thresholds are uncalibrated constants.
6. MediaPipe's face landmarks often carry no `presence` value, so "landmark confidence" may always read "unavailable". Check on a real run and choose a real source if needed.
7. Clearing the reference set removes the consent record but keeps the imported originals. This is disclosed, but a consent-based product should offer deleting them. The consent record also holds no document hash or expiry.
8. The new UI test covers consent gating and one invalid import. It never reaches Analyze, Review Faces or a non-zero coverage count.
9. If ingest fails midway on an unexpected error, a partial consent record remains until the user clears it.

## What unblocks Stage 08

1. The owner supplies authorized fixtures and a fixture-specific consent record, kept outside Git: five-view, single-image, dense video, and one mixed-identity set.
2. A reviewed, hash-pinned install of mediapipe, NumPy and Pillow, added to the SBOM and notices, plus the signed model install path with a release signing key (none exists yet).
3. Findings 2 and 4-6 fixed or answered with real-fixture evidence, and a re-review.

## Not verified by this review

No real face, detector, GPU, native Tauri window, GitHub Actions run or screen reader. Token totals are unavailable (`null`).

## Follow-up: finding 2 tests added (reviewer, not the implementer)

`tests/reference/test_detector_logic.py` (12 tests, `python -B -m unittest discover -s tests/reference`: 17 OK, exit 0). It covers `_face_item` (yaw sign and magnitude from a known rotation matrix, unavailable or degenerate matrices, blur, exposure and crop-size rejections, non-finite landmarks, box clamping, landmark-confidence mean), the five angle-bin boundaries, and the `analyze`/`detail`/`review` flow against a fake MediaPipe module (review gating, no-face rejection, original hash unchanged, repeat analysis refused, unverified model blocks analysis). No production code changed.

This tests the code's own convention only: that a positive matrix rotation maps to "right" is still unverified on a real face (finding 4). Findings 1, 3 and 5-9 are unchanged and the verdict stays CHANGES REQUIRED.

Follow-up 2: finding 3 (hash-pinned runtime, SBOM, notices, OSV scan) and finding 5 (near-duplicate frames) addressed, finding 9 withdrawn; see [runtime.md](runtime.md). Findings 1, 4, 6, 7 and 8 remain open, so the verdict stays CHANGES REQUIRED.
