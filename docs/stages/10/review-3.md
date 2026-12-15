# Stage 10 third independent review: mapping, real-view evaluation and trust boundary

Reviewed `0f655db` (implementation) and `a5a1a4d` (records) on `stage/10-camera-fitting`, authored in another session (Codex). Reviewer: Claude Opus 5.5 in a separate checkout `G:\workspace\Chehra-stage10-review3`, 2026-12-16. The reviewer did not write these two commits (it wrote earlier commits on this branch). Preferred reviewer Opus High; effort level not verifiable.

## Verdict: CHANGES REQUIRED. Stage 10 stays BLOCKED; Stage 11 stays gated.

The code is careful and the evidence is reproducible, but the real-view evaluation does not show that the fitted identity generalizes, and one change breaks the Stage 02 clean-install command.

## Reproduced (exit 0 unless noted)

- Suites on system Python 3.15: calibration 28 (3 skipped without the bundle), reference 36, project 36 (1 skipped; the junction and symlink cases the author could not run **did run here**), ipc 12, registry 32, scheduler 9, charter 9. Calibration 28/28 with `CHEHRA_BUNDLE_DIR` under the pinned venv. Secret scan 0; OSV 459 packages, 0 findings; `compileall` 0; `git diff --check bd0d0e6 HEAD` clean.
- `scripts/evaluate_multiview.py` re-run from this checkout with the author's local consent record, development signature and allowlist and the pinned face landmarker: exit 0, every number in `evaluation.json` reproduced exactly (frames, samples, train split, train and held-out NME, rejected counts, termination). The committed JSON differs from raw output only by replacing `video_sha256` with a note, which is a reasonable privacy edit.
- Mapping: an independent similarity alignment of the 51 mapped MediaPipe canonical vertices to the pinned head reproduced RMS/IOD 0.0803 and the per-region means (brows 10.3 mm, nose 5.0, eyes 6.1, mouth 5.1). No reflection is needed and left/right agree (MediaPipe 33 and iBUG 36 both on -X). Worst points are the outer brow ends (iBUG 26 and 17, about 15 mm) and the mid nose bridge (iBUG 29, 13 mm). Substituting commonly used alternative lip and nose indices did not improve the fit (0.0816).
- Speed fix: deforming only landmark and contour vertices in the Jacobian gives identical results and removes the bottleneck: 100/30 components, 25 iterations, 30 s to 1.4 s; full 300/100 basis, 4 iterations, 1.4 s (was about 70 s per iteration). Overfitting with large bases is unchanged (shape error 1.41 at the full basis).
- New input checks (six usable landmarks per view, two views for shared shape, positive robust thresholds, `termination` flag, majority-inlier requirement) close the first review's open findings and are tested.

## Findings

Blocking:
1. **`python scripts/models.py install` (no ids) now fails.** `pick(registry, [])` returns all approved entries, including the local-only `chehra-head`; `install` raises "import the approved local file offline", so a clean install downloads the two MediaPipe files and then exits 1. This regresses the Stage 02 gate ("clean install downloads only approved artifacts"). Skip or report local-only entries in install-all instead of failing, and add a test.
2. **The held-out evaluation does not measure held-out generalization.**
   - The three training views are the most frontal (yaw -1.1, -1.2, -3.6: a 2.5 degree spread), although the clip has usable views at about -22 to -26 and -41 to -43 degrees and one at +6.3. Shared shape is therefore learned from what is effectively one viewpoint.
   - Each held-out view is refitted (pose and 6 expression coefficients) on the same landmarks it is scored on, so the reported 0.049 / 0.058 is an in-sample residual on the points that survived rejection (23 and 19 of 51 rejected).
   - A landmark-split check run in this review (fit on half the held-out landmarks, score on the other half) gives NME 0.127 and 0.142, about 13.5 px mean. A near-template shape (shape regularization 1e6) scores the same (0.123 and 0.145), so the fitted identity shows no measurable held-out benefit.
   - NME is normalized by the image-space eye-corner distance, which shrinks with yaw (95-108 px at -47 to -51 degrees against about 150-158 px frontal-equivalent), inflating turned-view errors by about 1.5x and making yaws incomparable.
   - Required: a train split that spans yaw, scoring on landmarks or views not used for fitting, a pose-invariant normalizer, and a comparison against the template baseline.

Needs the owner:
3. **Registry approval rests on an acceptance this reviewer cannot see.** `chehra-head` was set to `approved` (local-only) in the implementation commit, before this review, citing the owner's acceptance of the FLAME 2023 Open content restrictions on 2026-12-15. That acceptance is recorded only by the authoring session. The owner should confirm it directly. Loading still needs a signed manifest, so nothing loads in this repo without a local signer.

Non-blocking:
4. The landmark mapping is approximate: brows are 10-15 mm off and profile landmarks are hallucinated by MediaPipe when occluded, which likely drives the 40 percent rejection at -50 degrees. The dense105 brow points are themselves geometric estimates, so part of the gap may sit on the head side.
5. Intrinsics are a fixed heuristic (1.2 x the longer side); the error budget includes unknown focal error.
6. The trust boundary is described honestly: the development signer's key was discarded, the signature and allowlist stay in the ignored cache, and release signing is not provisioned. `distribution: local-only` correctly refuses download URLs and downloads.

## Not verified

Owner acceptance of the licence restrictions (see 3), generalization to other subjects, metric 3D accuracy, GitHub Actions, the Rust, desktop and Playwright suites (no Rust or UI change in these commits).

## Rollback

This record changes only documents and state. Revert it to restore `review: PENDING`.

## Owner confirmation (2026-12-16)

The owner confirmed directly to the reviewer, in this session: "Yes, I accepted" the FLAME 2023 Open content restrictions (no pornographic, fake, misleading or defamatory content) for local fitting. Finding 3 is resolved. Findings 1 and 2 still block approval.

## Fixes after review (2026-12-16, Claude Opus 5.5; the reviewer wrote these, so a different reviewer must check them)

1. Install-all: `models.py install` with no ids now skips an absent local-only entry with a message instead of failing; an explicit id still refuses to download. Test `test_install_all_skips_absent_local_only_entries` fails on the old code and passes now.
2. Evaluation protocol: `split_views` trains on every view except the two most turned and refuses a training yaw span under 15°; `held_out_error` fits on half of a held-out view's landmarks and scores the unseen half (two folds); `pose_invariant_iod_px` normalizes by the fitted head's eye-corner distance at the head origin's depth; a zero-shape template baseline is scored the same way. Three tests cover the split, the yaw-invariance of the normalizer and that the right shape beats a wrong one on unseen landmarks.
3. (Superseded by review-4: this comparison used shape-dependent normalizers.) Real run with the new protocol: train span 48.9°, held-out NME 0.0831 and 0.0930, template baseline 0.0821 and 0.0926. The finding stands in a stronger form: on real held-out views the fitted identity is no better than the template. The likely causes are the approximate mapping (brows 10-15 mm), MediaPipe's hallucinated occluded landmarks at profile, and the heuristic focal length; none was changed here.
