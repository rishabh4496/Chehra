# Stage 12 — Persistent texture and Gaussian avatar

Status **BLOCKED**. The independent re-review approved the mesh-texture scope with limitations ([re-review.md](docs/stages/12/re-review.md)). Stage 13 is not authorized.

- Implementation `5d018fa`, fixes `12c2341` and `553cd7b`, on `stage/12-texture-avatar`. Read the [evidence](docs/stages/12/evidence.md) and the [benchmark](docs/stages/12/benchmark.json).
- Built and approved: a generated UV atlas, a z-buffered renderer, linear-light fusion with visibility, exposure gains and genuine-view priority, a confidence overlay, and hardened identity save/reload. Real runs require the subject's own recorded authorization. Evidence uses synthetic textures only.
- Blocker 1: real-media acceptance needs a consented capture whose config includes `subject_authorization`. The Stage 10 video has none and is refused, and the Stage 10 and 11 real evidence needs re-validation on consented media.
- Blocker 2: the Gaussian avatar needs the owner's decision on PyTorch and gsplat.
- The `553cd7b` fixes follow the re-review's own recommendations and were verified by mutation, not re-reviewed. The review that lifts the blockers covers them.
- The release signing identity is a Stage 36 release blocker.
