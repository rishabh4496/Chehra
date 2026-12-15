# 0003 — Coordinate conventions and units

Status: Stage 10 specification, aligned with [0001 — Local-first reconstruction architecture](0001-architecture.md).

## Canonical units

- **Linear distances:** meters (`m`) in world and camera 3D spaces; pixels (`px`) or normalized `[0, 1]` coordinates in 2D image space.
- **Angles:** radians (`rad`) internally for Rodrigues axis-angle vectors `rvec`, Euler angles, and trigonometric projection; degrees (`deg`) only at UI display and logging boundaries.

## Coordinate frames

1. **World / Head-Rig Space (Right-Handed, `+Y` up):**
   - Origin at canonical head center.
   - `+X`: subject's left / viewer's right when facing camera at identity pose (`+Z` toward viewer).
   - `+Y`: up.
   - `+Z`: forward out of the face.
   - Requirement: any rigid transform $R \in SO(3)$ must satisfy $\|R^\top R - I_3\| < 10^{-4}$ and $\det(R) = +1$ (never $-1$, rejecting mirrored geometry).

2. **OpenCV-Style Pinhole Camera Space (Right-Handed, `+Y` down, `+Z` forward):**
   - `+X_cam`: image right.
   - `+Y_cam`: image down.
   - `+Z_cam`: optical axis forward into the scene ($Z_{\text{cam}} > 0$ is in front of the camera).
   - **World-to-Camera Transform:** $X_{\text{cam}} = R_{wc} X_{\text{world}} + t_{wc}$, where at frontal identity view looking at the origin from distance $d$ along $+Z_{\text{world}}$, $R_{wc} = \operatorname{diag}(1, -1, -1)$ (still $\det = +1$!) and $t_{wc} = [0, 0, d]^\top$.

3. **Image & MediaPipe Normalized Space:**
   - Pixel coordinates $(u, v)$ originate at top-left $(0, 0)$, $+u$ right, $+v$ down:
     $$u = f_x \frac{X_{\text{cam}}}{Z_{\text{cam}}} + c_x, \qquad v = f_y \frac{Y_{\text{cam}}}{Z_{\text{cam}}} + c_y$$
   - MediaPipe normalized coordinates $(x_{\text{mp}}, y_{\text{mp}}) \in [0, 1]^2$ map to pixels via $u = x_{\text{mp}} W$, $v = y_{\text{mp}} H$.

## Asset & Security Boundary

- Production fitting accepts only an `approved`, SHA-256-pinned, signed asset from `registry/models.json` (`chehra-head`) converted out of unsafe `.pkl` into typed `safetensors` by `scripts/convert_chehra.py`; the loader reads only `.safetensors`.
- `chehra-head` is approved for local calibration only, with the FLAME Open restrictions recorded in the registry. Loading still requires an explicitly trusted signed manifest and the exact pinned bytes. See the [Stage 10 mapping and trust notes](../stages/10/mapping.md).
