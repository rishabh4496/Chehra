# Stage 12 evidence

Implementation `5d018fa315756315dec13b3fbe46913d239accf5` and benchmark script (records commit) on `stage/12-texture-avatar`, after the Stage 11 closure `e62cd355ba009a3cdf9014664e38103220512fab`. Owner: Claude Opus 5.5, worktree `G:\workspace\Chehra-stage12`.

Status: the **mesh-texture path is built and tested on synthetic data only**. Two parts of the acceptance gate are BLOCKED. Real held-out views, the real 360 preview and a real saved identity need a consented capture. The Gaussian avatar needs a dependency decision.

## What was built (`workers/python/texture.py`)

- **Atlas.** The approved head ships without UVs, so each face gets its own square. No third-party UV layout is used and no surfaces share texels. Texels past a triangle's hypotenuse clamp onto it, so every texel samples a real surface point. Lookups clamp inside the face's square, so bilinear filtering never blends another face.
- **Rasterizer.** Z-buffered, back-face culled, with perspective-correct barycentrics at integer pixel centers. NumPy, CPU.
- **Fusion.** Linear light. Each texel's 3D point is projected into every view and kept only if the view's z-buffer agrees within 2 mm and the surface faces the camera (cos > 0.15). Weights are foreshortening cosines. Each view gets one exposure gain per channel, relative to the best-covered genuine view, from the median ratio over shared texels.
- **Genuine priority.** Synthesized views only fill texels no genuine view saw. Their texels get confidence 0 and source `SYNTHETIC`. Unseen texels get a median fill, confidence 0 and source `UNOBSERVED`. They are never presented as observed.
- **Render and overlay.** Linear RGB, alpha, depth and per-pixel texture confidence. The overlay tints uncertain surface magenta.
- **Identity file.** `identity.npz` with no pickle, pinned by SHA-256 in `identity.json` together with the head hash and provenance. It is written atomically, data before manifest. Loading reads both through `bounded_read` (plain files, size caps), parses the exact hashed bytes, and refuses a different head, topology, format, pickled or malformed arrays and tampering. It is not the portable `.faceset3d` package, which is Stage 18.
- **Evaluator.** `scripts/evaluate_texture.py` shares consent and pin gating with `evaluate_multiview.py` (new `prepare`). It fixes 10×6 components beforehand, fuses training frames only, scores held-out frames against a flat-color baseline on the same geometry, renders a 12-view 360 preview with confidence overlay, and saves and reloads the identity. Images go only to a private output folder.

## Results

Synthetic head (`tests/texture`, 16 tests):

- Held-out views at −35° and 10° reach over 30 dB PSNR.
- Exposure gains are recovered within 2%. The fused color has a median error of 0.0006, against 0.013 without gains.
- The back of the head has confidence under 0.05.
- Skin hidden behind an occluding card stays unobserved.
- The reloaded identity renders bit-identically.

Approved head mesh, 5,023 vertices and 9,976 faces, with a procedural texture and no person's images ([benchmark.json](benchmark.json), `scripts/benchmark_texture.py`). Frames were 480×854, with nine training views from −40° to 40° and a 1000-texel atlas:

| Item | Result |
| --- | --- |
| Fuse 9 views | 6.3 s |
| Render one frame | 0.27–0.29 s |
| 12-frame orbit | 2.6 s |
| Held-out PSNR at −50° and 30° | 41.2 dB, 40.9 dB |
| Largest gain error | 0.05% |
| Texels seen by a genuine view | 58.9% |

Hardware: Intel Family 6 Model 183 with 32 logical CPUs. Rendering is CPU-only; the RTX 4070 is not used. This is texture "training" time for a closed-form fusion, not Gaussian optimization. Synthetic textures on exact geometry are an upper bound. They do not show photorealism.

## Real media: run withdrawn

A real run on the Stage 10 video completed (exit 0). Inspecting the renders showed watermarked press footage from a branded event of an apparent public figure. The consent record is an owner declaration, and `docs/consent.md` step 3 says a declaration alone cannot prove authorization. Stage 12 produces a reusable, drivable likeness, so the run was withdrawn. Its identity file and images were deleted, and its numbers are not evidence. The owner then stated in chat that they have the subject's consent. The owner chose this review on synthetic evidence, with the real-media gate blocked until a consented capture with a recorded authorization exists. The Stage 10 and 11 real-media evidence used the same video and needs the same re-validation.

## Validation

| Command | Result |
| --- | --- |
| `python -B -m unittest discover -s tests/texture` (system and pinned venv) | 0, 16 each |
| `python -B -m unittest discover -s tests/calibration` | 0, 46 ran, 3 skipped. Pinned venv with `CHEHRA_BUNDLE_DIR`: 0, 46, none skipped |
| reference, ipc, registry, scheduler, charter | 0 each: 36, 12, 33, 9, 9 |
| `CHEHRA_TEST_ALLOW_MISSING_JUNCTION=1` project | 0, 36 ran, 1 skipped |
| `<pinned venv> scripts/benchmark_texture.py --head <local> --signature <local> --signers <local>` | 0 |
| compileall, `scan_secrets.py`, `scan_dependencies.py` (459 packages, 0 findings), `git diff --check` | 0 |

Mutations, each restored with `git checkout`: z-buffer visibility off (1 failing), affine barycentrics (3), genuine priority off (1), gains not applied (1), synthetic texels given confidence (1). All exit 1. Turning off back-face culling exits 0, as expected: culling only saves time, because the z-buffer already gives the same image.

## Limits

- No real-media acceptance and no Gaussian avatar, as stated above.
- One global gain per view and channel. Spatially varying lighting is not modeled, and no relighting is done.
- Fusion is a weighted average, so misregistration blurs rather than being rejected. Hair, glasses and occluders are not segmented. The mesh has no hair, and scalp texels take whatever covers the scalp.
- The CPU renderer runs at about 0.3 s per frame. A GPU and WebGL preview are later stages.
- The checkpointing the playbook asks for applies to Gaussian optimization. Closed-form fusion has nothing to checkpoint.

## First review and fixes

The first review (Claude Sonnet 5.5, [review.md](review.md)) approved the mesh-texture scope with limitations and no blocking findings. Fix `12c23417bddfbede3ccaf6db9dad449c6804c8ba` addresses findings 1–4 and 7:

- Identity files are ignored anywhere in the repository. `--out` must be outside the repository or under `.cache`.
- A real run needs `subject_authorization` in the config, checked before any decode. It must have `authorized_by: "subject"`, a subject reference, a purpose, a YYYY-MM-DD date, `permitted_operations` including `persistent_texture_identity`, and the video's SHA-256. It is still a file the operator supplies and cannot prove identity (`docs/consent.md` step 3). It does refuse owner-only declarations, and the Stage 10 consent record is now refused.
- The loader refuses overflow and type errors cleanly and requires non-negative color. Saving refuses atlases that loading would refuse.

Tests: 21 texture tests. Five new mutations each fail the suite (exit 1): subject check removed, output guard removed, color range removed, overflow catch removed, save cell cap removed. Findings 5, 6, 8 and 9 stay open as limits: the fixed depth tolerance loses grazing texels near silhouettes, the flat baseline is weak, `run` has no end-to-end test without real media, and the render-time clamp is not independently tested.

## Re-review

The re-review ([re-review.md](re-review.md)) approved the mesh-texture scope with limitations at `ebf7384`. It found findings 1–3 and 7 fixed, finding 4 fixed for negative color (there is no upper bound in linear light), and 5, 6, 8 and 9 accurately documented. It added two non-blocking findings, both fixed in `553cd7b` as the reviewer recommended. These fixes were not re-reviewed.

- A subject authorization with no video hash passed when the config also had none, though `prepare` then refused it. It is now rejected unless it is a 64-hex hash equal to the config's.
- The ignore-rule test used a path already ignored through `exports/`. It now uses `docs/identity/…`.

Mutations, each failing the suite (exit 1): hash presence check off, `identity.npz` ignore line removed, hash binding off.

Stage 12 is **BLOCKED**, not complete. The mesh-texture scope is approved. Real-media acceptance and the Gaussian avatar remain open.

## Rollback

Revert `553cd7b`, `12c2341`, `5d018fa` and the Stage 12 records commits. Delete the ignored `.cache/stage12`.

## 2026-12-16 evaluator hardening

The Stage 12 evaluator and the Stage 10–11 revalidation command now read a single bounded consent record. The subject record must bind to the video hash and authorize the relevant operation. Both commands hash the same bounded local snapshot passed to FFprobe and FFmpeg. The temporary copy is cleaned up when evaluation leaves the decode step. The texture evaluator requires a fresh output directory and fails if the saved identity renders differently after reload.

The suggested local video was not processed because the depicted subject's recorded authorization did not accompany it. Subject authenticity, real-media Stage 10–12 metrics and learned Gaussian reconstruction remain unverified. The smoke test and benchmark used generated data. The signed development pin and the locally accepted FLAME-derived head were used only for the procedural benchmark and model tests.

| Check | Result |
| --- | --- |
| `python -B -m unittest discover -s tests/texture` | 22 passed, exit 0. Includes a synthetic fit/fuse/held-out/360/overlay/save/reload workflow with input asset and detector preparation stubbed. |
| `python -B -m unittest discover -s tests/calibration` | 44 passed, 3 skipped by default, exit 0. With the local head bundle, 47 passed. |
| `python -B -m unittest discover -s tests/<suite>` | Reference 36, IPC 12, registry 33, scheduler 9 and charter 9 passed, exit 0 each. Project 34 passed and 2 skipped, exit 0 with `CHEHRA_TEST_ALLOW_MISSING_JUNCTION=1`. Host restricted the junction and symlink fixtures. |
| FFmpeg and FFprobe smoke test | Exit 0. Verified-snapshot decode returned three 160×120 RGB frames from a generated video pattern. |
| `python -B scripts/benchmark_texture.py --head <local> --signature <local> --signers <local>` | Across two CPU-only runs, 6.26–7.59 s fusion, 2.60–2.74 s for 12 orbit frames, 0.27–0.43 s per held-out frame. Both reported 41.16 and 40.94 dB on procedural textures. Exit 0 confirmed on rerun. |
| Syntax, tracked secret scan, `git diff --check` | Exit 0. |
| `python -B scripts/scan_dependencies.py` | Exit 1 with `URLError`. This run could not verify OSV results. No dependencies changed. |

Session token totals were unavailable. The managed sandbox denied access to the linked-worktree Git index lock, so this follow-up is recorded as working-tree changes based on `f10eb2c`. To roll back this follow-up, restore the affected evaluator scripts, tests and stage records from that baseline. Retain the earlier commits and keep all private media and local model material outside Git.

### Independent follow-up review

The preferred reviewer, GPT-6.2 Sol at high effort, reviewed the changes read-only in the verified Stage 12 worktree. Scope included prior post-review fix `553cd7b` and the evaluator diff against `ebf7384`. Verdict **APPROVED WITH LIMITATIONS** for the synthetic mesh-texture scope. Stage 12 remains blocked. The review's output-directory and test-boundary findings were fixed and rechecked.

Independent commands passed with exit 0: texture 22 passed, calibration 44 passed with 3 skips, `git diff --check ebf7384`, and `git check-ignore -v` for the identity and temporary-file ignore rules. FFmpeg and FFprobe decoded three generated RGB frames each from MP4 and WebM snapshots. The reviewer accessed no real media. A user must still choose a private output location. This review did not measure real capture quality or exercise Gaussian reconstruction.

## Silhouette sampling

Texture fusion requires a covered nearest pixel with compatible depth, masks background corners of each bilinear source sample, normalizes the color over the covered portion and weights confidence by that portion. Synthetic input with the same foreground and different backgrounds now yields identical texture and confidence. The regression also verifies the expected uniform foreground color and the exact partial-coverage confidence in one view.

Preferred reviewer GPT-6.2 Sol (high effort) requested changes after a same-triangle depth exception admitted occluded texels. The exception was removed. The reviewer reran the 23 texture tests (exit 0) and approved the revised synthetic scope with limitations. The two-triangle probe found zero newly genuine texels among the 141 that exposed the first attempt. A separate probe confirmed all 833 eligible texels with an empty nearest pixel stayed unobserved. The nearest-pixel depth test still limits grazing coverage. Calibration with the local head bundle passed 47 tests. The secret scan and `git diff --check` passed.

The signed-head CPU benchmark ran with the procedural texture (exit 0). Fusion took 6.87 s, the 12-view orbit took 2.61 s and held-out PSNR was 52.61 and 55.26 dB, versus the prior procedural 41.16 and 40.94 dB. Scored masks changed slightly with the coverage gate (154675 and 149355 pixels versus 154707 and 149357). These numbers measure synthetic sampling and do not establish real capture quality.

## Gaussian wheel qualification

The owner authorized verifying and qualifying the exact local builds in an isolated runtime. SHA-256 matched the artifact link on the [official PyTorch CUDA 12.6 index](https://download.pytorch.org/whl/cu126/torch/) and the release details on [PyPI](https://pypi.org/project/gsplat/1.5.3/#gsplat-1.5.3-py3-none-any.whl).

| Wheel | SHA-256 |
| --- | --- |
| `torch-2.14.1+cu126-cp315-cp315-win_amd64.whl` | `e6e82966ed173fbf9535f2e7e6a572e91b29e583667decd242c7c93e8de96ad8` |
| `gsplat-1.5.3-py3-none-any.whl` | `515a3773641f5e7f7717acab6276c0b1d6dbcad087b7968ca653337c3189a982` |

The runtime is `G:/workspace/Chehra-gaussian-runtime/qualification-venv`. The verified local input list is `verified-local-wheels.txt` beside it. Twenty wheels matched their publisher checksums, including a verified `packaging==26.4` added after the first CUDA import exposed gsplat's undeclared dependency. The install used `--no-index --only-binary=:all: --require-hashes`. PyTorch used CUDA 12.6 on the RTX 4070 (driver 621.40, SM 8.9). An isolated child process exited 0 for importing PyTorch and for allocating a CUDA tensor. CPU and CUDA autograd each produced `[2.0, 4.0, 6.0, 8.0]` for the derivative of a squared sum and then exited with Windows access violation `0xC0000005` (3221225477, shown as -1073741819 by PowerShell). Explicit cache cleanup, synchronization and single-threaded autograd did not resolve it. Both `backward()` and `torch.autograd.grad` reproduced the crash. The equivalent CUDA calculation without autograd exited 0. Autograd therefore failed qualification. The developer machine's standalone compiler is CUDA 12.1.66.

`qualify_gaussian.py` and the two local runner scripts exercise a 64×64 three-splat forward render and gradients for scale, opacity and color. The first attempt exited 1 on the missing `packaging` import. After that was fixed, the native build failed with the installed MSVC 14.29 because NVCC ignored the required C++20 flag. CUDA 12.1 also rejected the installed MSVC 14.51 as unsupported. Both build attempts exited 1. No gsplat render, gradient or performance result was produced. The [upstream project](https://github.com/nerfstudio-project/gsplat) documents first-use CUDA compilation for this PyPI wheel. Its [official prebuilt index](https://docs.gsplat.studio/whl/gsplat/) did not provide a matching Windows Python 3.15 / PyTorch 2.14 CUDA 12.6 binary in the inspected list.

The wheel includes an Apache-2.0 notice for gsplat. The PyTorch wheel includes multiple code licenses and CUDA/cuDNN binaries that need separate redistribution review. Qualification changed neither Chehra's runtime manifest nor its distribution. No private input or model asset was used in the Gaussian tests. Stage 12 remains blocked on real-media acceptance and the Gaussian path. To roll back this follow-up, restore the texture sampling and tests to their baseline and discard the isolated qualification environment and build outputs under the Gaussian workspace if no longer needed. Preserve the wheel and checksum records if qualification is to resume.
