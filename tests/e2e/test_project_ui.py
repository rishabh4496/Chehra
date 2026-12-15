"""Stage 07 UI lifecycle against the REAL Python worker.

The browser has no Tauri runtime, so the test installs a `window.__TAURI_INTERNALS__.invoke` bridge that forwards
`project_request` to a real `workers/python/worker.py` process over the same authenticated framed protocol the
Rust shell uses (that Rust client has its own cargo tests). Nothing about project state is mocked.
"""
import hashlib
import json
import os
import secrets
import shutil
import socket
import struct
import subprocess
import tempfile
import time
import unittest
import urllib.request
import zlib
from pathlib import Path

from playwright.sync_api import sync_playwright

from tests.e2e.test_design_system import CONTRAST_SCRIPT

ROOT = Path(__file__).resolve().parents[2]
DESKTOP_DIR = ROOT / "apps" / "desktop"
SHOTS = ROOT / "docs" / "stages" / "07" / "screenshots"
WORKER = ROOT / "workers" / "python" / "worker.py"
PYTHON = os.environ.get("CHEHRA_PYTHON") or shutil.which("python") or "python"


def png(width=8, height=6, pixel=(200, 60, 40)):
    raw = (b"\x00" + bytes(pixel) * width) * height

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


class Bridge:
    """What the Rust `project_request` command does: one long-lived worker per app launch."""

    def __init__(self, home):
        self.token = secrets.token_hex(32)
        env = dict(os.environ, CHEHRA_SESSION_TOKEN=self.token, CHEHRA_HOME=str(home))
        self.proc = subprocess.Popen([PYTHON, "-B", str(WORKER)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.DEVNULL, env=env)
        self.exchange("hello", {"versions": [1]})

    def exchange(self, kind, payload):
        body = json.dumps({"version": 1, "token": self.token, "id": secrets.token_hex(16), "kind": kind,
                           "payload": payload}).encode()
        self.proc.stdin.write(struct.pack(">I", len(body)) + body)
        self.proc.stdin.flush()
        size = struct.unpack(">I", self.proc.stdout.read(4))[0]
        return json.loads(self.proc.stdout.read(size))

    def invoke(self, command, args):
        if command == "check_protocol":
            return 1
        assert command == "project_request", command
        return self.exchange("project", {"op": args["op"], "args": args["args"]})["payload"]

    def crash(self):
        self.proc.kill()
        self.proc.wait()
        self.proc.stdin.close()
        self.proc.stdout.close()

    def stop(self):
        self.proc.stdin.close()
        self.proc.wait(timeout=10)
        self.proc.stdout.close()


INIT = """
window.__TAURI_INTERNALS__ = {
  invoke: async (cmd, args) => JSON.parse(await window.chehraBridge(cmd, JSON.stringify(args || {}))),
  transformCallback: () => 0,
};
"""


class ProjectUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        SHOTS.mkdir(parents=True, exist_ok=True)
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        cls.url = f"http://127.0.0.1:{port}/"
        cls.server = subprocess.Popen(
            ["node", str(DESKTOP_DIR / "node_modules/vite/bin/vite.js"), "preview", "--host", "127.0.0.1",
             "--port", str(port), "--strictPort"], cwd=str(DESKTOP_DIR), stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT)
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
        self.tmp = Path(tempfile.mkdtemp(prefix="chehra-ui-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.home, self.parent, self.media = self.tmp / "home", self.tmp / "projects", self.tmp / "media"
        for folder in (self.parent, self.media):
            folder.mkdir()
        (self.media / "ref.png").write_bytes(png())
        (self.media / "second.png").write_bytes(png(pixel=(10, 200, 90)))
        (self.media / "bad.png").write_bytes(b"this is not a png")
        self.errors, self.external = [], []

    def launch(self, playwright, viewport=None):
        """One app launch: a fresh browser context plus a fresh worker process, like starting the app."""
        bridge = Bridge(self.home)
        browser = playwright.chromium.launch()
        context = browser.new_context(viewport=viewport or {"width": 1280, "height": 900})
        context.expose_function("chehraBridge", lambda cmd, args: json.dumps(bridge.invoke(cmd, json.loads(args))))
        context.add_init_script(INIT)
        page = context.new_page()
        page.on("pageerror", lambda e: self.errors.append(str(e)))
        page.on("console", lambda m: self.errors.append(m.text) if m.type == "error" else None)
        page.on("request", lambda r: self.external.append(r.url)
                if not r.url.startswith(self.url) and not r.url.startswith("data:") else None)
        page.goto(self.url, wait_until="networkidle")
        page.wait_for_function("document.body.innerText.includes('Project Dashboard')")
        page.keyboard.press("Alt+1")  # these tests exercise the Dashboard; the app opens on Make a Video
        page.locator("h1.stage-title", has_text="Project Dashboard").wait_for()
        return bridge, browser, page

    def main_text(self, page):
        return page.locator("main").inner_text()

    def test_reference_ingestion_and_visible_rejection(self):
        with sync_playwright() as p:
            bridge, browser, page = self.launch(p)
            try:
                page.fill("#new-project-parent", str(self.parent))
                page.fill("#new-project-name", "capture")
                page.get_by_role("button", name="Create Local Project").click()
                page.get_by_text("Project: capture").wait_for()
                page.get_by_role("button", name="Faceset Studio", exact=True).click()
                page.get_by_role("heading", name="Reference capture").wait_for()
                page.get_by_label("Authorized subject label").fill("Reference test")
                invalid = self.media / "bad.png"
                page.get_by_label("Photos or video of the person (a file, or a folder of photos)", exact=True).fill(str(invalid))
                submit = page.get_by_role("button", name="Import References")
                self.assertFalse(submit.is_enabled())
                page.get_by_role("checkbox", name="I have permission", exact=False).check()
                submit.click()
                page.get_by_text("File content does not match its extension.", exact=False).wait_for()
                page.get_by_role("heading", name="Angle coverage").wait_for()
                page.get_by_role("heading", name="Next views to capture").wait_for()
                text = self.main_text(page)
                self.assertIn("Replace this file with an unmodified, supported image or video", text)  # actionable reason
                self.assertIn("Capture a real front view", text)
                self.assertIn("Capture a real right profile view", text)
                self.assertIn("Observed views: 0 of 5", text)
                aria_tree = page.locator("main").aria_snapshot()
                self.assertIn("heading \"Angle coverage\"", aria_tree)
                self.assertIn("heading \"Next views to capture\"", aria_tree)
                self.assertIn("button \"Clear Reference Set\"", aria_tree)
                self.assertEqual(invalid.read_bytes(), b"this is not a png")
            finally:
                browser.close()
                bridge.stop()

    @unittest.skipUnless(os.environ.get("CHEHRA_STAGE08_AUTHORIZED_CONFIG"),
                         "Requires a private, consent-bound fixture configuration and signed model")
    def test_authorized_reference_review(self):
        config = json.loads(Path(os.environ["CHEHRA_STAGE08_AUTHORIZED_CONFIG"]).read_text(encoding="utf-8"))
        self.assertIs(config.get("confirmed"), True)
        self.assertEqual(config.get("scope"), "local_reference_analysis")
        source = Path(config["source_directory"])
        names = [config["reference_name"], config["reject_name"]]
        if config.get("blurred_name"):
            names.append(config["blurred_name"])
        self.assertEqual(len(set(names)), len(names))
        self.assertTrue(all(Path(name).name == name for name in names))
        supported = {".png", ".jpg", ".jpeg", ".webp", ".mp4", ".mov", ".mkv"}
        self.assertEqual({p.name for p in source.iterdir() if p.suffix.lower() in supported}, set(names))
        originals = {name: hashlib.sha256((source / name).read_bytes()).hexdigest() for name in names}
        self.assertEqual(originals, config["sha256"])
        with sync_playwright() as p:
            bridge, browser, page = self.launch(p)
            try:
                page.fill("#new-project-parent", str(self.parent))
                page.fill("#new-project-name", "authorized")
                page.get_by_role("button", name="Create Local Project").click()
                page.get_by_text("Project: authorized").wait_for()
                page.get_by_role("button", name="Faceset Studio", exact=True).click()
                page.get_by_label("Authorized subject label").fill("Authorized test subject")
                page.get_by_label("Photos or video of the person (a file, or a folder of photos)", exact=True).fill(str(source))
                page.get_by_role("checkbox", name="I have permission", exact=False).check()
                page.get_by_role("button", name="Import References").click()
                rows = [page.get_by_role("listitem").filter(has=page.get_by_text(name, exact=True)) for name in names]
                rows[0].get_by_role("button", name="Analyze").click()
                rows[0].get_by_role("button", name="Review Faces").click(timeout=60000)
                page.get_by_text("detection confidence", exact=False).first.wait_for()
                page.get_by_role("radio").first.check()
                page.get_by_role("button", name="Confirm Same Subject").click()
                page.get_by_text("1 accepted", exact=False).first.wait_for()
                rows[1].get_by_role("button", name="Analyze").click()
                rows[1].get_by_role("button", name="Review Faces").click(timeout=60000)
                page.get_by_role("button", name="Reject Reference").click()
                rows[1].get_by_text("Reviewer rejected this reference", exact=False).wait_for()
                if len(rows) == 3:
                    rows[2].get_by_role("button", name="Analyze").click()
                    rows[2].get_by_role("button", name="Review Faces").click(timeout=60000)
                    page.get_by_text("Face appears blurred", exact=False).first.wait_for()
                    self.assertFalse(page.get_by_role("radio").first.is_enabled())
                self.assertFalse(self.external)
            finally:
                browser.close()
                bridge.stop()
        self.assertEqual(originals, {name: hashlib.sha256((source / name).read_bytes()).hexdigest() for name in names})

    @unittest.skipUnless(os.environ.get("CHEHRA_STAGE08_SIGNED_SMOKE") == "1",
                         "Requires the pinned runtime and a local signed model")
    def test_real_detector_rejects_synthetic_no_face(self):
        blank = self.media / "blank.png"
        blank.write_bytes(png(width=320, height=240, pixel=(120, 120, 120)))
        original = blank.read_bytes()
        with sync_playwright() as p:
            bridge, browser, page = self.launch(p)
            try:
                page.fill("#new-project-parent", str(self.parent))
                page.fill("#new-project-name", "detector")
                page.get_by_role("button", name="Create Local Project").click()
                page.get_by_text("Project: detector").wait_for()
                page.get_by_role("button", name="Faceset Studio", exact=True).click()
                page.get_by_label("Authorized subject label").fill("Synthetic control")
                page.get_by_label("Photos or video of the person (a file, or a folder of photos)", exact=True).fill(str(blank))
                page.get_by_role("checkbox", name="I have permission", exact=False).check()
                page.get_by_role("button", name="Import References").click()
                page.get_by_role("button", name="Analyze", exact=True).click()
                page.get_by_text("No distinct sample contains a face", exact=False).wait_for()
                self.assertEqual(blank.read_bytes(), original)
                self.assertEqual(page.get_by_text("0 accepted", exact=False).count(), 5)
            finally:
                browser.close()
                bridge.stop()

    def test_import_exposes_new_media_page(self):
        bridge = Bridge(self.home)
        try:
            self.assertTrue(bridge.invoke("project_request", {"op": "project.create", "args": {
                "parent": str(self.parent), "name": "paged"}})["ok"])
            for index in range(20):
                path = self.media / f"existing-{index:02}.png"
                path.write_bytes(png(pixel=(index, 60, 40)))
                self.assertTrue(bridge.invoke("project_request", {"op": "project.import", "args": {
                    "path": str(path)}})["ok"])
            self.assertTrue(bridge.invoke("project_request", {"op": "project.save", "args": {}})["ok"])
        finally:
            bridge.stop()
        with sync_playwright() as p:
            bridge, browser, page = self.launch(p)
            try:
                page.get_by_text("paged", exact=True).wait_for()
                page.get_by_role("button", name="Open", exact=True).click()
                page.get_by_text("Project: paged").wait_for()
                more = page.get_by_role("button", name="Load More Media")
                self.assertEqual(more.count(), 0)
                page.fill("#import-media-path", str(self.media / "ref.png"))
                page.get_by_role("button", name="Import Media").click()
                more.click()
                page.get_by_text("ref.png", exact=True).wait_for()
            finally:
                browser.close()
                bridge.stop()

    def test_project_lifecycle_through_the_real_worker(self):
        project_dir = self.parent / "alpha.chehra"
        with sync_playwright() as p:
            # ---- launch 1: fresh, empty, create, import, save, discard
            bridge, browser, page = self.launch(p)
            self.assertIn("No project open", self.main_text(page))
            self.assertFalse(page.get_by_role("button", name="Create Local Project").is_enabled())  # needs a name
            page.fill("#new-project-parent", str(self.parent))
            page.fill("#new-project-name", "alpha")
            page.get_by_role("button", name="Create Local Project").click()
            page.get_by_text("Project: alpha").wait_for()
            self.assertTrue(project_dir.is_dir())
            self.assertIn("Saved", self.main_text(page))

            page.fill("#import-media-path", str(self.media / "ref.png"))
            page.get_by_role("button", name="Import Media").click()
            page.get_by_alt_text("Thumbnail of ref.png").wait_for()
            self.assertIn("Unsaved changes", self.main_text(page))
            page.fill("#import-media-path", str(self.media / "ref.png"))
            page.get_by_role("button", name="Import Media").click()
            page.get_by_text("already in the project").wait_for()
            page.fill("#import-media-path", str(self.media / "bad.png"))
            page.get_by_role("button", name="Import Media").click()
            page.get_by_role("alert").filter(has_text="does not match").wait_for()
            page.fill("#import-media-path", str(self.media) + "/../ref.png")
            page.get_by_role("button", name="Import Media").click()
            page.get_by_role("alert").filter(has_text="traversal").wait_for()

            page.get_by_role("button", name="Save", exact=True).click()
            page.get_by_text("Saved", exact=True).wait_for()
            page.fill("#import-media-path", str(self.media / "second.png"))
            page.get_by_role("button", name="Import Media").click()
            page.get_by_text("Unsaved changes").wait_for()
            page.screenshot(path=str(SHOTS / "project-open-unsaved-1280.png"))
            contrast = page.evaluate(CONTRAST_SCRIPT)
            self.assertEqual(contrast["failures"], [], contrast["failures"])

            page.get_by_role("button", name="Close Project").click()
            page.get_by_role("alertdialog").wait_for()
            page.get_by_role("button", name="Keep Editing").click()
            self.assertIn("Project: alpha", self.main_text(page))
            page.get_by_role("button", name="Close Project").click()
            page.get_by_role("button", name="Discard and Close").click()
            page.get_by_text("No project open").first.wait_for()
            bridge.stop()
            browser.close()

            # ---- launch 2: still empty although a recent project exists; explicit open sees only the saved state
            bridge, browser, page = self.launch(p)
            self.assertIn("No project open", self.main_text(page))
            page.get_by_text("alpha", exact=True).wait_for()
            page.get_by_role("button", name="Open", exact=True).click()
            page.get_by_text("Project: alpha").wait_for()
            self.assertEqual(page.locator("main table tbody tr").count(), 1)
            page.fill("#import-media-path", str(self.media / "second.png"))
            page.get_by_role("button", name="Import Media").click()
            page.get_by_text("Unsaved changes").wait_for()
            self.assertEqual(page.locator("main table tbody tr").count(), 2)
            bridge.crash()  # power loss: no save, no clean shutdown
            browser.close()

            # ---- launch 3: recovery prompt; nothing opens or changes until the user chooses
            bridge, browser, page = self.launch(p)
            page.get_by_role("dialog", name="Unsaved work found").wait_for()
            self.assertNotIn("Project: alpha", self.main_text(page))
            self.assertTrue((project_dir / "work.db").exists())
            page.screenshot(path=str(SHOTS / "recovery-prompt-1280.png"))
            page.get_by_role("button", name="Recover").click()
            page.get_by_text("Project: alpha").wait_for()
            self.assertEqual(page.locator("main table tbody tr").count(), 2)
            self.assertIn("Unsaved changes", self.main_text(page))
            page.get_by_role("button", name="Save", exact=True).click()
            page.get_by_text("Saved", exact=True).wait_for()
            page.get_by_role("button", name="Save As…").click()
            page.fill("#save-as-parent", str(self.parent))
            page.fill("#save-as-name", "alpha-copy")
            page.get_by_role("button", name="Save Copy").click()
            page.get_by_text("Project: alpha-copy").wait_for()
            self.assertTrue((self.parent / "alpha-copy.chehra" / "project.db").is_file())
            page.get_by_role("button", name="Close Project").click()
            page.get_by_text("No project open").first.wait_for()
            bridge.stop()
            browser.close()

            # ---- opt-in reopen and persisted preferences
            bridge, browser, page = self.launch(p)
            self.assertIn("No project open", self.main_text(page))
            page.keyboard.press("Alt+s")
            page.get_by_role("switch", name="Reopen last project on launch").click()
            page.keyboard.press("Alt+t")
            page.wait_for_timeout(300)
            bridge.stop()
            browser.close()
            bridge, browser, page = self.launch(p)
            page.get_by_text("Project: alpha-copy").wait_for()  # the most recently used, opted in
            self.assertEqual(page.evaluate("document.documentElement.getAttribute('data-theme')"), "light")
            page.keyboard.press("Alt+s")
            page.get_by_role("switch", name="Reopen last project on launch").click()
            page.wait_for_timeout(300)
            bridge.stop()
            browser.close()
            bridge, browser, page = self.launch(p)
            self.assertIn("No project open", self.main_text(page))
            bridge.stop()
            browser.close()

        self.assertEqual(self.errors, [])
        self.assertEqual(self.external, [])

    def test_browser_without_desktop_runtime_has_no_project_storage(self):
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page(viewport={"width": 1280, "height": 900})
            page.goto(self.url, wait_until="networkidle")
            self.assertTrue(page.get_by_role("button", name="Create Local Project").is_disabled())
            self.assertIn("desktop app", self.main_text(page))
            browser.close()


if __name__ == "__main__":
    unittest.main()
