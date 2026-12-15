"""Stage 10 tests: coordinate conversions, fail-closed FLAME Open asset boundary, and synthetic camera recovery."""

import hashlib
import json
import math
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "workers/python"))
sys.path.insert(0, str(ROOT / "scripts"))

import calibration as cal
import model_security as sec


def _make_synthetic_head_asset() -> cal.ParametricHeadAsset:
    """Right-handed parametric head mesh (meters, +Y up, +Z toward viewer) with landmarks on the front, like a face."""
    verts = []
    faces = []
    # Latitude/longitude rings on an ellipsoid: radius_x=0.085m, radius_y=0.11m, radius_z=0.095m
    lats = [-65, -40, -20, 0, 20, 40, 65]
    lons = [22.5 * i for i in range(16)]  # col 0 = +Z front, col 4 = +X, col 8 = back of head, col 12 = -X
    for lat in lats:
        phi = math.radians(lat)
        for lon in lons:
            theta = math.radians(lon)
            x = 0.085 * math.cos(phi) * math.sin(theta)
            y = 0.110 * math.sin(phi)
            z = 0.095 * math.cos(phi) * math.cos(theta)
            verts.append([x, y, z])
    verts.append([0.0, 0.115, 0.0])   # top pole
    verts.append([0.0, -0.115, 0.0])  # bottom pole
    v_template = np.asarray(verts, dtype=np.float64)
    n_verts = v_template.shape[0]
    n_lon = len(lons)

    for r in range(len(lats) - 1):
        for c in range(n_lon):
            cn = (c + 1) % n_lon
            a = r * n_lon + c
            b = r * n_lon + cn
            d = (r + 1) * n_lon + c
            e = (r + 1) * n_lon + cn
            # Outward CCW winding
            faces.append([a, b, e])
            faces.append([a, e, d])

    # Landmarks on rows 1..5 (lat -40..40) at lons -45, -22.5, 0, 22.5, 45: within the front, as face landmarks are
    front_cols = [14, 15, 0, 1, 2]
    lm_idx = [r * n_lon + c for r in (1, 2, 3, 4, 5) for c in front_cols]
    # Contour indices around the side (row 3 lons +-90, row 2 and row 4) and the poles
    contour_idx = [3 * n_lon + 4, 3 * n_lon + 12, n_verts - 2, n_verts - 1, 2 * n_lon + 4, 4 * n_lon + 12]

    rng = np.random.default_rng(10)
    k_shape, k_expr = 4, 3
    shapedirs = rng.normal(0.0, 0.004, size=(n_verts, 3, k_shape))
    # Ensure expressive deformation concentrates on lower-face landmarks (row 1)
    exprdirs = np.zeros((n_verts, 3, k_expr), dtype=np.float64)
    for m in range(k_expr):
        for c in front_cols:
            exprdirs[1 * n_lon + c, m % 3, m] = 0.006

    # IOD pair: row 4 (lat 20) at lon -45 and +45 -> positions 15 and 19 in lm_idx
    return cal.ParametricHeadAsset(
        name="synthetic-calibration-rig",
        v_template=v_template,
        shapedirs=shapedirs,
        exprdirs=exprdirs,
        faces=np.asarray(faces, dtype=np.int32),
        landmark_indices=np.asarray(lm_idx, dtype=np.int32),
        contour_indices=np.asarray(contour_idx, dtype=np.int32),
        iod_pair=(15, 19),
    )


def _look_at_extrinsics(yaw_deg: float, pitch_deg: float, dist_m: float, shift: tuple[float, float] = (0.0, 0.0)) -> cal.CameraExtrinsics:
    """World-to-camera extrinsics looking at origin (+Z_cam forward, +Y_cam down, det(R)=+1)."""
    # At yaw=0, pitch=0, camera sits at +Z_world looking toward -Z_world with +Y_cam = -Y_world
    r_base = np.diag([1.0, -1.0, -1.0])
    ry = cal.rodrigues_to_matrix(np.array([0.0, math.radians(-yaw_deg), 0.0]))
    rx = cal.rodrigues_to_matrix(np.array([math.radians(pitch_deg), 0.0, 0.0]))
    r_wc = r_base @ rx @ ry
    t_wc = np.array([shift[0], shift[1], dist_m], dtype=np.float64)
    return cal.CameraExtrinsics(cal.matrix_to_rodrigues(r_wc), t_wc)


class CoordinateAndSafetyTests(unittest.TestCase):
    def test_rodrigues_round_trip_and_mirror_rejection(self):
        for axis in ([1, 0, 0], [0, 1, 0], [0.4, -0.7, 0.5], [1, 0, 0]):
            for deg in (0.0, 1e-5, 25.0, 110.0, 179.9):
                v = np.asarray(axis, dtype=np.float64)
                v = v / np.linalg.norm(v) * math.radians(deg)
                r = cal.rodrigues_to_matrix(v)
                cal.validate_rotation_matrix(r)
                r_rt = cal.rodrigues_to_matrix(cal.matrix_to_rodrigues(r))
                self.assertTrue(np.allclose(r, r_rt, atol=1e-6))

        mirrored = np.diag([-1.0, 1.0, 1.0])
        with self.assertRaises(cal.CalibrationError):
            cal.validate_rotation_matrix(mirrored)
        with self.assertRaises(cal.CalibrationError):
            cal.project_to_so3(mirrored)
        with self.assertRaises(cal.CalibrationError):
            cal.rodrigues_to_matrix(np.array([0.0, float("nan"), 0.0]))

    def test_flame_open_fails_closed_while_quarantined_and_blocks_pickle(self):
        with self.assertRaises(cal.AssetBlockedError):
            cal.load_approved_flame_asset()

        keygen = shutil.which("ssh-keygen")
        if not keygen:
            self.skipTest("ssh-keygen unavailable")

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as raw:
            tmp = Path(raw)
            key = tmp / "key"
            subprocess.run([keygen, "-t", "ed25519", "-N", "", "-q", "-f", str(key)], check=True)
            pub = (tmp / "key.pub").read_text(encoding="utf-8").strip()
            signers = tmp / "allowed_signers"
            signers.write_text(f"{sec.SIGNER} {pub}", encoding="utf-8")

            asset = _make_synthetic_head_asset()
            tensors = {
                "v_template": ("F64", asset.v_template.astype("<f8")),
                "shapedirs": ("F64", asset.shapedirs.astype("<f8")),
                "exprdirs": ("F64", asset.exprdirs.astype("<f8")),
                "faces": ("I32", asset.faces.astype("<i4")),
                "landmark_indices": ("I32", asset.landmark_indices.astype("<i4")),
                "contour_indices": ("I32", asset.contour_indices.astype("<i4")),
                "iod_pair": ("I32", np.asarray(asset.iod_pair, dtype="<i4")),
            }
            header, payload, cursor = {}, bytearray(), 0
            for name, (dtype_tag, arr) in tensors.items():
                raw_bytes = arr.tobytes()
                header[name] = {"dtype": dtype_tag, "shape": list(arr.shape), "data_offsets": [cursor, cursor + len(raw_bytes)]}
                payload.extend(raw_bytes)
                cursor += len(raw_bytes)
            header_bytes = json.dumps(header).encode("utf-8")
            st_bytes = len(header_bytes).to_bytes(8, "little") + header_bytes + bytes(payload)
            st_path = tmp / "flame.safetensors"
            st_path.write_bytes(st_bytes)

            pkl_path = tmp / "flame2023_Open.pkl"
            pkl_path.write_bytes(b"pickle")
            registry = {
                "registry_version": "test",
                "artifacts": [
                    {
                        "id": "chehra-head",
                        "name": "Test FLAME",
                        "kind": "model",
                        "status": "approved",
                        "reason": "test",
                        "supplier": "test",
                        "source_url": "https://example.invalid/flame.safetensors",
                        "revision": "1",
                        "filename": "flame.safetensors",
                        "sha256": hashlib.sha256(st_bytes).hexdigest(),
                        "size": len(st_bytes),
                        "license": {"spdx": "CC-BY-4.0", "evidence": ["https://example.invalid/lic"]},
                        "format": "safetensors",
                        "backend": "stage10",
                        "fallback": "none",
                        "attribution": "test",
                    }
                ],
            }
            manifest = tmp / "models.json"
            manifest.write_bytes(json.dumps(registry).encode("utf-8"))
            subprocess.run(
                [keygen, "-Y", "sign", "-n", sec.NAMESPACE, "-f", str(key), str(manifest)],
                check=True,
                capture_output=True,
            )
            sig = tmp / "models.json.sig"
            with self.assertRaisesRegex(cal.AssetBlockedError, "pickle"):
                cal.load_approved_flame_asset(
                    asset_path=pkl_path,
                    signature=sig,
                    allowed_signers=signers,
                    registry_path=manifest,
                )
            loaded = cal.load_approved_flame_asset(
                asset_path=st_path,
                signature=sig,
                allowed_signers=signers,
                registry_path=manifest,
            )
            self.assertEqual(loaded.v_template.shape, asset.v_template.shape)


class SyntheticBundleAdjustmentTests(unittest.TestCase):
    def test_multiview_camera_recovery_outliers_and_held_out_reprojection(self):
        asset = _make_synthetic_head_asset()
        intr_gt = cal.CameraIntrinsics(fx=920.0, fy=920.0, cx=320.0, cy=240.0, width=640, height=480)
        shape_gt = np.array([0.8, -0.5, 0.35, -0.4], dtype=np.float64)

        train_specs = [
            (-55.0, -5.0, 0.58, (0.01, -0.01), [0.2, 0.0, -0.1]),
            (-25.0, 5.0, 0.55, (-0.01, 0.0), [0.0, 0.4, 0.1]),
            (0.0, 0.0, 0.52, (0.0, 0.01), [-0.2, 0.1, 0.3]),
            (25.0, -6.0, 0.56, (0.01, 0.01), [0.4, -0.2, 0.0]),
            (55.0, 4.0, 0.60, (-0.01, -0.01), [0.1, 0.2, -0.3]),
        ]

        exts_gt = [_look_at_extrinsics(y, p, d, s) for y, p, d, s, _ in train_specs]
        exps_gt = [np.asarray(e, dtype=np.float64) for *_, e in train_specs]

        observations = []
        rng = np.random.default_rng(42)
        for idx, (ext, exp) in enumerate(zip(exts_gt, exps_gt, strict=True)):
            verts = cal.deform_vertices(asset, shape_gt, exp)
            lm_uv, z, valid = cal.project_points(verts[asset.landmark_indices], intr_gt, ext)
            self.assertTrue(np.all(valid))
            self.assertTrue(np.all(z > 0.2))
            noisy_lm = lm_uv + rng.normal(0.0, 0.25, size=lm_uv.shape)
            if idx == 1:
                # Inject 2 gross outliers (>35 px) on visible central landmarks to verify Huber + outer outlier rejection
                noisy_lm[7] += np.array([38.0, -25.0])
                noisy_lm[12] += np.array([-30.0, 32.0])
            sil_uv, _, sil_valid = cal.project_points(verts[asset.contour_indices], intr_gt, ext)
            self.assertTrue(np.all(sil_valid))
            observations.append(
                cal.ViewObservation(
                    landmarks_px=noisy_lm,
                    landmark_weights=np.ones(lm_uv.shape[0], dtype=np.float64),
                    silhouette_px=sil_uv,
                )
            )

        # Perturbed initial guesses
        intr_init = cal.CameraIntrinsics(fx=845.0, fy=845.0, cx=320.0, cy=240.0, width=640, height=480)
        exts_init = [
            cal.CameraExtrinsics(
                ext.rvec + np.array([0.04, -0.03, 0.02]),
                ext.tvec + np.array([0.02, -0.015, 0.04]),
            )
            for ext in exts_gt
        ]

        result = cal.fit_multiview(asset, observations, intr_init, exts_init, optimize_intrinsics=True)

        # Verify focal length, extrinsics, shared shape, outliers, NME, and no NaNs/mirroring
        focal_rel_err = abs(result.intrinsics.fx - intr_gt.fx) / intr_gt.fx
        self.assertLess(focal_rel_err, 0.025, f"Focal recovery error too high: {result.intrinsics.fx}")
        shape_rmse = float(np.sqrt(np.mean((result.shape - shape_gt) ** 2)))
        self.assertLess(shape_rmse, 0.05, f"Shape RMSE too high: {shape_rmse}")
        self.assertGreaterEqual(result.rejected_outliers, 2)
        self.assertLess(result.nme_iod, 0.01)

        for ext_est, ext_gt in zip(result.extrinsics, exts_gt, strict=True):
            r_est = cal.validate_rotation_matrix(ext_est.rotation_matrix())
            r_gt = ext_gt.rotation_matrix()
            rot_err_deg = math.degrees(float(np.linalg.norm(cal.matrix_to_rodrigues(r_est @ r_gt.T))))
            trans_err_m = float(np.linalg.norm(ext_est.tvec - ext_gt.tvec))
            self.assertLess(rot_err_deg, 1.5, f"Rotation error {rot_err_deg:.2f} deg")
            self.assertLess(trans_err_m, 0.015, f"Translation error {trans_err_m:.4f} m")

        # Confidence atlas: observed front vertices > 0.5, unobserved back-of-head (lon=180 -> col 4) == 0.0
        self.assertTrue(np.isfinite(result.confidence_atlas).all())
        front_vertex = 3 * 16 + 0  # lat=0, lon=0
        back_vertex = 3 * 16 + 8   # lat=0, lon=180
        self.assertGreater(result.confidence_atlas[front_vertex], 0.5)
        self.assertEqual(result.confidence_atlas[back_vertex], 0.0)
        self.assertEqual(result.observed_vertex_counts[back_vertex], 0)

        # Held-out novel view reprojection using recovered shared shape & recovered camera intrinsics
        held_ext_gt = _look_at_extrinsics(40.0, 12.0, 0.57, (-0.01, 0.01))
        held_exp_gt = np.array([0.3, 0.25, -0.15], dtype=np.float64)
        held_verts = cal.deform_vertices(asset, shape_gt, held_exp_gt)
        held_lm, _, _ = cal.project_points(held_verts[asset.landmark_indices], intr_gt, held_ext_gt)
        held_obs = cal.ViewObservation(
            landmarks_px=held_lm,
            landmark_weights=np.ones(held_lm.shape[0], dtype=np.float64),
        )
        held_ext_init = cal.CameraExtrinsics(
            held_ext_gt.rvec + np.array([-0.05, 0.04, 0.02]),
            held_ext_gt.tvec + np.array([-0.02, 0.02, 0.05]),
        )
        # Fit held-out view pose/expression with fixed recovered intrinsics and fixed recovered shape
        held_fit = cal.fit_multiview(
            asset,
            [held_obs],
            result.intrinsics,
            [held_ext_init],
            init_shape=result.shape,
            optimize_intrinsics=False,
            freeze_shape=True,
        )
        self.assertLess(held_fit.nme_iod, 0.015)
        self.assertLess(held_fit.mean_px_error, 1.5)


if __name__ == "__main__":
    unittest.main()
