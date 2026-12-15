# Stage 13 evidence — Skin microgeometry and appearance

Branch: `stage/13-skin-appearance` (branched from Stage 12 `ab1f5d8`).
Status: **APPROVED_WITH_LIMITATIONS** (mesh-texture appearance path verified on synthetic fixtures; Gaussian microgeometry remains blocked on Stage 12 `torch`/`gsplat` runtime qualification; real-media evaluation remains blocked pending consented subject authorization).

## Implemented (`workers/python/appearance.py`, `workers/python/texture.py`)
- Extracted `sample_views_on_atlas`, `estimate_exposure_gains`, and `clamped_atlas_coords` in `workers/python/texture.py`.
- `estimate_appearance`: separates specular-suppressed diffuse albedo from multi-view angular specular spikes, gating specular on `>= 2` genuine views, `confidence >= min_detail_conf`, and `v_spread > 0.02`.
- `_compute_multiview_detail_normals`: estimates regularized triangle-local `(du, dv)` detail normals solely from multi-view photometric residuals (never from diffuse pigment edges), intra-cell smoothed and clamped to 15 degrees.
- `render_appearance`: deforms tangent frames with expression before applying detail normals, enforces `ndotl > 0` for specular highlights, and exposes `rgb`, `diffuse`, `specular`, `normals`, `alpha`, `depth`, `confidence`, and `seam`.

## Validation
- `.\.venv\Scripts\python.exe -B -m unittest discover -s tests/appearance -v`: 6/6 passed, exit 0.
- `.\.venv\Scripts\python.exe -B -m unittest discover -s tests/texture -q`: 23/23 passed, exit 0.
- Independent read-only review (`research` subagent `146dd25c`): `APPROVED_WITH_LIMITATIONS` after resolving all 5 initial findings plus finiteness/shape guards.
