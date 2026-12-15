# Stage 07 handoff

Status **AWAITING_REVIEW**. Independent review required before advancing to Stage 08.

- Owner Sonnet High. Worktree `G:\workspace\Chehra-stage07`. Branch `stage/07-project-lifecycle`.
- Implementation commit `a5c1c3293f0cb963b54459a852715d07850b550a`, based on Stage 06 `5b4a144bf757472e0ee02ca8bdbed16efb088250`. Stage 06 approval is owner-stated only ([approval.md](docs/stages/06/approval.md)); if the reviewer's record lands later, merge it.
- Read [STAGE_CURRENT.md](STAGE_CURRENT.md) and [evidence.md](docs/stages/07/evidence.md).
- Verify: `python -B -m unittest discover -s tests/project`, `tests/ipc`, `tests/scheduler`, `tests/registry`, `tests/charter`; `cargo test --locked` at the root and with `--manifest-path apps/desktop/src-tauri/Cargo.toml`; clippy and fmt for both; `npm run build --prefix apps/desktop`; Playwright suites `tests/e2e/test_project_ui.py` and `tests/e2e/test_design_system.py` (the Playwright interpreter here is `C:\Users\rishr\AppData\Local\Programs\Python\Python310\python.exe`; set `CHEHRA_PYTHON` to Python 3.15 for the worker).
- Not verified: launch inside a real Tauri window; GitHub Actions; screen reader.
- Preferred reviewer: `Sol 6.2 Medium` (Codex fallback authorized only if unavailable). Stage 08 remains gated until approval is recorded.
