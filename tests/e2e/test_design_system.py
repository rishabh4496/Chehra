"""Stage 06 Playwright UI verification: keyboard, contrast, states, and responsive screenshots."""
import json
import os
import socket
import subprocess
import time
import unittest
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
DESKTOP_DIR = ROOT / "apps" / "desktop"
SCREENSHOT_DIR = ROOT / "docs" / "stages" / "06" / "screenshots"

REGISTRY = json.loads((ROOT / "registry" / "models.json").read_text(encoding="utf-8"))
SAMPLE_MARKERS = ("Consent Verified", "Authorized Rig", "job-104", "Frame 120", "Frame 0214", "Dual-Person")

EXPECTED_VIEWS = [
    ("Alt+m", "Make a Video"),
    ("Alt+1", "Project Dashboard"),
    ("Alt+2", "Identity Library"),
    ("Alt+3", "Faceset Studio"),
    ("Alt+4", "3D Viewport"),
    ("Alt+5", "Preview"),
    ("Alt+6", "Masks & Protection"),
    ("Alt+7", "Model Manager"),
    ("Alt+8", "Jobs & Queue"),
    ("Alt+9", "Diagnostics"),
    ("Alt+0", "Render"),
    ("Alt+s", "Settings"),
    ("Alt+c", "Component Catalog"),
]

CONTRAST_SCRIPT = r"""
() => {
  function parseRgba(str) {
    const m = str.match(/rgba?\(([^)]+)\)/);
    if (!m) return null;
    const parts = m[1].split(",").map((p) => parseFloat(p.trim()));
    return { r: parts[0], g: parts[1], b: parts[2], a: parts.length > 3 ? parts[3] : 1 };
  }
  function blendOver(fg, bg) {
    const a = fg.a;
    return {
      r: fg.r * a + bg.r * (1 - a),
      g: fg.g * a + bg.g * (1 - a),
      b: fg.b * a + bg.b * (1 - a),
      a: 1,
    };
  }
  function effectiveBg(el) {
    const layers = [];
    let cur = el;
    while (cur && cur.nodeType === 1) {
      const bg = parseRgba(getComputedStyle(cur).backgroundColor);
      if (bg && bg.a > 0) layers.push(bg);
      cur = cur.parentElement;
    }
    let acc = { r: 0, g: 0, b: 0, a: 1 };
    for (let i = layers.length - 1; i >= 0; i--) {
      acc = blendOver(layers[i], acc);
    }
    return acc;
  }
  function relLum(c) {
    const srgb = [c.r, c.g, c.b].map((v) => {
      const s = v / 255;
      return s <= 0.03928 ? s / 12.92 : Math.pow((s + 0.055) / 1.055, 2.4);
    });
    return 0.2126 * srgb[0] + 0.7152 * srgb[1] + 0.0722 * srgb[2];
  }
  function ratio(fg, bg) {
    const l1 = relLum(fg);
    const l2 = relLum(bg);
    return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
  }

  const failures = [];
  let checked = 0;
  let minRatio = 999;
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  let node;
  while ((node = walker.nextNode())) {
    if (!node.nodeValue || !node.nodeValue.trim()) continue;
    const el = node.parentElement;
    if (!el) continue;
    const style = getComputedStyle(el);
    if (style.display === "none" || style.visibility === "hidden") continue;
    const rect = el.getBoundingClientRect();
    if (rect.width === 0 || rect.height === 0) continue;
    if (el.closest(".sr-only")) continue;
    // Skip intentionally dimmed disabled controls (WCAG exempts inactive controls)
    const disabledAncestor = el.closest("[disabled], [aria-disabled='true']");
    if (disabledAncestor) continue;

    const fg = parseRgba(style.color);
    if (!fg) continue;
    const bg = effectiveBg(el);
    const composedFg = fg.a < 1 ? blendOver(fg, bg) : fg;
    const cr = ratio(composedFg, bg);
    const fontSize = parseFloat(style.fontSize);
    const weight = parseInt(style.fontWeight, 10) || 400;
    const isLarge = fontSize >= 24 || (fontSize >= 18.66 && weight >= 700);
    const threshold = isLarge ? 3.0 : 4.5;
    checked++;
    if (cr < minRatio) minRatio = cr;
    if (cr < threshold) {
      failures.push({
        text: node.nodeValue.trim().slice(0, 40),
        tag: el.tagName,
        className: el.className,
        ratio: Number(cr.toFixed(2)),
        threshold,
        fg: style.color,
        bg: `rgb(${Math.round(bg.r)}, ${Math.round(bg.g)}, ${Math.round(bg.b)})`,
      });
    }
  }
  return { checked, minRatio: Number(minRatio.toFixed(2)), failures };
}
"""


def find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


class DesignSystemE2ETests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        SCREENSHOT_DIR.mkdir(parents=True, exist_ok=True)
        cls.port = find_free_port()
        cls.base_url = f"http://127.0.0.1:{cls.port}/"
        vite_bin = DESKTOP_DIR / "node_modules" / "vite" / "bin" / "vite.js"
        cls.server = subprocess.Popen(
            [
                "node",
                str(vite_bin),
                "preview",
                "--host",
                "127.0.0.1",
                "--port",
                str(cls.port),
                "--strictPort",
            ],
            cwd=str(DESKTOP_DIR),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        deadline = time.monotonic() + 20.0
        while time.monotonic() < deadline:
            try:
                with urllib.request.urlopen(cls.base_url, timeout=1.0) as resp:
                    if resp.status == 200:
                        return
            except OSError:
                time.sleep(0.2)
        raise RuntimeError("Vite preview server failed to start in time")

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.terminate()
        try:
            cls.server.wait(timeout=5)
        except subprocess.TimeoutExpired:
            cls.server.kill()

    def audit_view(self, page, heading: str, theme: str) -> None:
        # No horizontal overflow at 1280x720
        overflow = page.evaluate(
            "document.documentElement.scrollWidth > window.innerWidth"
        )
        self.assertFalse(overflow, f"Horizontal overflow on {heading} ({theme})")

        # Every enabled button and form control has an accessible name
        a11y_audit = page.evaluate(
            r"""() => {
              const bad = [];
              const resolveLabelledBy = (el) => {
                const ids = (el.getAttribute('aria-labelledby') || '').trim().split(/\s+/).filter(Boolean);
                return ids.map((id) => document.getElementById(id)?.innerText || '').join(' ').trim();
              };
              for (const btn of document.querySelectorAll('button')) {
                const label = (btn.getAttribute('aria-label') || resolveLabelledBy(btn) || btn.innerText || '').trim();
                if (!label) bad.push('unnamed button');
              }
              for (const inp of document.querySelectorAll('input, select')) {
                const id = inp.id;
                const hasLabel = (id && document.querySelector(`label[for="${id}"]`)) || inp.getAttribute('aria-label') || resolveLabelledBy(inp);
                if (!hasLabel) bad.push(`unlabeled ${inp.tagName}#${id}`);
              }
              return bad;
            }"""
        )
        self.assertEqual(a11y_audit, [], f"A11y audit issues on {heading}: {a11y_audit}")

        # WCAG contrast check across visible text
        contrast = page.evaluate(CONTRAST_SCRIPT)
        self.assertGreater(contrast["checked"], 10)
        self.assertEqual(
            contrast["failures"],
            [],
            f"Contrast failures on {heading} ({theme}): {contrast['failures']}",
        )

    def test_keyboard_contrast_views_and_screenshots(self) -> None:
        console_errors: list[str] = []
        page_errors: list[str] = []
        external_requests: list[str] = []

        with sync_playwright() as p:
            browser = p.chromium.launch()
            context = browser.new_context(viewport={"width": 1280, "height": 720})
            page = context.new_page()
            page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)
            page.on("pageerror", lambda err: page_errors.append(str(err)))
            page.on(
                "request",
                lambda req: external_requests.append(req.url)
                if not req.url.startswith(self.base_url) and not req.url.startswith("data:")
                else None,
            )

            page.goto(self.base_url, wait_until="networkidle")

            # 1. Fresh launch opens the step-by-step guide with no auto-reopened project
            self.assertIn("No Project Open", page.locator("header.topbar").inner_text())
            main_text = page.locator("main").inner_text()
            self.assertIn("Step 1: Project", main_text)
            self.assertIn("Create or open a project first.", main_text)

            # Screen-reader / ARIA tree structure verification (developer inspector starts closed)
            aria_tree = page.locator("body").aria_snapshot()
            for expected_role in ("banner:", "navigation \"Workspace navigation\":", "main:", "navigation \"Progress\":"):
                self.assertIn(expected_role, aria_tree, f"Missing ARIA landmark {expected_role} in:\n{aria_tree}")
            self.assertIn("heading \"Make a Video\" [level=1]", aria_tree)
            self.assertNotIn("complementary \"Session Inspector\"", aria_tree)
            page.keyboard.press("Alt+i")
            self.assertIn("complementary \"Session Inspector\":", page.locator("body").aria_snapshot())
            page.keyboard.press("Alt+i")

            # Screenshot 1: 1280x720 Dark Dashboard
            page.keyboard.press("Alt+1")
            self.assertIn("No project open", page.locator("main").inner_text())
            page.screenshot(path=str(SCREENSHOT_DIR / "dashboard-dark-1280x720.png"))

            # 2. Verify keyboard focus visibility + Command Palette + Shortcuts modal
            page.keyboard.press("Tab")
            focus_style = page.evaluate(
                "() => { const s = getComputedStyle(document.activeElement); return { tag: document.activeElement.tagName, outlineWidth: parseFloat(s.outlineWidth), outlineStyle: s.outlineStyle }; }"
            )
            self.assertGreater(focus_style["outlineWidth"], 0)
            self.assertNotEqual(focus_style["outlineStyle"], "none")

            page.keyboard.press("Control+k")
            self.assertTrue(page.locator('[role="dialog"]').is_visible())
            page.fill("#palette-search", "Catalog")
            page.keyboard.press("Enter")
            self.assertEqual(page.locator("h1.stage-title").inner_text(), "Component Catalog")

            page.keyboard.press("?")
            self.assertTrue(page.locator('[role="dialog"]').is_visible())
            page.keyboard.press("Escape")
            self.assertEqual(page.locator('[role="dialog"]').count(), 0)

            # 3. Traverse all 12 views via keyboard shortcuts, verify zero overflow, valid labels, and contrast in BOTH themes
            for theme in ("dark", "light"):
                current_theme = page.evaluate("document.documentElement.getAttribute('data-theme')")
                if current_theme != theme:
                    page.keyboard.press("Alt+t")
                    self.assertEqual(
                        page.evaluate("document.documentElement.getAttribute('data-theme')"),
                        theme,
                    )

                for shortcut, heading in EXPECTED_VIEWS:
                    page.keyboard.press(shortcut)
                    self.assertEqual(page.locator("h1.stage-title").inner_text(), heading)

                    self.audit_view(page, heading, theme)

            # 4. Verify Empty / Loading / Error state transitions on Dashboard
            page.keyboard.press("Alt+1")
            page.get_by_role("button", name="Loading", exact=True).click()
            self.assertTrue(page.locator('[aria-busy="true"]').is_visible())
            page.get_by_role("button", name="Cancel and return to view").click()
            page.get_by_role("button", name="Error", exact=True).click()
            self.assertTrue(page.locator('[role="alert"]').is_visible())
            page.get_by_role("button", name="Recover normal state").click()
            self.assertIn("No project open", page.locator("main").inner_text())

            # 4b. Fresh launch must show no fabricated sample data in project-scoped views
            page.keyboard.press("Alt+1")
            self.assertTrue(page.get_by_role("button", name="Create Local Project").is_disabled())
            for shortcut, heading in (
                ("Alt+2", "Identity Library"),
                ("Alt+3", "Faceset Studio"),
                ("Alt+5", "Preview"),
                ("Alt+6", "Masks & Protection"),
                ("Alt+8", "Jobs & Queue"),
            ):
                page.keyboard.press(shortcut)
                self.assertEqual(page.locator("h1.stage-title").inner_text(), heading)
                text = page.locator("main").inner_text()
                self.assertIn("No project open", text, heading)
                for fake in SAMPLE_MARKERS:
                    self.assertNotIn(fake, text, f"{heading} shows sample data on fresh launch")

            # 4c. Model Manager reflects registry/models.json exactly
            page.keyboard.press("Alt+7")
            counts = {"approved": 0, "quarantined": 0, "rejected": 0}
            for art in REGISTRY["artifacts"]:
                counts[art["status"]] += 1
            expected = f"{counts['approved']} Approved · {counts['quarantined']} Quarantined · {counts['rejected']} Rejected"
            self.assertIn(expected, page.locator("main").inner_text())
            self.assertEqual(page.locator("main table tbody tr").count(), len(REGISTRY["artifacts"]))

            # 4d. Design preview is explicit, labelled, closable, and audited in both themes
            page.keyboard.press("Alt+1")
            page.get_by_role("button", name="Load Design Preview Session").click()
            self.assertIn("sample data", page.locator("main").inner_text().lower())
            for theme in ("dark", "light"):
                if page.evaluate("document.documentElement.getAttribute('data-theme')") != theme:
                    page.keyboard.press("Alt+t")
                for shortcut, heading in (
                    ("Alt+2", "Identity Library"),
                    ("Alt+3", "Faceset Studio"),
                    ("Alt+5", "Preview"),
                    ("Alt+6", "Masks & Protection"),
                    ("Alt+8", "Jobs & Queue"),
                ):
                    page.keyboard.press(shortcut)
                    self.assertEqual(page.locator("h1.stage-title").inner_text(), heading)
                    self.assertIn("Design preview:", page.locator("main").inner_text())
                    self.audit_view(page, heading, theme)
            page.keyboard.press("Alt+5")
            self.assertEqual(page.get_by_role("button", name="Play Preview").count(), 0)
            page.get_by_role("button", name="Close Preview").click()
            self.assertIn("No project open", page.locator("main").inner_text())
            if page.evaluate("document.documentElement.getAttribute('data-theme')") != "dark":
                page.keyboard.press("Alt+t")
            page.keyboard.press("Alt+1")

            # 5. Screenshots at 1920x1080 (Dark 3D Viewport + Light Component Catalog)
            page.set_viewport_size({"width": 1920, "height": 1080})
            if page.evaluate("document.documentElement.getAttribute('data-theme')") != "dark":
                page.keyboard.press("Alt+t")
            self.assertEqual(page.evaluate("document.documentElement.getAttribute('data-theme')"), "dark")
            page.keyboard.press("Alt+4")
            self.assertEqual(page.locator("h1.stage-title").inner_text(), "3D Viewport")
            self.assertFalse(page.evaluate("document.documentElement.scrollWidth > window.innerWidth"))
            page.screenshot(path=str(SCREENSHOT_DIR / "viewport-dark-1920x1080.png"))

            page.keyboard.press("Alt+t")
            self.assertEqual(page.evaluate("document.documentElement.getAttribute('data-theme')"), "light")
            page.keyboard.press("Alt+c")
            self.assertEqual(page.locator("h1.stage-title").inner_text(), "Component Catalog")
            page.screenshot(path=str(SCREENSHOT_DIR / "catalog-light-1920x1080.png"))

            # 6. Screenshot at 4K (3840x2160) Dark Faceset Studio
            page.set_viewport_size({"width": 3840, "height": 2160})
            page.keyboard.press("Alt+t")
            self.assertEqual(page.evaluate("document.documentElement.getAttribute('data-theme')"), "dark")
            page.keyboard.press("Alt+3")
            self.assertEqual(page.locator("h1.stage-title").inner_text(), "Faceset Studio")
            self.assertFalse(page.evaluate("document.documentElement.scrollWidth > window.innerWidth"))
            page.screenshot(path=str(SCREENSHOT_DIR / "faceset-4k-3840x2160.png"))
            context.close()

            # 7. 4K HiDPI 200% scaling (1920x1080 logical @ device_scale_factor=2 => 3840x2160 pixels)
            hidpi_ctx = browser.new_context(
                viewport={"width": 1920, "height": 1080},
                device_scale_factor=2,
            )
            hidpi_page = hidpi_ctx.new_page()
            hidpi_page.goto(self.base_url, wait_until="networkidle")
            hidpi_page.keyboard.press("Alt+1")
            hidpi_page.get_by_role("button", name="Load Design Preview Session").click()
            self.assertFalse(
                hidpi_page.evaluate("document.documentElement.scrollWidth > window.innerWidth")
            )
            hidpi_page.screenshot(path=str(SCREENSHOT_DIR / "dashboard-4k-200pct-scale.png"))
            hidpi_ctx.close()

            browser.close()

        self.assertEqual(console_errors, [], f"Console errors: {console_errors}")
        self.assertEqual(page_errors, [], f"Page errors: {page_errors}")
        self.assertEqual(external_requests, [], f"Outbound requests detected: {external_requests}")


if __name__ == "__main__":
    unittest.main()
