# Stage 05 - Hardware detection and scheduler

Status **AWAITING_REVIEW**. Stage 04 approval is recorded in [re-review.md](docs/stages/04/re-review.md).

Run `python -B -m workers.python.hardware` to probe the host and execute a small scheduler diagnostic. Run `python -B -m unittest discover -s tests/scheduler -v` for queue, budget, cancellation and OOM recovery validation. The [evidence](docs/stages/05/evidence.md) describes the verified backends and limits. Stage 06 requires independent approval.
