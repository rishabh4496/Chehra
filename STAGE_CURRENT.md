# Stage 10 — Camera calibration and fitting

Status **COMPLETE**. The sixth independent review approved the code and evidence with limitations. See [review-6.md](docs/stages/10/review-6.md). Stage 11 may start.

- Implementation `0f655dbb581e00ea4cd4e130d1bd14b4e4390d17`, then fixes `c20a1cd`, `566b16b` and `299661a`, on `stage/10-camera-fitting`.
- Read [evidence](docs/stages/10/evidence.md), [mapping and trust](docs/stages/10/mapping.md) and [held-out results](docs/stages/10/evaluation.json).
- On 2026-12-16 the owner moved the missing release signing identity to Stage 36 as a release blocker. The local development signature is not a release credential, and nothing ships until a release signer is provisioned and trusted.
- Open limitations: the landmark mapping is approximate at profile, intrinsics are a fixed heuristic, the result covers one subject, and the Windows junction tests need an unrestricted runner.
