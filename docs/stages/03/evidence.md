# Stage 03 implementation evidence

Owner Sol 6.2 High on `stage/03-supply-chain` in `G:\workspace\Chehra-stage03`. `git worktree list --porcelain` verified the Stage 02 closure commit `8965765ada4ca835155e9f8a0c6af59a192b6826` before edits. The original checkout retained its earlier local metadata and files. Two direct clone attempts exited 128 after Git's MSYS shell was denied. A local Git bundle and fetch created the clean, writable checkout.

| Command or check | Exit | Observed evidence |
| --- | --- | --- |
| `python -m unittest discover -s tests/registry -v` on the baseline with three regression tests added | 1 | Three failures reproduced. Unsigned CLI installation and malformed range responses were accepted, and pickle filenames passed registry validation. |
| `python -m unittest discover -s tests/registry -v` | 0 | 27 tests passed, including real OpenSSH signatures, tamper, wrong signer and namespace, interrupted resume, pickle rejection, quarantine, archive bounds and restricted asset refusal. |
| `python -m unittest discover -s tests/charter -v` | 0 | 9 tests passed and the stage remains gated. |
| Signed offline CLI smoke with the two approved cached MediaPipe bundles | 0, 0 | First run installed both pinned files into a temporary directory. Second run reported both present. An ephemeral test signer was used and the scratch directory was removed. |
| `python scripts/models.py check` | 0 | Two approved of 15 audited. |
| `git diff --check` and staged diff check | 0 | Whitespace validation passed. |
| `Get-Command syft,osv-scanner` | Not found | Both commands absent. Official GitHub release API probe returned curl 6. No scanner results claimed. |

Git staging, staged diff check and the implementation commit exited 0. Implementation commit `9e724c5f7844bf0ca70ae1f8eaceb685fa5eaab5` is on the local Stage 03 branch.

Changed code in `scripts/models.py` and `scripts/model_security.py`. Added and extended `tests/registry/test_security.py` and `tests/registry/test_models.py`. Updated the README, stage state, context index, handoff, tool lock and this stage's audit and evidence. The model registry, notices and model SBOM stayed byte-for-byte at Stage 02.

Session input/output totals were not exposed. State records null. OpenSSH and Python were observed as host dependencies. Their executable SHA-256 values on this host were respectively `f9e71e6c78e8281770cef18526f549c7ebf37fd49bd035d3593893c4a96574b3` and `d4e19e9a33268fb0ce575a24ab2d4b85972524f1933df008a6befc14dce19fbd`. These hashes are observations, not release pins.

Remaining limits are in the [audit](audit.md). No live network install was exercised in this stage. The loopback fixtures checked the online entry point. No production key, signature or scanner output was generated.

To roll back, revert the handoff commit followed by the implementation commit on the isolated branch. Keep production installation disabled if rolling back restores the unsigned installer. Installed model files, quarantined payloads and partials are local data. Remove selected files only after confirming no installer process is active.
