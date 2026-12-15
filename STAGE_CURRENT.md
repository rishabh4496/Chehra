# Stage 11 — Multi-view optimization and uncertainty

Status **IN REVIEW**. Stage 12 is not authorized until an independent reviewer approves.

- Implementation `9b299ff` on `stage/11-multiview-uncertainty`. Read [evidence](docs/stages/11/evidence.md) and [real results](docs/stages/11/evaluation.json).
- Added: visibility-gated joint fitting, Laplace shape uncertainty with per-vertex std, per-region summaries, and a held-out uncertainty calibration check.
- Synthetic: the shape posterior is calibrated (coefficient z std 1.05, 2σ coverage 0.95) and held-out 95% coverage is 0.95.
- Real: at 10×6 the uncertainty is overconfident about fivefold (coverage 0.61), and the fitted identity no longer beats the template. 50×10 is near calibrated but its shape is implausible.
- The release signing identity is a Stage 36 release blocker (owner decision, 2026-12-16).
