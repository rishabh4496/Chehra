# Stage 11 evidence

> The earlier real-footage results are withdrawn from acceptance evidence. A new subject-authorized evaluation is pending. The synthetic results and historical review remain recorded. See [Stage 12 evidence](../12/evidence.md).

Implementation `9b299ffb151b528e2b29c01d4ca8cb1c09340908` and review fix `5335e0c720b3a4b22febd17c920caea1a5a6d2a8` on `stage/11-multiview-uncertainty`, after the Stage 10 closure commit `b4fc0e46f3ed3bb40dfc3c3e7c488c5905ee4939`. Owner: Claude Opus 5.5, worktree `G:\workspace\Chehra-stage11`.

## What changed

- **Visibility.** `fit_multiview` excludes a landmark from a view when its template surface faces away from that camera (cosine under `MIN_VISIBLE_COS` = 0.15, about 81°). These landmarks are counted as `hidden_landmarks`, not as outliers. Every view needs six visible usable landmarks, and a majority of them must be inliers. Hidden MediaPipe points are guesses, not observations (review-6 finding 2).
- **Uncertainty.** At the optimum, `fit_multiview` returns a Laplace covariance σ²(JᵀJ)⁻¹. IRLS weights are held fixed, σ is estimated from the inlier residuals, and the regularizers act as a Gaussian prior of variance σ²/reg. The prior therefore scales with the estimated landmark noise; it is not a fixed anatomical prior. The result also carries the shape covariance and a per-vertex RMS 3D std. A shared-shape fit with no covariance is refused. A frozen-shape pose refit returns its pose and expression covariance, or `None` when it has too few observations.
- **Regions.** `region_uncertainty` labels each vertex with the iBUG region of its nearest fitted landmark on the template (jaw, brows, nose, eyes, mouth, extra). Vertices more than 3 cm from every fitted landmark are labeled `unconstrained`. It reports mean and p95 std in mm.
- **Calibration check.** For each held-out view, the evaluator predicts each scored landmark's squared error. The prediction adds the training noise on two axes, the projected shape uncertainty, and the uncertainty of the held-out pose and expression refit (rescaled to the training noise). The evaluator reports observed/predicted error and the coverage of the predicted 95% radius. The terms are treated as independent; the cross-covariance between the training shape and the held-out refit is ignored. The prediction uses only the training fit and the half-landmark refit, so scored landmarks never reach it. A held-out view whose refit has too few visible landmarks makes the evaluator stop with an error instead of reporting a number. The existing leak test still covers the refit.
- **Fixture.** The synthetic test head's 15 landmarks spread over ±90°, which no face does. It now has 25 landmarks within ±45° on a 16-longitude mesh. Two injected outliers moved to central landmarks because their old positions are hidden at −25°. The weak-perspective start bound moved from 6° to 8° because the shallower landmark set gives 6.8–7.0°. The test that the start ignores unused landmarks is unchanged.

## Synthetic results (`tests/calibration/test_uncertainty.py`)

The setup was 24 random shapes drawn from N(0, 1), five views from −45° to 45°, and 1 px noise. Measured separately with 40 trials at 0.5 px and 2 px:

| Noise | Recovered σ | Coefficient z std | \|z\| < 2 | Vertex err²/var | Held-out ratio | 95% coverage |
| --- | --- | --- | --- | --- | --- | --- |
| 0.5 px | 0.499 | 1.050 | 0.950 | 1.10 | 0.83 | 0.958 |
| 2.0 px | 1.943 | 1.057 | 0.944 | 1.11 | 0.87 | 0.947 |

When the model is correct, the shape posterior is calibrated. Leaving out the refit term gave a held-out ratio of 1.7–1.9 and coverage of 0.80–0.83, so that term is required. The tests bound the 24-trial means on both sides: σ within 5%, coefficient z std 0.9–1.2, held-out ratio 0.7–1.1, and coverage 0.9–0.99. After the first review, all eight of these mutations fail the suite (exit 1): visibility off, refit term removed, prior subtraction dropped, `dof = rows`, doubled coverage radius, covariance ×0.7, held-out noise rescale dropped, and the eyes range shortened.

## Real results ([evaluation.json](evaluation.json))

The protocol, media, consent, train/held-out split and fixed heuristic intrinsics are the same as Stage 10. The held-out views are at −46.8° and −50.7°.

| Run | Fitted NME | Template NME | Hidden / rejected | σ train | Observed/predicted | 95% coverage |
| --- | --- | --- | --- | --- | --- | --- |
| 10×6 | 0.0742 / 0.0778 | 0.0710 / 0.0801 | 64 / 92 | 3.37 px | 5.04 / 4.56 | 0.61 / 0.61 |
| 50×10 | 0.0498 / 0.0519 | 0.0831 / 0.0851 | 58 / 24 | 2.55 px | 1.13 / 0.73 | 0.88 / 0.92 |

Region std at 10×6 is 2.0–2.9 mm (mean) for eyes, nose, brows and mouth. The 2,077 unconstrained vertices average 6.3 mm, with p95 17.8 mm. At 50×10 the observed regions are 5.3–6.3 mm and unconstrained vertices 19.8 mm.

- **Accuracy at 10×6.** With visibility gating, the fitted identity no longer beats the template on average (mean 0.0760 vs 0.0756). Diagnostics with uncommitted patches attribute this. Turning visibility off reproduces Stage 10 exactly (0.0794/0.0854 vs 0.0821/0.0926, norm 8.59), and 80 iterations change nothing. Gating mainly improves the template's held-out pose refit. Scoring still includes landmarks hidden in the held-out view, as in Stage 10. The protocol was not changed after seeing results.
- **Uncertainty at 10×6.** Mean squared error is about 5 times the predicted variance on real profile views. In RMS pixels that is about 2.2 times (about 17.6 px observed vs 7.8 px predicted). A Laplace posterior cannot represent model misspecification: an approximate landmark mapping, a heuristic focal length, 10 components, and extrapolation beyond the −40.8° to 6.3° training range. At 50×10 the ratio is near 1, but only because the prediction is very wide (RMS about 12.3 px), and its shape norm of 87 remains implausible (review-6 finding 3). Its lower error is not evidence of better anatomy.
- **Unconstrained regions.** Their std comes only from the global shape basis and the prior, not from observations. The confidence atlas still marks unobserved vertices 0.

## Validation

| Command | Result |
| --- | --- |
| `python -B -m unittest discover -s tests/calibration` (system Python) | 0, 46 ran, 3 skipped |
| `CHEHRA_BUNDLE_DIR=<owner bundle> <pinned venv>/python -B -m unittest discover -s tests/calibration` | 0, 46 ran, 0 skipped |
| `<pinned venv>/python -B scripts/evaluate_multiview.py --config <private> --head <local> --task <pinned> --signature <local> --signers <local>` | 0, 8.9 s |
| `python -B -m unittest discover -s tests/reference` | 0, 36 |
| `CHEHRA_TEST_ALLOW_MISSING_JUNCTION=1 python -B -m unittest discover -s tests/project` | 0, 36 ran, 1 skipped |
| `python -B -m unittest discover -s tests/ipc`, `registry`, `scheduler` | 0 each: 12, 33, 9 |
| `python -B -m unittest discover -s tests/charter`, at the records commit | 0, 9. At `c325a5f` it exited 1: the status `IN_REVIEW` is not an allowed value, and the suites had been run before the records were written. Fixed to `AWAITING_REVIEW`. |
| `python -m compileall -q scripts workers tests` | 0 |
| `python scripts/scan_secrets.py` | 0 |
| `python scripts/scan_dependencies.py` | 0, 459 packages, 0 findings |
| `git diff --check` | 0 |

No UI, desktop or CI run was performed. Stage 11 changes no UI or registry bytes, so the local development signature still verifies.

## Limits and follow-ups

- Visibility uses template normals and back-facing only. It ignores shape and expression changes and self-occlusion, for example the nose hiding the far cheek.
- Uncertainty is local (Laplace) with fixed IRLS weights. It is calibrated only where the model is right. On real profiles at 10×6 it understates error variance about fivefold, about 2.2 times in RMS pixels. A cross-validated inflation factor, or a richer noise model, is the upgrade.
- One subject, one video, fixed heuristic intrinsics. No synthetic or API-generated views exist yet, so none can leak. The held-out views are genuine frames.
- Scoring hidden held-out landmarks is unchanged from Stage 10. A visible-only score with a set shared by the fitted and template fits would be fairer, but it changes the protocol.

## Rollback

Revert `5335e0c`, `9b299ff` and the Stage 11 records commits. To reopen Stage 10's signer blocker, also revert `b4fc0e4`. The ignored `.cache/stage11` output can be deleted.
