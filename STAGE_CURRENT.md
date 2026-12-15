# Stage 01 - Agent bootstrap and context budget

Status **AWAITING_REVIEW**. The independent Codex review of the bootstrap contents is approved under the project owner's fallback authorization. The Git index block cleared; Stage 00 approval is committed as `f93072b` and this stage is committed separately. Stop here for formal reviewer signoff.

## Scope

- Maintain AGENTS.md, this stage brief, PROJECT_STATE.json, CONTEXT_INDEX.md, HANDOFF.md and SKILLS_LOCK.md.
- Retrieve context by stage and record worktree ownership and actual token usage when exposed.
- Verify Ponytail activation with a harmless task and have a fresh agent resume using the compact files.

Run `python -m unittest discover -s tests/charter -v`. Preserve the Stage 00 approval and its evidence in a separate commit, then commit this stage and stop for independent review.

Stage 00 approval is recorded in [review.md](docs/stages/00/review.md). Stage 02 requires Stage 01 approval. Application scaffolding and asset procurement are outside this stage.
