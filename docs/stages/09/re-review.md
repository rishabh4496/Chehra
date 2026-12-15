# Stage 09 independent re-review of the post-review fixes

Date 2026-12-15. Scope: branch tip `a3f719a` (implementation `cca6dfd` by Claude Sonnet 5.5, fixes `7607647` by Gemini 4 Hydrogen High, records `42d1e71` and `a3f719a`), diff base the approved Stage 08 closure `92ed2a8`.

**Reviewer: a fresh-context Claude subagent** (same model family as the Stage 09 author, no access to the author's reasoning), in a throwaway detached checkout, started by Claude Sonnet 5.5 at the project owner's request. This is a weaker form of independence than a different model family. A separate earlier review of `cca6dfd` by Gemini 4 Hydrogen High exists only as an unpushed local commit (`29a25d7`, branch `stage/09-review-record` in `G:\workspace\Chehra-stage09-review`); it is not part of this branch and predates the fixes.

## Verdict: APPROVED WITH LIMITATIONS

No blocking defect and no fake metric was found. The state file keeps `advance_allowed` false until the project owner accepts this reviewer arrangement.

## Reproduced by the reviewer (all exit 0)

`tests/reference` 36 OK; `project` 36 (1 skipped); `ipc` 12; `registry` 31; `scheduler` 9; `charter` 9; `npm ci` and `npm run build`; `scan_secrets.py`; Playwright `test_project_ui` + `test_design_system` 7 run, 2 env-gated skips. Regenerated screenshots were discarded.

## Independent checks

- **Pose math:** the reviewer built its own rotation matrices (yaw -180..180, pitch +-89, with roll) and found 0 mismatches. 4x4, 3x3, list and uniformly scaled matrices work; NaN, inf, zero, 2x2, ragged, string, None and flat inputs return no pose. Bin boundaries are inclusive exactly as intended (yaw -50/-15/15/50, pitch 15/35).
- **Observed vs inferred:** an inferred (mirrored) view is never counted as observed in `plan` or in `coverage`.
- **Legacy data:** a Stage 08 item without pitch, metrics, advice or warnings works in `summary` and `detail`, is JSON-serializable, and shows as "unmeasured". Duplicate counting was right.
- **Face quality probes:** landmarks exactly at 0 or 1 pass, -0.2 is "cut off", empty or missing blendshapes give no warnings, unknown names are ignored, a score of exactly 0.5 is not flagged, a tiny crop gives no metrics.
- **UI:** status is text, never colour alone; the Next-views text matches the backend fields; TypeScript types match the Python output.

## Findings (all non-blocking; fix before relying on them)

1. A sheared matrix gives a wrong yaw (30 degrees read as 41.3). MediaPipe transforms are rigid plus scale, so acceptable.
2. At pitch +-90 yaw is arbitrary (gimbal). Such a face is flagged "extreme pose" but still accepted.
3. `capture.plan([(nan, 0)])` counts a NaN yaw as an observed Right profile (`yaw_bin` falls through to the last case); a NaN pitch is dropped silently instead of counted as unmeasured. `pose` never produces NaN; stored JSON could.
4. Samples at Moderate or Steep pitch are not counted and the UI never says so (`plan([(0, 50)])` shows 0 observed with no note). Only a missing pitch gets the "unmeasured" note.
5. The older "Angle coverage" card counts by yaw only, so it can contradict the plan card (a steep-pitch front sample gives `coverage.Front = 1` while the plan shows Front missing).
6. The optional hand model: a registry or hash failure raises the Face Landmarker install message, and once the hand file exists the check is fail-closed for all analysis, not optional.
7. The model size cap was raised from 8 MB to 16 MB for every artifact and `CHEHRA_MODEL_DIR` is a new override. Both are still hash-pinned.
8. `hand_occluded` counts any two hand landmarks inside the face box, so a background hand or another person's hand can reject the face (false-positive risk, uncalibrated).
9. Evidence drift: `evidence.md` still says no occlusion detector exists and "34 OK" (stale after `fix.md`). The hand-occlusion tests use a mocked `HandLandmarker`; the real hand model was never run on a real hand image. "Every rejection reason is produced by a test" is overstated: `test_every_rejection_has_an_actionable_reason` checks only the advice table.
10. Cosmetic: a legacy rejected face shows a trailing ". " when `advice` is missing.

## Limitations later stages must respect

- Known-angle fixtures are analytic matrices, not photographs. Real-photo yaw and pitch accuracy, pitch sign, blendshape behaviour and every threshold (blur 18, exposure 0.45, blendshape 0.5, near-duplicate 3 bits, enough 3) are uncalibrated and need an authorized labelled capture set.
- Only hand occlusion (uncalibrated, mock-tested) and frame-edge cutoff are automatic. Glasses and hair are a manual reviewer check.
- Not verified by this reviewer: real MediaPipe output on photographs, the signed-model smoke run and the Face plus Hand landmarker run, the Tauri window and cargo claims in `fix.md`, a real screen reader, GitHub Actions on this branch, and the reviewer-unavailability record. Token totals unavailable (`null`).

## Rollback

Revert `7607647` and `cca6dfd` with their record commits; base `92ed2a8`.
