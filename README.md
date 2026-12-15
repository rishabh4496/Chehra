# Chehra

Local-first, consent-based 3D facial identity reconstruction and animation studio. The repository contains the engineering charter and model installer. Application and inference runtime work are in later stages. Model weights are kept out of Git.

Start with [AGENTS.md](AGENTS.md) and [STAGE_CURRENT.md](STAGE_CURRENT.md). The [context index](CONTEXT_INDEX.md) points to decisions and evidence. [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) records approved artifacts.

The installer requires a detached OpenSSH signature and an independently provisioned allowed-signers file. Obtain both through the release operator before installing. Paths below refer to those operator-supplied files.

```powershell
python scripts/models.py --signature models.json.sig --allowed-signers release-signers.txt install
```

For offline import, use the same options followed by `import` and the local artifact paths. The installer verifies exact bytes before writing an installed model. Run `python scripts/models.py check` for the unsigned schema and policy inspection. See the [Stage 03 audit](docs/stages/03/audit.md) for the trust boundary and format limits.
