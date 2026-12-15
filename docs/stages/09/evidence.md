# Stage 09 evidence: capture quality and coverage planning

Owner: Claude Sonnet 5.5 (playbook owner Sol 6.2 Medium; run at the project owner's request). Branch `stage/09-capture-planning`, worktree `G:\workspace\Chehra-stage09`, based on the approved Stage 08 closure `92ed2a8`. Implementation commit `cca6dfde836fc8b1c836c71436ace3a928c9a5eb`. Preferred reviewer Sonnet Medium; Codex fallback authorized.

## What was built

- `workers/python/capture.py` (pure functions): pose from the face transform (`pose`: yaw and pitch from the forward axis), yaw bins (five) and pitch bins by magnitude (Level up to 15 degrees, Moderate tilt up to 35, Steep above), measured sharpness and clipped-pixel fractions, non-blocking warnings, the reason-to-advice table, and `plan`.
- `workers/python/reference.py`: each analyzed face now carries `yaw`, `pitch`, `metrics` (sharpness, dark and bright fractions), blocking `reason` plus `advice`, and non-blocking `warnings`. New blocking reason: face cut off by the image edge. Expression comes from MediaPipe blendshapes (`output_face_blendshapes` is now requested): mouth open, smiling or eyes closed above 0.5 produce a warning, not a rejection. Extreme pose (yaw over 80 or pitch over 45) is a warning. `summary` adds `plan`, `duplicates` and per-item `advice`; `detail` adds frame advice.
- UI (`ReferencesView.tsx`): a "Next views to capture" card (what to capture, each marked not captured, inferred or optional), observed-view count, repeated-file count and redundancy notes; rejected files show their advice; face candidates show pitch, advice and notes.

## Design decisions

- **Observed vs inferred.** Coverage counts only reviewer-accepted real samples at a measured pitch. If one side of a view is observed, the opposite side is listed as `inferred` with the note that a mirrored side is not evidence of that side's anatomy, and it still appears in the capture list (after views that cannot be inferred). Nothing inferred is ever counted.
- **Missing genuine views first**, in order: Front, Left and Right three-quarter, Left and Right profile, then one optional tilted front view.
- **Occlusion** is only measured as "face cut off by the frame edge". Real occlusion (hand, glasses, hair) is not detectable from the landmark model, so it is not claimed; it stays a reviewer judgement at face selection.
- Pitch sign is unverified against screen direction, so bins use its magnitude only (shortcut noted in `capture.pose`).
- Thresholds (blur 18, exposure 0.45, blendshape 0.5, near-duplicate 3 bits, three samples are enough) are uncalibrated constants marked as shortcuts.

## Verification (checkout `cca6dfd`, all exit 0)

| Check | Result |
| --- | --- |
| `tests/reference` | 34 OK (13 new in `test_capture.py`; flow tests extended). Also 34 OK under the hash-pinned runtime venv (MediaPipe 1.4.0). |
| Known-angle fixtures | 17 yaw x 9 pitch analytic rotation matrices (-80..80, -40..40) round-trip within 0.11 degrees; five yaw bins and the pitch bins checked at known angles; bad or NaN matrices give no pose. |
| Unsuitable photos with actionable reasons | Every reason string in `capture.REASONS` has advice of 20+ characters; unknown import errors fall back to a supported-formats message; blur, exposure, crop size, frame-edge cut, duplicate and no-face are each produced by a test and surface advice; Playwright shows the advice and the five-view plan after a rejected import. |
| Planner | Empty set asks for all five views, front first; mirror is `inferred` and listed last among required views; full level coverage leaves only the optional tilt; unmeasured pitch is not counted; redundancy reported. |
| `project` 36 (1 skipped), `ipc` 12, `registry` 31, `scheduler` 9, `charter` 9 | OK |
| Playwright `test_project_ui` (6, 2 env-gated skips) and `test_design_system` | OK |
| `npm run build`, `scan_secrets.py`, `compileall` | exit 0 |
| Real library | With the hash-pinned runtime and the registry-pinned model, `analyze` ran the real FaceLandmarker and FaceDetector with blendshape output enabled on a no-face image: rejected visibly, zero coverage, original unchanged. |

## Limits and risks

- "Known-angle fixtures" here are analytic rotation matrices, not photographs. Mapping from a real photo to an angle still depends on MediaPipe, whose absolute accuracy and pitch direction are unverified (Stage 08 limitation 2). A labelled authorized capture set is needed to calibrate, and none was available.
- Blendshape names (`jawOpen`, `mouthSmileLeft/Right`, `eyeBlinkLeft/Right`) and the 0.5 cutoff were not observed on a real face; no real face was run this stage.
- No occlusion detector exists; no automatic rejection of glasses, hair or hands.
- Existing reference sets analyzed before this change lack `pitch`; they keep working but their accepted samples count as "unmeasured" in the plan until re-analyzed.
- Not verified: native Tauri window, GitHub Actions on this branch, screen reader. Token totals unavailable (`null`).

## Rollback

Revert `cca6dfd` and the records commit; base is `92ed2a8`.
