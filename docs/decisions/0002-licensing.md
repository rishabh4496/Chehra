# 0002 — Licensing and procurement

Status proposed, pending independent review. Select MIT for original Chehra code and documentation. Third-party components retain their own terms. The project license grants no rights to third-party models, data or codecs.

## Procurement policy

Stage 02 must identify exact artifacts, revisions, SHA-256, size, source, format, license text and evidence, data terms, attribution and redistribution rights before enabling installation. Audit code, weights, auxiliary files, native binaries and transitive dependencies separately. Unknown, noncommercial, research-only and nonredistributable assets remain quarantined. User-provided assets do not enter the distribution automatically. No model is approved at Stage 00.

| Candidate | Current position |
| --- | --- |
| FLAME 2023 Open | Official page identifies CC BY 4.0 and adds restrictions on pornographic and misleading or defamatory content. Review exact terms, attribution, publication citation and auxiliary assets. Older variants remain excluded. |
| MediaPipe face and hand | Code and exact task asset terms require separate review. |
| SAM 2.1, Depth Anything V2 Small | Candidate only. Audit exact weights, code and dependencies. |
| gsplat | Upstream code license is Apache 2.0. Audit selected build and dependencies. |
| RAFT, BiRefNet | Audit exact checkpoint and code terms. |
| CoTracker3, VGGT, AdaFace | Quarantine pending checkpoint and data review. |
| Real-ESRGAN, Grounding DINO, ViTMatte | Optional candidates, default off pending review. |
| FaceLift | Upstream identifies Adobe Research License for weights. Exclude from the free distribution. |
| Open3D, COLMAP, PyTorch3D, OpenCV, PyTorch, ONNX Runtime | Audit selected versions and transitive binary dependencies before use. |

Audit FFmpeg configuration, GPL/LGPL obligations, codec patent exposure, CUDA and SDK redistribution separately. The locally detected FFmpeg build includes GPL and version 3 flags. It is not approved for bundling. Drivers and proprietary SDKs are not bundled without rights.

Stage 02 produces the allowlist, notices and SBOM. Stage 03 adds signed manifests and hardened installation. Stage 36 qualifies distribution. Obtain qualified legal review where terms are unclear.

## Stage 02 outcome

Status proposed, pending independent Stage 02 review. The approved set is MediaPipe Face Landmarker, and MediaPipe Hand Landmarker. SAM 2.1 Hiera Small, FLAME 2023 Open, Depth Anything V2 Small and BiRefNet are quarantined pending legal review. RAFT, CoTracker3, VGGT, AdaFace, Real-ESRGAN, Grounding DINO and ViTMatte are rejected. The decision rule and the per-artifact basis are in [the Stage 02 audit](../stages/02/audit.md). The machine-readable allowlist is [registry/models.json](../../registry/models.json). Only `approved` entries can be installed or imported with `scripts/models.py`.
