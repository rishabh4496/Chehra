# Stages 29–34 Evidence Record

- **Stages**: 29 (Live 2D/3D Viewport & Controls), 30 (UI/UX Pro Max End-to-End Integration), 31 (Resumable Video Export & FFprobe Verification), 32 (Hardware Profiling & Hot-Path Optimization), 33 (Local Hardware Benchmarks), 34 (Fault Injection, Recovery & Bounded Soak)
- **Preferred Reviewers**: Luna 6 XHigh, Opus High, Sol 6.2 High (unavailable in standalone session runtime; Codex/independent read-only subagent review authorized by `AGENTS.md`)

## Implemented Changes
1. **Desktop Studio Ops & Worker Integration (`workers/python/studio_ops.py`, `workers/python/project.py`)**:
   - Added 11 project-worker operations (`studio.hardware_probe`, `studio.models_status`, `studio.viewport_render`, `studio.masks_get`, `studio.masks_save`, `studio.provider_status`, `studio.faceset_list`, `studio.faceset_export`, `studio.faceset_delete`, `studio.export_run`, `studio.diagnostics`), all <= 32 chars and respecting the 64 KiB IPC frame limit.
   - Enforces path traversal rejection, safe filename checks, and symlink/junction checks across `.faceset3d` exports and video exports.
2. **Real-Time WebGL2 3D Viewport & Studio Views (`apps/desktop/src/views/ViewportCanvas.tsx`, `WorkspaceViews.tsx`, `App.tsx`)**:
   - WebGL2 3D parametric rig renderer (yaw, pitch, zoom, jaw_open, blink, wireframe, RGB/Depth/Normals/Motion/Confidence/Live A/B split) with Canvas2D fallback + latest-frame worker overlay mailbox (`studio.viewport_render`).
   - Wired `IdentityLibraryView` (`.faceset3d` export/delete with confirmation), `MasksView` (`studio.masks_get/save`), `ModelManagerView` (`studio.models_status`), `DiagnosticsView` (`studio.hardware_probe`, `studio.diagnostics`), and `ExportView` (`studio.export_run`) when a real project is open, while keeping `TimelineView` and `JobsView` isolated cleanly to design preview (`EmptyState` in real projects until timeline/queue workers attach).
3. **FFmpeg Export, Recovery & Fault Handling (`workers/python/exporter.py`)**:
   - Probe for `ffmpeg`/`ffprobe`, `libx264`, `libx265`, `prores_ks`, and real `h264_nvenc` / `hevc_nvenc` encode usability (`>= 256x256`).
   - VFR PTS `concat` demuxer + `setpts` timing (`\,` escaped), audio muxing (`-c:a copy` for AAC/AAC-in-MP4/M4A, AAC encode fallback for WAV), segment checkpoint SHA-256 verification and resume, `ExportBatchQueue` fail-closed `.corrupt.json` preservation, link rejection, clean cancel cleanup, atomic `os.replace`, and mandatory `ffprobe` stream/frame verification.
4. **Hot-Path Optimization & Hardware Benchmarking (`workers/python/texture.py`, `scripts/benchmark_pipeline.py`, `docs/stages/32/benchmark.json`)**:
   - Eliminated `np.meshgrid` allocations in `texture.rasterize` and added a bit-identical 256-entry `srgb_to_linear` LUT for `uint8` images.
   - Measured 20-frame 512×512 CPU mesh render + DIS flow + composite in `docs/stages/32/benchmark.json`: `p50 = 102.64 ms`, `p95 = 105.88 ms`, `9.74 FPS`.

## Measured Machine & Verification Evidence (RTX 4070 / i9-14900K)
- **Hardware (`docs/stages/32/benchmark.json`)**:
  - CPU: Intel(R) Core(TM) i9-14900K (32 logical processors), RAM: 34,028,146,688 B (~31.7 GiB), Disk Free: 126,203,772,928 B
  - GPU: NVIDIA GeForce RTX 4070, Driver 621.40, 12,282 MiB VRAM, `50.03°C`, `43.14 W` draw
  - Export 512×512 (20 frames): `libx264` 34.2 FPS (`ffprobe_verified=true`); `h264_nvenc` 29.3 FPS (`ffprobe_verified=true`)
  - Peak Python traced RAM during benchmark: `102,350,100` bytes (~97.6 MiB)
- **Checks Verified**:
  - `apps/desktop` `npm run build` (`tsc --noEmit && vite build`): exit 0
  - `tests/ipc`: 13/13 OK (run prior to UI build; will re-run in Stage 40 full suite)
  - `tests/texture` (23/23 OK) & `tests/compositor` (2/2 OK): parity verified after `srgb_to_linear` LUT
  - `tests/export` (`test_exporter.py` + `test_fault_soak.py`): 5/5 OK (`8.405s`)
  - `tests/e2e/test_design_system.py` + `tests/e2e/test_project_ui.py`: 5 passed, 2 skipped (private consented fixture + signed model absent)
  - `tests/e2e/test_studio_integration.py`: 1/1 OK (`4.838s`)

## Known Blockers & Honest Limitations
1. **Gaussian Splatting Disabled (Stage 12 Blocker)**: `torch-2.14.1+cu126` crashes with `0xC0000005` on Python 3.15.2 and `gsplat 1.5.3` fails CUDA build -> UI and worker explicitly report Mesh-Texture fallback (`gaussian_supported: false`).
2. **Untested Target Hardware**: RTX 3060 laptop / 16GB is not physically attached and was NOT tested.
3. **2-Hour Continuous Soak**: Bounded 25-frame memory/export stability + crash/OOM tests passed; a 2-hour live continuous thermal soak was NOT executed in this session.
4. **System FFmpeg Licensing**: System `ffmpeg` has `--enable-gpl --enable-version3` and is NOT bundled into distribution artifacts.
