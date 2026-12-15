# Stage 10 fourth review: install-all fix and revised held-out protocol (c20a1cd)

Reviewer: fresh-context Claude Opus 5.5 subagent in a detached throwaway checkout, 2026-12-16. Same model family as the author of c20a1cd (Claude Opus 5.5, who also wrote review-3), so this is weaker than an outside review. Recorded by the session that wrote c20a1cd.

## Verdict: CHANGES REQUIRED (small fix). Stage 10 stays BLOCKED; Stage 11 stays gated.

The install-all fix is correct and the landmark-split protocol is sound. The gate's mechanics are met: held-out real-view reprojection, a normalized error, no NaNs, no mirrored geometry. But the recorded conclusion, "the fitted identity does not beat the template on held-out views", comes from a flawed comparison and must not stay on the record.

## Blocking

B1. `scripts/evaluate_multiview.py` `held_out_error` divides by `pose_invariant_iod_px(..., shape, ...)`, so the fitted result and the template baseline each use their own normalizer (confirmed in code at line 196). In pixels the fitted identity is better: 12.54 vs 13.26 px at −46.8°, 12.36 vs 13.40 px at −50.7°. It loses in NME only because the template's normalizer is 7–9% larger (161.6 vs 150.9 px; 144.8 vs 132.9 px). Fix: one normalizer per view shared by fitted and template, report template pixel error, rerun, correct evidence.md, review-3.md, PROJECT_STATE.json and STAGE_CURRENT.md.

## Non-blocking

1. The result depends strongly on the component count. Held-out NME fitted vs template: 5x6 0.0796/0.0876 vs 0.0821/0.0926; 20x6 0.0728/0.0811 vs 0.0821/0.0926; 50x10 0.0536/0.0504 vs 0.0814/0.0891 (8.1/7.1 px vs 12.4/12.9 px). The 10x6 fit's coefficient norm is 9.4 on a unit-variance basis, likely absorbing focal and mapping error. The causes listed in review-3 are untested.
2. At 10x6 the difference is within fold-assignment noise (about ±0.005). Leave-one-view-out: fitted 0.0689 vs template 0.0708, 6 of 11 wins. Holding out the −40.7° view raised CalibrationError (majority-inlier check), a robustness gap.
3. Synthetic sensitivity check with the real basis: the protocol shows the right direction with a small margin (fitted 0.0142/0.0145, template 0.0155/0.0170, true shape 0.0142/0.0146); pose plus 6 expression terms absorb much of identity.
4. No test catches fold leakage: fitting on all usable landmarks still passes `tests/calibration/test_evaluation.py`. `test_normalizer_does_not_shrink_with_yaw` cannot fail because `_look_at_extrinsics` keeps depth at 0.55 m.
5. `initial_camera` uses both outer eye corners, one of which is always in the scored fold; initialization-only leak.
6. The "held-out at least as turned" check in `split_views` is always true after sorting, and there is no minimum yaw gap; the real held-out view is 4.2° from the nearest training view.
7. `models.py` install-all checks presence outside the install lock, and a corrupt local head is quarantined with a "not downloaded" message and exit 0, without saying it quarantined the file.
8. PROJECT_STATE.json still records commit 0f655db.

## Confirmed correct

Explicit-id and other approved installs behave as before; explicit `chehra-head`, unsigned and quarantined installs exit 1; install-all with the head present reports present. Folds `usable[0::2]` and `usable[1::2]` are disjoint and exhaustive; weight-0 landmarks never enter fitting; `split_views` cannot leak held-out views into training.

## Commands (exit codes)

Suites on system Python: calibration 31 (3 skipped), reference 36, project 36 (1 skipped), ipc 12, registry 33, scheduler 9, charter 9, all 0. Pinned runtime with `CHEHRA_BUNDLE_DIR`: calibration 31, 0. Secret scan 0; dependency scan 459 packages, 0 findings. New install-all test against the parent `models.py`: 1 (fails as intended). Offline install paths with a development signature: check 0, install-all 0, explicit head 1, present 0, corrupt 0 (quarantined), unsigned 1, sam2.1 1; nothing downloaded. Real evaluation: 0, output identical to evaluation.json apart from the hash note. Probes and leak test: 0, reverted.

## Not verified

Release signing identity (not provisioned), other subjects, metric 3D accuracy, a real network install-all, project suite with the junction override, compileall, GitHub Actions.

## Fixes after review (2026-12-16, Claude Opus 5.5, author of c20a1cd; a different reviewer must check them)

- B1: `compare_to_template` scores the fitted shape and the zero-shape template with one normalizer per view (the template fit's pose-invariant eye distance) and reports both pixel errors. Real run: fitted 0.0794/0.0854 NME (12.8/12.4 px) vs template 0.0821/0.0926 (13.3/13.4 px). The earlier "does not beat the template" statements are withdrawn.
- N4: a new test fails if any scored landmark gets fit weight or reaches initialization (checked by planting both leaks). The normalizer test now shows the old image-space distance shrinks by more than 20% at 50° while the new one is unchanged, and that it halves at double depth.
- N5: held-out initialization uses only the fitted half (`initial_camera(..., use=...)`).
- N6: `split_views` drops training views within 5° of the held-out views (`min_gap_deg`); the dead check is gone.
- N7: the presence check now runs inside the install lock, and a corrupt existing file is reported as quarantined, for install-all and for an explicit id.
- N8: PROJECT_STATE.json records the fix commit.
- Not changed: component count stays 10x6 (N1); fold noise and the −40.7° leave-one-out failure (N2); protocol sensitivity (N3). Training now stops at the 35-iteration limit after the buffer view is dropped.
