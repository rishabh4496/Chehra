# CHEHRA
## Independent facial reconstruction studio — master engineering specification and agent playbook
**Revision 2.0 — Final planning edition · 15 December 2026 · Greenfield project**

## 1. Product contract
Build a local-first desktop studio that reconstructs an authorized person's persistent 3D facial identity from one image, five-angle faceset, larger faceset or video; animates that identity using authorized driving footage; renders photorealistic results with explicit geometry, visibility, lighting and uncertainty. Do not import Roop Ultimate, Roop 3D, InSwapper, HyperSwap, SimSwap or conventional crop-swap pipelines. Support face-only and full-head modes, but never promise unseen anatomy is factual. Preserve non-selected people and foreground objects. Default to visible generated-media disclosure and consent-based use; never support deceptive impersonation or nonconsensual intimate content.

Free means no mandatory subscription, royalty or paid API for core operation; open-source licenses still impose obligations. Optional cloud generation is billed by providers. No claim of zero bugs, guaranteed realism, or universal real-time speed is permitted. Release only tested capabilities. A pretrained commercially cleared universal photorealistic head generator is not established here; the primary route is per-identity optimization using licensed primitives, with original training as a later option.

## 2. Architecture decisions
- Windows 11 x64 first; Linux second; macOS/AMD/Intel support only after actual backend qualification. CPU fallback for analysis and low-resolution preview, not promised real-time reconstruction.
- Tauri 2 + React + TypeScript + accessible design tokens; Three.js/WebGL2 preview, optional WebGPU after capability probe. Rust desktop supervisor; Python/PyTorch worker with typed versioned IPC over authenticated loopback or local pipes. SQLite WAL for metadata, immutable content-addressed assets. No remote server required.
- Geometry: FLAME Open fitting, calibrated perspective cameras, robust bundle adjustment, explicit coordinate conventions (right-handed world, documented camera transform, meters, radians internally), UV texture and confidence atlas, expression rig, eyes and jaw. Use mesh-bound Gaussian primitives and custom deformation, not a face-swap embedding decoder.
- Separate analysis, reconstruction, tracking, rendering, compositing, export workers; cache stage outputs by input hash + model hash + config + schema version. Use bounded queues, backpressure, cancellation and atomic checkpoints.
- Pipeline: ingest → consent → reference analysis → geometry fit → optional synthetic views → validation → persistent identity optimization → driving performance/scene analysis → visibility/contact → render → composite → QA → encode. Render RGB, alpha, depth, normals, motion vectors and confidence; preserve original frame outside authorized mask before encoding.
- Default offline; explicit per-job consent before cloud upload. No telemetry or cloud keys in logs. Store credentials in OS keychain. No remote code execution from model cards; prefer safetensors, verified hashes, safe parsing and sandboxed legacy conversions.

## 3. Model and dependency procurement register
The links below are official upstream download entry points or specific assets where known. **Candidate is not approval**: The license and model registry stage must resolve exact revisions, checkpoint licenses, data terms, redistribution, attribution, dependencies, and SHA-256 before enabling downloads. Do not fabricate hashes or assume code licenses cover weights. Use SPDX expressions and retain notices. No NC, research-only, unknown, gated nonredistributable assets in the free distribution. User-provided optional assets must not silently become dependencies. License review is not legal advice.

| Asset | Exact candidate / download | License position and decision |
|---|---|---|
| Facial tracking | [face_landmarker.task FP16 v1](https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task), [docs](https://ai.google.dev/edge/mediapipe/solutions/vision/face_landmarker) | MediaPipe Apache-2.0 code; confirm asset terms. 478 landmarks and 52 blendshapes; bundled detector, no separate BlazeFace needed. |
| Hand tracking | [hand_landmarker.task](https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task) | Confirm checkpoint terms; lightweight contact cues. |
| Head geometry | [FLAME 2023 Open](https://flame.is.tuebingen.mpg.de/) | Official site explicitly identifies Open variant as CC BY 4.0; use only flame2023_Open.pkl, not earlier NC models; audit auxiliary assets and safe conversion. |
| Video masks | [SAM 2.1 Hiera Small](https://github.com/facebookresearch/sam2), [checkpoint](https://dl.fbaipublicfiles.com/segment_anything_2/092824/sam2.1_hiera_small.pt) | Apache-2.0 candidate; confirm checkpoint and config terms. Tiny variant for constrained hardware. |
| Depth | [Depth Anything V2 Small](https://huggingface.co/depth-anything/Depth-Anything-V2-Small-hf) | Apache-2.0 small candidate; exclude larger NC variants; relative depth only. |
| Optical flow | [Torchvision RAFT small/large weights](https://docs.pytorch.org/vision/stable/models/raft.html) | Verify exact weight terms; prefer small for preview; fallback classical OpenCV flow. |
| Matting | [BiRefNet](https://huggingface.co/ZhengPeng7/BiRefNet) | MIT candidate, audit weights; fallback guided alpha refinement. |
| Point tracking | [CoTracker3](https://github.com/facebookresearch/co-tracker) | Quarantine pending code and weights audit; fallback optical flow and feature tracks. |
| Multi-view geometry | [VGGT](https://github.com/facebookresearch/vggt) | Quarantine exact checkpoint pending commercial and redistribution review; default calibrated optimization. |
| Identity validation | [AdaFace](https://github.com/mk-minchul/AdaFace) | Quarantine weights/data; use consented human review and geometry/texture consistency until cleared encoder exists. |
| Renderer | [gsplat](https://github.com/nerfstudio-project/gsplat) | Apache-2.0 candidate; library not a pretrained model. Audit CUDA extensions. |
| Geometry utilities | [Open3D](https://github.com/isl-org/Open3D), [COLMAP](https://github.com/colmap/colmap), [PyTorch3D](https://github.com/facebookresearch/pytorch3d) | MIT/BSD candidates; inspect optional dependencies. COLMAP is optional, not reliable alone on expression-changing faces. |
| Image utilities | [OpenCV](https://github.com/opencv/opencv), [ONNX Runtime](https://github.com/microsoft/onnxruntime), [PyTorch](https://github.com/pytorch/pytorch) | Apache/MIT/BSD candidates; audit binary builds. |
| Optional SR | [Real-ESRGAN x4plus](https://github.com/xinntao/Real-ESRGAN/releases) | BSD code candidate; verify weights; default off to avoid identity drift. |
| Optional object detection | [Grounding DINO](https://github.com/IDEA-Research/GroundingDINO) | Audit exact weights; SAM manual prompts fallback. |
| Optional fine matting | [ViTMatte](https://github.com/hustvl/ViTMatte) | Audit weights and backbone; not required. |

### Research watchlist — not shipping dependencies
[FaceLift](https://github.com/weijielyu/FaceLift), [FATE paper](https://openaccess.thecvf.com/content/CVPR2025/html/Zhang_FATE_Full-head_Gaussian_Avatar_with_Textural_Editing_from_Monocular_Video_CVPR_2025_paper.html), [FlashAvatar](https://ustc3dv.github.io/FlashAvatar/), [GTAvatar](https://github.com/KelianB/GTAvatar), [GSwap](https://ustc3dv.github.io/GSwap/), [FFAvatar](https://ffavatar.github.io/), [Avat3r](https://tobias-kirschstein.github.io/avat3r/), [Instant4D](https://research.nvidia.com/labs/amri/projects/instant4d/), [GaussianAvatars](https://shenhanqian.github.io/gaussian-avatars/), [LivePortrait](https://github.com/KwaiVGI/LivePortrait), [MICA](https://github.com/Zielon/MICA), [EMOCA](https://github.com/radekd91/emoca), [HaMeR](https://github.com/geopavlakos/hamer), [Sapiens](https://github.com/facebookresearch/sapiens), [CodeFormer](https://github.com/sczhou/CodeFormer). Study publications and independently implement ideas where lawful; do not copy restricted code, weights or assets. Research availability and licenses not independently established for all entries. FaceLift weights and older FLAME/InsightFace assets are particularly important exclusion candidates. No dependency on any watchlist model for MVP.

## 4. Agent operating system and skills
Use the user's agent labels as routing aliases, not verified public model identifiers. Check actual CLI model list and effort options; never silently substitute. Gemini Hydrogen High = research/UI exploration; ChatGPT Luna 6 XHigh = hard geometry, architecture and final adversarial audit; Sol 6.2 High = integration, GPU and reliability; Sol Medium = bounded implementation; Claude Sonnet High/Medium = UI and tests; Claude Opus High = complex review and licensing. Use one implementation owner per stage, independent reviewer on risky stages, no simultaneous writes to same files. Use worktrees and small commits. Medium for routine tasks, high for ambiguity, XHigh for geometry and systemic failures.

Skill setup on developer machine (not end-user runtime):
- [UI UX Pro Max](https://github.com/nextlevelbuilder/ui-ux-pro-max-skill): upstream documents `npx ui-ux-pro-max-cli init --ai codex` (or `claude`, `gemini`, `antigravity`). Claude marketplace: `/plugin marketplace add nextlevelbuilder/ui-ux-pro-max-skill` then `/plugin install ui-ux-pro-max@ui-ux-pro-max-skill`. Inspect package, pin version, obtain approval before install; run design-system workflow and save tokens and rationale.
- [Ponytail](https://github.com/DietrichGebert/ponytail): user-supplied Codex commands `codex plugin marketplace add DietrichGebert/ponytail` and `codex plugin add ponytail@ponytail`; verify current syntax and repository before running. Use for concise implementation only; never suppress test evidence.
- [Matt Pocock skills](https://github.com/mattpocock/skills): inspect current catalog; select TDD, architecture, debugging and review skills if present. Do not assume exact names or installation syntax.
- EGM and REA: ambiguous identifiers; require exact marketplace publisher/repository and review permissions before installing. Do not guess or install similarly named packages.
- Discover official GitHub, Hugging Face, Playwright/browser, documentation lookup, security scanning and profiling tools via each CLI's marketplace. Prefer built-in equivalents; inspect hooks, network, secrets access and license, pin revision, sandbox, log installation. No blanket marketplace installation. Never send private faces or credentials to a plugin.
- Maintain `docs/skills.lock.md` with publisher, URL, version, permissions, commands, status and reason. Missing skill is not a blocker if equivalent tests are available. No skills were installed in the user's CLI by this document.

## 5. Agent operating contract — token-efficient execution

Bootstrap once with the master document. Thereafter load only `AGENTS.md`, `STAGE_CURRENT.md`, `PROJECT_STATE.json`, relevant ADRs, relevant model-lock entries and the latest handoff. Use `CONTEXT_INDEX.md` to retrieve targeted files; search symbols before reading whole files. Do not paste logs, full diffs or model cards into chat. Save evidence to disk and reference paths and line ranges. Never compress away safety, licensing, failure evidence or acceptance criteria.

### Ponytail and skill routing
- Default `/ponytail full` for bounded implementation; `lite` for complex numerical design; `ultra` only for proven simplification tasks, never to skip validation. Use `/ponytail-review`, `/ponytail-audit`, `/ponytail-debt`, `/ponytail-gain` if available in the installed version. Verify commands locally. Ponytail reduces needless complexity, not guaranteed token usage.
- Codex: `codex plugin marketplace add DietrichGebert/ponytail` then `codex plugin add ponytail@ponytail`; inspect `/hooks` and trust only reviewed hooks. Claude Code: `/plugin marketplace add DietrichGebert/ponytail` then `/plugin install ponytail@ponytail` in separate turns. Gemini: `gemini extensions install https://github.com/DietrichGebert/ponytail`; Antigravity: `agy plugin install https://github.com/DietrichGebert/ponytail`. Restart session. Instruction-only fallback: reviewed upstream AGENTS.md rules.
- [Ponytail upstream](https://github.com/DietrichGebert/ponytail); [installation reference](https://github.com/farfarfun-skills/dietrichgebert--ponytail/blob/main/INSTALL.md).
- [Matt Pocock skills](https://github.com/mattpocock/skills): candidate installer `npx skills add mattpocock/skills`; inspect and pin first. Route spec/tickets to architecture, TDD to behavior, diagnosing-bugs to reproduced defects, review to independent audit. Verify exact installed names.
- [UI UX Pro Max](https://github.com/nextlevelbuilder/ui-ux-pro-max-skill): design stages only; [Playwright](https://github.com/microsoft/playwright) and [Playwright MCP](https://github.com/microsoft/playwright-mcp): real browser tests; [GitHub MCP](https://github.com/github/github-mcp-server): scoped repository access; [Hugging Face MCP](https://huggingface.co/mcp): model research; [Context7](https://github.com/upstash/context7): targeted documentation; [OSV Scanner](https://github.com/google/osv-scanner), [Syft](https://github.com/anchore/syft): supply-chain evidence; [Nsight Systems](https://developer.nvidia.com/nsight-systems): profiling. These are candidates, not mandatory runtime dependencies. Inspect current official installation, permissions and licenses before use. EGM/REA require exact identifiers; do not guess. Marketplace discovery is stage-specific, not blanket installation.
- Record installed version, source, permissions, activation evidence and fallback in `SKILLS_LOCK.md`. No local CLI installations were performed by this document.

### Shared prompt (once per agent session)
```text
Implement only STAGE_CURRENT.md in greenfield Chehra. Apply Ponytail: prefer existing primitives and smallest complete solution, never omit tests, security, licensing, accessibility or error handling. Read compact state and targeted files, not the entire repository. Use approved assets and authorized fixtures. Reproduce failures before fixes. No fake UI, metrics, placeholders presented as working or silent fallbacks. Run stage-specific tests and record actual evidence, changed files, commands/exit codes, remaining risks and rollback. Update PROJECT_STATE.json and HANDOFF.md; commit separately and stop for reviewer. If blocked, mark BLOCKED and do not advance. Never install unreviewed plugins or push without authorization.
```

Handoff maximum target 300 words plus evidence paths: stage ID/status, commit, decisions, changed symbols, test commands/results, blockers, next action. Record actual input/output tokens when exposed; otherwise unknown. Escalate Medium to High only for demonstrated complexity or failed diagnosis; XHigh for hard geometry or systemic audits. Do not repeatedly invoke reviewers for trivial edits; independent review remains mandatory at release gates.

## 6. Sequential implementation prompts

Execute in order; each stage depends on the previous accepted stage. Optional research is last.

### Stage 00 — Discovery and greenfield charter
**Owner:** Luna 6 XHigh · **Independent reviewer:** Gemini Hydrogen High

**Skills:** Ponytail full (lite for numerical work); targeted TDD/review; UI UX Pro Max for design; Playwright for UI; profiler for GPU; license tools for procurement.

```text
Create ADRs, threat model, consent workflow, requirements matrix, hardware inventory and explicit non-goals. Research current upstream releases and compare per-identity fitting against feed-forward models. Establish clean repository, MIT or Apache-2.0 project license decision, no copied Roop code.
Use the shared operating contract; save evidence and stop for review.
Acceptance gate: Approved architecture, dependency graph and measurable requirements; no unsupported model promises.
```

### Stage 01 — Agent bootstrap and context budget
**Owner:** Sol 6.2 Medium · **Independent reviewer:** Sonnet Medium
**Skills:** Ponytail full; Matt Pocock setup

```text
Create compact AGENTS.md, STAGE_CURRENT.md, PROJECT_STATE.json, CONTEXT_INDEX.md, HANDOFF.md and skills lock. Establish stage-local context retrieval, token accounting and worktree ownership. Verify plugin activation with a harmless task.
Use the shared operating contract; save evidence and stop for review.
Acceptance gate: Fresh agent resumes from handoff without rereading master; record actual plugin status and token usage if exposed.
```

### Stage 02 — License and model registry
**Owner:** Opus High · **Independent reviewer:** Luna 6 XHigh

**Skills:** Ponytail full (lite for numerical work); targeted TDD/review; UI UX Pro Max for design; Playwright for UI; profiler for GPU; license tools for procurement.

```text
Audit every exact artifact in section 3, including training/data restrictions where applicable, notices, transitive dependencies, CUDA and codec redistribution. Create machine-readable allowlist with source URL, revision, SHA-256, size, license evidence, model format, compatible backend and fallback. Reject unknown or NC assets. Build download verifier with resume, atomic install, offline import, checksum failure and disk-space checks.
Use the shared operating contract; save evidence and stop for review.
Acceptance gate: Clean install downloads only approved artifacts; corrupted and unapproved assets rejected; SBOM and notices generated.
```

### Stage 03 — Supply-chain and model installer hardening
**Owner:** Sol 6.2 High · **Independent reviewer:** Opus High
**Skills:** Ponytail audit; OSV; Syft

```text
Implement signed manifest verification, hash pinning, safe tensor loading, resumable range downloads, archive limits and quarantine. Audit code, weights, auxiliary assets and runtime binaries separately.
Use the shared operating contract; save evidence and stop for review.
Acceptance gate: Tampered manifest, interrupted download, unsafe pickle and restricted asset tests fail closed.
```

### Stage 04 — Repository and CI foundation
**Owner:** Sol 6.2 High · **Independent reviewer:** Sonnet Medium

**Skills:** Ponytail full (lite for numerical work); targeted TDD/review; UI UX Pro Max for design; Playwright for UI; profiler for GPU; license tools for procurement.

```text
Scaffold apps/desktop, workers, packages/contracts, tests, docs, fixtures. Pin Python, Rust, Node and dependencies; CI lint/type/unit/build, secret scan and dependency scan. Implement typed IPC schemas, version negotiation, structured redacted logs and local authentication.
Use the shared operating contract; save evidence and stop for review.
Acceptance gate: Fresh clone builds; CI green; IPC invalid input and version mismatch tested.
```

### Stage 05 — Hardware detection and scheduler
**Owner:** Sol 6.2 High · **Independent reviewer:** Luna 6 XHigh

**Skills:** Ponytail full (lite for numerical work); targeted TDD/review; UI UX Pro Max for design; Playwright for UI; profiler for GPU; license tools for procurement.

```text
Probe GPU/driver, VRAM, CPU, RAM, disk, codec support and backend availability. Implement CUDA primary, CPU fallback, optional DirectML/ROCm/Metal only after qualification. Bounded queues, VRAM budgets, stage-specific model unload, cancellation, OOM retry with explicit downgrade, pinned memory and asynchronous transfer where measured.
Use the shared operating contract; save evidence and stop for review.
Acceptance gate: Real probe output; simulated OOM and cancellation recover without corrupting project; no unsupported backend claims.
```

### Stage 06 — Professional UX design system
**Owner:** Gemini Hydrogen High · **Independent reviewer:** Sonnet High

**Skills:** Ponytail full (lite for numerical work); targeted TDD/review; UI UX Pro Max for design; Playwright for UI; profiler for GPU; license tools for procurement.

```text
Use UI UX Pro Max skill after review. Create design tokens, accessible dark/light themes, responsive desktop workspace, keyboard shortcuts, command palette, onboarding, empty/loading/error states, visual hierarchy and component catalog. Design project dashboard, identity library, faceset studio, 3D viewport, timeline, masks, settings, model manager, jobs, diagnostics and export.
Use the shared operating contract; save evidence and stop for review.
Acceptance gate: Design system committed; keyboard and contrast checks; screenshots at 1280x720, 1920x1080, 4K scaling; no placeholder controls.
```

### Stage 07 — Desktop shell and project lifecycle
**Owner:** Sonnet High · **Independent reviewer:** Sol 6.2 Medium

**Skills:** Ponytail full (lite for numerical work); targeted TDD/review; UI UX Pro Max for design; Playwright for UI; profiler for GPU; license tools for procurement.

```text
Implement new project on launch, explicit recent-project open, save/save-as, autosave recovery prompt, project migration, media import, thumbnails, preferences, SQLite transactions and safe paths. Never automatically reopen old project unless user opts in.
Use the shared operating contract; save evidence and stop for review.
Acceptance gate: Fresh launch empty; save/reopen and crash recovery tests; project isolation and path traversal tests.
```

### Stage 08 — Identity ingestion and reference analysis
**Owner:** Sol 6.2 High · **Independent reviewer:** Sonnet High

**Skills:** Ponytail full (lite for numerical work); targeted TDD/review; UI UX Pro Max for design; Playwright for UI; profiler for GPU; license tools for procurement.

```text
Import images/folders/video, EXIF normalization, consent record, immutable originals, face selection, landmark confidence, pose estimation, blur/exposure/duplicate detection and coverage map. Support five views, one image and dense captures; reject mixed identities via review.
Use the shared operating contract; save evidence and stop for review.
Acceptance gate: Real authorized fixtures; angle coverage and image rejection visible; originals hash unchanged.
```

### Stage 09 — Capture quality and coverage planning
**Owner:** Sol 6.2 Medium · **Independent reviewer:** Sonnet Medium
**Skills:** Ponytail full; TDD

```text
Measure yaw/pitch bins, exposure, sharpness, occlusion, expression and duplicate coverage; guide user to missing genuine views first. Distinguish observed from inferred anatomy.
Use the shared operating contract; save evidence and stop for review.
Acceptance gate: Known-angle fixtures map correctly; unsuitable photos rejected with actionable reasons.
```

### Stage 10 — Camera calibration and FLAME Open fitting
**Owner:** Luna 6 XHigh · **Independent reviewer:** Opus High

**Skills:** Ponytail full (lite for numerical work); targeted TDD/review; UI UX Pro Max for design; Playwright for UI; profiler for GPU; license tools for procurement.

```text
Implement perspective camera intrinsics/extrinsics, shared identity shape and per-view pose/expression, robust landmark and silhouette losses, regularization, outlier rejection, multi-view bundle adjustment and confidence atlas. Fit only approved Open asset. Document coordinate conversions and units.
Use the shared operating contract; save evidence and stop for review.
Acceptance gate: Synthetic known-camera recovery and held-out real-view reprojection; report normalized landmark error; no NaNs or mirrored geometry.
```

### Stage 11 — Multi-view optimization and uncertainty
**Owner:** Luna 6 XHigh · **Independent reviewer:** Opus High
**Skills:** Ponytail lite; research

```text
Jointly optimize shared identity and camera parameters with robust losses, visibility and regularization; quantify uncertainty per surface region; compare held-out genuine views.
Use the shared operating contract; save evidence and stop for review.
Acceptance gate: Synthetic calibration recovery, held-out error and uncertainty calibration reported; no synthetic data leakage.
```

### Stage 12 — Persistent texture and Gaussian avatar
**Owner:** Luna 6 XHigh · **Independent reviewer:** Sol 6.2 High

**Skills:** Ponytail full (lite for numerical work); targeted TDD/review; UI UX Pro Max for design; Playwright for UI; profiler for GPU; license tools for procurement.

```text
Build UV texture fusion with visibility and exposure normalization; initialize mesh-bound Gaussians, optimize color/opacity/scale with gsplat and robust losses. Train per identity, preserve genuine view priority, separate uncertain regions; checkpoint optimization. Provide mesh-texture fallback.
Use the shared operating contract; save evidence and stop for review.
Acceptance gate: Render held-out views, 360 preview, confidence overlay and saved/reloaded identity; report quality and training time; no fake photorealism.
```

### Stage 13 — Skin microgeometry and appearance
**Owner:** Luna 6 XHigh · **Independent reviewer:** Sol 6.2 High
**Skills:** Ponytail lite; TDD

```text
Separate diffuse texture, specular response and detail normals where observable; use multi-scale losses and regularized appearance. Avoid invented pores and over-sharpening; expose confidence.
Use the shared operating contract; save evidence and stop for review.
Acceptance gate: Held-out lighting and texture comparisons; ablation against baseline; no identity-changing restoration by default.
```

### Stage 14 — Hair, ears, neck and full-head boundaries
**Owner:** Sol 6.2 High · **Independent reviewer:** Luna 6 XHigh
**Skills:** Ponytail full; research

```text
Build optional head-region geometry and alpha layers; distinguish observed hair/ears/neck from inferred areas. Preserve target hair in face-only mode; reject unsupported back views.
Use the shared operating contract; save evidence and stop for review.
Acceptance gate: Profile and rear-view tests, seam inspection, mode-specific protected pixels and uncertainty display.
```

### Stage 15 — API provider adapters
**Owner:** Sol 6.2 High · **Independent reviewer:** Opus High

**Skills:** Ponytail full (lite for numerical work); targeted TDD/review; UI UX Pro Max for design; Playwright for UI; profiler for GPU; license tools for procurement.

```text
Implement opt-in OpenAI Images, Gemini image generation, optional FLUX adapters using current official APIs; discover exact model IDs and input limits at implementation. BYOK in OS keychain, consent before upload, cost quote and hard budget, timeout/rate-limit handling, idempotency where supported, response validation and explicit provider terms. Never bypass provider restrictions. Mock network in CI; optional real smoke test with authorized subject and approved spend.
Use the shared operating contract; save evidence and stop for review.
Acceptance gate: Offline mode makes zero network requests; secrets redacted; failed requests recover; provider-specific capability matrix.
```

### Stage 16 — Geometry-guided faceset expansion
**Owner:** Luna 6 XHigh · **Independent reviewer:** Gemini Hydrogen High

**Skills:** Ponytail full (lite for numerical work); targeted TDD/review; UI UX Pro Max for design; Playwright for UI; profiler for GPU; license tools for procurement.

```text
Generate only missing yaw/pitch bins; render geometry guides, condition API on genuine references, generate candidates, estimate actual pose and compare geometry/appearance. Keep synthetic assets labeled and lower weighted; never overwrite originals or recursively promote synthetic images to ground truth. Manual approval and rejection.
Use the shared operating contract; save evidence and stop for review.
Acceptance gate: Five-view fixture expands and caches; repeat identical job incurs zero API calls; rejected candidates cannot enter approved training set.
```

### Stage 17 — Synthetic view weighting and validation
**Owner:** Luna 6 XHigh · **Independent reviewer:** Opus High
**Skills:** Ponytail lite; TDD

```text
Score candidates using actual pose, reprojection, appearance, duplicate and human approval; weight genuine observations higher, cap synthetic contribution, compare reconstruction with and without synthetic views.
Use the shared operating contract; save evidence and stop for review.
Acceptance gate: Reject drifted candidates; cache keys tested; held-out genuine view quality must not regress beyond calibrated tolerance.
```

### Stage 18 — Portable identity library
**Owner:** Sonnet High · **Independent reviewer:** Sol 6.2 Medium

**Skills:** Ponytail full (lite for numerical work); targeted TDD/review; UI UX Pro Max for design; Playwright for UI; profiler for GPU; license tools for procurement.

```text
Implement .faceset3d package with manifest, original and synthetic views, poses, mesh, textures, Gaussian state, confidence, provenance, model versions and checksums. Atomic export/import, zip traversal and size protection, version migration, deletion and privacy controls.
Use the shared operating contract; save evidence and stop for review.
Acceptance gate: Import on clean offline installation reproduces identity render within tolerance; malicious archive rejected.
```

### Stage 19 — Driving video performance capture
**Owner:** Luna 6 XHigh · **Independent reviewer:** Sol 6.2 High

**Skills:** Ponytail full (lite for numerical work); targeted TDD/review; UI UX Pro Max for design; Playwright for UI; profiler for GPU; license tools for procurement.

```text
Decode timestamped frames, track selected authorized subject, fit pose/expression/gaze/jaw, retarget coefficients to source rig, smooth adaptively without losing blinks or speech. Track cuts, re-entry and identity ambiguity; never switch to another face automatically.
Use the shared operating contract; save evidence and stop for review.
Acceptance gate: Multi-person and shot-cut tests; timestamp alignment and identity-lock evidence; low confidence flagged.
```

### Stage 20 — Eye and corneal rendering
**Owner:** Sol 6.2 High · **Independent reviewer:** Luna 6 XHigh
**Skills:** Ponytail lite; TDD

```text
Fit eyeball orientation, eyelid geometry, blink and gaze; render bounded corneal highlights with scene lighting; track uncertainty during occlusion.
Use the shared operating contract; save evidence and stop for review.
Acceptance gate: Gaze and blink clips; no eye penetration or uncontrolled highlights; manual correction works.
```

### Stage 21 — Eyes, mouth and expression realism
**Owner:** Opus High · **Independent reviewer:** Luna 6 XHigh

**Skills:** Ponytail full (lite for numerical work); targeted TDD/review; UI UX Pro Max for design; Playwright for UI; profiler for GPU; license tools for procurement.

```text
Implement eyeball geometry, gaze, eyelid closure, jaw and lip contact, teeth/inner-mouth proxy only where supported by capture; explicit uncertainty and fallback. Use consented expression footage for fitting. No invented dental details presented as observed.
Use the shared operating contract; save evidence and stop for review.
Acceptance gate: Blink, smile, speech and extreme expression fixtures; no mesh penetration above documented tolerance; human review.
```

### Stage 22 — Oral cavity and speech detail
**Owner:** Luna 6 XHigh · **Independent reviewer:** Opus High
**Skills:** Ponytail lite; research

```text
Separate lips, teeth, tongue and mouth interior with observed texture and geometry when available; use conservative proxy otherwise; synchronize jaw motion with video timestamps.
Use the shared operating contract; save evidence and stop for review.
Acceptance gate: Speech, open mouth and lip closure clips reviewed; inferred dental detail labeled; no invented ground truth.
```

### Stage 23 — Scene analysis and occlusion
**Owner:** Sol 6.2 High · **Independent reviewer:** Luna 6 XHigh

**Skills:** Ponytail full (lite for numerical work); targeted TDD/review; UI UX Pro Max for design; Playwright for UI; profiler for GPU; license tools for procurement.

```text
Use approved SAM, depth and matting models; track hands, glasses, hair, microphones and other people independently. Align relative depth to head geometry; retain original foreground pixels; refine alpha boundaries and confidence. Handle transparent objects as special cases, not opaque masks.
Use the shared operating contract; save evidence and stop for review.
Acceptance gate: Occlusion benchmark with annotated masks; protected non-target regions unchanged before encoding; uncertain transparency flagged.
```

### Stage 24 — Transparent and reflective objects
**Owner:** Luna 6 XHigh · **Independent reviewer:** Sol 6.2 High
**Skills:** Ponytail lite; TDD

```text
Treat glasses and transparent cups with separate alpha and uncertainty; preserve original object appearance when possible; provide manual matte and flag unsupported refraction.
Use the shared operating contract; save evidence and stop for review.
Acceptance gate: Annotated glass and reflection clips; no claim of exact optical recovery; fallback preserves protected regions.
```

### Stage 25 — Physical interaction and contact
**Owner:** Luna 6 XHigh · **Independent reviewer:** Opus High

**Skills:** Ponytail full (lite for numerical work); targeted TDD/review; UI UX Pro Max for design; Playwright for UI; profiler for GPU; license tools for procurement.

```text
Implement contact detection with hand landmarks, collision proxies and signed distance constraints; regularized local facial deformation, lip/cheek contact, temporal stability. Preserve non-selected faces. Treat ambiguous force, refraction and hidden contact as unsupported; provide manual masks and review.
Use the shared operating contract; save evidence and stop for review.
Acceptance gate: Synthetic collision tests and authorized contact clips; no claim of physically exact deformation from monocular video.
```

### Stage 26 — Neural renderer and relighting
**Owner:** Luna 6 XHigh · **Independent reviewer:** Sol 6.2 High

**Skills:** Ponytail full (lite for numerical work); targeted TDD/review; UI UX Pro Max for design; Playwright for UI; profiler for GPU; license tools for procurement.

```text
Render mesh-bound Gaussians with explicit camera, deformation, depth, alpha, normals and motion. Estimate low-order lighting and exposure, preserve identity texture, add constrained shadows where evidence supports them. Implement deterministic mesh fallback and tiled rendering.
Use the shared operating contract; save evidence and stop for review.
Acceptance gate: Held-out angle renders and lighting tests; renderer output contracts; no unbounded generative edits.
```

### Stage 27 — Temporal compositing and QA
**Owner:** Sol 6.2 High · **Independent reviewer:** Opus High

**Skills:** Ponytail full (lite for numerical work); targeted TDD/review; UI UX Pro Max for design; Playwright for UI; profiler for GPU; license tools for procurement.

```text
Implement linear-light premultiplied alpha, color management, occlusion order, temporal flow checks, confidence gating, shot boundaries and original-pixel preservation. Flag uncertain frames; default to review or clearly labeled original-frame fallback. Optional restoration off by default.
Use the shared operating contract; save evidence and stop for review.
Acceptance gate: Pixel invariance test outside authorized mask; temporal metrics, no cross-shot smoothing, QA report and review queue.
```

### Stage 28 — Independent anti-hallucination gate
**Owner:** Luna 6 XHigh · **Independent reviewer:** Opus High
**Skills:** Ponytail audit; TDD

```text
Validate pose, geometry, temporal consistency, protected pixels and identity against genuine observations. Calibrate confidence on held-out authorized clips; reject, rerender or flag uncertain frames; never silently switch identities.
Use the shared operating contract; save evidence and stop for review.
Acceptance gate: Injected drift, wrong-person, mask and geometry failures detected; false accept/reject rates documented.
```

### Stage 29 — Real-time viewport and timeline
**Owner:** Sonnet High · **Independent reviewer:** Sol 6.2 High

**Skills:** Ponytail full (lite for numerical work); targeted TDD/review; UI UX Pro Max for design; Playwright for UI; profiler for GPU; license tools for procurement.

```text
Connect actual worker output to 3D viewport and video preview; orbit, scrub, frame step, A/B, depth/mask/confidence overlays, selectable identity and render quality. Use latest-frame mailbox, cancel stale requests, progressive resolution and GPU-friendly transfer. Display true FPS and latency, never simulated output.
Use the shared operating contract; save evidence and stop for review.
Acceptance gate: Browser/desktop recordings of real render; scrubbing stress test; stale frames discarded; no UI thread blocking.
```

### Stage 30 — Adaptive preview and responsive scheduling
**Owner:** Sol 6.2 High · **Independent reviewer:** Sonnet High
**Skills:** Ponytail full; Playwright

```text
Prioritize interactive viewport over background jobs, coalesce updates, use adaptive resolution and bounded frame queues; report real presentation latency and dropped frames.
Use the shared operating contract; save evidence and stop for review.
Acceptance gate: Real rendered viewport remains responsive during export; p95 latency and frame pacing measured.
```

### Stage 31 — Production video export
**Owner:** Sol 6.2 High · **Independent reviewer:** Sonnet High

**Skills:** Ponytail full (lite for numerical work); targeted TDD/review; UI UX Pro Max for design; Playwright for UI; profiler for GPU; license tools for procurement.

```text
Implement FFmpeg decode/encode with VFR timestamps, audio passthrough or safe transcode, color metadata, resolution, preview/export separation, resumable segment jobs, batch queue, disk checks and atomic final output. Audit FFmpeg build LGPL/GPL and codec patent implications; do not bundle unapproved binaries.
Use the shared operating contract; save evidence and stop for review.
Acceptance gate: A/V sync, VFR, cancellation, reboot resume, corrupted input and export validation via ffprobe.
```

### Stage 32 — Performance engineering
**Owner:** Sol 6.2 High · **Independent reviewer:** Luna 6 XHigh

**Skills:** Ponytail full (lite for numerical work); targeted TDD/review; UI UX Pro Max for design; Playwright for UI; profiler for GPU; license tools for procurement.

```text
Profile RTX 4070 12GB/i9-14900K/32GB and RTX 3060 laptop/16GB with actual VRAM probe. Optimize hot paths only after measurement: batching, AMP precision validation, kernel fusion, CUDA streams, NVDEC/NVENC, TensorRT only supported subgraphs, cache and memory pooling. Avoid concurrent heavyweight models.
Use the shared operating contract; save evidence and stop for review.
Acceptance gate: Publish p50/p95 latency, end-to-end FPS, VRAM, RAM, power/thermal and 30-minute sustained throughput; no extrapolated GPU claims.
```

### Stage 33 — GPU kernel and backend qualification
**Owner:** Sol 6.2 High · **Independent reviewer:** Luna 6 XHigh
**Skills:** Ponytail lite; Nsight

```text
Profile actual hot paths, optimize transfers, kernel fusion and mixed precision only with parity tests; qualify RTX 4070 and 3060 separately; record CPU fallback and unsupported platforms.
Use the shared operating contract; save evidence and stop for review.
Acceptance gate: Before/after traces, sustained throughput and visual parity; revert regressions.
```

### Stage 34 — Resource exhaustion and long-job recovery
**Owner:** Sol 6.2 Medium · **Independent reviewer:** Sonnet High
**Skills:** Ponytail full; TDD

```text
Inject OOM, disk full, worker death, sleep/reboot and cancellation; checkpoint frame ranges and reconstruct queue state without duplicate output.
Use the shared operating contract; save evidence and stop for review.
Acceptance gate: Two-hour soak and fault injection; bounded memory; resumed output timestamps and frame counts match.
```

### Stage 35 — Security, privacy and provenance
**Owner:** Opus High · **Independent reviewer:** Luna 6 XHigh

**Skills:** Ponytail full (lite for numerical work); targeted TDD/review; UI UX Pro Max for design; Playwright for UI; profiler for GPU; license tools for procurement.

```text
Audit IPC, filesystem, model deserialization, API keys, logs, consent, retention, cloud uploads, malicious media and archives. Implement visible synthetic disclosure and signed provenance manifest where supported; protect local identity library, no automatic cloud sync.
Use the shared operating contract; save evidence and stop for review.
Acceptance gate: Threat-model coverage, dependency scan, redacted logs, offline network test, consent and deletion tests.
```

### Stage 36 — Cross-device installer and updates
**Owner:** Sol 6.2 High · **Independent reviewer:** Sonnet High

**Skills:** Ponytail full (lite for numerical work); targeted TDD/review; UI UX Pro Max for design; Playwright for UI; profiler for GPU; license tools for procurement.

```text
Build signed installer where signing credentials available, model manager with first-run hardware presets, offline bundle option, resumable downloads, repair/uninstall and rollback. Do not redistribute drivers or proprietary SDKs without permission. Validate clean Windows and Linux VMs; optional platforms gated.
Use the shared operating contract; save evidence and stop for review.
Acceptance gate: Clean machine install and offline second run; missing driver, disk full, interrupted update and rollback tested.
```

### Stage 37 — System QA and visual regression
**Owner:** Sonnet High · **Independent reviewer:** Gemini Hydrogen High

**Skills:** Ponytail full (lite for numerical work); targeted TDD/review; UI UX Pro Max for design; Playwright for UI; profiler for GPU; license tools for procurement.

```text
Use Playwright for web UI and desktop harness for native IPC. Test every control, keyboard navigation, accessibility, DPI, malformed inputs, multiple projects, model downloads, preview, export, API mock, long jobs and recovery. Use authorized golden clips and human review; compare visual output, not only screenshots of controls.
Use the shared operating contract; save evidence and stop for review.
Acceptance gate: Traceable requirements-to-tests matrix; zero unresolved critical/high defects; all mandatory gates pass.
```

### Stage 38 — Independent visual and interaction benchmark
**Owner:** Gemini Hydrogen High · **Independent reviewer:** Luna 6 XHigh
**Skills:** Ponytail review; Playwright

```text
Create authorized stratified test corpus with genuine held-out views, extreme yaw/pitch, occlusion, contact, speech, lighting and multiple people. Blind human review and report worst cases, not just averages.
Use the shared operating contract; save evidence and stop for review.
Acceptance gate: Publish per-scenario results and reproducible fixtures; failures become tracked release blockers.
```

### Stage 39 — Cross-device acceptance and documentation
**Owner:** Sonnet Medium · **Independent reviewer:** Sol 6.2 High
**Skills:** Ponytail full; Playwright

```text
Test fresh installations, model downloads, offline import, UI scaling, accessibility, driver mismatch, repair and uninstall. Write user manual and troubleshooting with measured limits.
Use the shared operating contract; save evidence and stop for review.
Acceptance gate: Independent clean-device run; untested hardware labeled; no fake screenshots or compatibility claims.
```

### Stage 40 — Independent red-team and final release
**Owner:** Luna 6 XHigh · **Independent reviewer:** Opus High

**Skills:** Ponytail full (lite for numerical work); targeted TDD/review; UI UX Pro Max for design; Playwright for UI; profiler for GPU; license tools for procurement.

```text
Audit entire repository from clean checkout; challenge architecture, model licensing, identity drift, unsupported views, object interaction, security, actual FPS, installation and documentation. Reproduce critical tests independently. Fix root causes in separate commits and rerun regressions. Produce release notes, SBOM, model manifest, known limitations and user manual.
Use the shared operating contract; save evidence and stop for review.
Acceptance gate: Release only if all mandatory gates pass; otherwise issue NO-GO with exact blockers and remediation.
```

### Stage 41 — Optional next-generation research
**Owner:** Gemini Hydrogen High · **Independent reviewer:** Luna 6 XHigh

**Skills:** Ponytail full (lite for numerical work); targeted TDD/review; UI UX Pro Max for design; Playwright for UI; profiler for GPU; license tools for procurement.

```text
After stable release, investigate independently trained feed-forward multi-view Gaussian avatar using consented commercially licensed datasets, relightable materials, better mouth/contact models and alternative GPU backends. Compare to per-identity baseline; do not add restricted checkpoints or regress offline functionality.
Use the shared operating contract; save evidence and stop for review.
Acceptance gate: Separate experimental branch, documented dataset rights, ablation and reproducible benchmark; opt-in only.
```
## 7. Faceset expansion specification
Default five views: yaw −90, −45, 0, +45, +90 at neutral pitch. Standard grid yaw every 15° from −90 to +90, pitch −30/0/+30 = 39 target bins; professional 10° yaw × five pitch levels = 95 bins; full head 10° yaw × five pitch levels = 180 bins (no duplicate 360 endpoint). Five original views do not necessarily match every grid: calculate actual occupied bins, not simply total minus five. Generate incrementally, prefer 39-view pilot; more synthetic views may degrade identity. Back of head and unseen anatomy explicitly estimated. Cache key includes original hashes, provider/model/version, prompt, guide, pose, seed if supported, resolution and consent scope. Store accepted/rejected candidate status, actual pose, confidence and cost. API docs: [OpenAI](https://platform.openai.com/docs/guides/images), [Gemini](https://ai.google.dev/gemini-api/docs/image-generation), [FLUX](https://docs.bfl.ai/). Exact model IDs and terms are deliberately deferred to provider capability discovery, not guessed. Local geometry rendering always available without API.

## 8. UI acceptance checklist
Project dashboard; identity library; original/synthetic filters; angle coverage sphere; generation provider/key/budget controls; candidate comparison and approval; 3D orbit and expression controls; timeline and target selection; mask/contact editor; live A/B and depth/normal/confidence views; processing queue; model downloads/license/size/status; hardware diagnostics; quality profiles; cache management; export settings; accessibility; logs and support bundle. Every button must call a real command or be visibly disabled with reason. Show progress, cancellation, error and recovery. Never silently reopen old projects. No network by default. No mock rendered face in production.

## 9. Quantitative release gates (proposed targets, not measurements)
| Metric | Initial gate |
|---|---|
| UI input response | p95 under 100 ms during processing on reference desktop |
| Interactive preview | target 24 FPS at adaptive 512px face viewport after identity fit; report actual p95 frame time |
| Offline 1080p export | report true end-to-end FPS; aspirational 20 FPS standard mode on RTX 4070, not mandatory until baseline established |
| Stability | 30-minute sustained test, no crash, no unbounded memory growth; 2-hour soak before release |
| Protected pixels | exact match outside authorized composite region before lossy encoding |
| Identity geometry | normalized landmark error and held-out reprojection reported by angle; thresholds calibrated on authorized validation data before release |
| Occlusion | report mask IoU and boundary F-score on annotated clips; no protected face overwritten in test suite |
| Temporal | report flow-warped error and identity drift by shot; human review of worst segments |
| Photorealism | blinded human review plus held-out perceptual metrics; no universal score claim; compare genuine references and baseline |
| Licensing | 100% distributed artifacts approved, checksummed and attributed |
| Reliability | zero open critical/high defects; mandatory CI green; recovery tested |
| Offline | zero outbound network in offline mode; cached identity import and export work |

Quality modes: Draft mesh preview; Standard Gaussian; Ultra higher-resolution Gaussian + refined masks/lighting; Cinematic optional expensive refinement only after validation. Profile actual memory and quality; no fabricated percentages. Separate reconstruction time from playback/rendering FPS and complete export throughput. Test 0/45/90° yaw, upward/downward pitch, unseen views, blur, low light, hands, glasses, transparent cups, overlapping people, contact, speech, cuts and long clips. Use only authorized test subjects. Unsupported frames require review, not hallucinated certainty.

## 10. Repository evidence and handoff
Suggested tree: `apps/desktop`, `workers/{analysis,reconstruction,render,export}`, `packages/contracts`, `models/manifest`, `tests/{unit,integration,e2e,visual,hardware}`, `docs/{decisions,stages,licenses,benchmarks}`, `fixtures/authorized`, `scripts`, `AGENTS.md`. Keep generated model files, private faces and keys out of Git. Store model manifest separately from binaries. Each stage report includes status PASS/FAIL/BLOCKED, commit, changed files, commands and exit codes, actual screenshots/metrics, license evidence, known defects, rollback and reviewer signoff. Never advance a blocked dependency. Use GitHub issues for defects, not undocumented TODOs.

### Final release prompt (paste after the independent red-team and final release stage)
```text
Act as independent release authority for Chehra. From a clean checkout and clean test machine, verify every mandatory requirement and model asset against the specification. Reproduce install, five-image identity creation, optional authorized API expansion, cached offline import, real-time preview, selected-subject tracking, occlusion/contact handling, video export, recovery and deletion. Verify no restricted model or dependency ships, no secrets or private images are committed, and no claims exceed measured evidence. Run full tests and publish reproducible benchmark logs for each available hardware profile. If a machine is unavailable, mark UNTESTED rather than pass. Issue GO only when all mandatory gates pass; otherwise issue NO-GO with ranked blockers and exact remediation prompts. Do not call the app bug-free or hallucination-free.
```

## 11. Verification status of this specification
The FLAME official site confirms the November 2025 CC BY 4.0 Open release and distinguishes older research-only variants. UI UX Pro Max upstream README documents the CLI and Claude marketplace routes. Other model URLs are procurement candidates, not a completed live artifact/license audit; exact hashes and redistribution evidence are required in the license and model registry stage. EGM/REA identities remain unresolved. Agent aliases and effort availability must be checked locally. No application code, actual GPU tests, provider calls or CLI plugin installations were performed in creating this playbook. This is a greenfield engineering plan, not a certified finished application. The proposed stack and numerical acceptance targets are engineering decisions made for this specification and should be revised using actual benchmarks.

## 12. Final completeness and execution status

This revision retains the original architecture, model links, API workflow, UI and release requirements and adds dedicated implementation stages for uncertainty, interaction, token management and production validation. All model links are procurement entry points, not a verified royalty-free binary bundle. No plugin has been installed, no application built and no hardware benchmark run. Release is blocked until exact licenses, hashes, tests and quality evidence are recorded. Optional paid image APIs are not required for offline operation.
