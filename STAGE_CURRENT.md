# Stage 10 — Camera calibration and fitting

Status **BLOCKED** pending independent review and release trust provisioning. Local implementation and real-view evaluation are complete. Stage 11 is not authorized.

- Implementation `0f655dbb581e00ea4cd4e130d1bd14b4e4390d17`, then fixes `c20a1cd`, `566b16b` and `299661a`, on `stage/10-camera-fitting`.
- Read [evidence](docs/stages/10/evidence.md), [mapping and trust](docs/stages/10/mapping.md) and [held-out results](docs/stages/10/evaluation.json).
- The owner accepted the FLAME Open restrictions and confirmed local fitting consent. The signed development manifest is local only. A release operator must provision and trust the release signer.
- An independent reviewer must assess the mapping, real-view results and trust boundary. Windows junction and symlink tests need an unrestricted runner.

Third independent review: **CHANGES REQUIRED**. See [review-3.md](docs/stages/10/review-3.md). Fix install-all for local-only entries, redo the held-out evaluation with a yaw-spanning train split and true held-out scoring, and have the owner confirm the licence acceptance.

Third-review findings fixed (install-all, held-out protocol); awaiting a different reviewer. (Its held-out comparison was withdrawn by the fourth review.) See [review-3.md](docs/stages/10/review-3.md).

Fourth review: **CHANGES REQUIRED**. The fitted-vs-template comparison used different normalizers; in pixels the fitted identity is better. See [review-4.md](docs/stages/10/review-4.md). The "does not beat the template" statements above are superseded.

Fourth-review fixes in: shared normalizer, leak-free init, yaw buffer, quarantine message. Real held-out NME 0.0794/0.0854 vs template 0.0821/0.0926 (12.8/12.4 px vs 13.3/13.4 px). Awaiting a reviewer other than Claude Opus 5.5.

Fifth review (fresh-context Claude subagent, same family as the fix author): **APPROVED WITH LIMITATIONS** for code and evidence. See [review-5.md](docs/stages/10/review-5.md). Stage 10 stays BLOCKED on the release signing identity and on acceptance of a same-family review.

The owner accepted the fifth review on 2026-12-16. The only remaining blocker is the release signing identity.

Post-acceptance changes (leak-free initialization, 10x6 and 50x10 reported) need review; see review-5.md. Blockers: that review and the release signing identity.

Sixth review (Claude Sonnet 5.5, different model from the author) of the post-acceptance changes: **APPROVED WITH LIMITATIONS**. See [review-6.md](docs/stages/10/review-6.md). The only remaining blocker is the release signing identity.
