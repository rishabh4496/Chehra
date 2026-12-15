# Stage 04 - Repository and CI foundation

Status **BLOCKED**. Independent review returned CHANGES REQUIRED ([review](docs/stages/04/review.md)). Stage 03 was independently approved in `9b25208463b4f4ff90cba936ab6bb7bc5d7d91fd`. Stage 05 remains gated.

The workspace contains the Rust supervisor, Python worker, shared IPC schema, desktop scaffold and Windows CI workflow. IPC tests exercise authentication, negotiation, bounded frames and redacted logs across both processes.

The desktop dependency lockfiles could not be generated in this environment. The fresh desktop build and CI acceptance gate remain unverified. See [evidence](docs/stages/04/evidence.md) and [dependency audit](docs/stages/04/dependencies.md).
