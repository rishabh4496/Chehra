# Research and release discovery

Observed 2026-12-15. These are upstream entry points, not artifact approvals. Stage 02 must pin exact revisions and audit licenses and hashes.

| Source | Observation | Decision |
| --- | --- | --- |
| [FLAME](https://flame.is.tuebingen.mpg.de/) and [license](https://flame.is.tuebingen.mpg.de/modellicense.html) | November 2025 release identifies FLAME 2023 Open. Older models have noncommercial terms. Open terms include content restrictions. | Candidate geometry for per-identity fitting. Exact artifact and auxiliary terms pending. |
| [FaceLift upstream](https://github.com/weijielyu/FaceLift) | Feed-forward single-image reconstruction uses generated views and Gaussian representation. Code is Apache 2.0, weights use Adobe Research License. | Research comparison only. Exclude weights from distribution. |
| [gsplat latest release](https://github.com/nerfstudio-project/gsplat/releases/latest) and [license](https://github.com/nerfstudio-project/gsplat/blob/main/LICENSE) | Release page lists v1.5.3, commit 937e299, and CUDA rasterization. Code license is Apache 2.0. | Candidate renderer. Windows, Python, CUDA and binary compatibility require qualification. |
| [Tauri release index](https://v2.tauri.app/release/), [core 2.13.1](https://v2.tauri.app/release/tauri/v2.13.1/) and [sidecars](https://v2.tauri.app/develop/sidecar/) | The index lists core 2.13.1 and CLI 2.13.1 on December 12, 2026, and JS API 2.13.0 on November 28. | Candidate shell. Pin compatible packages and test in Stage 04. |

The release pages were checked on December 15, 2026. These observations do not pin a distribution or establish compatibility. Recheck versions and advisories when selecting dependencies.

## Comparison

| Criterion | Per-identity fitting | Feed-forward reconstruction |
| --- | --- | --- |
| Preparation | Iterative optimization per identity | Potentially one inference pass or a small pipeline |
| Evidence | Explicit cameras, geometry, visibility and held-out observations | Depends on learned priors and training distribution |
| Unseen surfaces | Mark inferred regions and measure uncertainty | Generated detail may be plausible but unobserved |
| Procurement | Geometry, renderer and auxiliary assets need exact clearance | Checkpoints, training data and dependencies need clearance |
| Decision | Primary route, subject to qualification | Research only until rights and comparative tests are established |

FaceLift is an example of a learned reconstruction pipeline using generated views and a Gaussian representation. Its upstream README distinguishes the code license from the Adobe Research License for weights. Its results cannot establish Chehra quality or speed. A fair future comparison needs the same authorized held-out views, pose and lighting bins, hardware, fitting and inference timing, memory, and worst-case failure review. No such comparison has been run.

These tradeoffs are architectural inferences. No model was downloaded or run. No speed or quality improvement was measured.
