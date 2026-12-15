# Stage 04 independent review

**CHANGES REQUIRED.** The scaffold and IPC logic are sound, but the Stage 04 acceptance gate ("fresh clone builds; CI green") is not met. Do not advance to Stage 05.

## Reviewer and scope

- **Reviewer:** Claude Sonnet 5.5, separate session and detached worktree. The playbook names Sonnet Medium. The session cannot report its effort level, so this is recorded as the preferred reviewer family with effort unverified.
- **Date:** 2026-12-15.
- **Commits reviewed:** `cc79320ca5a237e3782f2c172cea6d7099048498` and `218cfaf` against baseline `9b25208`.
- **Files read:** `packages/contracts/src/lib.rs`, `workers/python/worker.py`, the supervisor, desktop shell and Tauri config, the CI workflow, both scan scripts, and the Stage 04 evidence and dependency audit.

## Reproduced results

| Check | Exit | Result |
| --- | --- | --- |
| `python -B -m unittest discover -s tests/ipc` | 0 | 7 tests OK |
| `python -B -m unittest discover -s tests/registry` | 0 | 27 tests OK |
| `python -B -m unittest discover -s tests/charter` | 0 | 9 tests OK |
| `cargo +stable test --locked --offline` | 0 | Rust tests pass |
| `cargo +stable clippy --locked --offline --all-targets -- -D warnings` | 0 | Clean |
| `cargo +stable fmt --check` | 1 | **Diff in `packages/contracts/src/lib.rs`.** The first review recorded this as clean by reading the exit code of a piped `tail`. Corrected in the fix commit. |
| `python scripts/scan_secrets.py` | 0 | Clean |
| `python scripts/scan_dependencies.py` on the branch | 1 | `FileNotFoundError`: desktop lockfiles are missing |

## What is good

- The Rust and Python sessions enforce the same rules: token authentication with constant-time compare, strict field sets, duplicate JSON keys rejected, version negotiation before `ping`, a 64 KiB frame limit and a 16-entry version list. Shared fixtures run against both and the tests agree.
- Logs are fixed event names only, so no tokens or payloads can leak. The token is removed from the environment after read.
- The CSP is restrictive, the dev server binds to 127.0.0.1, and the desktop UI exposes one status region with `aria-live`.

## Blocking findings

1. **Acceptance gate unmet.** Neither desktop lockfile exists (`apps/desktop/package-lock.json`, `apps/desktop/src-tauri/Cargo.lock`). The desktop build, TypeScript check and CI have not run. The implementer's evidence says so.
   - This is an environment limit, not a design problem. In a scratch copy with network access, `npm install --package-lock-only --ignore-scripts` and `cargo generate-lockfile` both exited 0 and produced 72 npm integrity entries and 464 Cargo packages.
   - The lockfiles must be committed, then `npm ci`, the frontend build, `cargo build --locked` for the desktop crate and a green CI run recorded.
2. **The dependency scan fails on the current pins.** Against those scratch lockfiles, `scan_dependencies.py` scanned 546 packages and exited 1 with 32 findings. The affected packages include:
   - `vite 6.3.5` (12)
   - `serde_json 1.0.149` (6)
   - `rand` 0.8.5 and 0.7.3 (4)
   - `glib 0.18.5` (2)
   - `tauri 2.5.1` (1)
   - several unmaintained `unic-*` crates and `proc-macro-error`

   Some advisories may be unmaintained-crate notices or may not apply, but the CI gate treats any finding as a failure, so CI cannot go green until the pins are updated or each advisory has a recorded, reviewed exception. The result is a snapshot from 2026-12-15. Findings may differ later.

## Non-blocking notes

- CI runs only on Windows, so there is no Linux or macOS signal. That is acceptable for a Windows-first stage, but record it.
- The Rust and Python `ping` handlers share no code. Drift is caught only by the shared fixtures, so keep adding cases there.
- The in-app `check_protocol` command talks to a local `Session` and does not exercise the supervisor, worker or process boundary. The label "local protocol verified" overstates it slightly. Rename or note it.
- Pinned toolchain versions (Rust 1.98.1, Python 3.15.2, Node 26.13.0) match this host but were not exercised in CI.

## Re-review needed

After the lockfiles, build and scan results are committed with evidence from a clean clone and a real CI run, a reviewer should re-run the checks above.

Token totals were not exposed to this session.

## Correction

The first review's `cargo fmt --check` line was wrong (see the table). Formatting was a real, if minor, failure that CI would have caught. The rest of the table was re-verified in the fix evidence.
