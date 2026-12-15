# Stage 04 dependency audit

| Scope | Evidence and status |
| --- | --- |
| Rust contracts and supervisor | `Cargo.lock` generated offline. Cargo metadata reports MIT or Apache-2.0 for most crates, BSD-3-Clause for subtle, Unlicense or MIT for memchr, and Unicode-3.0 alongside MIT or Apache-2.0 for unicode-ident. Preserve upstream notices when distributing. |
| Desktop Rust | Direct Tauri, tauri-build and rand versions are pinned in the manifest. Transitive resolution and license review are pending because the Tauri crate is absent from the local cache. |
| Desktop frontend | Direct React, Tauri API, TypeScript, Vite and type packages are version-pinned. Lockfile, transitive integrity and license review remain pending. No packages were installed. |
| Python | Worker and scripts use the standard library. No third-party Python runtime packages are required by this stage. |
| Runtime | Windows OpenSSH and Python were verified in Stage 03. Desktop runtime and WebView2 redistribution require qualification before packaging. |

The CI workflow requires committed lockfiles and queries OSV for locked npm and Cargo packages. It fails on missing locks or scan errors. The scanner and workflow have yet to run against a complete dependency set. No vulnerability clearance is claimed. Syft remains unavailable locally.
