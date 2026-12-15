# Stage 14 evidence — Hair, ears, neck and full-head boundaries

Branch: `stage/13-skin-appearance` (Stages 13–14 milestone).
Status: **APPROVED_WITH_LIMITATIONS** (synthetic fixtures; real-media subject evaluation pending).

## Implemented (`workers/python/appearance.py`)
- `classify_head_regions`: partitions `ParametricHeadAsset` faces into `face_core`, `ears`, `neck`, and `scalp_back` from canonical template bounds and landmark midpoints, plus `seam_faces` across region boundaries.
- `render_appearance(..., mode="face-only" | "full-head")`: masks non-`face_core` faces (`alpha = 0`) in `face-only` mode so target hair/ears/neck pixels remain protected.
- `filter_supported_views`: rejects unsupported rear views (`|yaw| > 110 deg`) by default or filters them with `reject_unsupported=False`.
- `region_uncertainty_summary`: reports observed vs inferred texel coverage and mean confidence per region and seam.

## Validation
- `.\.venv\Scripts\python.exe -B -m unittest discover -s tests/appearance -v`: 6/6 passed (including 4-region partition, seam render, `face-only` protection, `+-155/110 deg` boundaries, and topology mismatch errors), exit 0.
- Independent read-only review (`research` subagent `146dd25c`): `APPROVED_WITH_LIMITATIONS`.
