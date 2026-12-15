# Stage 07 correction evidence

- Recovery checks the working database identity before migration or activation.
- Save As requires every referenced asset, checks copied bytes, uses independent media and thumbnail files, and publishes the destination database after writing and syncing it.
- Import verifies reused content by SHA-256 before generating a preview. Thumbnail responses are capped.
- A stable project guard holds a nonblocking OS file lock until close or process exit. Recovery and lock ownership are checked in the same critical section. Legacy PID locks are honored when present. Running old and new versions on the same project concurrently is unsupported.
- Project replies ship bounded media pages. The desktop can request more pages and the worker sends a bounded error if a reply exceeds the frame limit.

The project suite initially reproduced the junction fixture creation error. This sandbox denied both the default temporary directory and a workspace-local temporary directory. The local opt-in skip applies only to failed junction fixture setup. CI keeps the default mandatory assertion. Symlink privilege is already handled by the existing test.

| Check | Observed |
| --- | --- |
| Project unit suite with local junction override | 36 cases, 34 passed and two skipped |
| TypeScript and Vite build | 30 modules, exit 0 with matching-lock cached packages |
| Project browser integration | Three Playwright tests passed using the authenticated Python worker, including import that adds a new media page |
| IPC, scheduler, registry and charter | 12, 9, 27 and 9 tests passed |

Native Tauri window and screen readers were outside this validation. The Stage 06 prerequisite is recorded in [re-review.md](../06/re-review.md). Roll back the fix commit to return to the prior blocked candidate. Token totals were unavailable.
