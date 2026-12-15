# Chehra

Local-first, consent-based 3D facial reconstruction, performance transfer, and linear-light compositing studio (Windows 11 x64). Model weights, private captures, keys, and build logs are kept out of Git.

> **Current Build Scope:** Calibrated **Mesh-Texture Studio** pipeline is implemented end-to-end (`calibration`, `texture`, `appearance`, `expansion`, `faceset3d`, `performance`, `scene`, `compositor`, `exporter`, `studio_ops`, React/WebGL2 + Tauri desktop shell). **Gaussian splatting (`gsplat`) remains disabled** due to the Stage 12 PyTorch 3.15 / CUDA 12.1 runtime blocker, and installer/code-signing tooling (`makensis`, `candle`/`light`, `signtool`) is not provisioned in this build environment.

Start with [AGENTS.md](AGENTS.md), [STAGE_CURRENT.md](STAGE_CURRENT.md), and the [User & Troubleshooting Guide](docs/USER_GUIDE.md). The [context index](CONTEXT_INDEX.md) points to stage decisions and evidence, [docs/stages/37/matrix.md](docs/stages/37/matrix.md) maps requirements to tests, and [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) records approved artifacts.

The installer requires a detached OpenSSH signature and an independently provisioned allowed-signers file. Obtain both through the release operator before installing. Paths below refer to those operator-supplied files.

```powershell
python scripts/models.py --signature models.json.sig --allowed-signers release-signers.txt install
```

For offline import, use the same options followed by `import` and the local artifact paths. The installer verifies exact bytes before writing an installed model. Run `python scripts/models.py check` for the unsigned schema and policy inspection. See the [Stage 03 audit](docs/stages/03/audit.md) for the trust boundary and format limits.
