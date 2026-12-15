# Stage 10 fifth review: fourth-review fixes (566b16b, records 49eb0ed and 2770775)

Reviewer: fresh-context Claude Opus 5.5 subagent in a detached throwaway checkout, 2026-12-16. **Same model family as the author of 566b16b.** HANDOFF.md and review-4.md ask for a reviewer other than Claude Opus 5.5, so by the project's own rule this does not count as the required independent review unless the owner accepts it, as was done for Stage 09.

## Verdict: APPROVED WITH LIMITATIONS for the code and evidence. Stage 10 stays BLOCKED.

Review-4's blocking finding B1 is fixed. The gate's mechanics are met: synthetic known-camera recovery, held-out real-view reprojection, a normalized landmark error, no NaNs and no mirrored geometry. Remaining stage blockers: the release signing identity (only a development signature exists) and acceptance of this same-family review.

## What was checked

- Shared normalizer: `compare_to_template` divides both errors by the template fit's pose-invariant scale, so NME ranks shapes as pixel error does. Using the fitted fit's normalizer instead (152.5 and 136.3 px) still gives fitted 0.0841/0.0907 against template 0.0869/0.0983: the fitted shape wins on both views either way; only the absolute level shifts by about 6%.
- Leak-free initialization: with `use=keep` depth and centre come only from the fit-half landmarks. Synthetic depth 0.555 and 0.548 m at −40° and −60° (true 0.55 m).
- Yaw buffer: one real view dropped; nearest training view now 6.0° from the held-out −46.8° view (was 4.2°).
- Install: presence check inside the lock; a corrupt local-only file is quarantined and reported (install-all exits 0, an explicit id exits 1); held entries refused; valid local file reported present; download logic unchanged.
- No new bugs found in the changed code.

## Commands (exit codes)

Suites on system Python: calibration 32 ran (3 skipped), reference 36, project 36 (1 skipped), ipc 12, registry 33, scheduler 9, charter 9, all 0. Pinned runtime with `CHEHRA_BUNDLE_DIR`: calibration 32 ran, 0 skipped, 0. Secret scan 0; dependency scan 459 packages, 0 findings; compileall 0. Reverting each fix makes a test fail (exit 1): init without `use`, `use=usable`, `fit_w[usable]=1` (leak test); `min_gap_deg=0` (split test); per-shape normalizers (shared-normalizer test); parent `models.py` (install-all/quarantine test). Real evaluation: 0, identical to evaluation.json apart from the hash note.

## Non-blocking findings

1. Records named the original implementation commit 0f655db and the rollback omitted c20a1cd and 566b16b. **Corrected with this record.**
2. PROJECT_STATE.json `validation` held stale `calibration_passed: 28` and `registry_passed: 32`. **Corrected with this record**; note 32 calibration tests pass only with the private bundle (29 pass, 3 skip without it).
3. `scripts/evaluate_multiview.py:90` takes the initial rotation from MediaPipe's whole-mesh transform, which includes scored landmarks. Initialization only and the pose is refit, but "initialization uses only the fitted half" is true for depth and centre, not rotation.
4. Training initialization (eye-corner path, lines 102–112) overestimates depth at yaw (0.87 m at −40°, 1.70 m at −60°, true 0.55 m). The spread path makes training converge with identical held-out numbers to 4 decimals; a one-line cleanup.
5. evidence.md calls the margin "within fold-assignment noise"; at −50.7° it is now 0.0072, above review-4's ±0.005 estimate. Conservative rather than wrong.
6. Review-4 N1–N3 stay open by choice: component-count sensitivity, the −40.7° leave-one-out CalibrationError, protocol sensitivity.
7. No test for the explicit-id corrupt-file message or concurrent installers.

## Not verified

Release signing identity, a real network install, concurrent installs, the project suite's junction cases on an unrestricted runner, GitHub Actions, other subjects, metric 3D accuracy.

## Owner acceptance (2026-12-16)

The owner was told this review is same-family with the fix author and answered "Yes, accept". The review counts as Stage 10's independent review with its limitations. The release signing identity remains the only blocker; Stage 11 stays gated until it is provisioned.

## Changes after owner acceptance (2026-12-16, Claude Opus 5.5; not covered by this review)

- Findings 3 and 4: `initial_camera` now solves a weak-perspective pose from only the landmarks being fitted, for training and held-out views alike; MediaPipe's whole-mesh transform is no longer read. A test checks the start is within 6° and 3 cm on synthetic heads at 0°, −40° and 60°, and that moving the unused landmarks does not move it. Training at 10x6 now converges; held-out numbers are unchanged to 4 decimals.
- Finding 5 and review-4 N1: the evaluation reports 10x6 and 50x10. 50x10 lowers held-out error to 8.3/7.4 px but with a shape coefficient norm of 95.7, an implausible face, so it is recorded as a warning, not an improvement.
- Finding 7: a test now covers the explicit-id corrupt-file message. Concurrent installers remain untested.
- Not removable in code: the release signing identity, one subject and one video, the heuristic focal length, metric 3D accuracy, and review-4 N2 (the −40.7° leave-one-out failure, which is outside this protocol).
