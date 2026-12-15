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
