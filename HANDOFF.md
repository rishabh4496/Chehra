# Stage 12 handoff

Status **BLOCKED**. The mesh-texture scope is approved with limitations. Do not start Stage 13.

- Owner Claude Opus 5.5. Branch `stage/12-texture-avatar`. Worktree `G:\workspace\Chehra-stage12`. Stage 11 closed at `e62cd35`.
- Reviews by Claude Sonnet 5.5 (fresh context, detached checkout, as the owner chose; preferred Sol 6.2 High): [review.md](docs/stages/12/review.md) and [re-review.md](docs/stages/12/re-review.md), both APPROVED WITH LIMITATIONS for the mesh-texture scope. Post-review fixes `553cd7b` are not yet reviewed.
- To unblock: (1) Record a consented capture, for example a 20-second slow head turn, with a config carrying `subject_authorization` (authorized_by "subject", subject_reference, purpose, date, permitted_operations including persistent_texture_identity, video_sha256). Then rerun `scripts/evaluate_multiview.py` and `scripts/evaluate_texture.py --out <outside repo or .cache>` and replace the Stage 10–11 real evidence. (2) Decide on PyTorch and gsplat for the Gaussian avatar.
- Open limits: grazing texels near silhouettes, a weak flat baseline, no end-to-end `run` test without media, and an untested render clamp.
