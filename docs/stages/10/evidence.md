# Stage 10 evidence

Implementation commit `0f655dbb581e00ea4cd4e130d1bd14b4e4390d17` on GitHub. The equivalent local commit is `5874c5a758ba4d862d855916869d6dd35f47e09d` on `stage/10-unblock-local`. The isolated checkout began from the verified tree of published commit `bd0d0e66c06360c57a51762c95f0cb5bb554ff9a`. The local import commit `3cd312c84d43fda4cc390afd1af3187b8be66de9` preserves the tree, not the published commit ancestry.

## Results

- Converted the owner-supplied numeric head without unpickling. SHA-256 `3479d07e567c1e9b44ccc435f4505e0f1276c81f6e72cba775be2499ddfb9575`, 48,462,120 bytes. Restricted academic pickles remain rejected.
- Owner accepted FLAME Open restrictions for this derivative and confirmed local fitting/evaluation consent for all supplied subjects and one subject throughout the first 24 seconds of the video. No media, weights, private keys or consent files are committed.
- Verified the exact registry with a temporary local development signer. Its private key was discarded. A trusted release signer has not been provisioned. See [mapping and trust](mapping.md).
- [Local evaluation](evaluation.json) (protocol revised after the third review) used the first 24 seconds and 12 sampled frames. It trains on the 10 least-turned views (yaw -42.6° to +6.3°, a 48.9° span) and holds out the two most turned. For each held-out view, pose and expression are fitted on half of its landmarks with the shape frozen and the other half is scored, then the halves swap. NME divides by the fitted head's eye-corner distance projected at the head origin's depth, so it does not shrink with yaw. Intrinsics are a fixed heuristic.
- Held-out yaw −46.8° and −50.7° gave NME 0.0831 and 0.0930 (12.5 and 12.4 px mean, 51 unseen landmarks each). The template head with zero shape coefficients, scored the same way, gave 0.0821 and 0.0926. **The fitted identity does not beat the template on held-out views.** Training rejected 132 of 510 landmark observations. This single-subject run does not establish anatomical accuracy, generalization or metric 3D recovery.

## Validation

Commands used the pinned Stage 08 Python environment. Exit codes are actual local results.

| Command | Result |
| --- | --- |
| `python scripts/convert_chehra.py <local-npz> <local-landmarks> <new-local-safetensors>` | 0, pin matched |
| `python scripts/evaluate_multiview.py --config <private-config> --head <local-head> --task <pinned-task> --signature <local-signature> --signers <local-allowlist>` | 0 |
| `CHEHRA_BUNDLE_DIR=<private-bundle> python -B -m unittest discover -s tests/calibration` | 0, 31 passed |
| `python -B -m unittest discover -s tests/reference` | 0, 36 passed |
| `python -B -m unittest discover -s tests/project` | 1 initially, junction creation denied by Windows sandbox. With existing `CHEHRA_TEST_ALLOW_MISSING_JUNCTION=1`, exit 0, 34 passed and 2 skipped |
| `python -B -m unittest discover -s tests/ipc` | 0, 12 passed |
| `python -B -m unittest discover -s tests/registry` | 0, 33 passed |
| `python -B -m unittest discover -s tests/scheduler` | 0, 9 passed |
| `python -B -m unittest discover -s tests/charter` | 0, 9 passed |
| `python -m compileall -q scripts workers tests` | 0 |
| `python scripts/scan_secrets.py` | 0 |
| `python scripts/scan_dependencies.py` | 0, 459 locked packages, 0 findings |
| `git diff --cached --check` | 0 after normalizing trailing whitespace in the license text |

The junction probe returned Windows “Access is denied.” Run the project suite on an unrestricted Windows runner to cover the skipped junction and symlink cases. No CI run or full desktop build was performed for this local change.

## Reproduction and limits

The evaluator requires a private JSON consent record with `consent`, `scope` set to `local_fitting_evaluation`, `same_subject_confirmed`, `video` and `video_sha256`. Supply only consented media. The video hash is retained in the private record. The signer and head must be supplied explicitly. FFmpeg, FFprobe, NumPy, Pillow and the pinned MediaPipe runtime are required. The evaluator refuses missing consent, mismatched hashes, insufficient distinct views and insufficient yaw separation.

The mapping is approximate, especially at profile angles. Sampling uses whole-frame difference hashes and does not establish identity. The owner confirmed the subject. The confidence atlas is a geometric visibility heuristic, not calibrated uncertainty. An independent reviewer must assess the mapping, validation and release trust before approval. No Stage 11 work was started.

## Rollback

Revert implementation commit `0f655dbb581e00ea4cd4e130d1bd14b4e4390d17` and the subsequent Stage 10 records commit. Remove the ignored local Stage 10 cache only if its private evidence is no longer needed. No owner source files were modified.
