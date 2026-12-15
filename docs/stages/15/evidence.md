# Stages 15–17 evidence — API provider adapters, geometry-guided expansion & validation

Branch: `stage/13-skin-appearance` (Stages 15–17 milestone).
Status: **APPROVED_WITH_LIMITATIONS** (offline-by-default, mocked provider transports in CI; live paid API calls deferred to authorized spend/smoke test).

## Implemented (`workers/python/expansion.py`, `workers/python/texture.py`)
- **Stage 15 (Provider adapters)**: `ProviderBroker` (`offline_mode=True` default, zero network calls when offline), `PROVIDER_CAPABILITIES` (`openai` multipart `/v1/images/edits`, `gemini` `generateContent`, `flux` `input_image_N` + async `https://*.bfl.ai` polling), `UploadConsent` (`cloud_faceset_expansion` scope + hard USD budget cap), `WindowsCredentialKeyring` (Win32 Credential Manager via `ctypes`) + `MemoryKeyring`, `redact_secrets`, and pixel/size-bounded `validate_image_bytes`.
- **Stage 16 (Geometry-guided faceset expansion)**: `pose_grid` (5/39/95/180 bins without 360 duplicate), `occupied_pose_bins` (measured directly), `render_geometry_guide` (world-normal guide aimed at head center), `expansion_cache_key` (11-field SHA-256), `ExpansionCache` (symlink-safe, strict JSON, local image path binding, zero repeat API calls on identical keys), immutable `ExpansionCandidate` (`origin="synthetic"`, `genuine=False`), and `set_status` blocking approval of duplicate/rejected candidates.
- **Stage 17 (Synthetic validation & weighting)**: `validate_candidate` (pose, reprojection, appearance drift, dhash duplicate, `NaN` rejection), `select_training_views` (synthetic weight <= 0.35 < genuine 1.0), `fuse_texture(..., view_weights=...)`, and `validate_synthetic_ablation`.

## Validation
- `.\.venv\Scripts\python.exe -B -m unittest discover -s tests/expansion -v`: 6/6 passed, exit 0.
- `.\.venv\Scripts\python.exe -B -m unittest discover -s tests/texture -q`: 23/23 passed, exit 0.
- Independent read-only review (`research` subagent `147ad331`): `APPROVED_WITH_LIMITATIONS` (two minor non-blocking notes on FLUX polling host pin/redaction and `status=="rejected"` check also remediated immediately after).
