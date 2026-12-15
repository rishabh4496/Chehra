# Stage 04 handoff

**BLOCKED. Review CHANGES REQUIRED** ([review.md](docs/stages/04/review.md)). Commit lockfiles, update vulnerable pins or record reviewed exceptions, run a clean-clone build and green CI, then request re-review.

- Owner Sol 6.2 High. Branch `stage/04-foundation`. Worktree `G:\workspace\Chehra-stage04`.
- Approved Stage 03 review is on GitHub at `9b25208463b4f4ff90cba936ab6bb7bc5d7d91fd`. Its five changed records were imported into the local checkout and committed as the Stage 04 baseline.
- Read [evidence](docs/stages/04/evidence.md) and [dependency audit](docs/stages/04/dependencies.md). Rust and Python IPC tests pass locally.
- Resolve and review the desktop npm and Tauri Cargo lockfiles on a host with registry access. Run the complete clean-clone build and Windows CI, including the OSV and secret scans. Record results and obtain independent approval.
- Stage 03 carried forward signed-by-default library loading before an in-app installer caller, rollback protection by Stage 36 and ZIP prefix rejection. This stage adds no installer caller.

Implementation commit `cc79320ca5a237e3782f2c172cea6d7099048498` contains the blocked work for review.
