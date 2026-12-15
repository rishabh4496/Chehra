# Stages 19–22 evidence — Driving performance, eye/corneal rig, and mouth/oral-cavity proxy

Branch: `stage/13-skin-appearance` (Stages 19–22 milestone).
Status: **APPROVED_WITH_LIMITATIONS** (synthetic 68-landmark fixtures & synthetic VFR MKV; real consented driving footage remains outside scope).

## Implemented (`workers/python/performance.py`, `workers/python/calibration.py`)
- `calibration.solve_weak_perspective_pose`: shape/weight-validated weak-perspective pose initializer rejecting degenerate/collinear inputs.
- **Stage 19**: `probe_video_pts` (ffprobe VFR PTS extraction with strict monotonic/JSON checks), `OneEuroFilter` (adaptive velocity smoothing on pose, expression, and 5-channel eye/jaw rig), `track_driving_performance` (identity-similarity primary ranking, all-rival ambiguity check, refusal to switch to non-target faces, shot-cut reset of `prev_bbox`/`prev_ext`/`prev_expr`/filters).
- **Stages 20–22**: `clamp_anatomy_and_expression` (gradient-projected inner-lip non-penetration across iBUG `(61,67),(62,66),(63,65)`, consistent `lip_contact` vs `inner_mouth_observed`, conservative `dental_detail_inferred=True`), `render_corneal_and_oral_overlay` (camera-space `LightRig` transform, `cv2.fillPoly` masked eye corneal glint & oral darkening, gated on `frame.locked`).

## Validation
- `.\.venv\Scripts\python.exe -B -m unittest discover -s tests/performance -v`: 3/3 passed (true VFR MKV PTS, 3-face ambiguity + IoU distractor + shot-cut reset, One-Euro blink impulse + 68-lm lip solver + corneal/oral overlay), exit 0.
- `.\.venv\Scripts\python.exe -B -m unittest discover -s tests/calibration -q`: 47 passed, 3 skipped, exit 0.
- Independent read-only re-review (`research` subagent `d5acd77d`): `APPROVED_WITH_LIMITATIONS`.
