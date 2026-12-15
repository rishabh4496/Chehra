# Stage 10 handoff

Status **BLOCKED**. Do not advance to Stage 11.

- Owner Gemini 4 Hydrogen (High) (playbook owner `Luna 6 XHigh` unavailable). Worktree `G:\workspace\Chehra-stage10`. Branch `stage/10-camera-fitting`. Implementation `d21e0b2c14378314c526ad46dfaf0731e7a9e84a`, based on approved Stage 09 `007b34a1491ce0290fc1da3dd8fddcd206f4a372`.
- Read [STAGE_CURRENT.md](STAGE_CURRENT.md), [evidence.md](docs/stages/10/evidence.md), and [0003-coordinates.md](docs/decisions/0003-coordinates.md).
- Blockers to clear before independent review (`Opus High` preferred, Codex fallback authorized):
  1. Record the owner's acceptance of the FLAME 2023 Open content restrictions, review a MediaPipe-to-iBUG landmark mapping, then flip `chehra-head` (already pinned to `3479d07e…`) to `approved` and sign the manifest. See [chehra-head.md](docs/stages/10/chehra-head.md).
  2. Run Stage 10 fitting and held-out real-view reprojection on authorized real captures (`CHEHRA_STAGE08_AUTHORIZED_CONFIG`).

Independent review returned CHANGES REQUIRED ([review.md](docs/stages/10/review.md)). Reviewer hardening fixes are in `c30da448c1ef8774d63b8960fdeb8921dfa369a2`. Do not advance to Stage 11 until the FLAME asset is cleared, converted, signed and pinned and a held-out real-view reprojection is run.

FLAME files supplied by the owner were audited and the Open pickle source is hash-pinned (still quarantined). See [flame-assets.md](docs/stages/10/flame-assets.md). Remaining: owner acceptance of the added restrictions, a landmark embedding, the final signed pin, real-view reprojection.

Second independent review: [review-2.md](docs/stages/10/review-2.md) (BLOCKED; code approved with limitations). The `G:\workspace\Chehra-stage10` checkout is behind GitHub; pull before working.
