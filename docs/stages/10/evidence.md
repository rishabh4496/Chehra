# Stage 10 evidence

> The earlier real-footage results are withdrawn from acceptance evidence. A new subject-authorized evaluation is pending. The synthetic results and historical review remain recorded. See [Stage 12 evidence](../12/evidence.md).

Implementation commits on GitHub: `0f655dbb581e00ea4cd4e130d1bd14b4e4390d17` (restricted local head and mapping), `c20a1cd` (install-all and held-out protocol) and `566b16b` (fourth-review fixes) and `299661a` (landmark-only initialization, 10x6 and 50x10 reporting). The equivalent local commit is `5874c5a758ba4d862d855916869d6dd35f47e09d` on `stage/10-unblock-local`. The isolated checkout began from the verified tree of published commit `bd0d0e66c06360c57a51762c95f0cb5bb554ff9a`. The local import commit `3cd312c84d43fda4cc390afd1af3187b8be66de9` preserves the tree, not the published commit ancestry.

## Results

- Converted the owner-supplied numeric head without unpickling. SHA-256 `3479d07e567c1e9b44ccc435f4505e0f1276c81f6e72cba775be2499ddfb9575`, 48,462,120 bytes. Restricted academic pickles remain rejected.
- Owner accepted FLAME Open restrictions for this derivative and confirmed local fitting/evaluation consent for all supplied subjects and one subject throughout the first 24 seconds of the video. No media, weights, private keys or consent files are committed.
- Verified the exact registry with a temporary local development signer. Its private key was discarded. A trusted release signer has not been provisioned. See [mapping and trust](mapping.md).
- [Local evaluation](evaluation.json) used the first 24 seconds and 12 sampled frames. It holds out the two most turned views and trains on the 9 views at least 5° less turned (yaw -40.8° to +6.3°, a 47.1° span; one buffer view excluded). Every camera starts from a weak-perspective pose solved only from the landmarks it is fitted on; MediaPipe's own head transform is no longer used. Each held-out view is fitted on half of its landmarks with the shape frozen and scored on the other half, then the halves swap. Fitted and template errors share one normalizer per view. Two component counts are reported, 10x6 and 50x10; neither was chosen on the held-out views. Intrinsics are a fixed heuristic.
- Held-out yaw −46.8° and −50.7°. 10x6: fitted NME 0.0794/0.0854 (12.8/12.4 px) vs template 0.0821/0.0926 (13.3/13.4 px); training converged; shape coefficient norm 8.6. 50x10: fitted 0.0546/0.0507 (8.3/7.4 px) vs template 0.0814/0.0890 (12.4/12.9 px); training hit the 35-iteration limit; shape coefficient norm 95.7. The fitted identity beats the template in both configurations. At 10x6 the margin is small (fourth review put fold noise near ±0.005). The 50x10 gain comes with a shape about 13 standard deviations per component from the mean, which is not a plausible face: it is likely absorbing focal-length and mapping error, so its error is not evidence of better anatomy. This single-subject run does not establish anatomical accuracy, generalization or metric 3D recovery.

## Validation

Commands used the pinned Stage 08 Python environment. Exit codes are actual local results.

| Command | Result |
| --- | --- |
| `python scripts/convert_chehra.py <local-npz> <local-landmarks> <new-local-safetensors>` | 0, pin matched |
| `python scripts/evaluate_multiview.py --config <private-config> --head <local-head> --task <pinned-task> --signature <local-signature> --signers <local-allowlist>` | 0 |
| `CHEHRA_BUNDLE_DIR=<private-bundle> python -B -m unittest discover -s tests/calibration` | 0, 33 passed |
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

Revert `299661a`, `566b16b`, `c20a1cd` and `0f655dbb581e00ea4cd4e130d1bd14b4e4390d17` with their Stage 10 records commits, newest first. Remove the ignored local Stage 10 cache only if its private evidence is no longer needed. No owner source files were modified.
