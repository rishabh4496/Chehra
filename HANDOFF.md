# Stage 02 handoff

**AWAITING_REVIEW.** Preferred reviewer: Luna 6 XHigh. The owner authorized the Codex fallback if Luna is unavailable. Don't start Stage 03 before approval.

- **Owner and worktree:** Claude Opus 5.5 Stage 02 session, `G:\pinokio\api\Chehra`, branch `main`. Verified with `git worktree list --porcelain` (one worktree). Reviewers who need to write use a separate checkout.
- **Prerequisite:** Stage 01 closed APPROVED at `02357307ea0f2d91b1816823b7642dc460192e22` on the owner's instruction to begin Stage 02.
- **Decisions:**
  - Approved: MediaPipe Face and Hand Landmarker, SAM 2.1 Hiera Small.
  - Quarantined: FLAME 2023 Open, Depth Anything V2 Small, BiRefNet.
  - Rejected: RAFT x2, CoTracker3, VGGT x2, AdaFace, Real-ESRGAN, Grounding DINO, ViTMatte.
  - Basis: [audit.md](docs/stages/02/audit.md). Allowlist: [registry/models.json](registry/models.json).
- **Changed symbols:** `scripts/models.py` (`validate`, `load`, `pick`, `install`, `import_file`, `sbom`, `notices`, CLI `install|import|check|sbom|notices`), `tests/registry/test_models.py`.
- **Generated files:** [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md), `registry/sbom.cdx.json` and `LICENSES/Apache-2.0.txt`.
- **Verification:** see [evidence.md](docs/stages/02/evidence.md).
- **Open risks:**
  - Stage 10 is blocked until FLAME is approved. That needs an owner download and legal review.
  - The transitive library SBOM waits for the Stage 04 lockfile.
  - FFmpeg must not be bundled.
  - The SAM checkpoint is a pickle and must be loaded with `weights_only=True`.
- **Next action:** independent review. The reviewer records the verdict in `docs/stages/02/review.md` and updates PROJECT_STATE.json.
