# Stages 26–28 evidence — Multi-pass renderer, linear-light compositing & anti-hallucination gate

Branch: `stage/13-skin-appearance` (Stages 26–28 milestone).
Status: **APPROVED_WITH_LIMITATIONS** (deterministic mesh-texture 6-plane renderer; Gaussian splatting stays disabled due to Stage 12 PyTorch/gsplat runtime blocker; real-media calibration pending).

## Implemented (`workers/python/compositor.py`, `workers/python/appearance.py`)
- **Stage 26**: `RenderPlanes` & `render_frame_planes` outputting `rgb_linear` (premultiplied), `alpha`, `depth`, `normals`, `motion` (reusing `face_id`/`bary` without double rasterization), `confidence`, `backend="mesh-texture"`, `gaussian_supported=False`; `estimate_constrained_lighting` clamped to `[0.65, 1.45]` ratio; contact-deformed vertex alignment across mesh render and corneal/oral overlays.
- **Stage 27**: `composite_frame` implementing linear-light premultiplied compositing, `restoration_enabled=False` default policy enforcement, guided-filter silhouette clamp (`alpha <= 1e-6`), intra-shot DIS optical flow residual check (suppressed across shot boundaries), confidence gating with original-frame fallback, exact byte-for-byte `protected_hard_mask` invariance, and `summarize_sequence_qa`.
- **Stage 28**: `AntiHallucinationGate.verify_frame` independently validating protected-pixel invariance, identity lock & similarity, landmark reprojection NME, temporal warp error, and confidence with fail-closed `CompositorError` on `NaN`/`Inf`.

## Validation
- `.\.venv\Scripts\python.exe -B -m unittest discover -s tests/compositor -v`: 2/2 passed, exit 0.
- `.\.venv\Scripts\python.exe -B -m unittest discover -s tests/appearance -q`: 6/6 passed, exit 0.
- Independent read-only re-review (`research` subagent `4c1ab739`): `APPROVED_WITH_LIMITATIONS`.
