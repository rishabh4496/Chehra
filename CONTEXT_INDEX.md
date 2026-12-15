# Context index

| Need | Read |
| --- | --- |
| Current stage and prerequisites | [STAGE_CURRENT.md](STAGE_CURRENT.md), [PROJECT_STATE.json](PROJECT_STATE.json), [HANDOFF.md](HANDOFF.md) |
| Architecture and dependencies | docs/decisions/0001-architecture.md |
| License and procurement | docs/decisions/0002-licensing.md |
| Security and consent | docs/threat-model.md, docs/consent.md |
| Acceptance and non-goals | docs/requirements.md, docs/non-goals.md |
| Research and sources | docs/research.md |
| Environment, plugin activation and test results | [SKILLS_LOCK.md](SKILLS_LOCK.md), [Stage 00 evidence](docs/stages/00/evidence.md) |
| Full specification | Library ID in PROJECT_STATE.json, sections 1–12 |

Load the smallest relevant set. Search for a section or symbol before reading long files. Reopen the master only when a requirement is missing or a conflict needs resolution.

Use the `evidence` field in project state to find the current stage's evidence. For a resume check, give a fresh agent the compact files and ask it to identify the current stage, reviewer gate, owner, worktree, validation command, blockers and next permitted action.
