# Requirements and acceptance matrix

All gates below are planned. Stage numbers refer to the master specification. Numerical values are proposed targets unless stated otherwise. The entire stage sequence requires independent acceptance.

| ID | Requirement | Verification gate |
| --- | --- | --- |
| R01 | Charter, context and evidence | 00–01 · Review ADRs, threat model, context handoff and skill evidence. |
| R02 | Approved, attributable assets only | 02–03 · Verify exact hashes, licenses, notices and SBOM. Reject unknown, restricted, tampered and unsafe assets. |
| R03 | Reproducible desktop and worker foundation | 04 · Fresh build and CI lint, type, unit, build, secret and dependency scans. Invalid IPC and version mismatch rejected. |
| R04 | Resource-aware execution | 05 · Real hardware probe; simulated OOM and cancellation recover without corruption. |
| R05 | Accessible desktop workflow | 06–07 · Keyboard and contrast checks, screenshots at 1280×720, 1920×1080 and 4K scaling. Fresh launch empty; explicit reopen, save, recovery and traversal tests. |
| R06 | Consent and genuine references | 08–09 · Authorized fixtures, original hashes unchanged, mixed identity review, quality rejection and known-angle coverage tests. |
| R07 | Calibrated geometry and uncertainty | 10–11 · Synthetic camera recovery, held-out normalized reprojection by angle, no NaNs or mirrored geometry. Calibrate thresholds on authorized data. |
| R08 | Persistent identity and appearance | 12–14 · Save/reload, held-out renders, confidence, lighting and texture ablations, boundary checks and inferred-region labels. Record fitting time. |
| R09 | Optional provider expansion | 15–17 · Offline zero network, explicit upload consent and cost ceiling, redacted secrets, pose and drift checks, reject candidates, identical repeat uses cache with zero API calls. |
| R10 | Portable identity package | 18 · Offline import reproduces render within calibrated tolerance. Reject traversal, oversized archives and invalid checksums. |
| R11 | Selected-subject performance and anatomy | 19–22 · Timestamp alignment, cut and multi-person tests, blink, gaze, speech and lip contact fixtures. Flag uncertainty and unsupported dental detail. |
| R12 | Scene protection and interaction | 23–25 · Annotated occlusion IoU and boundary F-score, transparent-object review, collision tolerance and contact tests. Protect non-target people. |
| R13 | Render and composite | 26–28 · Verify RGB, alpha, depth, normals, motion and confidence; exact protected-pixel invariance before encoding; measure flow error and drift by shot. Inject wrong-person, mask and geometry failures. |
| R14 | Responsive viewport | 29–30 · Actual render, scrub stress, stale-frame cancellation and p95 latency. Target p95 input under 100 ms during processing and 24 FPS at adaptive 512px after fitting. |
| R15 | Reliable video export | 31 · ffprobe validates timestamps, VFR, A/V sync and frame count. Test corrupt input, cancellation, atomic output and resume. |
| R16 | Measured performance | 32–33 · Profile RTX 4070 and 3060 separately when available. Report p50/p95 latency, true export FPS, VRAM, RAM, power and thermal over 30 minutes. 20 FPS at 1080p is aspirational. Check parity before optimization. |
| R17 | Fault recovery | 34 · Two-hour soak and injected disk full, OOM, worker death, reboot and cancellation. Verify bounded memory and no duplicate frames. |
| R18 | Privacy and security | 35 · Threat coverage, dependency scan, redaction, consent and deletion tests, offline network silence and visible disclosure. |
| R19 | Installation and updates | 36, 39 · Clean Windows and Linux qualification, offline rerun, repair, rollback and uninstall. Mark unavailable platforms untested. |
| R20 | Release quality | 37–40 · Trace tests to requirements; visual regression and blind human review across angles, lighting, blur, occlusion, contact, speech and cuts. Report worst cases and false accept/reject rates. Zero open critical/high defects and all mandatory gates green. |
| R21 | Optional research | 41 · Separate opt-in branch, dataset rights, reproducible ablation and benchmark after stable release. |

The UI checklist in master section 8 includes project and identity libraries, capture coverage, provider controls, 3D viewport, timeline, masks, overlays, queue, model manager, diagnostics, cache, export, accessibility and logs. Every control must work or show a disabled reason. Synthetic views stay distinct from genuine observations. Stage 16 uses actual occupied pose bins and records provenance and consent in cache keys.

Reference targets and limits are in master section 9. Hardware unavailability means UNTESTED. No performance target is a measured result.

## Stage 00 review checklist

| Gate | Evidence required for signoff |
| --- | --- |
| Architecture | Reviewer confirms both ADRs, the dependency graph, platform boundaries and the per-identity decision. |
| Security and consent | Reviewer traces denied, revoked and cloud-upload cases through the threat model and consent workflow. |
| Requirements | Reviewer checks R01–R21 against the master, including exact protected pixels, zero offline network, p95 under 100 ms and the 24 FPS preview target. Targets remain unmeasured. |
| Procurement | Reviewer confirms no model is approved or bundled and MIT applies only to original project material. |
| Reproducibility | Charter tests pass, hardware inventory is captured and the Stage 00 commit is recorded. |

Record the reviewer identity, date, findings and decision before advancing.
