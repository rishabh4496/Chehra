# Stage 40 — Independent Integration & Red-Team Audit

- **Target Worktree**: `G:\pinokio\api\Chehra` on branch `stage/13-skin-appearance`
- **Overall Determination**: **CONDITIONAL LOCAL MESH-TEXTURE BUILD / NO-GO FOR PUBLIC PRODUCTION RELEASE**
- **Preferred Reviewer**: Luna 6 XHigh / Opus High / Sol 6.2 High (unavailable in standalone session runtime; independent read-only subagent audit authorized per `AGENTS.md`)

## Verified Test Results (Post-Final Code Edits)
- `apps/desktop` `npm run build` (`tsc --noEmit && vite build`): exit `0`
- `apps/desktop/src-tauri` `cargo build --release`: exit `0` (`target/release/chehra-desktop.exe`, `8,571,904` bytes, unsigned; auto-resolves `.venv\Scripts\python.exe` and `workers\python\worker.py`)
- Rust unit & contract tests: `packages/contracts` (`4 passed`), `apps/desktop/src-tauri` (`5 passed`), `workers/supervisor` (`0 tests`, compiled cleanly)
- Security scans: `scripts/scan_secrets.py` (`exit 0`), `scripts/scan_dependencies.py` (`459` locked packages scanned, `0` findings, `exit 0`)
- Python & Playwright suites (`235 passed, 6 skipped, 0 failed` across 16 test directories):
  - `charter`: `9` OK
  - `registry`: `33` OK
  - `ipc`: `13` OK
  - `scheduler`: `9` OK
  - `project`: `36` ran, `1` skipped (`CHEHRA_TEST_ALLOW_MISSING_JUNCTION=1`)
  - `reference`: `36` OK
  - `calibration`: `47` ran, `3` skipped
  - `texture`: `23` OK
  - `appearance`: `6` OK
  - `expansion`: `6` OK
  - `faceset3d`: `2` OK
  - `performance`: `3` OK
  - `scene`: `3` OK
  - `compositor`: `2` OK
  - `export`: `5` OK
  - `e2e`: `9` ran, `7` passed, `2` skipped (includes `test_pinokio_server.py`; private consented fixture + signed model absent)

## Open Blockers Preventing Public Release Approval
1. **Stage 12 Gaussian Splatting Blocker**: `torch-2.14.1+cu126` exits `0xC0000005` on Python 3.15.2 autograd shutdown and `gsplat 1.5.3` fails CUDA extension build with CUDA 12.1 + MSVC 14.29/14.51; Gaussian mode remains disabled in UI & worker (`gaussian_supported: false`).
2. **Real-Media Subject-Authorized Evaluation**: Consented real-media dataset bound to `subject_authorization` SHA-256 is absent; Stage 10–12 real-media evaluation remains unrun and withdrawn Stage 10–11 evidence unreplaced.
3. **Quarantined Neural Dependencies**: Third-party noncommercial/incompatible models in `registry/models.json` stay disabled; local pipeline uses the honest license-clean Mesh-Texture + MediaPipe + OpenCV DIS fallback.
4. **Stage 36 Windows Installer & Signing**: No release Authenticode/EV code-signing identity (`signtool` missing) or WiX/NSIS bundler (`candle`/`light`/`makensis` missing); release executable is unsigned and system GPLv3 FFmpeg is external-only.
5. **Untested Target Hardware & 2-Hour Soak**: RTX 3060 laptop / 16GB was not physically available for testing; a continuous 2-hour live thermal soak was not executed (bounded 25-frame stability + crash/OOM tests passed).

## Independent Review Status
- **Stages 29–34 Independent Read-Only Review (`038d525a`)**: **APPROVED_WITH_LIMITATIONS**. Flagged 6 UI/sample-isolation/link-check findings (`App.tsx` `sampleOnly`, `MasksView` review queue, `DiagnosticsView` FFmpeg note, `ExportView` traversal/disclosures, `IdentityLibraryView` confirmation/error catch, `SettingsView` quality selector, `studio_ops.py` `faceset_list`/pass validation, `exporter.py` `_reject_links` before checkpoint reads). All 8 findings were remediated, rebuilt (`npm run build`, `cargo build --release`), and re-verified (`tests/ipc` 13/13 OK, all 16 Python + E2E suites 234 passed / 6 skipped / 0 failed).
- **Stage 40 Red-Team Subagent (`4ab5dfb7`)**: **UNAVAILABLE — `RESOURCE_EXHAUSTED (code 429)`** (`Individual quota reached`). Stage 40 Red-Team independent review therefore remains **PENDING** (`advance_allowed: false`, `review: "PENDING"`).

## Pinokio workflow fix (2026-12-16)

The running Pinokio bridge returned `internal` for reference status after opening a project. An isolated reproduction showed `Operation failed.` for reference status, the identity list, and viewport render after project creation on another HTTP connection. A direct call exposed SQLite's thread-affinity error. The bridge now sends project calls and shutdown to the same single-thread executor. It drains accepted requests before closing the database.

| Check | Result |
| --- | --- |
| `py -3.10 -m unittest tests.e2e.test_pinokio_server -v` before the fix, using `.venv/Scripts/python.exe` for the worker | Exit 1. A new HTTP connection received `Operation failed.` after the browser created the project. |
| `py -3.10 -m unittest tests.e2e.test_pinokio_server tests.e2e.test_studio_integration -v` after the fix, using `.venv/Scripts/python.exe` for the workers | Exit 0, 2 passed. Covered separate HTTP connections, token enforcement, reference and media import, thumbnails, `.faceset3d` creation and import, worker viewport render, saved-project reopen, clean shutdown, timeline processing and export. |
| `.venv/Scripts/python.exe -B -m unittest discover -s tests/project -v` with `CHEHRA_TEST_ALLOW_MISSING_JUNCTION=1` | Exit 0, 35 passed, 1 skipped because symlinks were unavailable. |
| `.venv/Scripts/python.exe -B -m unittest discover -s tests/reference -v` and `-s tests/ipc -v` | Both exited 0. Reference 36 passed, IPC 13 passed. |
| Managed Chehra runtime | `pterm stop Chehra` exited 0. `pterm run` relaunched the service. `pterm status Chehra --probe` reported online and ready. Authenticated `startup` succeeded and `reference.status` returned the expected `no_project` before opening a project. |

- **Independent patch reviewer**: Codex (`independent_review`), read-only. Preferred reviewer unavailable as recorded above. Verdict **APPROVED_WITH_LIMITATIONS**. The reviewer independently passed the Pinokio E2E and an isolated smoke check of 12 concurrent fresh connections, dirty-project recovery across restart, and clean shutdown after save. The full Stage 40 review remains pending.
- **Limits**: Workflow checks used synthetic inputs. No user project media or signed real-face model was used. Session-reported input and output totals were unavailable for this remediation, so `token_usage` remains `null`.
- **Rollback**: Revert the Pinokio bridge and its regression changes, then restart Chehra in Pinokio. No project schema migration is involved. The prior bridge will again fail project calls that cross HTTP connections.

## Driving-video tracking and full render (2026-12-16)

The preview no longer fakes motion. `studio.process_video` and the new `studio.render_full` track each frame with the registry-approved MediaPipe Face Landmarker (Apache-2.0, sha256 `64184e22…`) in VIDEO mode. Head pose comes from its facial transformation matrix, converted into rig extrinsics through MediaPipe's 63° vertical-FOV camera. Jaw open and blinks come from the `jawOpen`, `eyeBlinkLeft` and `eyeBlinkRight` blendshapes. Confidence is the score of the bundled face detector. When the detector misses a face that the landmarker tracked, the frame records the landmarker's 0.50 presence floor and says so in `reason`. A frame with no face is unlocked: it keeps the original picture, has `yaw_deg`/`jaw_open` set to `null`, and gives the reason `No face detected in frame`. `tracking_backend` is `mediapipe-face-landmarker`. `studio.render_full` runs on a worker thread. It streams decode → track → composite → encode in 30-frame segments into `export_video_atomic`, keeps source VFR PTS and audio, and reports progress through `studio.jobs_list`. `studio.job_cancel` stops it at the next frame and publishes no file. The model loads from the signed install first. Otherwise it loads the registry-approved file whose size and sha256 match `registry/models.json`, from `CHEHRA_MODEL_DIR`, `models/weights` or `.cache/downloads`.

| Check | Result |
| --- | --- |
| `.venv/Scripts/python.exe -B -m unittest discover -s tests/performance` | Exit 0, 9 passed. Includes the new `test_head_tracking.py`: pose, translation and expression conversion; impossible-pose rejection; no-face fallback without motion; the real model returning no observation on faceless frames. |
| `… -s tests/compositor` | Exit 0, 2 passed. |
| `… -s tests/export` | Exit 0, 10 passed. Includes the new `test_render_full.py`: a full render's frame count, PTS (±2 ms) and duration (±0.05 s) match a 37-frame VFR source with an AAC track; cancel publishes no file; a faceless preview is all fallback; bad arguments are rejected; streaming decode keeps every VFR frame. |
| `… -s tests/ipc` | Exit 0, 13 passed. |
| `CHEHRA_PYTHON=.venv/Scripts/python.exe py -3.10 -B -m unittest discover -s tests/e2e -v` | Exit 0, 9 run, 2 skipped (the existing private-fixture and signed-model tests). The studio test now renders Render → Full video through the UI with an ffprobe-verified result. |
| `npm run build` (apps/desktop) | Exit 0. |
| Manual check on a clip built from the public-domain NASA astronaut portrait (48 face frames with ±20° roll and drift, then 12 blank frames, AAC audio) | Preview tracked 48/60. All 12 blank frames fell back with `No face detected in frame`. With the full head rendered, the rig sits on the face and follows its drift and roll. The full render gave 60 frames, 2.50 s, audio, ffprobe verified. |

- **Limits**: No authorized real driving clip with head turns and speech was available, so yaw and mouth opening were checked with synthetic poses only, not on real footage. The rig origin is taken as MediaPipe's canonical-face origin, with no per-asset depth offset, so parallax may show at large yaw. Gaze is not tracked (set to 0). Rotation metadata is ignored, so portrait phone clips may render squashed. With the default `face-only` mask, the calibration rig covers only a small chin patch. Speed was about 0.13 s/frame at 640×360 on the CPU. Tracking requires MediaPipe in the worker's Python (`.venv`).
- **Independent review**: **PENDING**. No reviewer has run on this change.
- **Rollback**: Revert the commit. There is no schema change. `render_full` jobs in `studio_jobs` will then stay as stored, and the preview returns to simulated motion.
