"""Stage 12 timing on the approved head mesh with a procedural texture: no person's images are used."""
import argparse, sys, time, json, math
from pathlib import Path
root = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser(description=__doc__)
for name in ("head", "signature", "signers"):
    parser.add_argument("--" + name, type=Path, required=True)
args = parser.parse_args()
sys.path.insert(0, str(root / "workers/python")); sys.path.insert(0, str(root / "scripts")); sys.path.insert(0, str(root / "tests/calibration"))
import numpy as np, calibration as cal, texture as tx
from test_calibration import _look_at_extrinsics
full = cal.load_approved_flame_asset(asset_path=args.head, signature=args.signature, allowed_signers=args.signers)
asset = full.with_components(10, 6)
w, h = 480, 854
intr = cal.CameraIntrinsics(1.2 * h, 1.2 * h, w / 2, h / 2, w, h)
centre = asset.v_template.mean(axis=0)
def cam(yaw, pitch=0.0, dist=0.55):
    ext = _look_at_extrinsics(yaw, pitch, dist)
    return cal.CameraExtrinsics(ext.rvec, ext.tvec - ext.rotation_matrix() @ centre)
atlas = tx.Atlas.for_faces(len(asset.faces), 1024)
f, b = atlas.texels(); used = f >= 0
pts = np.einsum("nk,nkd->nd", b[used], asset.v_template[asset.faces[f[used]]])
col = np.zeros(f.shape + (3,)); col[used] = 0.3 + 0.2 * np.sin(pts * [120.0, 90.0, 150.0])
truth = tx.Texture(atlas, col, np.ones(f.shape), np.full(f.shape, 2, np.uint8), np.ones((1, 3)))
shape, e0 = np.zeros(10), np.zeros(6)
t0 = time.perf_counter()
views = [tx.FusionView(tx.linear_to_srgb(tx.render(asset, shape, e0, truth, intr, cam(y))["rgb"] * g), intr, cam(y), e0)
         for y, g in zip(np.linspace(-40, 40, 9), (1.0, 1.1, 0.9, 1.0, 1.2, 0.95, 1.0, 1.05, 0.85))]  # exposure gains, GAINS below
render9 = time.perf_counter() - t0
t0 = time.perf_counter(); fused = tx.fuse_texture(asset, shape, views); fuse_s = time.perf_counter() - t0
GAINS = np.array((1.0, 1.1, 0.9, 1.0, 1.2, 0.95, 1.0, 1.05, 0.85))
gain = GAINS[int(np.argmax(np.all(np.isclose(fused.gains, 1.0), axis=1)))]
expected = gain / GAINS
out = {}
for yaw in (-50.0, 30.0):
    want = tx.render(asset, shape, e0, truth, intr, cam(yaw, 8.0))
    t0 = time.perf_counter(); got = tx.render(asset, shape, e0, fused, intr, cam(yaw, 8.0)); rs = time.perf_counter() - t0
    m = (want["alpha"] > 0) & (got["confidence"] >= 0.3)
    d = tx.linear_to_srgb(want["rgb"] * gain).astype(float)[m] - tx.linear_to_srgb(got["rgb"]).astype(float)[m]
    out[f"held_out_yaw_{yaw:g}"] = {"psnr_db": round(10 * math.log10(255**2 / np.mean(d**2)), 2), "scored_pixels": int(m.sum()), "render_seconds": round(rs, 2)}
t0 = time.perf_counter()
for yaw in np.linspace(-180, 180, 12, endpoint=False):
    tx.render(asset, shape, e0, fused, intr, cam(yaw, 0.0, 0.7))
orbit_s = time.perf_counter() - t0
used_n = int(used.sum())
print(json.dumps({"mesh": {"vertices": len(asset.v_template), "faces": len(asset.faces)}, "frame": [w, h], "atlas_size": atlas.size,
  "texels": used_n, "genuine_fraction": round(float((fused.source[used] == 2).mean()), 3),
  "render_9_training_views_seconds": round(render9, 2), "fuse_seconds": round(fuse_s, 2), "orbit_12_frames_seconds": round(orbit_s, 2),
  "gains_relative_error_max": round(float(np.max(np.abs(fused.gains[:, 0] / expected - 1.0))), 4),
  **out}, indent=2))
