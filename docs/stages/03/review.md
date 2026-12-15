# Stage 03 independent review

**APPROVE**, with three non-blocking findings to track.

## Reviewer and scope

- **Reviewer:** Claude Opus 5.5, high effort, in a separate session from the implementer. This is the preferred reviewer (Opus High), so no fallback was used.
- **Date:** 2026-12-15.
- **Commits reviewed:** implementation `9e724c5f7844bf0ca70ae1f8eaceb685fa5eaab5` and handoff `8915fd6c7573b1f735f6205a2644c63a47285abb`, against baseline `8965765`.
- **Checkout:** a separate detached worktree. The implementer's worktree and `main` were not touched.
- **Files read:** `scripts/model_security.py`, `scripts/models.py`, both registry test modules, and the Stage 03 audit and evidence.

## Reproduced results

| Check | Exit | Result |
| --- | --- | --- |
| `python -B -m unittest discover -s tests/registry -v` | 0 | 27 tests OK. No skips. A missing OpenSSH raises instead of skipping. |
| `python -B -m unittest discover -s tests/charter -v` | 0 | 9 tests OK |
| Removed lines in `tests/registry/test_models.py` | n/a | Only fixture renames (`.bin` to `.task`), and "discarded" assertions replaced by stronger quarantine assertions. No check was weakened. |
| `HEAD` with `Range: bytes=100-` on the approved GCS face bundle | 0 | `206`, `Content-Range: bytes 100-3758595/3758596`, no redirect or encoding. This matches the strict range rule. |

## Adversarial probes

The probes used an ephemeral Ed25519 key and the committed registry. They were run with `python -B -I` from outside the repository, with the review checkout on `sys.path`.

| Probe | Outcome |
| --- | --- |
| Signed offline import of the real cached MediaPipe face and hand bundles | Installed. Real member names pass the flat-ZIP rules. |
| Signed import of the real SAM 2.1 `.pt` bytes (quarantined) | Refused, exit 1. No destination created. |
| Unsigned CLI import | Refused before any read of the artifact. |
| Signature produced for a different manifest | `manifest signature verification failed` |
| PyTorch-style ZIP (`archive/data.pkl`) renamed `.task` | Refused: unsafe member |
| Pickle bytes named `model.tflite` | Refused: no `TFL3` identifier |
| ZIP comment, case-duplicate names, `..\` member | Refused |
| Safetensors with a `2^80` shape product, oversize header length or unknown dtype | Refused |

**Acceptance gate:** a tampered manifest, an interrupted download, an unsafe pickle and a restricted asset all fail closed. This is shown by the suite and the probes above. The gate is met.

## Findings (non-blocking)

1. **Rollback (medium).** An older manifest that is still validly signed is accepted. A probe re-signed the registry with Depth Anything V2 marked approved under an older version string, and `check` accepted it (`3 approved of 15`). Anyone who can serve an old manifest and signature pair can bring back an approval that was later revoked.
   - The audit acknowledges there is no expiry, so this is a documented limit, not a defect against the Stage 03 gate.
   - **Fix by Stage 36 at the latest:** record the highest installed `registry_version` per destination and refuse lower ones, or add a signed `expires` field.
2. **Unsigned library path (medium).** `models.load()` defaults to unsigned, and `install()` and `import_file()` accept any validated registry dict. A probe installed the real face bundle via `import_file(load(), ...)` with no signature. Today only the CLI calls these functions, and it requires a signature.
   - **Fix before any in-app installer (Stage 07 or the first non-CLI caller):** make signed loading the default, or make `install` and `import_file` accept only a verified-manifest object.
3. **ZIP prefix (low).** `_task_archive` accepts bytes before the first local header. A probe prepending 40 junk bytes passed.
   - Impact is limited because the bytes are hash-pinned under a signed manifest. Requiring the first local header at offset 0, and the central directory to end exactly at the end-of-central-directory record, would rule out polyglot files.

## Not verified

- **Live signed install over the network:** not exercised. The implementer did not run it either. Only the GCS range headers were checked, with HEAD.
- **Syft and OSV-Scanner:** absent, so there is no dependency vulnerability scan. This is consistent with the audit and deferred to Stage 04.
- **Production signing key and signature:** not provisioned, so production installation stays disabled until the owner issues them.
- **Token totals:** not exposed to this session.
