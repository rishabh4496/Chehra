# Stage 10 evidence: camera calibration, bundle adjustment, and FLAME Open gate

Stage 10 was started from approved Stage 09 (`007b34a1491ce0290fc1da3dd8fddcd206f4a372`) by **Gemini 4 Hydrogen (High)** (playbook owner `Luna 6 XHigh` unavailable in this session) on branch `stage/10-camera-fitting` in worktree `G:\workspace\Chehra-stage10`. Implementation commit: `d21e0b2c14378314c526ad46dfaf0731e7a9e84a`.

Status is **BLOCKED** pending external procurement and private real-view validation: `chehra-head` remains `quarantined` in [registry/models.json](../../../registry/models.json) (pinned to sha256 `3479d07e…`, 48,462,120 bytes, but not approved and not signed; see [chehra-head.md](chehra-head.md)), and held-out real-view human photographs are outside Git.

## What was built

- [0003-coordinates.md](../../decisions/0003-coordinates.md): Canonical coordinate conventions and units (right-handed world `+Y` up in meters, radians internally, OpenCV pinhole `+Y` down / `+Z` forward world-to-camera transform `[R | t]` with $\det(R) = +1$, MediaPipe normalized `[0, 1]^2` pixel mapping, and pickle-free asset boundary).
- [calibration.py](../../../workers/python/calibration.py):
  - `validate_rotation_matrix`, `project_to_so3`, `rodrigues_to_matrix`, `matrix_to_rodrigues`, and finite-value checks (mirrored reflections and `NaN`/`Inf` fail closed).
  - `load_approved_flame_asset`: fail-closed loader bound to `models.load(..., require_signature=True)` and `models.pick(..., ["chehra-head"])`, explicitly rejecting `.pkl` pickle files and verifying signed `.safetensors` tensors via `model_security.load_tensor`.
  - `fit_multiview`: two-phase IRLS Levenberg-Marquardt multi-view bundle adjustment with $SO(3)$ Lie-algebra tangent retraction, optimizing shared focal length, shared identity shape $\beta$, per-view pose $(\omega_v, t_v)$ and expression $\psi_v$, Huber robust landmark loss, soft silhouette contour loss, L2 regularization, outer outlier rejection, `freeze_shape` held-out evaluation, normalized landmark error (`nme_iod`), and per-vertex `compute_confidence_atlas` (unseen back-of-head vertices stay `0.0`).
- [test_calibration.py](../../../tests/calibration/test_calibration.py): Tests Rodrigues round-trip and mirror rejection, fail-closed quarantined `chehra-head` + `.pkl` refusal + signed `.safetensors` load, and 5-view synthetic known-camera recovery with 2 injected gross outliers (`+38/-25`, `-30/+32` px), silhouette constraints, confidence atlas, and held-out novel view reprojection.

## Observed synthetic recovery metrics & tests (all exit `0`)

| Check | Result |
| --- | --- |
| `python -B -m unittest discover -s tests/calibration -v` (Python 3.15.2 & pinned `.venv` NumPy 2.5.5) | 3 passed on both runtimes |
| Synthetic 5-view recovery (`fx_init=845` → `fx_gt=920`, noisy landmarks + 2 gross outliers) | `fx_recovered = 920.578 px`, `shape_rmse = 0.00432`, `outliers = 2`, `nme_iod = 0.001805`, `mean_px = 0.1961 px`, `max_rot_deg = 0.1234°`, `max_trans_m = 0.00075 m`, `front_conf = 0.7209`, `back_conf = 0.0000` |
| Synthetic held-out novel view (`+40°` yaw, `+12°` pitch, `freeze_shape=True`) | `held_nme_iod = 0.000394`, `held_mean_px = 0.0525 px` |
| `tests/reference` / `tests/project` / `tests/ipc` / `tests/registry` / `tests/scheduler` / `tests/charter` | 36 / 36 (35 pass, 1 symlink skip) / 12 / 31 / 9 / 9 OK |
| `python -m compileall -q scripts workers tests`, `scan_secrets.py`, `git diff --check` | Exit 0 |

## Blockers & rollback

1. `chehra-head` in `registry/models.json` is `quarantined` but now pinned (sha256 `3479d07e…`, 48,462,120 bytes) pending the owner's acceptance of the provider restrictions, a reviewed landmark mapping and a signed manifest. See [chehra-head.md](chehra-head.md).
2. Held-out **real-view** reprojection requires private authorized captures (`CHEHRA_STAGE08_AUTHORIZED_CONFIG`). Token totals are `null`.
3. Rollback: revert `d21e0b2c14378314c526ad46dfaf0731e7a9e84a` and the Stage 10 records commit (or remove worktree `G:\workspace\Chehra-stage10`) to return to `007b34a`.
