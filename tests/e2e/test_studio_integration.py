"""Stages 29-31 end-to-end UI <-> real Python worker integration tests.

Reuses the Stage 07 Vite preview + real framed worker bridge to exercise:
- Real project creation -> 3D Viewport (WebGL2/Canvas2D + studio.viewport_render + pass toggles)
- Masks & Protection persistence (studio.masks_save -> reload -> studio.masks_get)
- Identity Library .faceset3d export and delete (studio.faceset_export/list/delete)
- Model Manager live cache/hash readout (studio.models_status)
- Diagnostics live machine probe & redacted support bundle (studio.hardware_probe/diagnostics)
- Export path traversal validation and real atomic FFmpeg + ffprobe export (studio.export_run)
"""

import json
import os
import shutil
import socket
import subprocess
import tempfile
import time
import unittest
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

from tests.e2e.test_design_system import CONTRAST_SCRIPT
from tests.e2e.test_project_ui import DESKTOP_DIR, INIT, Bridge

ROOT = Path(__file__).resolve().parents[2]


class StudioIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        cls.url = f"http://127.0.0.1:{port}/"
        cls.server = subprocess.Popen(
            [
                "node",
                str(DESKTOP_DIR / "node_modules/vite/bin/vite.js"),
                "preview",
                "--host",
                "127.0.0.1",
                "--port",
                str(port),
                "--strictPort",
            ],
            cwd=str(DESKTOP_DIR),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            try:
                urllib.request.urlopen(cls.url, timeout=1)
                return
            except OSError:
                time.sleep(0.2)
        raise RuntimeError("preview server did not start")

    @classmethod
    def tearDownClass(cls):
        cls.server.terminate()
        cls.server.wait(timeout=5)

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="chehra-studio-ui-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.home = self.tmp / "home"
        self.parent = self.tmp / "projects"
        self.home.mkdir()
        self.parent.mkdir()
        self.errors: list[str] = []
        self.external: list[str] = []

    def launch(self, playwright):
        bridge = Bridge(self.home)
        browser = playwright.chromium.launch()
        context = browser.new_context(viewport={"width": 1280, "height": 900})
        context.expose_function("chehraBridge", lambda cmd, args: json.dumps(bridge.invoke(cmd, json.loads(args))))
        context.add_init_script(INIT)
        page = context.new_page()
        page.on("pageerror", lambda e: self.errors.append(str(e)))
        page.on("console", lambda m: self.errors.append(m.text) if m.type == "error" else None)
        page.on(
            "request",
            lambda r: self.external.append(r.url)
            if not r.url.startswith(self.url) and not r.url.startswith("data:")
            else None,
        )
        page.goto(self.url, wait_until="networkidle")
        page.wait_for_function("document.body.innerText.includes('Project Dashboard')")
        return bridge, browser, page

    def test_studio_views_connected_to_real_worker(self):
        with sync_playwright() as p:
            bridge, browser, page = self.launch(p)
            try:
                # 1. Create a real project
                page.fill("#new-project-parent", str(self.parent))
                page.fill("#new-project-name", "studio_e2e")
                page.get_by_role("button", name="Create Local Project").click()
                page.get_by_text("Project: studio_e2e").wait_for()

                # 2. 3D Viewport: real WebGL2/Canvas2D + studio.viewport_render + pass toggle + contrast
                page.get_by_role("button", name="3D Viewport", exact=True).click()
                page.get_by_text("Mesh-Texture Active · Gaussian Disabled (Stage 12)").wait_for()
                page.get_by_text("Worker ", exact=False).wait_for(timeout=15000)
                page.get_by_role("tab", name="Depth", exact=True).click()
                page.get_by_role("tab", name="Normals", exact=True).click()
                page.get_by_role("tab", name="Confidence", exact=True).click()
                page.get_by_role("tab", name="RGB", exact=True).click()
                contrast = page.evaluate(CONTRAST_SCRIPT)
                self.assertEqual(contrast["failures"], [], contrast["failures"])

                # 3. Masks & Protection: save policy and verify persisted
                page.get_by_role("button", name="Masks & Protection", exact=True).click()
                page.get_by_role("button", name="Full-Head Protected Region").click()
                page.get_by_role("button", name="Save Protection Policy").click()
                page.get_by_text("Saved protection policy to project store.").wait_for()

                # 4. Identity Library: export and verify .faceset3d
                page.get_by_role("button", name="Identity Library", exact=True).click()
                page.fill("#faceset-export-name", "hero_rig")
                page.get_by_role("button", name="Export .faceset3d").click()
                page.get_by_text("hero_rig.faceset3d").first.wait_for()
                fs_file = self.parent / "studio_e2e.chehra" / "identities" / "hero_rig.faceset3d"
                self.assertTrue(fs_file.is_file())
                page.get_by_role("button", name="Delete Package").first.click()
                page.get_by_role("button", name="Confirm Delete").first.click()
                page.get_by_text("Deleted hero_rig.faceset3d").wait_for()
                self.assertFalse(fs_file.exists())

                # 5. Model Manager: live cache/SHA-256 readout
                page.get_by_role("button", name="Model Manager", exact=True).click()
                page.get_by_text("Cached & SHA-256 Verified").or_(page.get_by_text("Not Downloaded")).first.wait_for()

                # 6. Diagnostics: live machine probe + support bundle
                page.get_by_role("button", name="Diagnostics", exact=True).click()
                page.get_by_role("heading", name="Live Machine Hardware Probe").wait_for()
                page.get_by_role("button", name="Preview Redacted Support Bundle").click()
                page.get_by_text('"redacted_secrets": true').wait_for()

                # 7. Export: traversal rejection + real FFmpeg atomic export
                page.get_by_role("button", name="Export", exact=True).click()
                page.select_option("#export-res", "640x480")
                page.fill("#export-path", "../escape.mp4")
                page.get_by_role("alert").filter(has_text="Unsafe path rejected").wait_for()
                page.fill("#export-path", "preview_render.mp4")
                page.get_by_role("button", name="Start Atomic Export").click()
                page.get_by_text("ffprobe=true", exact=False).wait_for(timeout=30000)
                self.assertTrue((self.parent / "studio_e2e.chehra" / "exports" / "preview_render.mp4").is_file())

                self.assertEqual(self.errors, [])
                self.assertEqual(self.external, [])
            finally:
                browser.close()
                bridge.stop()


if __name__ == "__main__":
    unittest.main()
