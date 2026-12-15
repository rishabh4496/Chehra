# Stage 10 sixth review: post-acceptance changes (299661a, records 88a5397)

Reviewer: Claude Sonnet 5.5 in a separate checkout `G:\workspace\Chehra-stage10-review6`, 2026-12-16 (effort level not verifiable). The playbook's preferred Stage 10 reviewer is Opus High; the session model at the time of this request was Sonnet 5.5, and the owner asked for this review directly. The author of 299661a is Claude Opus 5.5, so this is a different model family member from the author, as review-4 and HANDOFF asked, but it is not the preferred reviewer and shares this session's tooling.

## Verdict: APPROVED WITH LIMITATIONS for the code and evidence. Stage 10 stays BLOCKED on the release signing identity.

The accepted fifth review covered 566b16b only. This review covers the later change: landmark-only weak-perspective camera initialization, the 10x6 and 50x10 reporting, and the explicit-id corrupt-file test. I found no blocking defect. The gate's mechanics (synthetic known-camera recovery, held-out real-view reprojection, a normalized landmark error, no NaNs, no mirrored geometry) are met. The remaining stage blocker is the unprovisioned release signing identity.

## Checked

- `initial_camera` (scripts/evaluate_multiview.py): least-squares affine fit of the given landmarks, SVD to the nearest orthonormal two rows, third row by cross product (det +1), depth from the singular values, translation from the landmark centroid. It indexes `landmarks_px[use]` only. The new test recovers synthetic poses at 0°, −40° and 60° within 6° and 3 cm, and moving the unused landmarks does not move the guess.
- End-to-end leak probe (independent of the repo tests): on a synthetic head at −45° with noise, I added 300 px to the landmarks of each scored half in turn. The pose, translation and expression fitted for that half were bit-identical (atol 1e-12) while its score rose more than tenfold. So scored landmarks reach neither the fit nor its initialization.
- Mutating `initial_camera` to ignore `use` makes the new test fail (exit 1); the file was restored and the tree is clean.
- MediaPipe's whole-mesh transform is no longer read anywhere (`collect` returns no rotation); this closes review-5 findings 3 and 4.
- Shared per-view normalizer and 5° buffer from review-4 are unchanged and still correct.

## Commands (exit codes)

Suites on system Python: calibration 33 ran (3 skipped), reference 36, project 36 (1 skipped), ipc 12, registry 33, scheduler 9, charter 9, all 0. Pinned runtime with `CHEHRA_BUNDLE_DIR`: calibration 33 ran, 0 skipped, 0. Secret scan 0; dependency scan 459 packages, 0 findings; compileall 0; `git diff --check` clean. Real evaluation (owner-consented local media, pinned runtime, FFmpeg): exit 0, output identical to `docs/stages/10/evaluation.json` apart from the video-hash note. Held-out numbers: 10x6 fitted NME 0.0794/0.0854 (12.83/12.36 px) vs template 0.0821/0.0926 (13.26/13.40 px), coefficient norm 8.59, converged; 50x10 fitted 0.0546/0.0507 (8.31/7.37 px) vs template 0.0814/0.0890 (12.39/12.94 px), coefficient norm 95.74, iteration limit. All match evidence.md and PROJECT_STATE.json.

## Non-blocking findings

1. STAGE_CURRENT.md, HANDOFF.md and the evidence.md implementation and rollback lines omit `299661a`. **Corrected with this record.**
2. The weak-perspective start fits every usable landmark with plain least squares, including MediaPipe points that are hallucinated at profile (100+ rejected observations in training). It worked on this subject and the fit refines it, but it is not robust to gross outliers; a robust start (for example a trimmed refit) is the upgrade.
3. The reading of the 50x10 coefficient norm as "implausible" assumes the basis is scaled to roughly unit standard deviation per component. I did not check the basis scaling myself, so treat the 50x10 warning as a plausible flag, not a measurement. Either way, the lower 50x10 error is not evidence of better anatomy with a heuristic focal length.
4. The interleaved landmark split puts spatially adjacent points in the fitted and the scored halves, which flatters held-out error; review-4 saw this method rank a region split differently. Absolute NME values are optimistic. Template vs fitted is the fair comparison, and the 10x6 margin remains small.
5. The initial-pose test tolerance was loosened from 3° to 6° because weak perspective at 0.55 m cannot do better; the fit refines the start.
6. Review-4 N2 (leave-one-out at −40.7° raising CalibrationError) and concurrent-install behaviour remain untested.

## Not verified

Release signing identity (only a development signature exists), other subjects, metric 3D accuracy, a real network install, the project suite's junction cases on an unrestricted runner, GitHub Actions, basis scaling of the Chehra head.
