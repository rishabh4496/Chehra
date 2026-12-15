# Stage 04 - Repository and CI foundation

Status **AWAITING_REVIEW** (re-review). The first review returned CHANGES REQUIRED ([review](docs/stages/04/review.md)); fixes are in [fix.md](docs/stages/04/fix.md). CI passed on GitHub Actions ([run](https://github.com/rishabh4496/Chehra/actions/runs/49516803748)).

The workspace contains the Rust supervisor, Python worker, shared IPC schema, desktop scaffold and Windows CI workflow. IPC tests exercise authentication, negotiation, bounded frames and redacted logs across both processes.

Desktop lockfiles are committed and the dependency scan reports 0 findings. A clean clone and the Windows CI run both passed; the desktop app was built but not launched. See [fix.md](docs/stages/04/fix.md), [evidence](docs/stages/04/evidence.md) (pre-fix) and [dependency audit](docs/stages/04/dependencies.md) (pre-fix; superseded by fix.md).
