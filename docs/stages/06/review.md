# Stage 06 independent review

Verdict **CHANGES REQUIRED** for implementation `df226dfb8c1c6e41d52048bd0bfd7a3d16e0a47b` and handoff `316a263`.

Reviewer: Sonnet-family model (preferred reviewer `Sonnet High`; the model's effort level cannot be verified from inside the session). Review ran in a separate checkout. Token totals were unavailable (`null`).

The design system itself is sound. The acceptance gate also says "no placeholder controls", and the stage contract forbids fake UI, metrics and placeholders presented as working. Those two conditions are not met.

## Reproduced and passing

| Check | Result |
| --- | --- |
| `npm ci` then `npm run build` in `apps/desktop` | exit 0; bundle hashes `index-0fAkzj2B.css` and `index-DGeFoWfW.js` match the evidence |
| `tests/e2e/test_design_system.py` (Playwright, `vite preview`) | exit 0, 1 test |
| charter / ipc / scheduler / registry suites | 9 / 7 / 9 / 27 tests, all exit 0 |
| `scan_secrets.py`, `scan_dependencies.py` | exit 0; 440 packages, 0 findings |
| `cargo fmt --check` (workspace and desktop) | exit 0 |
| Own probe: page served with the exact `tauri.conf.json` CSP, all 12 views visited | 0 CSP violations, 0 console errors |
| Own probe: palette focus trap | Tab stays inside the dialog |

The five committed screenshots were viewed. They show no faces.

## Blocking findings

1. **Fabricated data is shown as live state on a fresh launch with no project open.** Reproduced by pressing the view shortcuts without loading anything.
   - Identity Library lists three identities with "Consent Verified", "Bins 24/39" and "Conf 0.94/0.86/0.71". In a consent-based product, an invented consent status is the most serious case.
   - Faceset Studio shows an occupied pose matrix ("Originals 5, Synthetic 6, Occupied 11/39") with working Approve and Reject buttons.
   - Jobs & Queue shows `job-104` running on `CUDA:0` at 64% with a working "Cancel Safely" button, and a 12% VRAM meter.
   - Timeline shows "Frame 120 / 480 (24.00 FPS)". Masks lists flagged frames 0214 and 0308 with confidences. Dashboard lists recent projects with file paths.
   - Source: `apps/desktop/src/data/studioData.ts` and the views that read it. Nothing labels these as sample data except the Dashboard button name.
   - Fix: show empty states until a project exists, or put all sample data behind an explicit preview mode with a persistent on-screen "sample data" banner, and add an E2E assertion that a fresh launch shows none of it.
2. **Model Manager counts contradict the registry it claims to be backed by.** The view says "Backed by registry/models.json" and shows "2 Approved · 3 Quarantined · 1 Rejected" (the Dashboard shows "2 Approved / 3 Quarantined"). `registry/models.json` has 2 approved, 4 quarantined and 9 rejected. BiRefNet and eight rejected assets are missing, and the list is a hard-coded six. Fix: read the counts from the registry, or add a test that fails when they diverge.
3. **Controls that look working but do nothing real.**
   - "Play Preview" only flips its own label and announces "Timeline playing preview"; the frame never advances.
   - "Create Local Project" announces "Created local project" and shows a `.chehra` path, but nothing is written anywhere.
   - "Cancel Safely" claims "prior project output preserved" with no backend behind it.
   - Fix: disable each with a stated gating stage, as the Export and Import controls already do, or label them as simulation.

## Non-blocking findings

- Diagnostics "Hardware Telemetry" is the author's machine (i9-14900K, RTX 4070) hard-coded. It is labeled "Stage 05 Reference Probe", but it will show wrong hardware on any other machine. Wire it to the real probe or mark it clearly as a reference sample.
- The E2E test does not check non-text contrast (3:1 for borders, icons and the focus ring), ARIA tab arrow-key behaviour, or modal focus return. It also skips text in disabled controls. The CSP result above is my own probe, not part of the suite.
- The "4K" screenshot is a 3840 CSS-pixel viewport, so the UI is tiny with a large empty area. The `device_scale_factor=2` screenshot is the real scaling evidence.
- The evidence says `git diff --check` reported zero errors. It reports four trailing-whitespace lines in `design-system/chehra/MASTER.md` (markdown line breaks, harmless).
- `stage/06-design-system` is based on the Stage 05 approval line, and `main` is still at Stage 03. Merge order across stages 04 to 06 needs a decision.

## Not verified

The desktop app was not launched in a Tauri window, so `check_protocol` and WebView2 rendering are untested. Dark/light screenshots beyond the five committed were not reviewed pixel by pixel. No screen-reader pass was done.

## Rollback

Revert `df226df` and `316a263` to return to the approved Stage 05 baseline `b41a557`.
