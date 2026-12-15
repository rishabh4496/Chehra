# Context index

| Need | Read |
| --- | --- |
| Current stage and prerequisites | [STAGE_CURRENT.md](STAGE_CURRENT.md), [PROJECT_STATE.json](PROJECT_STATE.json), [HANDOFF.md](HANDOFF.md) |
| Architecture and dependencies | docs/decisions/0001-architecture.md |
| License and procurement | docs/decisions/0002-licensing.md |
| Security and consent | docs/threat-model.md, docs/consent.md |
| Acceptance and non-goals | docs/requirements.md, docs/non-goals.md |
| Research and sources | docs/research.md |
| Worktree and token totals | [PROJECT_STATE.json](PROJECT_STATE.json), [HANDOFF.md](HANDOFF.md) |
| Plugin activation and bootstrap checks | [SKILLS_LOCK.md](SKILLS_LOCK.md), [Stage 01 evidence](docs/stages/01/evidence.md) |
| Model allowlist, licenses, SBOM, notices | [registry/models.json](registry/models.json), [Stage 02 audit](docs/stages/02/audit.md), [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md), `scripts/models.py` |
| Installer trust, quarantine, audit and tests | [Stage 03 audit](docs/stages/03/audit.md), [Stage 03 evidence](docs/stages/03/evidence.md), [Stage 03 review](docs/stages/03/review.md) |
| Camera fitting, landmark mapping, held-out protocol | [Stage 10 evidence](docs/stages/10/evidence.md), [mapping](docs/stages/10/mapping.md), `workers/python/calibration.py`, `scripts/evaluate_multiview.py` |
| Visibility, shape uncertainty and calibration | [Stage 11 evidence](docs/stages/11/evidence.md), [evaluation](docs/stages/11/evaluation.json), `tests/calibration/test_uncertainty.py` |
| Texture atlas, renderer, fusion and identity files | [Stage 12 evidence](docs/stages/12/evidence.md), `workers/python/texture.py`, `tests/texture/` |
| Foundation and IPC | [Stage 04 evidence](docs/stages/04/evidence.md), [dependency audit](docs/stages/04/dependencies.md), [IPC schema](packages/contracts/ipc.schema.json) |
| Hardware probe and scheduler | [Stage 05 evidence](docs/stages/05/evidence.md), [live probe](docs/stages/05/hardware.json) |
| UX design system and desktop views | [MASTER.md](design-system/chehra/MASTER.md), [Stage 06 evidence](docs/stages/06/evidence.md), [tokens.css](apps/desktop/src/design-system/tokens.css), [tokens.ts](apps/desktop/src/design-system/tokens.ts) |
| Charter approval and hardware | [Stage 00 review](docs/stages/00/review.md), [Stage 00 evidence](docs/stages/00/evidence.md) |
| Full specification | Library ID in PROJECT_STATE.json, sections 1–12 |

Load the smallest relevant set. Search for a section or symbol before reading long files. Reopen the master only when a requirement is missing or a conflict needs resolution.

Use the `evidence` field in project state to find the current stage's evidence. For a resume check, give a fresh agent the compact files and ask it to identify the current stage, reviewer gate, owner, worktree, validation command, blockers and next permitted action.
| Project lifecycle, recovery, safe paths | [Stage 07 evidence](docs/stages/07/evidence.md), workers/python/project.py, tests/project/test_project.py |

Stage 08 consent, ingestion and detector setup are documented in [Stage 08 evidence](docs/stages/08/evidence.md). Current real-fixture results and review status are in [authorized validation](docs/stages/08/authorized-validation.md) and [re-review](docs/stages/08/re-review.md).

Stage 09 capture quality, hand-occlusion check, pose bins and coverage planner are in [Stage 09 evidence](docs/stages/09/evidence.md) and [Stage 09 fix](docs/stages/09/fix.md).

Stage 10 coordinates, bundle adjustment, synthetic recovery and FLAME Open gate are in [0003-coordinates.md](docs/decisions/0003-coordinates.md), [Stage 10 evidence](docs/stages/10/evidence.md), `workers/python/calibration.py`, and `tests/calibration/test_calibration.py`.

Stage 10 local evaluation, mapping, trust boundary and remaining review gates are in [evidence](docs/stages/10/evidence.md), [mapping](docs/stages/10/mapping.md) and [evaluation](docs/stages/10/evaluation.json).

Stages 13–40 local Mesh-Texture modules, UI integration, exporter, benchmarks, user guide and Stage 40 review are in [Stages 29–34 evidence](docs/stages/29-34/evidence.md), [benchmark](docs/stages/32/benchmark.json), [requirements matrix](docs/stages/37/matrix.md), [User Guide](docs/USER_GUIDE.md), and [Stage 40 review](docs/stages/40/review.md).
