# Stage 08 implementation evidence

Owner Sol 6.2 High. The Stage 07 approval was verified in the local checkout and on GitHub. `git worktree list --porcelain` verified `G:\workspace\Chehra-stage08`, branch `stage/08-identity-ingestion`, before editing.

## Implementation

- Faceset Studio accepts a local still, a flat folder or a video. The project stores consent scope, date, subject label, project ID and original content digests. It uses the existing immutable media store. Database migration 3 records review data in the existing project transactions.
- Image analysis uses bounded EXIF-normalized RGB decoding. FFmpeg supplies up to 12 video samples from the first 24 seconds at two-second intervals. Up to 40 files are accepted in a folder.
- The MediaPipe adapter requires the signed registry, a separate trust file and the SHA-256-pinned Face Landmarker model. It prepares coarse yaw from the reported face matrix and exposes landmark presence if the provider reports it. The browser shows a bounded preview, candidate numbers and reasons for blur, exposure or unavailable pose.
- Duplicate originals and exact repeat frames are flagged. Only explicit human confirmation adds a reviewed sample to one of five yaw bins. Reviewers can reject mixed-subject references. No identity matching or inference result is claimed.
- Save As clears reference authorization in the new project. Clearing the set is an ordinary project edit and removes the working review record. Previously imported originals remain in the media library.

## Verification

| Check | Exit | Result |
| --- | --- | --- |
| `python -B -m unittest discover -s tests/reference -q` | 0 | Five synthetic workflow tests passed. Covers denied consent, duplicate reporting, immutable stored and source hashes, explicit face review, coverage and Save As consent isolation. |
| Generated JPEG and MP4 decoder smoke | 0 | EXIF orientation changed a 36 × 24 image to 24 × 36 for analysis. FFmpeg decoded two 256 × 256 samples. Source bytes remained identical in both cases. |
| Project lifecycle suite | 0 | 36 cases, 34 passed and two sandbox fixture skips. |
| IPC, registry and charter suites | 0 | Passed 12, 27 and 9 tests respectively. |
| TypeScript and Vite | 0 | 31 modules built using dependencies matching the existing lockfile. The initial build exposed an incorrect field import and was fixed. |
| Targeted Playwright against the running worker | 0 | Consent gates import. An invalid local reference shows a visible rejection. Coverage is visible and fixture bytes were unchanged. |

The UI design check reused existing desktop primitives and verified focusable validation feedback. No packages or plugins were installed. Relevant APIs are documented in [MediaPipe Face Landmarker](https://ai.google.dev/edge/mediapipe/solutions/vision/face_landmarker/python) and [Pillow ImageOps](https://pillow.readthedocs.io/en/stable/reference/ImageOps.html).

## Remaining acceptance blockers

The owner pointed to `G:\pinokio\api\Chehra`. That directory had no `fixtures/authorized` directory or fixture-specific authorization record. The cached model was present. MediaPipe was absent from the inspected Python runtimes, and neither `CHEHRA_MODEL_SIGNATURE` nor `CHEHRA_MODEL_ALLOWED_SIGNERS` was configured. The cached model was left untouched. The Python runtime dependencies and their exact distribution artifacts still require stage qualification before the live path is enabled for release.

Real angle accuracy, landmark confidence, rejection thresholds and mixed-identity review remain unverified on authorized human media. The synthetic observations exercise state transitions only. No native Tauri or hosted CI result was claimed. Token totals were unavailable.

## Rollback

Revert Stage 08's local commits. Schema migration uses the project migration backup. Restore a pre-migration backup with the project closed if returning to schema 2. Keep original media and retain the Stage 07 approval record.
