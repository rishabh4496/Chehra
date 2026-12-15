# Stage 07 evidence: desktop shell and project lifecycle

Owner: Sonnet High (Claude Sonnet 5.5). Branch `stage/07-project-lifecycle`, based on `stage/06-design-system` at `5b4a144` (Stage 06 approval is owner-stated only, see [approval](../06/approval.md)). Implementation commit `a5c1c3293f0cb963b54459a852715d07850b550a`. Preferred reviewer Sol 6.2 Medium; Codex fallback authorized.

## What was built

- `workers/python/project.py` (stdlib only): project folder `<name>.chehra` with `project.db` (saved state), `work.db` (working state), `project.lock`, content-addressed `assets/` and `thumbs/`. Operations: create, open, save, save-as, close/discard, rename, media import, thumbnails, verify, recent list, preferences, startup report.
- Worker protocol: new authenticated `project` request kind `{op, args}`; failures are replies (`ok:false, code`), never protocol errors, and unexpected errors reply a generic `internal` message.
- Rust: `apps/desktop/src-tauri/src/worker_client.rs` keeps one long-lived Python worker per app launch and a `project_request` Tauri command. Closing the worker's stdin is the graceful exit.
- UI: Project Dashboard now has New Project, Recent Projects (explicit open, open-by-path, remove), Active Project (Save, Save As, Close with unsaved prompt, Import Media, Verify Media, thumbnail table), a startup "Unsaved work found" recovery dialog, and a Settings opt-in "Reopen last project on launch". The fake "Verify Content-Addressed Cache" button is gone. Appearance preferences persist.

## Design decisions

- **Fresh launch is empty.** `startup` only reports (recent list, pending recovery, preferences). A project opens at launch only if the user turned on `reopen_last` (default off) and that project has no pending recovery.
- **Autosave** is every committed transaction into `work.db` (SQLite WAL, `synchronous=FULL`, `BEGIN IMMEDIATE`). **Save** copies it to `project.db` via the SQLite backup API, fsync, atomic rename. A crash leaves `work.db` plus a dead-pid lock; the next launch shows a prompt and does nothing until the user picks Recover or Discard.
- **Save As** creates a new project with a new `project_id`; the original stays at its last saved state.
- **Migration**: `PRAGMA user_version`, ordered migrations v1 to v2 in one transaction, `.v<N>.bak` backup first, newer schema refused untouched.
- **Safe paths**: user-supplied paths must be absolute, local (no UNC), free of `..` and NUL. Project and file names are single components (no separators, `:`, reserved device names, trailing dot). Paths inside a project are derived from a validated 64-hex SHA-256, never read from the database. Links and junctions are refused for the project root, asset shards, imported files and served thumbnails.
- **Import**: regular files only, extension allowlist plus magic-byte check, streamed copy with hashing and a size cap, fsync, atomic rename, deduplicated by hash, read-only asset. One transaction inserts the row and bumps the revision.
- **Thumbnails**: built-in decoder for 8-bit non-interlaced PNG only (CRC-checked, size and pixel bounded, inflate bounded), 96 px nearest-neighbour. JPEG, WebP and video report `unsupported` visibly; a corrupt PNG reports `failed`.
- CSP gained `img-src 'self' data:` so thumbnails can render.

## Verification (checkout `a5c1c32`, all exit 0)

| Check | Result |
| --- | --- |
| `python -B -m unittest discover -s tests/project` | 34 tests OK, 1 skipped (file-symlink case; Windows without symlink privilege) |
| `tests/ipc` | 12 OK (5 new project-over-IPC tests plus Rust/Python interop) |
| `tests/scheduler`, `tests/registry`, `tests/charter` | 9, 27, 9 OK |
| `cargo test --locked` (workspace) / desktop crate | 4 / 4 OK (desktop tests spawn the real Python worker) |
| `cargo fmt --check`, `cargo clippy -D warnings` (workspace and desktop), `cargo build --locked` desktop | exit 0 |
| `npm run build` (`tsc --noEmit && vite build`) | 30 modules, exit 0 |
| `tests/e2e/test_project_ui.py` (Playwright, UI against the real worker) | 2 tests OK |
| `tests/e2e/test_design_system.py` (Stage 06 suite) | 1 test OK |
| `compileall`, `scan_secrets.py`, `scan_dependencies.py` | exit 0; 440 packages, 0 findings (lockfiles unchanged) |

Acceptance gate coverage:
- **Fresh launch empty**: unit (`startup` empty, nothing created, recent project not auto-opened) and UI (launches 1, 2 and 5).
- **Save/reopen**: unit round trip; UI save, discard, reopen shows only saved state.
- **Crash recovery**: unit tests kill a real subprocess mid-edit (`os._exit`); the UI test kills the worker process, relaunches, sees the prompt, recovers both media and saves. Discard removes orphaned assets.
- **Project isolation**: unit tests hash project B before and after working in A; save-as leaves the original byte-identical; identities differ.
- **Path traversal**: bad names, absolute/relative/UNC/`..` paths, planted junction project root and asset shard (nothing written outside), tampered database hashes never followed, UI shows the traversal error.

## Limits and risks

- The UI-to-worker path is exercised in a browser through a bridge that speaks the same framed protocol the Rust client uses. The app was **not launched in a real Tauri window**, so the WebView2 plus Rust spawn path is covered only by the Rust client tests. Debug builds still point at the dev server.
- Worker lookup is development-only (`CHEHRA_WORKER`, `CHEHRA_PYTHON`, repo-relative path). Packaging a Python runtime with the app is not done.
- No native file picker: locations and media are typed paths (no new dependency).
- Thumbnails: PNG up to 4 megapixels only; larger PNGs and all JPEG/WebP/video show "unsupported". A vetted image library belongs to Stage 08.
- A recycled process id could make a stale lock look live (the user sees "already open"; no data loss).
- The worker has no request timeout. Any code in the webview can call `project_request`; the webview only loads bundled content under a strict CSP.
- Stage 06 approval is owner-stated, not independently recorded. GitHub Actions has not run on this branch. Token totals unavailable (`null`).

## Rollback

Revert `a5c1c32` and the records commit; the base is `5b4a144`.
