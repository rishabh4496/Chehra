# Historical asset audit

This audit predates the local approval and mapping work. Current status is in [mapping and trust](mapping.md) and [Stage 10 evidence](evidence.md).

# Stage 10: the Chehra head replaces the FLAME 2023 Open pickle

Date 2026-12-15. The owner built `G:\test file\chehra` (a pure-NumPy adaptation of FLAME 2023 Open with its own landmark embeddings). `chehra-head` is now the Stage 10 asset. `flame-2023-open` stays in the registry as a provenance-only `rejected` entry that pins the upstream pickle bytes (a pickle is never installed). See [flame-assets.md](flame-assets.md) for the upstream audit.

## What was checked before anything was pinned

| Check | Result |
|---|---|
| `chehra.npz` is a plain numeric zip (opened with `allow_pickle=False`), 8 arrays plus JSON metadata | yes |
| All eight arrays (`v_template`, `f`, `shapedirs`, `posedirs`, `weights`, `J`, `kintree_table`, `J_regressor` densified) equal the pinned upstream `flame2023_Open.pkl` | **bit-identical**, no extra arrays |
| `build_landmarks.py` (run from a scratch copy, `python -I`, no network or exec calls in the source) regenerates all four landmark `.npz` files | **identical** |
| Landmark validity | face ids 260-8946 (< 9976), barycentric weights non-negative, sum 1; all 105 dense points sit exactly on a vertex, so vertex ids are exact (no snapping) |
| Static scan of `chehra.pkl` (never loaded) | only `numpy` references |

Pinned: `chehra.npz` `1c14b089…620a` (47,306,647 bytes); `chehra_landmarks_dense105.json` `e91bb22d…a677` (10,358 bytes). `scripts/convert_chehra.py` turns them into `chehra_head.safetensors`, `3479d07e567c1e9b44ccc435f4505e0f1276c81f6e72cba775be2499ddfb9575`, 48,462,120 bytes, reproducible byte for byte. It carries geometry, 300 shape and 100 expression components, faces, 105 landmark vertex ids, the 17 jaw-contour ids (`contour_00-16`) and the iBUG outer eye corners 36 and 45 (88.2 mm apart on the template).

## Used and not used

- Used: `chehra.npz`, the dense105 JSON.
- Not used: `chehra.pkl` and the `.pkl` landmark files (`chehra.py` calls plain `pickle.load` on them; keep the NumPy and JSON paths), `chehra.py` and `build_landmarks.py` (not vendored; outputs verified instead), the 51, iBUG68 static and dynamic presets (the dynamic yaw-bin contour needs barycentric support and a pose-dependent loss that Stage 10 does not have).
- The dense105 file's own `landmark_indices` field is just 0..104 (the landmark order), **not** mesh vertex ids. The converter derives vertex ids from the face and barycentric data instead.

## Adjustable speed

`ParametricHeadAsset.with_components(n_shape, n_expr)` keeps the first components, like Chehra's `n_shape`/`n_expr`. Real asset, 5 views, 105 landmarks, noise 0.25 px, camera 0.6 m, ground-truth focal 1000 (pinned-runtime venv; the asset loaded through the signed fail-closed loader with an ephemeral test key, nothing written to the repo):

| Components (shape, expr) | Iterations | Time | Recovered focal | NME (IOD) | Mean px |
|---|---|---|---|---|---|
| 10, 6 | 8 | 1.6 s | 996.3 | 0.0025 | 0.30 |
| 30, 10 | 25 | 3.8 s | 998.9 | 0.0024 | 0.29 |
| 100, 30 | 25 | 30 s | 991.6 | 0.0022 | 0.27 |
| 300, 100 (full) | 2 | about 2.4 min | n/a | n/a | n/a |

The full basis is about 70 s per iteration, so it is unusable until the Jacobian stops deforming all 5023 vertices. More components also overfit 105 landmarks: shape error against the 6 nonzero ground-truth coefficients rose from 0.018 (10) to 0.09 (30) and 0.30 (100) while reprojection stayed flat. Use 30 shape and 10 expression as the default for landmark-only fits. These errors come from synthetic observations of the real mesh, not from photographs.

## Evidence (exit 0)

`tests/calibration` 20 tests (3 skipped without `CHEHRA_BUNDLE_DIR`; all pass with it, including reproducing the registry pin, the coordinate convention, and refusing all five academic files); registry 31 (16 entries, SBOM regenerated); both Playwright UI suites (7 ran, 2 skipped) with the new registry counts; reference, project, ipc, scheduler, charter unchanged; secret scan and OSV scan clean.

## Licence notice gap in the bundle

The bundle's `LICENSE_AND_ATTRIBUTION.md` says commercial use needs only attribution. FLAME 2023 Open also forbids pornographic use and fake, libelous, misleading or defamatory content (peer-reviewed analysis excepted), asks for citation of the FLAME paper, and requires changes to be indicated. The registry entry carries all of that, and any redistribution of the bundle should too. I did not edit your folder.

## Still needed before approval (nothing is enabled)

1. The owner's recorded acceptance of those content restrictions.
2. A reviewed mapping from MediaPipe landmarks to the dense105/iBUG order. The fit pairs observed landmarks with `landmark_indices` by position, and no mapping was supplied; none was invented.
3. A release signing key, and a hosted `source_url` for the approved file.
4. Held-out real-view reprojection on authorized captures.
5. Speed: deform only landmark and contour vertices in the Jacobian so that larger bases are usable.

## Rollback

Revert this commit; the owner's files were only read.
