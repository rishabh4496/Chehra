# Stage 00 evidence

## Commit verified

`git log` and `git show --stat` verified Stage 00 commit `b11aa3495eadd6dc5fdf38652b6bd493979644bd` on `main`. It contains 21 charter files. The master playbook remained untracked. The earlier Git write failures below are historical. The [independent review](review.md) approved the charter after eight tests passed on an export of the exact commit.

After recording approval, the workspace charter tests passed again with exit 0. The follow-up staging attempt exited 128 because the managed workspace denied `.git/index.lock`. The approval record and status updates remain in the working tree.

Date 2026-12-15. Git initialized. Stage commit blocked by Git index permissions. Independent review pending.

The GitHub connector authenticated as the project owner. No installed repository named Chehra was found. GitHub app permissions do not control the local workspace sandbox. The local bootstrap script `scripts/initialize_git.ps1` is provided for execution in the user's terminal.

## Environment

Raw read-only probe output is in [environment.json](environment.json). Run `python scripts/probe_environment.py` to repeat. Probe completed with exit 0. It reports Windows 11, 32 logical CPUs, 34,028,146,688 bytes of physical memory and an RTX 4070 with 12,282 MiB and driver 621.40. The CPU probe returned a family identifier. The second machine was not tested.

CLI versions and path presence are in the JSON. Codex 0.167.1 supports plugin listing and model catalog inspection. `codex debug models` returned entries including `gpt-6-luna` with low, medium, high, xhigh and max, and `gpt-6.1-sol` with those efforts plus ultra. The playbook's Sol 6.2 and Gemini Hydrogen labels are routing aliases. No equivalent is assumed. Gemini CLI was absent from PATH. Agy 1.5.6 was present and its model access was not tested. Claude 2.1.316 was present and its model access was not tested.

`codex plugin list --json` exited 0 and reported Ponytail 5.4.0 and Matt Pocock skills 1.3.2 installed and enabled. Remote catalog listing emitted a network warning. The local Ponytail skill was read and used. A harmless Node call to `getPonytailInstructions('full')` returned 2,859 characters and validation guidance, exit 0.

The inspected `ponytail-activate.js` ran with temporary `PLUGIN_DATA` and `CLAUDE_CONFIG_DIR`, `PONYTAIL_MAP=0` and stdin `{"source":"startup"}`. Exit 0, flag created, instructions emitted and validation text present. This verifies isolated activation. Automatic invocation and trust in a live CLI session remain unverified.

## Gates and commands

| Check | Result |
| --- | --- |
| `python -m unittest discover -s tests/charter -v` | Exit 0, six tests passed. Checks context, relative links, requirements IDs, privacy exclusions, license and stage gate. |
| `python -m py_compile scripts/probe_environment.py tests/charter/test_charter.py` | Exit 0. |
| `python scripts/probe_environment.py` | Exit 0, inventory saved. |
| `git init --initial-branch=main` | Retried on 2026-12-15. Exit 1, permission denied on `.git`. No repository or commit created. The first combined shell invocation did not retain the individual exit code. |
| Architecture and dependency review | Pending independent reviewer signoff. |
| GPU performance, model compatibility, UI and export | Not run. No application or approved model exists at this stage. |

An initial inventory redirection failed because the evidence directory did not exist. The directory was created and the probe and tests passed on the next run. A Library source archive transfer failed DNS resolution. The full specification was read through Library, and its ID is retained in project state.

## Decisions and risks

The [architecture](../../decisions/0001-architecture.md), [license policy](../../decisions/0002-licensing.md) and [research](../../research.md) contain the proposed decisions and primary sources. No model license clearance, compatibility test or benchmark is claimed. The installed FFmpeg build reports GPL and version 3 flags and is not approved for bundling. Independent approval and commit remain outstanding.

Rollback before the first commit requires reviewing and removing only the Stage 00 files. Preserve later user edits and retain the initialized repository.

## Local Git initialization verified

Repository root verified by git rev-parse --show-toplevel. Independent review and commit remain pending.

## Stage commit attempt

Explicit `git add --` of the Stage 00 files failed with exit 128 and permission denied creating `.git/index.lock`. No commit was created. The workspace must permit Git metadata writes for agent commits.

The bootstrap read Markdown using the Windows PowerShell default encoding. A new UTF-8 record check reproduced the corrupted heading with exit 1. The heading was repaired and the bootstrap now explicitly reads UTF-8.

## Final validation

| Command | Result |
| --- | --- |
| `python -m unittest discover -s tests/charter -v` | Exit 0, seven tests passed, including the new UTF-8 regression test. |
| `python -m py_compile scripts/probe_environment.py tests/charter/test_charter.py` | Exit 0. |
| PowerShell parser on `scripts/initialize_git.ps1` | Exit 0, no syntax errors. |

Changed in the final pass were the bootstrap encoding and existing-repository guard, the charter UTF-8 test, stage state, stage instructions, handoff and this evidence. All Stage 00 files remain uncommitted. No push was attempted.

## Refreshed charter review

On 2026-12-15 the official [Tauri release index](https://v2.tauri.app/release/), [gsplat latest release](https://github.com/nerfstudio-project/gsplat/releases/latest), [FLAME model terms](https://flame.is.tuebingen.mpg.de/modellicense.html) and [FaceLift upstream](https://github.com/weijielyu/FaceLift) were checked. See [research](../../research.md) for observed versions, restrictions and inference limits. No artifacts were installed or benchmarked.

`python scripts/probe_environment.py` exited 0. The refreshed [inventory](environment.json) reports Windows 11, 32 logical CPUs, 34,028,146,688 bytes RAM and an RTX 4070 with 12,282 MiB on driver 621.40. Free disk space at probe time was 150,180,921,344 bytes. CUDA execution and the second machine remain untested.

`python -m unittest discover -s tests/charter -v` exited 0 with eight tests passed. The new graph check verifies required edges, no direct worker-to-provider edge and acyclicity. It checks the documented design only.

The architecture graph, consent boundaries and Stage 00 review checklist were expanded. The previous Git index denial remains unresolved. No independent signoff or commit has been recorded.

## Bootstrap preflight

- `git worktree list --porcelain` exited 0 and reported one worktree on `main` with no initial commit. Explicit Stage 00 staging again failed with exit 128 because Git could not create `.git/index.lock`. The separately present untracked master playbook was outside the staging list.
- `codex plugin list --json` exited 0 and reported Ponytail 5.4.0 installed and enabled. The isolated Node startup-hook probe exited 0, created a temporary flag and emitted validation guidance. Automatic invocation in a live CLI session was not exercised.
- `python -m unittest discover -s tests/charter -v` exited 0 with eight tests. The compact files now describe the ownership record, stage-local retrieval and the token accounting convention. Actual per-session input and output totals were unavailable, so `token_usage` remains `null`.
- Changed AGENTS.md, STAGE_CURRENT.md, PROJECT_STATE.json, CONTEXT_INDEX.md, HANDOFF.md, SKILLS_LOCK.md and this evidence. Roll back by reversing only the bootstrap preflight edits. Fresh-agent resume validation remains pending until the Stage 00 commit and independent signoff are recorded.
