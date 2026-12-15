"""End-to-end Playwright and security tests for the Pinokio HTTP bridge (workers/python/pinokio_server.py)."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

from tests.e2e.test_project_ui import png

ROOT = Path(__file__).resolve().parents[2]
PYTHON = os.environ.get("CHEHRA_PYTHON") or str(ROOT / ".venv" / "Scripts" / "python.exe")
SERVER_SCRIPT = ROOT / "workers" / "python" / "pinokio_server.py"


class PinokioServerE2ETests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="chehra-pinokio-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_pinokio_http_server_enforces_token_and_runs_full_ui(self):
        home = self.tmp / "home"
        proj_parent = self.tmp / "projects"
        bundle = proj_parent / "pinokio_live.chehra"
        home.mkdir()
        proj_parent.mkdir()
        media = self.tmp / "media.png"
        media.write_bytes(png(96, 96))
        reference = self.tmp / "reference.png"
        reference.write_bytes(png(128, 128))
        env = dict(os.environ, CHEHRA_HOME=str(home))
        proc = subprocess.Popen(
            [PYTHON, "-u", "-B", str(SERVER_SCRIPT), "--port", "0"],
            cwd=str(ROOT),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            env=env,
        )
        try:
            url = None
            deadline = time.monotonic() + 15
            while time.monotonic() < deadline:
                line = proc.stdout.readline()
                if not line:
                    time.sleep(0.05)
                    continue
                m = re.search(r"(http://[0-9.:]+)", line)
                if m:
                    url = m.group(1)
                    break
            self.assertIsNotNone(url, "pinokio_server.py did not print a loopback URL")

            req = urllib.request.Request(
                f"{url}/api/rpc",
                data=b'{"cmd":"check_protocol"}',
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(req, timeout=5)
            self.assertEqual(ctx.exception.code, 403)

            with self.assertRaises(urllib.error.HTTPError) as ctx2:
                urllib.request.urlopen(f"{url}/../README.md", timeout=5)
            self.assertEqual(ctx2.exception.code, 404)

            errors: list[str] = []
            external: list[str] = []
            with sync_playwright() as p:
                browser = p.chromium.launch()
                page = browser.new_page(viewport={"width": 1280, "height": 900})
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
                page.on(
                    "request",
                    lambda r: external.append(r.url)
                    if not r.url.startswith(url) and not r.url.startswith("data:")
                    else None,
                )
                page.goto(url, wait_until="networkidle")
                page.get_by_role("button", name="Create Local Project").wait_for()

                page.fill("#new-project-parent", str(proj_parent))
                page.fill("#new-project-name", "pinokio_live")
                page.get_by_role("button", name="Create Local Project").click()
                page.get_by_text("Project: pinokio_live").wait_for()

                # A fresh socket must see the project opened by the browser connection.
                status_request = urllib.request.Request(
                    f"{url}/api/rpc",
                    data=b'{"cmd":"project_request","op":"reference.status"}',
                    headers={"X-Chehra-Bridge-Token": page.evaluate("window.__CHEHRA_BRIDGE_TOKEN__")},
                )
                with urllib.request.urlopen(status_request, timeout=5) as response:
                    status = json.load(response)
                self.assertTrue(status["ok"], status.get("message"))
                self.assertIsNone(status["result"]["consent"])

                page.get_by_role("button", name="Faceset Studio", exact=True).click()
                page.locator("#ref-source").wait_for(timeout=5000)
                page.fill("#ref-source", str(reference))
                page.fill("#ref-subject", "Synthetic test")
                page.get_by_role("checkbox", name="I have permission", exact=False).check()
                page.get_by_role("button", name="Import References").click()
                page.get_by_text("reference.png", exact=True).wait_for()
                page.get_by_role("button", name="Reconstruct & Activate 3D Identity").click()
                page.get_by_text("Activated reconstructed_rig.faceset3d", exact=False).wait_for()

                page.get_by_role("button", name="Project Dashboard", exact=True).click()
                page.fill("#import-media-path", str(media))
                page.get_by_role("button", name="Import Media").click()
                page.get_by_alt_text("Thumbnail of media.png").wait_for()
                page.get_by_text("reference.png", exact=True).wait_for()

                page.get_by_role("button", name="Identity Library", exact=True).click()
                page.get_by_text("reconstructed_rig.faceset3d", exact=True).wait_for()
                page.get_by_text("Active Rig", exact=True).wait_for()
                portable = self.tmp / "imported_rig.faceset3d"
                shutil.copyfile(bundle / "identities" / "reconstructed_rig.faceset3d", portable)
                page.fill("#faceset-import-path", str(portable))
                page.get_by_role("button", name="Import & Activate .faceset3d").click()
                page.get_by_text("Imported and activated imported_rig.faceset3d", exact=True).wait_for()

                page.get_by_role("button", name="Diagnostics", exact=True).click()
                page.get_by_role("button", name="Run IPC check_protocol").click()
                page.get_by_text("Local protocol version 1 verified.").wait_for()

                page.get_by_role("button", name="3D Viewport", exact=True).click()
                page.get_by_text("Worker ", exact=False).wait_for(timeout=15000)

                page.get_by_role("button", name="Project Dashboard", exact=True).click()
                page.get_by_role("button", name="Save", exact=True).click()
                page.get_by_text("Project saved.", exact=True).wait_for(state="attached")
                page.get_by_role("button", name="Close Project").click()
                page.get_by_text("No project open").first.wait_for()
                page.get_by_role("button", name="Open", exact=True).click()
                page.get_by_alt_text("Thumbnail of media.png").wait_for()

                self.assertEqual(errors, [])
                self.assertEqual(external, [])
                self.assertTrue(page.evaluate("""async () => (await fetch('/api/rpc', {
                    method: 'POST', headers: {'X-Chehra-Bridge-Token': window.__CHEHRA_BRIDGE_TOKEN__},
                    body: JSON.stringify({cmd: 'shutdown'}),
                })).ok"""))
                self.assertEqual(proc.wait(timeout=10), 0)
                self.assertFalse((bundle / "work.db").exists())
                browser.close()
        finally:
            if proc.poll() is None:
                proc.terminate()
            proc.wait(timeout=10)
            if proc.stdout:
                proc.stdout.close()


if __name__ == "__main__":
    unittest.main()
