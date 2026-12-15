# Stage 11 re-review

Reviewer: Claude Sonnet 5.5, fresh context, separate detached checkout (`G:\workspace\Chehra-stage11-review`, HEAD `fa8a4df`), effort level not verifiable, not the author (Claude Opus 5.5). Preferred reviewer Opus High unavailable per the owner's arrangement. This is the same reviewer as the first review (`c325a5f`, CHANGES REQUIRED).

## Verdict: APPROVED WITH LIMITATIONS

## Checked

Reviewed `git diff c325a5f fa8a4df`. No product code changed in this range; only tests and records.

- Finding 1 (charter status): fixed. `PROJECT_STATE.json` status is `AWAITING_REVIEW`, the charter suite exits 0, and the full 40-hex commit `5335e0c...` resolves in the repository. The evidence table records the earlier charter failure honestly.
- Finding 2 (loose tests): fixed. Bounds are now two-sided: sigma within 5%, z std 0.9-1.2, held-out ratio 0.7-1.1, coverage 0.9-0.99. New tests cover strong regularization (prior subtraction), the held-out noise rescale, and the refusal of a refit without uncertainty.
- Finding 3 (regions): fixed. `IBUG_REGIONS` is asserted exactly, and every region is checked in isolation.
- Finding 4 (independence): documented in evidence.md.
- Finding 5 (variance vs RMS): fixed in evidence, STAGE_CURRENT and PROJECT_STATE (about 5x variance, about 2.2x RMS).
- Finding 6 (50x10 width): documented, with predicted RMS about 12.3 px.
- Finding 7 (underdetermined refit): the `None` branch is now tested, with a shared-shape refusal. The evaluator stopping on a too-sparse refit is documented, not changed.
- Finding 8 (prior scales with sigma): documented.
- Finding 9 (short hash): fixed.

Mutations, each restored with `git checkout`, tree clean:

| Mutation | Exit | Failing tests |
| --- | --- | --- |
| drop `prior_ss` | 1 | 1 |
| `dof = rows` | 1 | 3 |
| doubled coverage radius | 1 | 1 |
| covariance x0.7 | 1 | 1 |
| drop held-out sigma rescale | 1 | 1 |
| eyes range 36-46 | 1 | 1 |
| visibility off | 1 | 3 |
| predicted noise term 2s² to s² | 1 | 1 |

All eight fail the suite, so "mutations_caught: 8" is accurate.

## Commands (exit codes)

- charter: 0, 9 ran.
- calibration, system Python: 0, 46 ran, 3 skipped.
- calibration, pinned venv with `CHEHRA_BUNDLE_DIR`: 0, 46 ran, 0 skipped.
- reference: 0 (36). ipc: 0 (12). registry: 0 (33). scheduler: 0 (9).
- project (`CHEHRA_TEST_ALLOW_MISSING_JUNCTION=1`): 0, 36 ran, 1 skipped.
- `test_uncertainty.py` alone: 13 tests, exit 0.

## Findings

1. Non-blocking. The tests tolerate a covariance error near 20% in the shape posterior. They catch 30% errors but not smaller ones. This is acceptable for a 24-trial synthetic check.
2. Non-blocking. The real evaluation still shows 10x6 overconfident (coverage 0.61) and no gain over the template. Both are honestly stated, and the mean error is similar to the template's.
3. Non-blocking. Carried over from the first review: the evaluator stops on a held-out view with too few visible landmarks, and visibility ignores shape, expression and self-occlusion.

## Not verified

- I did not re-run the real evaluation. The code under test is unchanged since `c325a5f`, where it reproduced `evaluation.json` exactly.
- I did not run compileall, the secret and dependency scans, or the UI and CI suites.
