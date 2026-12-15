# Stage 04 fix evidence

Fix commit on `stage/04-foundation`, after the CHANGES REQUIRED review (`f89f23f`). Owner for the fix: Claude Sonnet 5.5. A reviewer other than this session should re-review.

## Changes

| Finding | Fix |
| --- | --- |
| Desktop lockfiles missing | Generated and committed `apps/desktop/package-lock.json` and `apps/desktop/src-tauri/Cargo.lock`. Root `Cargo.lock` regenerated for the new `serde_json`. |
| 32 dependency advisories | `vite` 6.3.5 to 8.4.3, `@tauri-apps/api` 2.5.0 to 2.13.0, `tauri` 2.5.1 to 2.13.1, `tauri-build` 2.2.0 to 2.8.1, `serde_json` 1.0.149 to 1.0.157. Dropped `rand` for `getrandom` 0.4.4 (`getrandom::fill`) in `check_protocol`. |
| Formatting failure (review error) | `cargo fmt` applied. CI now also checks formatting and Clippy for the desktop crate, which the workspace excludes. |
| Found while fixing | The charter link test scanned `node_modules` and `target` and failed 12 times once `npm ci` had run, so CI would have failed after the install step. It now skips vendored and generated directories. Tauri's generated `gen/` is git-ignored. |

## Results (this host, 2026-12-15)

| Command | Exit | Result |
| --- | --- | --- |
| `python -B scripts/scan_dependencies.py` | 0 | 440 locked packages, 0 findings (OSV, snapshot of today) |
| `npm.cmd ci --ignore-scripts` | 0 | 0 vulnerabilities reported by npm |
| `npm.cmd run build` (tsc and vite) | 0 | 17 modules built |
| `cargo +stable fmt --all -- --check` and desktop equivalent | 0 | Clean |
| `cargo +stable clippy --locked --all-targets -- -D warnings`, root and desktop | 0 | Clean |
| `cargo +stable test --locked` | 0 | 4 tests passed |
| `cargo +stable build --locked --manifest-path apps/desktop/src-tauri/Cargo.toml` | 0 | Tauri 2.13.1 desktop crate builds |
| IPC, registry and charter suites | 0 | 7, 27 and 9 tests OK |
| `python -m compileall -q scripts workers tests` and `scan_secrets.py` | 0 | Clean |

## Fresh clone

`git clone` of commit `3210d5f` into an empty folder, then the CI steps in order (`npm ci`, frontend build, fmt, Clippy, Rust tests, desktop build, compileall, IPC, registry and charter suites, secret scan, dependency scan): all exited 0, 0 advisories. This is a local clone, not GitHub Actions.

## GitHub Actions

Run [49516803748](https://github.com/rishabh4496/Chehra/actions/runs/49516803748) on `4f6d131` (Windows runner) completed with conclusion **success**, with no failed steps. Run 2026-12-15. Earlier runs on `218cfaf` and `f89f23f` failed, as expected for the pre-fix code.

## Not verified

- The desktop app was built but not launched, so the TypeScript UI and the `check_protocol` command were not exercised in a window. Accessibility is unverified beyond the source.
- The advisory scan is a point-in-time snapshot.
- Newer `vite` 8 and `tauri` 2.13 are untested by this project beyond the build and checks above.

## Rollback

Revert the fix commit. That restores the blocked state with unscanned pins.
