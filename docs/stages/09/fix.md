# Stage 09 limitation fixes and verification

Follow-up commit `7607647c15bd027314cc9b66582811354d6ba8a2` on `stage/09-capture-planning` (`G:\workspace\Chehra-stage09`), owner **Gemini 4 Hydrogen (High)**, after the initial independent review of `cca6dfd`. A fresh independent review of `7607647` is required before advancing to Stage 10.

## Limitations resolved

| Prior limitation | Fix & verification |
| --- | --- |
| No occlusion detector beyond frame-edge cutoff | Added optional fail-closed loading of the already-approved `mediapipe-hand-landmarker` (`hand_landmarker.task`) via shared `_verified_bundle` in [reference.py](../../../workers/python/reference.py), `capture.hand_occluded` in [capture.py](../../../workers/python/capture.py), actionable rejection `"Face is partially occluded by a hand"`, and explicit UI status (`Hand-occlusion check active` / `inactive`) in [ReferencesView.tsx](../../../apps/desktop/src/views/ReferencesView.tsx). Tested in `test_capture.py` and `test_detector_logic.py`. |
| `test_real_detector_rejects_synthetic_no_face` skipped | Enabled `CHEHRA_STAGE08_SIGNED_SMOKE=1` with an ephemeral OpenSSH Ed25519 signature (`chehra-model-release`, namespace `chehra-model-registry-v1`) and isolated `CHEHRA_MODEL_DIR` containing both cached `face_landmarker.task` and `hand_landmarker.task` under the pinned MediaPipe 1.4.0 runtime; test passed. |
| Screen-reader / ARIA traversal untested | Added Playwright `aria_snapshot()` accessibility-tree assertions in `tests/e2e/test_design_system.py` and `tests/e2e/test_project_ui.py` verifying ARIA landmarks (`banner`, `navigation`, `main`, `complementary`), headings, and action controls. |
| Native Tauri desktop window & crate tests not run | Ran `cargo test --locked --manifest-path apps/desktop/src-tauri/Cargo.toml` (4 passed), `cargo build --locked`, and launched `chehra-desktop.exe` in an isolated `CHEHRA_HOME`: confirmed window `Chehra` (`hwnd=4720256`) opened cleanly and exited `0` on `CloseMainWindow()`. |

## Verified results after `7607647` (all exit `0`)

| Check | Result |
| --- | --- |
| `npm.cmd run build --prefix apps/desktop` | `tsc --noEmit && vite build`, 31 modules built cleanly |
| `python -B -m unittest discover -s tests/reference -v` (Python 3.15.2 & pinned MediaPipe 1.4.0 venv) | 36 passed on both interpreters |
| `tests/project` | 36 run: 35 passed, 1 skipped (`symlinks unavailable`) |
| `tests/ipc` / `tests/registry` / `tests/scheduler` / `tests/charter` | 12 / 31 / 9 / 9 passed |
| `cargo fmt --check`, `cargo clippy --locked --all-targets -- -D warnings` (root & desktop) | Clean |
| `cargo test --locked` (root & desktop) & `cargo build --locked` (desktop) | 4 desktop tests passed; root clean; `chehra-desktop.exe` built and smoke-launched (exit `0`) |
| Signed-model Playwright `tests/e2e/test_project_ui.py` + `tests/e2e/test_design_system.py` | 7 run: 6 passed, 1 skipped (`test_authorized_reference_review` — requires private owner media) |
| `python scripts/scan_secrets.py` & `python scripts/scan_dependencies.py` | 0 secret findings; 459 locked packages, 0 OSV findings |

## Remaining unfixable limits (cannot be fabricated)

1. **Real-photograph pose/blendshape & threshold calibration:** `test_authorized_reference_review` and empirical calibration of `sharpness=18`, `exposure=0.45`, `BLEND_LIMIT=0.5`, `NEAR_DUPLICATE_BITS=3`, `ENOUGH=3`, and pitch sign require an authorized, consent-cleared human fixture set (`CHEHRA_STAGE08_AUTHORIZED_CONFIG`), which is private and unavailable in Git.
2. **Non-hand occlusion (glasses, hair):** No segmentation/matting model is approved in `registry/models.json` (`SAM 2.1` and `BiRefNet` remain quarantined), so non-hand occlusion remains a manual reviewer check.
3. **Token totals:** Unavailable via active tools (`null`).

## Rollback

Revert `7607647c15bd027314cc9b66582811354d6ba8a2` and the handoff commit to return to `42d1e71`, or revert to Stage 08 closure `92ed2a8`.
