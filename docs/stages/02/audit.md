# Stage 02 license and procurement audit

Audited 2026-12-15 against playbook section 3. The machine-readable result is [registry/models.json](../../../registry/models.json). The verifier is `scripts/models.py`. This audit is not legal advice. Items marked for legal review need a qualified reviewer.

## Decision rule

An artifact is **approved** only when all of these hold:

- Its rights holder states a permissive license that allows commercial use and redistribution: Apache-2.0, MIT, BSD-2/3-Clause or CC-BY-4.0.
- There is no known third-party non-commercial or research-only training data.
- Exact upstream bytes were hashed (SHA-256 and size).

Statuses:

- **Quarantined:** the weights license is permissive, but the training-data terms or provider add-ons are unresolved.
- **Rejected:** the asset is non-commercial, its license is unknown or unstated, it is gated, or it can't be redistributed.

`python scripts/models.py check` enforces the license, hash, size, filename and HTTPS rules in code.

## Model artifacts

| Artifact | Decision | Basis |
| --- | --- | --- |
| MediaPipe Face Landmarker `float16/1` | Approved | Three bundled model cards (BlazeFace SR, Face Mesh V2, Blendshape V2) each say "Licensed under Apache License, Version 2.0". Google-captured data. SHA-256 computed locally. The MD5 matched GCS `x-goog-hash`. |
| MediaPipe Hand Landmarker `float16/1` | Approved | The Hand Tracking (Lite/Full) card states Apache 2.0. The card notes training on limited datasets, "meant for experimental usage". The MD5 matched GCS. |
| SAM 2.1 Hiera Small | Quarantined | The checkpoint is Apache 2.0. The [SAM 2 paper](https://proceedings.iclr.cc/paper_files/paper/2025/file/45c1f6a8cbf2da59ebf2c802b4f742cd-Paper-Conference.pdf) reports SA-1B training and the [SA-1B data card](https://ai.meta.com/datasets/segment-anything/) limits use to research. Commercial clearance requires review. |
| FLAME 2023 Open | Quarantined | CC BY 4.0 plus provider restrictions on pornographic, fake, misleading or defamatory content. Download needs the owner's account, so the hash is unverified. Legal review of the add-on restrictions is needed for labelled outputs. Pickle needs sandboxed conversion. |
| Depth Anything V2 Small | Quarantined | Weights are Apache-2.0 (the HF LFS SHA-256 is recorded). The teacher was trained on Hypersim, Virtual KITTI 2, IRS, TartanAir and BlendedMVS, whose terms were not verified here. The NC Base/Large/Giant variants are excluded. |
| BiRefNet (DIS) | Quarantined | Weights are MIT. Trained on DIS5K, whose terms PDF could not be read. The HF repo also requires remote Python code. |
| RAFT small C_T_V2, large C_T_SKHT_V2 | Rejected | No weight license. FlyingChairs and FlyingThings3D are research-only, and commercial use is prohibited. Fallback: OpenCV DIS or Farneback flow. |
| CoTracker3 | Rejected | CC BY-NC 4.0. |
| VGGT-1B | Rejected | Upstream states non-commercial. |
| VGGT-1B-Commercial | Rejected | Custom licence: AUP, military exclusion, indemnity, gated per-user access. |
| AdaFace | Rejected | Models are for non-commercial research only. Face-recognition training sets. |
| Real-ESRGAN x4plus | Rejected | No weight license. DIV2K is academic research only. SR stays off. |
| Grounding DINO SwinT OGC | Rejected | No checkpoint license. O365, GoldG and Cap4M terms unknown. |
| ViTMatte | Rejected | No checkpoint license. Adobe matting data available on request only. |

Research-watchlist entries (FaceLift, older FLAME, InsightFace and the others) are not shipping candidates and are not registered.

## Libraries and transitive dependencies

The GitHub license API was queried on 2026-12-15. Versions are not selected until the Stage 04 lockfile, so no library is in the SBOM yet.

| Library | Declared license | Notes |
| --- | --- | --- |
| gsplat | Apache-2.0 | CUDA extension builds link the CUDA runtime. Audit the built wheel. |
| OpenCV | Apache-2.0 (4.5+) | Prebuilt wheels bundle FFmpeg (LGPL) and Qt (LGPL) in some variants. Prefer `opencv-python-headless` and audit the wheel's bundled notices. |
| ONNX Runtime | MIT | The GPU package depends on the CUDA/cuDNN EULA. |
| PyTorch | BSD-style (GitHub reports NOASSERTION) | CUDA wheels redistribute NVIDIA libraries under NVIDIA's license. Record per-wheel notices. |
| Open3D | MIT (GitHub reports NOASSERTION) | Optional deps such as librealsense and filament need checking for the chosen build. |
| PyTorch3D | BSD-3-Clause (GitHub reports NOASSERTION) | Optional. |
| COLMAP | BSD-3-Clause (GitHub reports NOASSERTION) | Optional. Some builds link GPL components (for example SiftGPU or CGAL) and must be checked. |
| MediaPipe | Apache-2.0 | The Python wheel pulls in numpy, protobuf, flatbuffers, absl-py, opencv-contrib-python, matplotlib and sounddevice. Audit them at lock time. |
| sam2 | Apache-2.0 | `LICENSE_cctorch` covers the connected-components extension. Ship that file with the package. |

NOASSERTION means GitHub's classifier did not match. The upstream LICENSE file must be read at lock time.

**Transitive audit is incomplete.** Without a lockfile there is nothing exact to scan. Syft and OSV-Scanner are not installed (SKILLS_LOCK.md). Stage 03/04 must generate the dependency SBOM from the lockfile and rerun this audit on it.

## CUDA, drivers and codecs

- **NVIDIA driver:** never bundled. The user installs it. Detected locally: RTX 4070, driver 621.40.
- **CUDA runtime and cuDNN:** use only what PyTorch or ONNX Runtime wheels redistribute under the NVIDIA EULA's redistributable list. Don't bundle a separate toolkit. Keep NVIDIA notices from the wheels.
- **FFmpeg:** the local gyan.dev build is configured with `--enable-gpl --enable-version3` (GPLv3). It is **not redistributable** with an MIT app bundle. Options are a user-installed FFmpeg at runtime, or an LGPL-only build (no `--enable-gpl`, no `--enable-nonfree`) with relinking and notices.
- **Codec patents:** H.264 and HEVC encoding may carry patent-licensing obligations in some jurisdictions. Default export codecs to royalty-free AV1 or VP9 in WebM/MKV. H.264/HEVC only through the user's own system or hardware encoder.

## Verification evidence

See [evidence.md](evidence.md).
