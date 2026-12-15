# Stage 03 - Supply-chain and model installer hardening

Status **AWAITING_REVIEW**. Stage 02 approval and closure are recorded in `8965765ada4ca835155e9f8a0c6af59a192b6826`. Stage 04 remains gated.

- Verify the detached manifest signature before installation or offline import. Enforce SHA-256, size, license status, artifact type and strict HTTP ranges.
- Validate bounded MediaPipe ZIP bundles without extraction. Read supported safetensors as typed data and reject pickle.
- Record separate assessments for code, weights, auxiliary assets and runtime binaries in [audit.md](docs/stages/03/audit.md).

Acceptance requires tampered manifests, interrupted transfers, pickle and restricted assets to fail closed. Run `python -m unittest discover -s tests/registry -v` and `python -m unittest discover -s tests/charter -v`. See [evidence.md](docs/stages/03/evidence.md) for results.
