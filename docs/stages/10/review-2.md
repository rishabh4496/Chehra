# Stage 10 second independent review

Reviewed `0e37eb9` (asset pinning, Chehra head, converter, registry) on top of `d21e0b2` and the first review's hardening `c30da44`. Reviewer: a fresh-context Claude subagent in a throwaway checkout (same model family as the author of the later commits, so this is weaker than an outside review). Preferred reviewer Opus High; Codex fallback not used.

## Verdict: BLOCKED is the honest status. Code and asset tooling: approve with limitations. Gate: not met.

The gate needs an approved, signed asset and a real-view held-out reprojection. `chehra-head` is `quarantined` and unsigned, and every accuracy number comes from synthetic observations of the same model. Stage 11 stays gated. The state keeps `review: CHANGES_REQUIRED` only because the charter allows no other non-approved value; the remaining changes are external (owner decision, landmark mapping, key, captures), not code defects.

## Reproduced (exit 0)

All suites on system Python 3.15: calibration 20 (3 skipped without the bundle; 20 pass with `CHEHRA_BUNDLE_DIR` under the pinned venv), reference 36, project 36 (1 skipped), ipc 12, registry 31, scheduler 9, charter 9; secret scan 0; OSV 459 packages, 0 findings; `git diff --check` clean. `python -I scripts/convert_chehra.py` on the owner's bundle reproduced `3479d07e567c1e9b44ccc435f4505e0f1276c81f6e72cba775be2499ddfb9575` / 48,462,120 bytes exactly. The five academic FLAME pickles each exit 1 with the Academic Model License reason. All 16 registry entries validate; `models.pick(["chehra-head"])` refuses (quarantined); `load_approved_flame_asset` raises `AssetBlockedError` with no arguments and with the converted asset path (unsigned registry gate fires first). Import, tensor loading, `.pkl` and size checks also fail closed.

## Probes

Rejected as expected: NaN landmarks, all-zero weights, view-count mismatch, focal guess 2.5x or more off (raises; 2x off recovers 900.1), camera behind the head, mirrored or scaled rotations, object-array npz, 300 MB zip bomb (refused before unpacking), falsified zip header (CRC failure). No NaNs or mirrored geometry in any successful fit.

## Findings and what was done

Fixed in this change (tests in `tests/calibration/test_hardening.py`, now 22 calibration tests):
- A view with the wrong landmark count raised a raw numpy error; it now raises `CalibrationError`.
- An empty `contour_indices` was accepted; refused.
- A linked or hardlinked asset file raised `VerificationError` instead of `AssetBlockedError`; wrapped (still failed closed).
- Stale records: `PROJECT_STATE.json` test counts, `evidence.md` and `STAGE_CURRENT.md` still said `sha256: null` and `d21e0b2`; `0003-coordinates.md` stated a 1e-5 tolerance (code uses 1e-4) and an `.npz` loader that does not exist. All corrected.

Not fixed, recorded as limitations:
- `fit_multiview` has no converged flag. A badly wrong initial rotation near pi returns normally with `nme_iod` 0.53 (focal 635 instead of 900), and 50% gross outliers return a biased result (focal 805) with no breakdown warning. Callers must check `nme_iod` and `rejected_outliers`.
- No minimum-constraint check: a 1-view or 5-landmark fit succeeds while underdetermined. Non-positive `huber_delta_px`, negative regularization and wrong-size `init_shape` give bare errors.
- The one-shot loader reads the file before `load_tensor` re-hashes it, so there is no practical TOCTOU gap, only redundant reads.
- Approval of `chehra-head` also needs a hosted `source_url` (`validate` requires one).
- `HANDOFF.md` and `PROJECT_STATE.json` name `G:\workspace\Chehra-stage10` as the owner worktree; that checkout is still at `5fa56d8`.

## Not verified

The timing and overfitting table in `chehra-head.md` (the reviewer did not re-run it), bit-identity to the upstream pickle (nothing unpickled), licence acceptance, the MediaPipe-to-iBUG mapping, any real-view reprojection, GitHub Actions, the Playwright UI suites and the Rust and desktop suites.
