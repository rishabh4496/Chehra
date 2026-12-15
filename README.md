# Chehra

![Chehra Studio Icon](icon.png)

Local-first, consent-based 3D facial reconstruction, performance transfer, and linear-light compositing studio for **Windows 11 x64**. Built with a Rust/Tauri desktop shell, a React + WebGL2 workspace, and an authenticated Python processing worker. Model weights, private captures, API keys, and logs are kept out of Git.

> **Current Build Scope (Conditional Local Mesh-Texture Studio):**
> - **Ready & Verified:** Calibrated Mesh-Texture reconstruction, 3D WebGL2 + worker render passes (`RGB`, `Depth`, `Normals`, `Motion`, `Confidence`, `Live A/B`), `.faceset3d` portable packaging, optional OpenAI/Gemini missing-angle expansion (offline/cached default, OS keyring), driving-video performance transfer & timeline scrubber, scene occlusion/non-target pixel protection, linear-light compositing with anti-hallucination gate, resumable VFR FFmpeg/NVENC + `ffprobe`-verified export, Operational Log Viewer, and **Pinokio 1-click launcher**.
> - **Known Open Blockers (Not Ready for Public Production Ship):**
>   - **Gaussian Splatting (`gsplat`):** Disabled (`torch-2.14.1+cu126` exits `0xC0000005` on Python 3.15.2 autograd shutdown; `gsplat 1.5.3` fails CUDA 12.1 + MSVC extension compilation).
>   - **Signed Weights & Consent Media:** Operator detached signature + local `chehra_head.safetensors` + subject-authorized real-media captures must be supplied locally; quarantined/rejected models stay locked.
>   - **Packaging, Hardware & Final Audit:** WiX/NSIS installer & EV signing cert absent (release `.exe` is unsigned); RTX 3060 laptop / 16GB and 2-hour continuous thermal soak are untested; final Stage 40 independent Red-Team re-audit (`4ab5dfb7`) halted at `RESOURCE_EXHAUSTED (429)` and remains pending.

---

## Quick Start in Pinokio (1-Click)

Chehra includes a Pinokio app launcher ([pinokio.js](pinokio.js), [pinokio.json](pinokio.json), [install.js](install.js), [start.js](start.js), [update.js](update.js), [reset.js](reset.js)):

1. **Install**: Sets up `.venv` via `uv` against the hash-locked [python-runtime-requirements.txt](registry/python-runtime-requirements.txt) (or offline `.cache/wheels` when present) and builds `apps/desktop/dist`.
2. **Start**: Launches the localhost-only HTTP studio bridge ([pinokio_server.py](workers/python/pinokio_server.py) on `127.0.0.1:{{port}}`) with per-session token authentication and opens **Chehra Web UI** directly inside Pinokio.
3. **Launch Desktop App (Optional)**: Launches the native Tauri binary ([launch_desktop.js](launch_desktop.js)) when built under `apps/desktop/src-tauri/target/release/chehra-desktop.exe` (auto-detects `.venv`).

---

## Model Verification & Signed Registry

Approved models require a release-operator detached OpenSSH signature (`models.json.sig`) and `allowed-signers` file. Obtain both through the release operator, then verify/install via **Model Manager** in the UI or CLI:

```powershell
.\.venv\Scripts\python.exe scripts/models.py --signature models.json.sig --allowed-signers release-signers.txt install
```

For air-gapped local imports (`chehra_head.safetensors`), replace `install` with `import <local-paths>`. Unsigned schema/policy inspection:

```powershell
.\.venv\Scripts\python.exe scripts/models.py check
```

See the [Stage 03 audit](docs/stages/03/audit.md) and [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) for registry trust boundaries and license terms.

---

## Manual Developer Build & Verification

```powershell
# Frontend build
Push-Location apps/desktop; npm ci; npm run build; Pop-Location

# Rust contract & Tauri desktop tests + release EXE
Push-Location packages/contracts; cargo test; Pop-Location
Push-Location apps/desktop/src-tauri; cargo test; cargo build --release; Pop-Location

# Security scans
.\.venv\Scripts\python.exe -B scripts/scan_secrets.py
.\.venv\Scripts\python.exe -B scripts/scan_dependencies.py

# Python charter & studio tests
.\.venv\Scripts\python.exe -B -m unittest discover -s tests/charter -v
.\.venv\Scripts\python.exe -B -m unittest discover -s tests/ipc -v
.\.venv\Scripts\python.exe -B -m unittest discover -s tests/export -v
```

---

## Documentation & Governance

- **Architecture & Non-Negotiables:** [AGENTS.md](AGENTS.md), [Architecture ADR](docs/decisions/0001-architecture.md), [Licensing ADR](docs/decisions/0002-licensing.md), [docs/threat-model.md](docs/threat-model.md), [docs/non-goals.md](docs/non-goals.md) — strictly no Roop, Roop 3D, InSwapper, HyperSwap, SimSwap, or conventional crop-overlay swap engines.
- **Usage & Troubleshooting:** [User Guide](docs/USER_GUIDE.md)
- **Requirements Matrix & Records:** [Stage 37 Matrix](docs/stages/37/matrix.md), [Stage 40 Review](docs/stages/40/review.md), [Hardware Benchmark](docs/stages/32/benchmark.json), [Context Index](CONTEXT_INDEX.md), [STAGE_CURRENT.md](STAGE_CURRENT.md), [PROJECT_STATE.json](PROJECT_STATE.json), [HANDOFF.md](HANDOFF.md)
