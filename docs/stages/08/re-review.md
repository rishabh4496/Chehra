# Stage 08 independent re-review

Reviewer: Claude Sonnet 5.5 (effort level unverified), separate checkout of `997c6f7`, 2026-12-15. Implementation reviewed: `d4a77b006cc2c8e3f6273c6d20ff8fdee7761087` plus the runtime lock `3334cfb`. The implementer's attempts to reach Sonnet High and the Codex fallback failed (API DNS, state database access); this review supersedes them.

## Verdict: APPROVED WITH LIMITATIONS

The prior [CHANGES REQUIRED review](review.md) is answered as follows. Stage 09 may start, subject to the limitations at the end.

| Finding | Status |
| --- | --- |
| 1 Gate on real media | Met on owner-attested private media (see limitation 1). Coverage, rejection and original-hash checks were observed there. |
| 2 Live path untested | Fixed: synthetic helper tests, plus the new code checked here against the real library (below). |
| 3 Unqualified dependencies | Fixed: 19 hash-pinned wheels, SBOM, notices, OSV scan (0 findings). |
| 4 Left/right yaw convention | Narrowed: a 16-sample geometry probe found matching signs and the UI now says left and right refer to the image. Absolute accuracy is unverified. |
| 5 Near duplicates | Fixed with an uncalibrated difference hash. Blur and exposure thresholds are still uncalibrated. |
| 6 Landmark confidence | Resolved honestly: the provider returns none, so the UI shows "unavailable" and a separately labelled detector score from the verified task bundle. |
| 7 Delete originals on clear | Fixed: optional removal of only the media this set newly imported; pre-existing media survives. |
| 8 UI through Analyze | Covered by the authorized UI test, which is skipped without the private configuration. |
| 9 Partial ingest | Withdrawn earlier. |

## Reproduced by this reviewer (all exit 0)

- Suites: reference 21, project 36 (1 skipped: file symlink), IPC 12, registry 31, scheduler 9, charter 9. Playwright `test_project_ui` + `test_design_system`: 7 run, 2 skipped (the private authorized test and the signed-model smoke, both env-gated). `npm run build`, `scan_secrets.py`, and the OSV scan (459 packages, 0 findings) pass.
- Pinned runtime: an offline `pip install --require-hashes --only-binary=:all:` of the lock into a fresh virtual environment succeeded; MediaPipe 1.4.0, NumPy 2.5.5 and Pillow 13.0.0 import. The reference suite also passes under that environment.
- Real library, real model: the cached `face_landmarker.task` matches the registry pin (size and SHA-256). `_detector_bytes` extracted a 229,746-byte detector from it. `analyze` with the real FaceLandmarker and FaceDetector rejected a random-noise PNG ("No distinct sample contains a face", zero coverage) and left the original's hash unchanged. `clear(remove_imports=True)` removed only the set's import (media count 2 to 1) and dropped the consent record.
- Code read: the signed-model boundary is unchanged and fail-closed, detector extraction is size-bounded and takes one exact entry, and score association requires box overlap (IoU 0.3) with one-to-one matching.

## Limitations Stage 09 and later must respect

1. **The gate evidence is owner-attested.** The authorized media, consent record and results are private. I did not see them and did not run the authorized test; I accept the owner's statement that the subjects consented. A different reviewer with the private configuration can re-run `test_authorized_reference_review`.
2. **Yaw is coarse and uncalibrated.** Do not treat bins or angles as measured pose. Right-side real capture and a real mixed-subject case are untested. The video sampler reads only the first 24 seconds. `.fsz` is not a supported format.
3. Blur, exposure and near-duplicate thresholds are uncalibrated across subjects.
4. Production trust for the signed model is operator-provisioned: no release signing key exists. The runtime lock covers CPython 3.15 on Windows x64 only, and MediaPipe pulls unused OpenCV (bundled LGPL FFmpeg), matplotlib and sounddevice packages (a Stage 36 packaging decision).
5. Not verified: native Tauri window, GitHub Actions on these commits, screen reader. Token totals unavailable (`null`).

## Rollback

Revert the Stage 08 commits after `36fa672`; the base is the approved Stage 07 closure.
