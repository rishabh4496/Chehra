# Skills and tool lock

Observed 2026-12-15. Installation status comes from `codex plugin list --json`. An enabled listing does not prove a lifecycle hook ran.

| Item | Publisher and source | Version and status | Permissions and decision |
| --- | --- | --- | --- |
| Ponytail | Dietrich Gebert, https://github.com/DietrichGebert/ponytail | 5.4.0 installed and enabled | Instructions and lifecycle command hooks. Skill loaded and full rules applied here. Local instruction generator returned 2,859 characters with validation guidance. Isolated startup hook created its flag and emitted instructions. Automatic session hook execution unverified. No install needed. |
| Matt Pocock skills | https://github.com/mattpocock/skills | 1.3.2 installed and enabled | Instruction skills available. Target TDD or review when code needs it. No additional hooks run. |
| EGM | https://github.com/google/elephant-goldfish-model | 0.2.0 installed and enabled | Identity observed in local marketplace only. No task benefit established here. Not used. |
| REA | Unresolved | Unverified | No exact publisher established. Do not install. |
| UI UX Pro Max | https://github.com/nextlevelbuilder/ui-ux-pro-max-skill | `ui-ux-pro-max-cli@2.15.0` installed globally by user; skills placed in `g:\pinokio\api\Chehra\.agents\skills` | Offline `search.py` executed in Stage 06 (`--design-system`, `--domain ux`, `--domain product`, `--domain color`, `--domain style`, `--stack react`); generated baseline adapted for dual-theme WCAG AA and strict Tauri CSP. |
| Playwright | https://github.com/microsoft/playwright | Python Playwright `1.64.0` + Chromium `156.0.8078.4` | Executed in Stage 06 E2E suite (`tests/e2e/test_design_system.py`): keyboard navigation, WCAG contrast audit, 1280×720, 1920×1080, 3840×2160, and 200% DPI scaling screenshots. |
| OSV Scanner, Syft, Nsight | https://github.com/google/osv-scanner, https://github.com/anchore/syft, https://developer.nvidia.com/nsight-systems | Not on PATH | Use for supply-chain evidence and profiling when relevant. No installation performed. |

Ponytail's cached Codex manifest declares hooks in `hooks/claude-codex-hooks.json` for SessionStart, SubagentStart and UserPromptSubmit. The inspected startup hook was tested in a temporary directory with `PLUGIN_DATA` and `CLAUDE_CONFIG_DIR` isolated and `PONYTAIL_MAP=0`. Trust was not changed. Verify automatic lifecycle activation in a trusted CLI session if needed. Explicitly load the skill as fallback.

Bootstrap preflight rechecked the Codex listing and isolated startup hook. Ponytail 5.4.0 was installed and enabled. The hook exited 0, wrote the temporary activation flag and emitted validation guidance. Live CLI lifecycle activation remains unverified.

Stage 01 reran the listing and isolated startup check. Ponytail 5.4.0 and Matt Pocock skills 1.3.2 remained installed and enabled. The temporary activation flag and validation guidance were both verified. See [Stage 01 evidence](docs/stages/01/evidence.md).

Stage 03 loaded the Ponytail audit instructions explicitly. The local plugin listing reported Ponytail 5.4.0 installed and enabled. Automatic lifecycle activation was not measured. Syft and OSV-Scanner remained absent, and the official release API probe failed DNS resolution. The Stage 03 evidence records the scoped manual audit. Windows system OpenSSH 9.5p2 provided signature verification and was exercised with disposable Ed25519 keys.
