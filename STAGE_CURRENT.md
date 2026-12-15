# Stage 12 — Persistent texture and Gaussian avatar

Status **AWAITING REVIEW** for the mesh-texture path, with two parts BLOCKED. Stage 13 is not authorized.

- Implementation `5d018fa`, review fixes `12c2341`, on `stage/12-texture-avatar`. First review: approved with limitations ([review.md](docs/stages/12/review.md)); fixes await re-review. Read the [evidence](docs/stages/12/evidence.md) and the [benchmark](docs/stages/12/benchmark.json).
- Built: a generated UV atlas, a z-buffered renderer, linear-light fusion with visibility, exposure gains and genuine-view priority, a confidence overlay, and hash-pinned identity save/reload. Tests and the benchmark use synthetic textures only.
- Blocked: real-media acceptance needs a consented capture with a recorded subject authorization. The Stage 10 video's run was withdrawn, and Stage 10 and 11 real evidence needs the same re-validation. The Gaussian avatar needs a decision on PyTorch and gsplat.
- The release signing identity is a Stage 36 release blocker.
