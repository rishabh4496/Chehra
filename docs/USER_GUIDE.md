# Chehra Desktop Studio — User & Troubleshooting Guide

Chehra is a local-first, consent-based 3D facial reconstruction and animation workstation for Windows 11 x64.

> **Current Build Scope (Local Mesh-Texture Studio):**
> Gaussian splatting (`gsplat`) remains **disabled** on this runtime because `torch-2.14.1+cu126` triggers `0xC0000005` on Python 3.15.2 and `gsplat 1.5.3` fails CUDA extension compilation against the local toolchain. Reconstruction, live viewport rendering, relighting, and video export run cleanly through the calibrated parametric Mesh-Texture pipeline.

---

## 1. Quick Start & Model Setup (Offline-Capable)

1. **Install Approved Model Assets (Signed Manifest Required)**:
   Obtaining model binaries requires a release-operator detached Ed25519 signature (`models.json.sig`) and `allowed-signers` file:
   ```powershell
   .\.venv\Scripts\python.exe scripts/models.py --signature models.json.sig --allowed-signers release-signers.txt install
   ```
   For air-gapped environments, use `import` with local artifact files. Unsigned inspection:
   ```powershell
   .\.venv\Scripts\python.exe scripts/models.py check
   ```
2. **Launch the Desktop App**:
   - Fresh launch always opens to **No project open** (except when *Reopen last project on launch* is explicitly enabled in **Settings**).
   - Create or open a local `.chehra` bundle; unsaved crashes trigger explicit **Recover** or **Discard** prompts before opening.
3. **Consent & Identity Ingestion**:
   - Confirm explicit subject authorization before ingesting reference photos, 5-view captures, or driving footage.
   - Multi-face captures require selecting the exact authorized subject; mismatched faces, synthetic blank inputs, or blurry frames are flagged and kept out of the canonical identity.
4. **3D Viewport, Masks & Export**:
   - Inspect Orbit Yaw/Pitch/Zoom, Jaw Open, Blink, Wireframe, and render passes (**RGB**, **Depth**, **Normals**, **Confidence**, **Live A/B**).
   - Configure protected boundaries (`face-only` or `full-head`, non-target lock, hand occlusion, eyewear review) in **Masks & Protection**.
   - Package reusable offline identities to `.faceset3d` in **Identity Library**.
   - Export segmented H.264/HEVC/ProRes video in **Export** with `ffprobe` validation and atomic file replacement.

---

## 2. Optional Cloud Expansion (Off by Default)

Chehra performs zero silent uploads. Cloud view expansion (`workers/python/expansion.py`) is **disabled by default**:
- Requires explicit per-request upload consent and an approved provider adapter (`OpenAI` or `Gemini`) with an explicit USD budget cap.
- Synthesized angles are watermarked in provenance metadata as `SOURCE_SYNTHETIC` (`confidence = 0.0` at fusion priority below camera observations) and cached by content hash locally so identical requests never trigger repeat network calls.

---

## 3. Troubleshooting

| Symptom | Likely Cause | Fix / Action |
|---|---|---|
| *"Requires detached signature / allowed-signers"* | Installing weights without verified manifest signature | Obtain `models.json.sig` + `release-signers.txt` or inspect policy with `python scripts/models.py check` |
| *"Gaussian Disabled (Stage 12)"* in Viewport/Diagnostics | Unresolved PyTorch 3.15 / `gsplat` CUDA build blocker | Expected in Mesh-Texture build; use RGB/Depth/Normals/Confidence/Wireframe passes normally |
| *NVENC unavailable or fails* on small clip | `h264_nvenc`/`hevc_nvenc` driver minimum frame dimensions (`>= 256x256`) or missing NVIDIA GPU | Export automatically falls back to software `libx264` / `libx265`; verify with **Diagnostics** |
| *"Unsaved work from an earlier session was found"* | Previous worker crashed before **Save** / **Close** | Choose **Recover** to resume working DB or **Discard** to return to last clean save |
| *Export path rejected* | Relative output path contains `..`, `:`, backslashes, or absolute prefix | Enter a clean relative filename inside `exports/` (e.g., `preview_render.mp4`) |
| *FFmpeg / FFprobe missing* | `ffmpeg` / `ffprobe` not on `PATH` (not bundled due to GPLv3 system build) | Install FFmpeg 6+ and ensure `ffmpeg.exe` and `ffprobe.exe` are reachable in `PATH` |

---

## 4. Security, Privacy & Non-Goals

- **No silent uploads, no telemetry, no bundled external weights or keys in Git.**
- **No crop-overlay swap engines** (Roop, Roop 3D, InSwapper, HyperSwap, SimSwap are explicitly prohibited by architecture charter).
- Quarantined/rejected noncommercial or incompatible models remain disabled in `registry/models.json` and cannot be enabled without license & hash remediation.
- See [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md), [docs/threat-model.md](threat-model.md), and [docs/non-goals.md](non-goals.md).
