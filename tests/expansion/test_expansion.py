"""Stages 15-17 tests: API provider adapters, geometry-guided expansion, cache keys, and synthetic validation."""

from __future__ import annotations

import base64
import dataclasses
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "workers/python"))
sys.path.insert(0, str(ROOT / "tests/calibration"))
sys.path.insert(0, str(ROOT / "tests/texture"))

import calibration as cal
import expansion as ex
import texture as tx
from test_calibration import _look_at_extrinsics, _make_synthetic_head_asset
from test_texture import E0, INTR, SHAPE, photograph, truth_texture


def _png_bytes(rgb: np.ndarray) -> bytes:
    buf = io.BytesIO()
    Image.fromarray(rgb, mode="RGB").save(buf, format="PNG")
    return buf.getvalue()


def _webp_bytes(rgb: np.ndarray) -> bytes:
    buf = io.BytesIO()
    Image.fromarray(rgb, mode="RGB").save(buf, format="WEBP")
    return buf.getvalue()


class ProviderAdapterTests(unittest.TestCase):
    def test_offline_mode_makes_zero_network_calls(self):
        called = False

        def poison_transport(*args):
            nonlocal called
            called = True
            raise AssertionError("network transport called while offline")

        kr = ex.MemoryKeyring()
        kr.set_key("openai", "sk-test-secret-1234567890abcdef")
        broker = ex.ProviderBroker(keyring=kr, offline_mode=True, transport=poison_transport)
        consent = ex.UploadConsent(True, "subj-1", "cloud_faceset_expansion", ("cloud_faceset_expansion",), 1.0)
        with self.assertRaises(ex.NetworkDisabledError):
            broker.generate("openai", consent, prompt="p", guide_png=b"g", ref_pngs=[b"r"])
        self.assertFalse(called)
        self.assertEqual(broker.api_calls, 0)

    def test_openai_multipart_flux_async_polling_webp_and_secret_redaction(self):
        secret = "sk-live-supersecret-9999999999"
        kr = ex.MemoryKeyring()
        kr.set_key("openai", secret)
        kr.set_key("flux", "bfl_secret_key_123456789012")
        sample_png = _png_bytes(np.full((32, 32, 3), 140, dtype=np.uint8))
        sample_webp = _webp_bytes(np.full((32, 32, 3), 120, dtype=np.uint8))

        attempts = 0
        seen_headers: dict[str, str] = {}
        seen_body = b""

        def openai_transport(method, url, headers, body, timeout_s):
            nonlocal attempts, seen_headers, seen_body
            attempts += 1
            seen_headers = headers
            seen_body = body or b""
            if attempts == 1:
                return 429, b'{"error": "rate limit"}'
            return 200, json.dumps({"data": [{"b64_json": base64.b64encode(sample_png).decode("ascii")}]}).encode()

        broker = ex.ProviderBroker(keyring=kr, offline_mode=False, transport=openai_transport)
        bad_consent = ex.UploadConsent(False, "subj-1", "cloud_faceset_expansion", ("cloud_faceset_expansion",), 1.0)
        with self.assertRaises(ex.ConsentRequiredError):
            broker.generate("openai", bad_consent, prompt="p", guide_png=b"g", ref_pngs=[b"r"])

        ok_consent = ex.UploadConsent(True, "subj-1", "cloud_faceset_expansion", ("cloud_faceset_expansion",), 0.05)
        img, cost = broker.generate("openai", ok_consent, prompt="p", guide_png=b"g", ref_pngs=[b"r1", b"r2", b"r3", b"r4"])
        self.assertEqual(attempts, 2)
        self.assertEqual(img, sample_png)
        self.assertAlmostEqual(cost, 0.04)
        self.assertTrue(seen_headers["Content-Type"].startswith("multipart/form-data; boundary="))
        self.assertEqual(seen_body.count(b'name="image[]"'), 4)  # 1 guide + 3 refs = 4 <= max_ref_images

        with self.assertRaises(ex.BudgetExceededError):
            broker.generate("openai", ok_consent, prompt="p", guide_png=b"g", ref_pngs=[b"r"])

        # FLUX async polling_url + raw WebP download
        flux_calls = []

        def flux_transport(method, url, headers, body, timeout_s):
            flux_calls.append((method, url))
            if method == "POST":
                return 200, json.dumps({"id": "job-1", "polling_url": "https://api.bfl.ai/v1/get_result?id=job-1"}).encode()
            if "get_result" in url and len(flux_calls) == 2:
                return 200, json.dumps({"status": "Pending"}).encode()
            if "get_result" in url:
                return 200, json.dumps({"status": "Ready", "result": {"sample": "https://cdn.bfl.ai/sample.webp"}}).encode()
            return 200, sample_webp

        flux_broker = ex.ProviderBroker(keyring=kr, offline_mode=False, transport=flux_transport)
        f_img, _ = flux_broker.generate("flux", ex.UploadConsent(True, "subj-1", "cloud_faceset_expansion", ("cloud_faceset_expansion",), 1.0),
                                        prompt="p", guide_png=b"g", ref_pngs=[b"r"])
        self.assertEqual(f_img, sample_webp)
        self.assertEqual(ex.validate_image_bytes(f_img), (32, 32))

        # Invalid/corrupt image rejected
        with self.assertRaises(ex.ProviderError):
            ex.validate_image_bytes(b"not-an-image")

        # Secret redaction
        def auth_fail_transport(method, url, headers, body, timeout_s):
            return 401, f"invalid key {secret} Bearer tok-abcdefghijklm".encode()

        bad_broker = ex.ProviderBroker(keyring=kr, offline_mode=False, transport=auth_fail_transport)
        with self.assertRaises(ex.ProviderError) as ctx:
            bad_broker.generate("openai", ok_consent, prompt="p", guide_png=b"g", ref_pngs=[b"r"])
        self.assertNotIn(secret, str(ctx.exception))
        self.assertIn("[REDACTED]", str(ctx.exception))

    def test_windows_keyring_roundtrip_and_provider_validation(self):
        if sys.platform != "win32":
            self.skipTest("Windows-only credential store")
        kr = ex.WindowsCredentialKeyring(prefix="ChehraTest/API")
        try:
            kr.set_key("openai", "sk-win-test-1234567890")
            self.assertEqual(kr.get_key("openai"), "sk-win-test-1234567890")
            kr.delete_key("openai")
            self.assertIsNone(kr.get_key("openai"))
            with self.assertRaises(ex.ExpansionError):
                kr.set_key("../evil", "secret")  # type: ignore[arg-type]
        finally:
            kr.delete_key("openai")


class FacesetExpansionAndValidationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.asset = _make_synthetic_head_asset()
        cls.truth = truth_texture(cls.asset, size=256)

    def test_pose_grid_counts_and_all_11_cache_key_fields(self):
        self.assertEqual(len(ex.pose_grid(5)), 5)
        self.assertEqual(len(ex.pose_grid(39)), 39)
        self.assertEqual(len(ex.pose_grid(95)), 95)
        self.assertEqual(len(ex.pose_grid(180)), 180)
        counts = ex.occupied_pose_bins([(0.0, 0.0), (1.0, 0.0), (-45.0, 0.0)], ex.pose_grid(39))
        self.assertEqual(sum(1 for c in counts.values() if c > 0), 2)

        base_kw = dict(
            original_hashes=["a" * 64],
            provider="gemini",
            model_id="gemini-2.5-flash-image",
            model_version="v1beta",
            prompt="p",
            guide_sha256="b" * 64,
            target_yaw_deg=15,
            target_pitch_deg=0,
            seed=42,
            resolution=(640, 480),
            consent_scope="cloud_faceset_expansion",
        )
        base_key = ex.expansion_cache_key(**base_kw)
        mutations = [
            {"original_hashes": ["c" * 64]},
            {"provider": "openai"},
            {"model_id": "gpt-image-1"},
            {"model_version": "v2"},
            {"prompt": "other"},
            {"guide_sha256": "d" * 64},
            {"target_yaw_deg": 30},
            {"target_pitch_deg": 30},
            {"seed": 99},
            {"resolution": (512, 512)},
            {"consent_scope": "other_scope"},
        ]
        for mod in mutations:
            self.assertNotEqual(ex.expansion_cache_key(**{**base_kw, **mod}), base_key)

    def test_non_origin_centered_geometry_guide_and_cache_security(self):
        # Shift template off-origin by (+0.5, -0.3, +1.0) and verify guide still renders foreground at center.
        shifted = dataclasses.replace(self.asset, v_template=self.asset.v_template + np.array([0.5, -0.3, 1.0]))
        guide = ex.render_geometry_guide(shifted, SHAPE, 0.0, 0.0, INTR)
        arr = np.asarray(Image.open(io.BytesIO(guide)).convert("RGB"))
        self.assertGreater((arr.sum(axis=-1) > 0).sum(), 5_000)

        with tempfile.TemporaryDirectory() as tmp:
            cache = ex.ExpansionCache(Path(tmp))
            with self.assertRaises(ex.ExpansionError):
                cache.get("../escape")
            key = "e" * 64
            png = _png_bytes(np.full((16, 16, 3), 100, dtype=np.uint8))
            import hashlib
            cand = ex.ExpansionCandidate(
                cache_key=key, target_yaw_deg=0, target_pitch_deg=0,
                actual_yaw_deg=0.0, actual_pitch_deg=0.0, provider="gemini", model_id="m",
                guide_sha256="f" * 64, image_sha256=hashlib.sha256(png).hexdigest(),
                image_path="", cost_usd=0.04,
            )
            cache.put(cand, png)
            # Corrupt JSON image_path -> get() ignores untrusted path and binds to verified local PNG
            meta_file = Path(tmp) / f"{key}.json"
            meta = json.loads(meta_file.read_text(encoding="utf-8"))
            meta["image_path"] = "C:\\evil\\outside.png"
            meta_file.write_text(json.dumps(meta), encoding="utf-8")
            loaded = cache.get(key)
            self.assertEqual(Path(loaded.image_path).resolve(), (Path(tmp) / f"{key}.png").resolve())

            # Tampered PNG fails hash check
            (Path(tmp) / f"{key}.png").write_bytes(png + b"tamper")
            with self.assertRaises(ex.ExpansionError):
                cache.get(key)

    def test_expansion_validation_rejects_drift_nan_duplicates_and_detects_ablation_regression(self):
        genuine_yaws = (-90.0, -45.0, 0.0, 45.0, 90.0)
        genuine_views = [photograph(self.asset, self.truth, y) for y in genuine_yaws]
        ref_pngs = [_png_bytes(v.image_rgb) for v in genuine_views]

        def mock_gemini(method, url, headers, body, timeout_s):
            req = json.loads(body.decode("utf-8"))
            text = req["contents"][0]["parts"][0]["text"]
            yaw = float(text.split("target yaw ")[1].split(" deg")[0])
            pitch = float(text.split("pitch ")[1].split(" deg")[0])
            img = _png_bytes(photograph(self.asset, self.truth, yaw, pitch=pitch, genuine=False).image_rgb)
            return 200, json.dumps({"candidates": [{"content": {"parts": [{"inlineData": {"mimeType": "image/png", "data": base64.b64encode(img).decode("ascii")}}]}}]}).encode()

        kr = ex.MemoryKeyring()
        kr.set_key("gemini", "AIzaSyTestKey123456789012345678")
        broker = ex.ProviderBroker(keyring=kr, offline_mode=False, transport=mock_gemini)
        consent = ex.UploadConsent(True, "subj-1", "cloud_faceset_expansion", ("cloud_faceset_expansion",), 5.0)

        with tempfile.TemporaryDirectory() as tmp:
            cache = ex.ExpansionCache(Path(tmp))
            cands = ex.expand_missing_bins(
                asset=self.asset, shape=SHAPE, observed_poses=[(y, 0.0) for y in genuine_yaws],
                original_hashes=["a" * 64], ref_pngs=ref_pngs, preset=39, provider="gemini",
                broker=broker, cache=cache, consent=consent, intr=INTR, max_bins=3,
            )
            self.assertEqual(broker.api_calls, 3)

            # Repeat incurs ZERO API calls
            ex.expand_missing_bins(
                asset=self.asset, shape=SHAPE, observed_poses=[(y, 0.0) for y in genuine_yaws],
                original_hashes=["a" * 64], ref_pngs=ref_pngs, preset=39, provider="gemini",
                broker=broker, cache=cache, consent=consent, intr=INTR, max_bins=3,
            )
            self.assertEqual(broker.api_calls, 3)

            gen_rgbs = [v.image_rgb for v in genuine_views]
            rgb0 = np.asarray(Image.open(cands[0].image_path).convert("RGB"))

            # NaN pose, high reprojection, appearance drift, and duplicate rejection
            nan_cand = ex.validate_candidate(dataclasses.replace(cands[0], actual_yaw_deg=float("nan")), rgb0, gen_rgbs)
            self.assertEqual(nan_cand.status, "rejected")
            reproj_cand = ex.validate_candidate(cands[0], rgb0, gen_rgbs, reprojection_error=0.5)
            self.assertEqual(reproj_cand.status, "rejected")
            drift_img = np.full_like(rgb0, 250)
            drift_cand = ex.validate_candidate(cands[0], drift_img, gen_rgbs)
            self.assertEqual(drift_cand.status, "rejected")
            dup_cand = ex.validate_candidate(cands[0], gen_rgbs[0], gen_rgbs)
            self.assertEqual(dup_cand.status, "rejected")
            self.assertTrue(dup_cand.duplicate)

            # Persist validation for cands[0] (drifted) -> set_status("approved") must be refused!
            ex.validate_candidate(dataclasses.replace(cands[0], actual_yaw_deg=float(cands[0].target_yaw_deg) + 45.0), rgb0, gen_rgbs, cache=cache)
            with self.assertRaises(ex.ExpansionError):
                cache.set_status(cands[0].cache_key, "approved")

            # Valid candidate cands[1] persists confidence and approves cleanly
            rgb1 = np.asarray(Image.open(cands[1].image_path).convert("RGB"))
            scored1 = ex.validate_candidate(cands[1], rgb1, gen_rgbs, cache=cache)
            approved1 = cache.set_status(scored1.cache_key, "approved")
            self.assertGreater(approved1.confidence, 0.5)

            rgb2 = np.asarray(Image.open(cands[2].image_path).convert("RGB"))
            ex.validate_candidate(cands[2], rgb2, gen_rgbs, cache=cache)
            rejected2 = cache.set_status(cands[2].cache_key, "rejected", "Manual rejection")

            syn_pairs = [
                (cache.get(cands[0].cache_key), tx.FusionView(rgb0, INTR, _look_at_extrinsics(float(cands[0].target_yaw_deg), float(cands[0].target_pitch_deg), 0.55), E0, genuine=False)),
                (approved1, tx.FusionView(rgb1, INTR, _look_at_extrinsics(float(cands[1].target_yaw_deg), float(cands[1].target_pitch_deg), 0.55), E0, genuine=False)),
                (rejected2, tx.FusionView(rgb2, INTR, _look_at_extrinsics(float(cands[2].target_yaw_deg), float(cands[2].target_pitch_deg), 0.55), E0, genuine=False)),
            ]
            selected, weights = ex.select_training_views(genuine_views, syn_pairs)
            self.assertEqual(len(selected), 6)
            self.assertGreater(weights[-1], 0.1)
            self.assertLess(weights[-1], weights[0])

            # Held-out ablation with non-regressing view
            held_out = [photograph(self.asset, self.truth, -60.0), photograph(self.asset, self.truth, 60.0)]
            ablation = ex.validate_synthetic_ablation(self.asset, SHAPE, genuine_views, held_out, syn_pairs, atlas_size=256)
            self.assertFalse(ablation["regressed"])

            # Corrupt synthetic image with mismatched chromatic stripes at unseen side angle -> ablation flags regression
            partial_gen = [photograph(self.asset, self.truth, -45.0), photograph(self.asset, self.truth, -30.0)]
            side_gt = photograph(self.asset, self.truth, 75.0)
            bad_syn_img = np.zeros_like(side_gt.image_rgb)
            bad_syn_img[:240, :, 1] = 255
            bad_syn_img[240:, :, 2] = 255
            bad_syn = (approved1, tx.FusionView(bad_syn_img, INTR, _look_at_extrinsics(75.0, 0.0, 0.55), E0, genuine=False))
            ablation_reg = ex.validate_synthetic_ablation(self.asset, SHAPE, partial_gen, [side_gt], [bad_syn], atlas_size=256)
            self.assertTrue(ablation_reg["regressed"])
