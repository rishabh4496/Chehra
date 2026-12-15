# Stages 23–25 evidence — Scene analysis, occlusion, transparent objects & contact deformation

Branch: `stage/13-skin-appearance` (Stages 23–25 milestone).
Status: **APPROVED_WITH_LIMITATIONS** (license-clean MediaPipe hand + classical guided-filter + manual matte fallback; quarantined `sam2.1-hiera-small`, `depth-anything-v2-small`, `birefnet-dis` and rejected `raft`/`vitmatte` remain disabled; real annotated clips pending).

## Implemented (`workers/python/scene.py`)
- **Stage 23**: `resolve_scene_protection` (hard non-target person mask protection, hand depth-ordered occlusion, `polygon_to_mask` / `manual_protect_mask`, classical OpenCV `guided_alpha_refine`), `evaluate_occlusion_metrics` (IoU & boundary F-score).
- **Stage 24**: `transparent_boxes_xywh` (`"glasses" | "cup" | "reflective"`) + `manual_transparent_mask` outputting separate `transparent_mask` with explicit `transparency_warning=True` and `refraction_unsupported=True`.
- **Stage 25**: `apply_contact_deformation` (signed-distance soft-tissue compression clamped `<= max_displacement_m` after temporal blending, smooth release decay, explicit `physically_exact=False` & `ambiguous_force_unsupported=True`).

## Validation
- `.\.venv\Scripts\python.exe -B -m unittest discover -s tests/scene -v`: 3/3 passed, exit 0.
- Independent read-only re-review (`research` subagent `9a93a686`): `APPROVED_WITH_LIMITATIONS`.
