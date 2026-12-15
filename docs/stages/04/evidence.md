# Stage 04 evidence

Owner Sol 6.2 High. `git worktree list --porcelain` verified `G:\workspace\Chehra-stage04` on `stage/04-foundation`. The approved Stage 03 review at GitHub commit `9b25208463b4f4ff90cba936ab6bb7bc5d7d91fd` was imported as a local baseline commit.

| Check | Exit | Result |
| --- | --- | --- |
| `cargo +stable generate-lockfile --offline` | 0 | Root workspace lock generated with cached crates. |
| `cargo +stable test --locked --offline` | 0 | Two Rust tests passed. |
| `cargo +stable clippy --locked --offline --all-targets -- -D warnings` | 0 | Passed after correcting two print-literal lint findings. |
| `python -B -m unittest discover -s tests/ipc -v` | 0 | Six tests passed before adding shared fixture cases. Both processes rejected invalid input and version mismatch. |
| `npm.cmd install --package-lock-only --ignore-scripts --offline --prefix apps/desktop` | 1 | ENOTCACHED for the Tauri API. Registry lookup returned ENOTFOUND. |
| `cargo +stable generate-lockfile --offline --manifest-path apps/desktop/src-tauri/Cargo.toml` | 101 | Tauri unavailable in the local crate index. |
| `npm.cmd ci --ignore-scripts --prefix apps/desktop` | 1 | Lockfile missing. |
| `cargo +stable build --locked --offline --manifest-path apps/desktop/src-tauri/Cargo.toml` | 101 | Tauri dependency unavailable. |
| Toolchain installation | denied | Pinned Rust version is present as stable. Rustup attempted a sync for the versioned channel and could not write its temp directory. Local checks used `+stable` at 1.98.1. |

Ponytail full instructions were loaded. No new plugins were installed. Network escalation was rejected by the managed approval policy. CI has not run and the desktop build remains unverified.

Changed files cover the root toolchain and Cargo files, desktop scaffold, Rust contracts and supervisor, Python worker, IPC fixtures and tests, CI and scan scripts, and stage records. No private assets or production keys were added.

Rollback by reverting the Stage 04 implementation and record commits on this branch. Preserve the Stage 03 approval records.

## Final checks

The final IPC suite passed 7 tests, including shared synthetic fixtures. The charter suite passed 9 and the registry suite passed 27. Rust tests passed 4 and Clippy and formatting passed. All returned exit 0. A regression test initially demonstrated that duplicate payload fields were accepted by Rust. Typed payload deserialization corrected the issue and the test passed.

The desktop shell is source scaffolding with a local protocol diagnostic. Its TypeScript, native build and accessibility behavior remain unverified until the desktop lockfiles and dependencies are available. CI has not run. No production distribution is approved.

Implementation commit `cc79320ca5a237e3782f2c172cea6d7099048498` completed with exit 0. The local secret scan, Python compileall and staged whitespace check passed. The dependency scan returned 1 with FileNotFoundError for the missing desktop lockfiles.
