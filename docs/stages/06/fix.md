# Stage 06 fix for review `CHANGES_REQUIRED`

Addresses the three blocking findings in [review.md](review.md). Fix commit `e7998f8858ecece5a4a13b933952f08ce5a4ec5b` on `stage/06-design-system`. I wrote this fix, so re-review must be done by someone other than the Sonnet reviewer who raised the findings.

## Changes

1. **Fabricated data** (`apps/desktop/src/App.tsx`, `data/studioData.ts`, `views/WorkspaceViews.tsx`): Identity Library, Faceset Studio, Timeline, Masks and Jobs show sample data only in the explicit "Design Preview Session". Without a project they show "No project open". A project that is not the preview shows "No <thing> yet". The preview has a persistent "Design preview: sample data" banner with a Close Preview button. The invented second recent project is gone; the Dashboard says there are no recent projects until Stage 07.
2. **Registry counts**: `MODEL_REGISTRY_SUMMARY` and the counts are now derived from `registry/models.json` (tsconfig `resolveJsonModule`). The Model Manager table shows all 15 artifacts; the badges read 2 Approved / 4 Quarantined / 9 Rejected. The Session Inspector badge uses the same counts.
3. **Controls that did nothing**: "Create Local Project" is now a disabled control that says project storage ships in Stage 07 (the in-memory create path is deleted). "Play Preview" is removed. Job buttons are renamed "Cancel Sample Job" and no longer claim output is preserved.
4. Non-blocking items also handled: Diagnostics is labelled "Hardware Reference Sample (not this machine)"; `MASTER.md` trailing-whitespace removed and a no-sample-data rule added.

## Tests added to `tests/e2e/test_design_system.py`

- Fresh launch: five project-scoped views show "No project open" and none of six sample markers; Create Local Project is disabled.
- Model Manager badge and row count equal the counts read from `registry/models.json`.
- Preview mode shows the banner, passes the contrast and accessible-name audit in both themes on the five sample views, has no Play button, and Close Preview returns to empty.
- I confirmed the new test fails against the pre-fix source (first failure: Create Local Project not disabled), then passes after the fix.

## Results (checkout of the fix, all exit 0)

| Check | Result |
| --- | --- |
| `npm ci`, `npm run build` (`tsc --noEmit && vite build`) | 27 modules; bundle `index-B6UukY4a.js` |
| `tests/e2e/test_design_system.py` | 1 test, OK |
| charter / ipc / scheduler / registry | 9 / 7 / 9 / 27 tests OK |
| `scan_secrets.py`, `scan_dependencies.py` | exit 0; 440 packages, 0 findings |
| `git diff --check` | exit 0 |

Screenshots in `docs/stages/06/screenshots/` were regenerated from the fixed build; the Dashboard now shows the correct registry counts and the disabled create control.

## Not verified

Not re-run for this fix: `cargo fmt`, Clippy and the Rust tests (no Rust files changed). The app was not launched in a Tauri window. No screen-reader pass. GitHub Actions has not run on this branch. Token totals unavailable (`null`).

## Rollback

Revert `e7998f8`; the prior state is `9fb3243` (review record).
