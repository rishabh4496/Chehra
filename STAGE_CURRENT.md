# Stage 07 - Desktop shell and project lifecycle

Status **AWAITING_REVIEW**. Implementation `a5c1c32` is committed on `stage/07-project-lifecycle` and stopped for independent review (`Sol 6.2 Medium` preferred, Codex fallback authorized if unavailable).

- Project store: SQLite WAL transactions, save/save-as, autosave recovery prompt, schema migration with backup, content-addressed media import, PNG thumbnails, preferences, recent list and an opt-in (default off) reopen-last setting.
- Safe paths: absolute local paths only, no traversal, no UNC, no links or junctions, names validated as single components.
- Worker `project` IPC operations, a Rust worker client with a `project_request` Tauri command, and Dashboard/Settings UI wired to them.

Stage 06 approval is owner-stated only: see [approval.md](docs/stages/06/approval.md).

See [evidence.md](docs/stages/07/evidence.md).
