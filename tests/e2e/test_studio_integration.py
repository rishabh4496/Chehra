"""Stages 29-39 end-to-end UI <-> real Python worker integration tests.

Reuses the Stage 07 Vite preview + real framed worker bridge to exercise:
- Real project creation & MP4 driving video import
- 3D Viewport (WebGL2/Canvas2D + studio.viewport_render + pass toggles + WCAG contrast)
- Faceset Studio: Reconstruction + Optional 5-Angle Expansion controls
- Timeline: Driving video performance transfer, scene compositing, frame scrubber & playback controls
- Masks & Protection persistence (studio.masks_save -> studio.masks_get)
- Identity Library: .faceset3d export, activate, and confirmed delete
- Model Manager: live cache/hash readout & signed install inputs
- Jobs & Queue: live worker job telemetry
- Diagnostics: live machine probe, redacted support bundle & operational log viewer
- Export: path traversal validation & processed timeline atomic FFmpeg + ffprobe export with audio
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
        self.media = self.tmp / "media"
        self.home.mkdir()
        self.parent.mkdir()
        self.media.mkdir()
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
        clip = self.media / "driving.mp4"
        subprocess.run(
            ["ffmpeg", "-y", "-f", "lavfi", "-i", "color=c=gray:s=128x128:d=0.25", "-f", "lavfi", "-i", "sine=f=440:d=0.25", "-c:v", "libx264", "-c:a", "aac", str(clip)],
            capture_output=True,
            check=True,
        )
        with sync_playwright() as p:
            bridge, browser, page = self.launch(p)
            try:
                # 1. Make a Video (landing page), step 1: create a real project
                self.assertEqual(page.locator("h1.stage-title").inner_text(), "Make a Video")
                self.assertEqual(page.locator('.guide-stepper [aria-current="step"]').inner_text().split()[-1], "Project")
                page.fill("#new-project-parent", str(self.parent))
                page.fill("#new-project-name", "studio_e2e")
                page.get_by_role("button", name="Create Local Project").click()
                page.get_by_text("Project: studio_e2e").wait_for()

                # 2. Step 2: build a face in Faceset Studio, then return to the guide
                page.get_by_role("button", name="Open Faceset Studio").click()
                page.get_by_role("button", name="Reconstruct & Activate 3D Identity").click()
                page.get_by_text("Activated reconstructed_rig.faceset3d").wait_for(timeout=15000)
                page.get_by_role("button", name="Continue in Make a Video").click()
                page.get_by_text("Active face: reconstructed_rig.faceset3d").wait_for()

                # Step 3: add the driving video; step 4 unlocks
                page.fill("#studio-video-path", str(clip))
                page.get_by_role("button", name="Add Video").click()
                page.get_by_text("Video: driving.mp4").wait_for()
                self.assertEqual(page.locator('.guide-stepper [aria-current="step"]').inner_text().split()[-1], "Preview")

                # 3. 3D Viewport: real WebGL2/Canvas2D + studio.viewport_render + pass toggles + contrast
                page.get_by_role("button", name="3D Viewport", exact=True).click()
                page.get_by_text("Mesh-Texture Active · Gaussian Disabled (Stage 12)").wait_for()
                page.get_by_text("Worker ", exact=False).wait_for(timeout=15000)
                for tab_name in ("Depth", "Normals", "Confidence", "RGB"):
                    page.get_by_role("tab", name=tab_name, exact=True).click()
                contrast = page.evaluate(CONTRAST_SCRIPT)
                self.assertEqual(contrast["failures"], [], contrast["failures"])

                # 4. Masks & Protection: save policy
                page.get_by_role("button", name="Masks & Protection", exact=True).click()
                page.get_by_role("button", name="Full-Head Protected Region").click()
                page.get_by_role("button", name="Save Protection Policy").click()
                page.get_by_text("Saved protection policy to project store.").wait_for()

                # 5. Make a Video, step 4: generate the preview & inspect composited frame + scrubber
                page.get_by_role("button", name="Make a Video", exact=True).click()
                page.get_by_role("checkbox", name="I confirm authorization to drive", exact=False).check()
                page.get_by_role("button", name="Generate Preview").click()
                page.get_by_alt_text("Composited frame 0").wait_for(timeout=30000)
                page.get_by_role("button", name="+1 Frame").click()
                page.get_by_alt_text("Composited frame 1").wait_for()
                page.locator('.guide-stepper [aria-current="step"]', has_text="Render").wait_for()

                # 6. Step 5: traversal rejection + render of the previewed video with audio + ffprobe
                page.select_option("#export-res", "640x480")
                page.fill("#export-path", "../escape.mp4")
                page.get_by_role("alert").filter(has_text="Unsafe path rejected").wait_for()
                page.fill("#export-path", "timeline_render.mp4")
                self.assertEqual(page.locator("#export-source").input_value(), "full")
                page.select_option("#export-source", "timeline")
                page.get_by_role("button", name="Render Video").click()
                page.get_by_text("ffprobe=true", exact=False).wait_for(timeout=30000)
                page.get_by_text("timeline_render.mp4", exact=False).first.wait_for()
                self.assertTrue((self.parent / "studio_e2e.chehra" / "exports" / "timeline_render.mp4").is_file())

                # Full video: every frame, streamed in the background with progress via the jobs list
                page.select_option("#export-source", "full")
                page.fill("#export-path", "full_render.mp4")
                self.assertTrue(page.get_by_role("button", name="Render Full Video").is_disabled())
                page.get_by_role("checkbox", name="with the whole video", exact=False).check()
                page.get_by_role("button", name="Render Full Video").click()
                page.get_by_text("ffprobe verified", exact=False).wait_for(timeout=60000)
                page.get_by_text("full_render.mp4", exact=False).first.wait_for()
                self.assertTrue((self.parent / "studio_e2e.chehra" / "exports" / "full_render.mp4").is_file())

                # The standalone Render view defaults to the full video
                page.get_by_role("button", name="Render", exact=True).click()
                self.assertEqual(page.locator("#export-source").input_value(), "full")

                # 7. Jobs & Queue: verify live job records appear
                page.get_by_role("button", name="Jobs & Queue", exact=True).click()
                page.get_by_text("Performance & Composite", exact=False).first.wait_for()

                # 8. Identity Library: verify reconstructed_rig + export + delete hero_rig
                page.get_by_role("button", name="Identity Library", exact=True).click()
                page.get_by_text("reconstructed_rig.faceset3d").first.wait_for()
                page.fill("#faceset-export-name", "hero_rig")
                page.get_by_role("button", name="Export .faceset3d").click()
                page.get_by_text("hero_rig.faceset3d").first.wait_for()
                fs_file = self.parent / "studio_e2e.chehra" / "identities" / "hero_rig.faceset3d"
                self.assertTrue(fs_file.is_file())
                page.get_by_role("button", name="Delete Package").first.click()
                page.get_by_role("button", name="Confirm Delete").first.click()
                page.get_by_text("Deleted hero_rig.faceset3d").wait_for()
                self.assertFalse(fs_file.exists())

                # 9. Model Manager: live cache/SHA-256 readout & signed install inputs
                page.get_by_role("button", name="Model Manager", exact=True).click()
                page.get_by_text("Cached & SHA-256 Verified").or_(page.get_by_text("Not Downloaded")).first.wait_for()
                self.assertTrue(page.locator("#mod-sig").is_visible())

                # 10. Diagnostics: live machine probe + support bundle + operational logs
                page.get_by_role("button", name="Diagnostics", exact=True).click()
                page.get_by_role("heading", name="Live Machine Hardware Probe").wait_for()
                page.get_by_role("button", name="Preview Redacted Support Bundle").click()
                page.get_by_text('"redacted_secrets": true').wait_for()
                page.get_by_text("studio.process_video", exact=False).first.wait_for()

                self.assertEqual(self.errors, [])
                self.assertEqual(self.external, [])
            finally:
                browser.close()
                bridge.stop()


if __name__ == "__main__":
    unittest.main()
