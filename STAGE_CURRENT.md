# Stage 10 — Camera calibration and fitting

Status **BLOCKED** pending independent review and release trust provisioning. Local implementation and real-view evaluation are complete. Stage 11 is not authorized.

- Implementation `0f655dbb581e00ea4cd4e130d1bd14b4e4390d17` on `stage/10-unblock-local`.
- Read [evidence](docs/stages/10/evidence.md), [mapping and trust](docs/stages/10/mapping.md) and [held-out results](docs/stages/10/evaluation.json).
- The owner accepted the FLAME Open restrictions and confirmed local fitting consent. The signed development manifest is local only. A release operator must provision and trust the release signer.
- An independent reviewer must assess the mapping, real-view results and trust boundary. Windows junction and symlink tests need an unrestricted runner.

Third independent review: **CHANGES REQUIRED**. See [review-3.md](docs/stages/10/review-3.md). Fix install-all for local-only entries, redo the held-out evaluation with a yaw-spanning train split and true held-out scoring, and have the owner confirm the licence acceptance.

Third-review findings fixed (install-all, held-out protocol); awaiting a different reviewer. (Its held-out comparison was withdrawn by the fourth review.) See [review-3.md](docs/stages/10/review-3.md).

Fourth review: **CHANGES REQUIRED**. The fitted-vs-template comparison used different normalizers; in pixels the fitted identity is better. See [review-4.md](docs/stages/10/review-4.md). The "does not beat the template" statements above are superseded.

Fourth-review fixes in: shared normalizer, leak-free init, yaw buffer, quarantine message. Real held-out NME 0.0794/0.0854 vs template 0.0821/0.0926 (12.8/12.4 px vs 13.3/13.4 px). Awaiting a reviewer other than Claude Opus 5.5.
