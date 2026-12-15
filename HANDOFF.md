# Stage 10 handoff

Status **BLOCKED**. Do not advance to Stage 11.

- Owner Gemini 4 Hydrogen (High) (playbook owner `Luna 6 XHigh` unavailable). Worktree `G:\workspace\Chehra-stage10`. Branch `stage/10-camera-fitting`. Implementation `d21e0b2c14378314c526ad46dfaf0731e7a9e84a`, based on approved Stage 09 `007b34a1491ce0290fc1da3dd8fddcd206f4a372`.
- Read [STAGE_CURRENT.md](STAGE_CURRENT.md), [evidence.md](docs/stages/10/evidence.md), and [0003-coordinates.md](docs/decisions/0003-coordinates.md).
- Blockers to clear before independent review (`Opus High` preferred, Codex fallback authorized):
  1. Complete legal review and owner download of `flame2023_Open.pkl`, convert in a sandbox to `safetensors`, and approve `flame-2023-open` with exact SHA-256 and size in `registry/models.json`.
  2. Run Stage 10 fitting and held-out real-view reprojection on authorized real captures (`CHEHRA_STAGE08_AUTHORIZED_CONFIG`).
