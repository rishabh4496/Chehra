# 0001 — Local-first reconstruction architecture

Status proposed, pending independent Stage 00 review. This is a design decision, with implementation and qualification deferred.

## Decision

Use Tauri 2 with React and TypeScript for the desktop shell, Three.js with WebGL2 for preview, a Rust supervisor and separate Python/PyTorch workers. Windows 11 x64 is the first qualification target. Linux follows. Other platforms and GPU backends remain unqualified until measured. WebGPU is optional after a capability probe. CPU supports analysis and low-resolution preview as a target.

Fit a persistent identity per person using FLAME Open geometry only after exact artifact approval, calibrated perspective cameras, shared shape and per-view pose and expression. Use robust losses, regularization and visibility. Fuse observed UV texture with confidence and optimize mesh-bound Gaussian appearance. Keep a deterministic mesh-texture renderer as fallback. Track driving pose, gaze and expression for the selected authorized subject. Render depth, normals, alpha, motion and confidence alongside RGB. Composite in linear light with foreground protection and explicit review of uncertain frames.

World coordinates are right-handed, distances in meters and angles in radians. Define camera transforms as world-to-camera matrices and document axis conversions at each external boundary. Record visibility and uncertainty for inferred surfaces. Full-head and face-only modes have separate protected regions.

## Dependency direction

The graph shows runtime calls or required interfaces. Arrows point from a caller to its dependency. The worker pool is split by responsibility as listed below. The provider is external and optional.

```mermaid
flowchart TD
    UI["Desktop UI"] --> Supervisor["Rust supervisor"]
    UI --> Contracts["Versioned contracts"]
    Supervisor --> Contracts
    Supervisor --> Workers["Python workers"]
    Workers --> Contracts
    Supervisor --> Store["SQLite and asset store"]
    Supervisor --> Registry["Approved asset registry"]
    Supervisor --> Broker["Optional provider broker"]
    Broker --> Provider["External provider"]
```

The supervisor validates authorization and passes scoped inputs to workers. Workers receive approved assets and staged output locations. The provider broker receives media only after job-specific consent and budget checks. Workers have no direct UI or provider dependency. The graph is a proposed design and has not been implemented.

| Component | Depends on | Boundary |
| --- | --- | --- |
| Desktop UI | Typed contracts | No direct model or filesystem access |
| Rust supervisor | Typed contracts, SQLite, worker process | Validated commands, authorization, job lifecycle |
| Analysis worker | Approved assets, contracts | Observations and confidence |
| Reconstruction worker | Analysis outputs, approved geometry | Persistent identity and provenance |
| Tracking worker | Driving observations, identity rig | Time-stamped selected-subject performance |
| Render and composite workers | Identity, tracking, scene masks | Render planes, protected-pixel QA |
| Export worker | Validated composites | Atomic output and encoding audit |

The supervisor coordinates the pipeline. Workers do not import the UI or grant each other permissions. IPC uses versioned typed messages over local pipes or authenticated loopback, with size limits and version negotiation. Store metadata in SQLite WAL and immutable assets by content hash. Cache keys include inputs, model hashes, configuration and schema version. Use bounded queues, cancellation, backpressure and atomic checkpoints.

## Consequences

Per-identity optimization costs preparation time and requires reliable observations. It provides explicit geometry and provenance and can be evaluated on held-out views. Feed-forward models may reduce preparation time but can infer unseen anatomy and require independent checkpoint and data clearance. See [research](../research.md). No performance claim follows from this choice.

Cloud expansion is optional, separately authorized and budgeted. Offline operation is the default. No external network is required for core operation after approved assets are installed.
