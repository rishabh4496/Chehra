# Stage 10 independent review

Reviewer: Claude Sonnet 5.5 (effort level unverified; preferred Opus High, owner-authorized fallback in force), separate checkout of `5fa56d8`, 2026-12-15. Implementer: Gemini 4 Hydrogen High. Reviewed `d21e0b2` (calibration, bundle adjustment, FLAME gate) and the `5fa56d8` records. Hardening fixes by the reviewer: `c30da448c1ef8774d63b8960fdeb8921dfa369a2`.

## Verdict: CHANGES REQUIRED (gate not met). Stage 10 stays BLOCKED.

The code is sound once the fixes below are applied. The acceptance gate, however, needs two things that do not exist yet: an approved, hash-pinned FLAME 2023 Open asset ("fit only approved Open asset") and a held-out **real-view** reprojection on authorized captures. Neither was provided, so the gate is not met and Stage 11 stays gated. Nothing here approves or enables FLAME.

## Reproduced (all exit 0, `5fa56d8`)

`tests/calibration` 3 OK (system Python and the hash-pinned venv); reference 36, project 36 (1 skipped), ipc 12, registry 31, scheduler 9, charter 9 OK; `scan_secrets.py` 0; OSV scan 459 packages, 0 findings; `compileall` clean. `registry/models.json` is unchanged by Stage 10: `flame-2023-open` is still `quarantined` with null hash and size; only the two MediaPipe artifacts are approved.

## Independent probes

- **Asset gate fails closed:** with the real registry, `load_approved_flame_asset` raises `AssetBlockedError` with and without a `.pkl` path; a signed safetensors fixture loads only when the registry entry is approved and the hash matches.
- **Rotation inverse:** round trip was exact except within about 1e-4 rad of pi (worst error 2.6e-5, eigen-decomposition of a non-symmetric matrix).
- **Scale:** a FLAME-sized synthetic asset (5023 vertices, 100 shape, 50 expression, 68 landmarks, 5 views) fitted in about 19 s for 20 LM iterations, so one fit stays well under a minute.
- **Inputs:** negative weights produced a NaN warning, an out-of-range `iod_pair` raised a bare IndexError, a focal guess 3x too small was silently clamped to a 10% wrong answer, and the asset file was read fully before its size was compared.

## Fixed by the reviewer in `c30da448c1ef8774d63b8960fdeb8921dfa369a2` (tests in `tests/calibration/test_hardening.py`, 6 new)

1. `matrix_to_rodrigues`: exact across [0, pi] (round trip below 1e-9 including pi).
2. `ParametricHeadAsset` validates `iod_pair` (two different landmarks), `faces` shape and non-empty landmarks, so a bad signed asset fails with `CalibrationError`.
3. `ViewObservation` validates shapes, finiteness and non-negative weights.
4. A focal estimate that hits its search bound now raises instead of returning a clamped, wrong value. Initial focal must be within about 2.5x of the truth.
5. The asset size is checked from `stat` before the file is read.
6. The inlier-mask projection no longer divides by a depth near zero.

## Limitations that cannot be fixed in code

1. `flame-2023-open` needs the owner's legal clearance, an owner-account download, a sandboxed pickle-free conversion and an exact SHA-256 and size in the signed registry. Its licence adds provider restrictions (for example no fake or misleading content) that the owner's legal review must judge against Chehra's purpose. I did not fetch or enable it.
2. Held-out real-view reprojection needs private authorized captures (`CHEHRA_STAGE08_AUTHORIZED_CONFIG`). All reported errors (nme_iod 0.0018, held-out 0.0004) come from synthetic noise-free-model data, so they say nothing about real faces.
3. Intrinsics model: one shared focal scale, principal point fixed at the image centre, no lens distortion.
4. The fit uses finite-difference Jacobians (fine at this size, the first thing to optimise if views or shape dimensions grow). The silhouette term is nearest-point with all observed contour points in memory.
5. Not verified: GitHub Actions on this branch, GPU use, Windows native app. Token totals unavailable (`null`).

## Rollback

Revert c30da448c1ef8774d63b8960fdeb8921dfa369a2 and the records commit; base `5fa56d8`.
