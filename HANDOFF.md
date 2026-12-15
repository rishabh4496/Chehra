# Stage 40 Handoff — Integrated Mesh-Texture Studio & Honest Release Status

Status **BLOCKED** for public production ship (conditional local Mesh-Texture build **VERIFIED**).

- **Owner**: Codex (Stage 40 Pinokio workflow fix)
- **Worktree**: `G:\pinokio\api\Chehra`
- **Branch**: `stage/13-skin-appearance`
- **User Guide & Coverage Matrix**: [docs/USER_GUIDE.md](docs/USER_GUIDE.md), [docs/stages/37/matrix.md](docs/stages/37/matrix.md)
- **Benchmark & Stage Records**: [docs/stages/32/benchmark.json](docs/stages/32/benchmark.json), [docs/stages/29-34/evidence.md](docs/stages/29-34/evidence.md), [docs/stages/40/review.md](docs/stages/40/review.md)
- **Pinokio workflow fix**: The HTTP bridge now uses one thread for project operations and SQLite cleanup. The existing Pinokio instance was restarted, and the local startup request passed. See the Stage 40 review record for the workflow regression and rollback.

## Implemented Stages Since Stage 12 (`ab1f5d8`)
- Stages 13–14 (`876c990`): Skin microgeometry, lighting, relighting, semantic head region classification (`workers/python/appearance.py`)
- Stages 15–17 (`0df70d0`): Pose expansion adapters (OpenAI/Gemini), consent/cost caps, local cache (`workers/python/expansion.py`)
- Stage 18 (`d01ab62`): Portable `.faceset3d` archive export/import/checksum verification (`workers/python/faceset3d.py`)
- Stages 19–22 (`51d2ac9`): Identity selection, 1-Euro smoothing, eye/jaw tracking, VFR PTS extraction (`workers/python/performance.py`)
- Stages 23–25 (`f389d62`): Non-target lock, hand occlusion, transparency warning, contact deformation (`workers/python/scene.py`)
- Stages 26–28 (`deaf1e2`): Six render planes, DIS optical flow, linear-light compositing, anti-hallucination gate (`workers/python/compositor.py`)
- Stages 29–40 (current branch tip): Live WebGL2/worker 3D Viewport, auto-`.venv` Tauri launcher (`apps/desktop/src-tauri/src/worker_client.rs`), full UI-to-worker wiring (`workers/python/studio_ops.py`, `ReferencesView.tsx`, `WorkspaceViews.tsx`: reconstruction, 5-angle expansion, `.faceset3d` import/activate/export/delete, driving-video performance transfer & timeline scrubber, signed model install, live Jobs queue, OS keyring BYOK API keys, Operational Log Viewer), atomic FFmpeg/ffprobe exporter & recovery (`workers/python/exporter.py`), `srgb_to_linear` LUT optimization (`workers/python/texture.py`), fault/soak tests (`tests/export/test_fault_soak.py`), Studio Playwright E2E (`tests/e2e/test_studio_integration.py`), RTX 4070 benchmark, release `.exe`, user guide & coverage matrix.

## Remaining Gates Before Any External Release
1. Resolve Stage 12 PyTorch/`gsplat` runtime compatibility on supported Python/CUDA/MSVC versions (or formally drop Gaussian requirement in product charter).
2. Acquire subject-authorized real-media captures with SHA-256 bound `subject_authorization` and re-run `scripts/evaluate_multiview.py` + `scripts/evaluate_texture.py`.
3. Provision EV/Authenticode signing certificate (`signtool`) + WiX/NSIS installer tooling for Stage 36 bundling.
4. Run qualification on RTX 3060 laptop / 16GB hardware and execute a full 2-hour continuous thermal soak.
