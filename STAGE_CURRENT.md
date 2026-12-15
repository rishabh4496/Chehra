# Stage 02 - License and model registry

Status **AWAITING_REVIEW**. Preferred independent reviewer: Luna 6 XHigh. The Codex fallback is authorized if Luna is unavailable. Stage 03 needs Stage 02 approval.

## Scope

- Audit every section 3 artifact: weights license, training-data terms, notices, transitive dependencies, CUDA and codec redistribution. See [audit.md](docs/stages/02/audit.md).
- Keep the machine-readable allowlist in [registry/models.json](registry/models.json): source URL, revision, SHA-256, size, license evidence, format, backend and fallback. Reject unknown and non-commercial assets.
- Use `scripts/models.py` to download with resume, install atomically, import offline, and check checksums and disk space. It also generates [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) and `registry/sbom.cdx.json`.

Run `python -m unittest discover -s tests/charter -v` and `python -m unittest discover -s tests/registry -v`.

Stage 01 closed APPROVED at `0235730` ([review](docs/stages/01/review.md)). Signed manifests and hardened installation belong to Stage 03. Dependency lockfiles belong to Stage 04.
