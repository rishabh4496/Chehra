# Stage 11 independent review

Reviewer: Claude Sonnet 5.5, fresh context, separate detached checkout (`G:\workspace\Chehra-stage11-review`, HEAD `c325a5f`), effort level not verifiable, not the author (Claude Opus 5.5). Preferred reviewer Opus High is unavailable per the owner's arrangement. Also reviewed Stage 10 closure `b4fc0e4`.

## Verdict: CHANGES REQUIRED

The math and held-out protocol are sound, and the real numbers reproduce exactly. The blocker is a failing stage test that the evidence records as passing. It is a one-line fix.

## Checked

- `fit_multiview`: visibility uses the same convention as the atlas (normal dotted with direction to the camera, over `MIN_VISIBLE_COS`). The inlier majority is now over visible landmarks, and hidden points are counted separately.
- Laplace: weighted residual rows give cov = sigma^2 (J^T J)^-1, with the shape, expression and focal regularizers as a Gaussian prior. `prior_ss` covers exactly the regularizer rows. Parameter order and the left rotation tangent `R = exp([w]x) R_fit` match `unpack`, and the tangent is zero after retraction. Silhouette rows (2 per contour vertex) and `dof = rows - params` are counted correctly. The shared-shape fit raises when covariance fails. The frozen-shape fit returns None. A focal-optimizing run gives a positive-definite shape covariance.
- `region_uncertainty`: iBUG ranges are correct (17/10/9/12/20 and extras 68-104). Labeling by nearest fitted landmark is right.
- Evaluator: predicted variance is 2 sigma^2 plus the shape term plus the held-out pose/expression term. All traces over x,y are consistent, and the training sigma is used throughout. The held-out Jacobian order (dw, dt, de) matches the fit. The 95% radius r^2 = v ln 20 is correct for an isotropic 2D Gaussian. The held-out refit sees only the kept half, and its sigma ratio uses kept landmarks only. I found no route for a scored landmark into the prediction or the fit.
- Fixture and the 8 degree bound: the fixture move to a front-only 25-landmark set is justified (the old landmarks spanned +-90 degrees), and the leak test is unchanged. Widening 6 to 8 degrees is a start-quality bound on a shallower set, not an accuracy check. I accept it.
- Stage 10 closure: HANDOFF, STAGE_CURRENT and PROJECT_STATE accurately record the owner's 2026-12-16 deferral to Stage 36 and `deferred_release_blockers`.
- Real evaluation re-run reproduces `evaluation.json` exactly. The only differences are the video hash replaced by a note and the added diagnostics block, as stated.
- Mutations (`test_uncertainty.py`, 9 tests; each restored with `git checkout`, tree clean):
  - Visibility off: exit 1, 2 failures (caught).
  - Shape covariance x0.5: exit 1, 2 failures (caught).
  - Predicted noise term 2s^2 to s^2: exit 1, 1 failure (caught).
  - Mouth range 48 to 50: exit 1, 1 failure (caught).
  - Drop `prior_ss` subtraction: exit 0 (survives).
  - `dof = rows`: exit 0 (survives).
  - Coverage radius doubled: exit 0 (survives).
  - Shape covariance x0.7: exit 0 (survives).
  - Drop held-out sigma rescale: exit 0 (survives).
  - Eyes range 36-48 to 36-46: exit 0 (survives).

## Commands (exit codes)

- Calibration, system Python: 0, 42 ran, 3 skipped.
- Calibration, pinned venv with `CHEHRA_BUNDLE_DIR`: 0, 42 ran, 0 skipped.
- reference: 0 (36). ipc: 0 (12). registry: 0 (33). scheduler: 0 (9).
- **charter: 1**, 9 ran, 1 failure (`test_stage_is_gated`).
- project (`CHEHRA_TEST_ALLOW_MISSING_JUNCTION=1`): 0, 36 ran, 1 skipped.
- `evaluate_multiview.py` real run: 0. Output in the ignored `.cache/r11`.

## Findings

1. **Blocking.** `PROJECT_STATE.json` has `"status": "IN_REVIEW"`, but `tests/charter/test_charter.py:22` only allows BLOCKED or AWAITING_REVIEW when `advance_allowed` is false. The charter suite fails (exit 1), yet evidence.md (validation table) and `PROJECT_STATE.json` `validation.charter_passed` report 9 passing. Fix the status value or the test, then correct the record.
2. Non-blocking. The synthetic tests are one-sided and loose. Coverage is only checked from below (>0.88), the ratio window is 0.6-1.4, and `prior_ss` is negligible in the fixture. So the mutations listed above survive: a 30% covariance error, a wrong dof, a doubled radius, and a missing sigma rescale. The tests catch gross errors only. Add a two-sided coverage bound and a case with a large shape norm so the prior subtraction matters.
3. Non-blocking. `test_dense105_landmarks_get_ibug_region_names` only checks mouth, so range errors in the other regions go unnoticed (eyes mutation survived). Assert every region boundary.
4. Non-blocking. The held-out prediction treats shape error and held-out pose error as independent. The refit pose absorbs shape error, so cross-covariance is ignored. The synthetic ratio is 0.83-0.87 (conservative), but it is an approximation that the evidence does not name.
5. Non-blocking. Wording: "overconfident about fivefold" is the ratio of squared error to predicted variance (5.04/4.56). In pixels it is about 2.2x (observed RMS ~17.6 px against predicted 7.8 px). Say "variance".
6. Non-blocking. The 50x10 "near calibrated" result comes from a very wide prediction (predicted RMS 12.3 px against 7.8 px at 10x6), and its shape norm is implausible. The evidence caveats the norm but not that the calibration is bought by width.
7. Non-blocking. A held-out view with too few visible landmarks makes the evaluator raise (`ValueError` or `CalibrationError`) instead of reporting. The frozen-shape None branch is untested.
8. Non-blocking. The shape prior scales with the estimated sigma (variance sigma^2/shape_reg), so it widens when the data are noisy. The documented design is acceptable but should be stated.
9. Non-blocking. `PROJECT_STATE.json` still has `"commit": "9b299ff"` (short, not the reviewed `c325a5f`). It must be the full 40-hex hash on closure.

## Not verified

- The real-data claim that visibility gating causes the loss against the template (diagnostics used uncommitted patches, not reproducible from this checkout).
- Anatomical plausibility of the 50x10 shape.
- Self-occlusion, expression-dependent visibility, and focal-optimizing calibration on real views.
- UI, desktop and CI. The Windows junction test was skipped as in the evidence.
