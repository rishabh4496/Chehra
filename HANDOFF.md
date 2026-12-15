# Stage 08 handoff

**BLOCKED** on real-fixture acceptance and detector runtime qualification.

- Owner Sol 6.2 High. Branch `stage/08-identity-ingestion`. Worktree `G:\workspace\Chehra-stage08`.
- Stage 07 independent approval is recorded locally at `65b0e03b5d60d1491dd0deefe14d252e68fe742a` and published at `36fa6727c0145df2d20435955bf066ba86eb024e`.
- Read [evidence](docs/stages/08/evidence.md) for setup, tests and limits. Preferred reviewer Sonnet High. Use the owner-authorized independent Codex fallback if unavailable.
- Validate authorized images and video locally. Review angle bins, mixed-subject rejection and hash preservation. Keep the fixtures and consent documents outside Git.

Implementation commit 975222c3cbbb41b7cde9b5c4baf26d8e6ecb4227. The staged whitespace and tracked secret checks passed.

Independent review returned **CHANGES REQUIRED** ([review.md](docs/stages/08/review.md)): the live detector path is untested, runtime dependencies are not supply-chain qualified, and real authorized fixtures are still missing. Do not advance to Stage 09.
