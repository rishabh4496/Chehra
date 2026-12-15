# Stage 03 supply-chain audit

The installer is a local CLI for one operator. Per-artifact locks protect against concurrent installer processes. Keep the trust file, destination and parent directories under operator control. The local operator and OS are part of the trust boundary.

| Category | Inspected | Disposition |
| --- | --- | --- |
| Code | First-party MIT installer and tests. Python standard library imports and OS OpenSSH signature verification. No package lockfiles, vendored model code, training scripts or remote model code execution. | Review source and test behavior. Stage 04 owns dependency lockfiles and packaged dependency inventories. |
| Weights | Stage 02 evaluated 15 entries. Two approved MediaPipe task bundles retain the same SHA-256, size and license records. Four remain quarantined and nine rejected. | Signed manifests and exact pins gate retrieval. Only the approved task bundles were exercised with real cached bytes. Safetensors coverage uses synthetic data. No checkpoint compatibility or inference result was established. |
| Auxiliary assets | MediaPipe bundles contain TFLite members and, for face landmarks, geometry metadata. Stage 02 approval covers the pinned bundles and notices. | Bounded flat ZIP inspection checks names, count, compression and CRC. The installer never extracts members. Standalone auxiliary assets are outside this allowlist. |
| Runtime binaries | Host OpenSSH 9.5p2 for Windows and Python 3.15.2. Authenticode reported Valid for both executables on this host. | Both are host prerequisites. No OpenSSH, Python, CUDA, codec or inference binaries were bundled or approved for redistribution here. |

The committed CycloneDX inventory is scoped to the approved model artifacts. Syft and OSV-Scanner were absent from the host. The official GitHub release API probe returned curl exit 6. No package vulnerability scan or Syft SBOM was produced. Once verified scanner binaries and a locked runtime exist, run [Syft](https://github.com/anchore/syft) against the clean build or dependency environment and [OSV-Scanner](https://google.github.io/osv-scanner/usage/scan-source) against the lockfiles or package SBOM. Preserve each tool version and result.

## Trust and format boundaries

- The release operator provisions an allowed-signers file through a trusted channel. Use the principal `chehra-model-release` and namespace `chehra-model-registry-v1`. The installer checks the signature over the exact manifest bytes before parsing or using them. Release signing stays outside the installer.
- `check`, `sbom` and `notices` can read unsigned input for inspection. `install` and `import` require both trust inputs. Unsigned reports confer no installation authority.
- The controlled repository and out-of-band trust file determine which signer is trusted. There is no online key retrieval or automatic expiration of older signatures. The release operator must retire obsolete keys or manifests when policy changes.
- Task ZIPs are limited to 64 entries, 64 MiB uncompressed in total and a 100:1 per-member expansion ratio. The central directory is bounded to 1 MiB. Only flat regular TFLite and binary protobuf members are accepted. TFLite identifiers and ZIP CRC are checked. Runtime model parsing and sandboxing remain separate.
- Safetensors headers are bounded to 1 MiB. The reader validates supported dtypes, shapes and a complete non-overlapping index. It returns the requested tensor's little-endian bytes only after SHA-256 verification. A single tensor read is capped at 256 MiB. File size is capped at 4 GiB. Legacy pickle, arbitrary archives and executable formats are refused.
- Download partials are isolated by the expected hash and resume from the exact pinned range. HTTP redirects are refused. Bad downloaded bytes move to a dot-prefixed quarantine name that loaders ignore. Only the latest failure for each filename is retained. Unknown and restricted offline files remain at their source.
- A process killed while holding a lock can leave its lock directory. Confirm the installer has exited before removing the corresponding empty lock directory. Preserve its pinned partial for retry.
