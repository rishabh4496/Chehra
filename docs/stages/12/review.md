# Stage 12 independent review: mesh-texture path

Reviewer: Claude Sonnet 5.5, fresh context, separate detached checkout (HEAD 7493767), reasoning effort not verifiable. Not the author (Claude Opus 5.5). Preferred reviewer Sol 6.2 High is unavailable, per the owner's arrangement.

## Verdict: APPROVED WITH LIMITATIONS

Scope is the mesh-texture path on synthetic evidence. The full Stage 12 gate is NOT met. Real-media acceptance (held-out views, 360 preview, saved identity from consented media) is blocked, and the Gaussian avatar is blocked pending a PyTorch/gsplat decision. Stage 13 must not start on this verdict alone.

## Checked

- `texture.py` read line by line. Atlas, barycentric formulas, perspective-correct interpolation (`b/z*d`) and back-face sign are correct. The rasterizer, `project_points` and the fusion rounding all use integer pixel centres. `lookup` matches `texels()` for in-triangle texels, and hypotenuse-clamped texels land on the diagonal. Fusion semantics hold: genuine priority, confidence 0 for synthetic and unobserved texels, unobserved fill marked. `save_identity` writes data before manifest. `load_identity` hashes and parses the same bytes, refuses pickle, and runs shape checks.
- `evaluate_texture.py`: consent and pin gating still run in `prepare` before `sample_frames`. Fusion uses training frames only (`zip(..., strict=True)`). The flat baseline uses the same atlas, confidence mask and pixels, so it is fair, though weak (see 6).
- `benchmark_texture.py`: output matches `benchmark.json`.
- No real video was decoded and neither evaluator was run on real media.

## Commands (exit codes)

All run from the review checkout: texture 0 (16 ran); calibration 0 (46 ran, 3 skipped); reference 0 (36); ipc 0 (12); registry 0 (33); scheduler 0 (9); charter 0 (9); project with `CHEHRA_TEST_ALLOW_MISSING_JUNCTION=1` 0 (36 ran, 1 skipped). Pinned venv texture 0 (16). Benchmark 0: PSNR 41.16/40.94, texels 997600, genuine 0.589, scored pixels 154707/149357 and gain error 0.0005 are identical to `benchmark.json`. Timings vary slightly (fuse 6.09 s, render 0.28/0.27 s, orbit 2.38 s). `compileall` 0, `scan_secrets` 0, `scan_dependencies` 0 (459 packages, 0 findings). The tree was clean after the runs.

Mutations (each reverted with `git checkout`):

| Mutation | Result |
| --- | --- |
| Swap s/t in `lookup` | caught (5 failures) |
| Uniform instead of cosine weights | caught (1) |
| `np.round` replaced by `floor` for the pixel lookup | caught (1) |
| Depth tolerance 2 mm to 3 cm | caught (1) |
| Identity hash check removed | caught (1) |
| Leak a held-out frame into `fusion_views` | caught (1) |
| Flat baseline replaced by the fused texture | caught (1) |
| Remove render-time clamp | SURVIVES |
| Remove `cos > MIN_VISIBLE_COS` | SURVIVES |
| Reference view = worst covered | SURVIVES |
| Unobserved fill = 0 | SURVIVES |
| `allow_pickle=True` | SURVIVES |
| Remove the confidence range check | SURVIVES |

I did not re-run the author's five listed mutations. The two floor-pixel and tolerance mutations above are not in `evidence.md`.

## Findings

1. Non-blocking, `.gitignore`: `identity.npz` and `identity.json` are not ignored outside `.cache/` (checked with `git check-ignore`; only `*.png` and `.cache/` match). `evaluate_texture.py:135` accepts any `--out`, so a person's reusable likeness texture can land in the repo as untracked content. Add ignore rules, or refuse an `--out` inside the repo.
2. Non-blocking, `texture.py:286`: `inf` in the `atlas` array raises `OverflowError` (probed), not `CalibrationError`. It is still refused, but a caller catching `CalibrationError` would crash. Add `OverflowError` to the except tuple at line 291.
3. Non-blocking, `texture.py:52,293`: `save_identity` accepts a cell above 64, but `load_identity` refuses it. Probed with the 192-face test head at atlas 1024 (cell 73): the round trip is refused. The real head (cell 10) is unaffected. Validate the cell at save time or relax the load limit.
4. Non-blocking, `texture.py:299`: only confidence is range-checked. Color is only finite-checked, so huge or negative values load. The "range checks" claim is partial.
5. Non-blocking, `texture.py:178-179`: the fixed 2 mm depth tolerance is not scaled to the pixel footprint. At grazing angles near cos 0.15, half-pixel rounding gives about 1.7 mm error at 0.55 m and more at larger distances. This hides visible texels near the silhouette, which loses coverage but never gives wrong colour. The cosine threshold, reference choice and fill value have no test (survivors above).
6. Non-blocking, `evaluate_texture.py:31`: the baseline is the median texture colour, not the best constant for the held-out frame. It is fair but easy to beat, so "beats the baseline" is weak evidence on real media.
7. Non-blocking, honesty, `evaluate_texture.py:109,130`: the output and identity provenance hard-code `owner-confirmed local fitting and evaluation`. The gate trusts config flags only, and nothing blocks pointing it at the withdrawn video. The blocker is recorded only in prose. A consent record bound to subject authorization (`docs/consent.md` step 3) should gate real runs before any real-media evidence is accepted.
8. Non-blocking: no test covers `evaluate_texture.run` or its gating. The existing `tests/calibration/test_evaluation.py` covers `prepare` only through `evaluate_multiview.run`.
9. Non-blocking: the render-time clamp (`texture.py:229`) is effectively redundant, since barycentrics already stay inside the cell. The "never blends another face" claim is true but not independently tested.

Records are honest. `evidence.md` states the synthetic-only scope, that PSNR is an upper bound with no photorealism claim, the real-media withdrawal, and both blockers. `PROJECT_STATE.json` and `benchmark.json` match what ran, and `token_usage` is null. No blocking findings.

## Not verified

Any real-media behaviour, including `evaluate_texture.py` end to end, the fit and pose stage, and the real 360 preview. Gaussian avatar. GPU rendering. Photorealism. Subject consent. The author's five mutations were not re-run. I did not check that the Stage 10 and 11 real-media evidence needs re-validation.
