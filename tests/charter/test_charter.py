import json
import re
import unittest
from graphlib import TopologicalSorter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


class CharterTests(unittest.TestCase):
    def test_stage_is_gated(self):
        state = json.loads((ROOT / "PROJECT_STATE.json").read_text(encoding="utf-8"))
        self.assertGreaterEqual(int(state["stage"]), 0)
        self.assertIn(state["review"], ("PENDING", "APPROVED", "CHANGES_REQUIRED"))
        if state["advance_allowed"]:
            self.assertEqual(state["status"], "COMPLETE")
            self.assertEqual(state["review"], "APPROVED")
            self.assertRegex(state["commit"], r"^[0-9a-f]{40}$")
            self.assertTrue((ROOT / state["review_record"]).is_file())
            self.assertFalse(state["blockers"])
        else:
            self.assertIn(state["status"], ("BLOCKED", "AWAITING_REVIEW"))
        if state["review"] == "CHANGES_REQUIRED":
            self.assertFalse(state["advance_allowed"])
            self.assertEqual(state["status"], "BLOCKED")
            self.assertTrue((ROOT / state["review_record"]).is_file())
        self.assertTrue(state["spec"]["library_id"])

    def test_bootstrap_handoff(self):
        state = json.loads((ROOT / "PROJECT_STATE.json").read_text(encoding="utf-8"))
        if state["stage"] != "01":
            return
        previous = state["previous_stage"]
        self.assertEqual((previous["stage"], previous["review"]), ("00", "APPROVED"))
        self.assertRegex(previous["commit"], r"^[0-9a-f]{40}$")
        self.assertTrue((ROOT / previous["review_record"]).is_file())
        self.assertTrue((ROOT / state["evidence"]).is_file())
        worktree = state["worktree"]
        handoff = (ROOT / "HANDOFF.md").read_text(encoding="utf-8")
        for key in ("owner", "path", "branch"):
            self.assertIn(worktree[key], handoff)
        if state["token_usage"] is not None:
            for key in ("input_tokens", "output_tokens"):
                self.assertIsInstance(state["token_usage"][key], int)
                self.assertGreaterEqual(state["token_usage"][key], 0)

    def test_context_files_exist(self):
        for name in ("AGENTS.md", "STAGE_CURRENT.md", "HANDOFF.md", "SKILLS_LOCK.md",
                     "docs/decisions/0001-architecture.md", "docs/decisions/0002-licensing.md",
                     "docs/threat-model.md", "docs/consent.md", "docs/requirements.md",
                     "docs/non-goals.md", "docs/research.md"):
            with self.subTest(name=name):
                self.assertTrue((ROOT / name).is_file())

    def test_relative_markdown_links(self):
        for path in ROOT.rglob("*.md"):
            if {".git", "node_modules", "target", "dist"} & set(path.parts):
                continue  # vendored or generated, not project documentation
            for target in re.findall(r"\[[^\]]+\]\(([^)]+)\)", path.read_text(encoding="utf-8")):
                if "://" in target or target.startswith("#"):
                    continue
                with self.subTest(path=str(path.relative_to(ROOT)), target=target):
                    self.assertTrue((path.parent / target.split("#")[0]).exists())

    def test_requirements_are_unique(self):
        matrix = (ROOT / "docs/requirements.md").read_text(encoding="utf-8")
        ids = re.findall(r"^\| (R\d+) \|", matrix, re.MULTILINE)
        self.assertEqual(ids, [f"R{i:02}" for i in range(1, 22)])

    def test_no_approved_models_claimed(self):
        policy = (ROOT / "docs/decisions/0002-licensing.md").read_text(encoding="utf-8")
        self.assertIn("No model is approved at Stage 00", policy)

    def test_license_and_privacy_exclusions(self):
        self.assertTrue((ROOT / "LICENSE").read_text(encoding="utf-8").startswith("MIT License"))
        ignores = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
        for pattern in (".env", "*.safetensors", "fixtures/authorized/", "models/weights/"):
            self.assertIn(pattern, ignores)

    def test_stage_records_are_utf8(self):
        for name in ("STAGE_CURRENT.md", "HANDOFF.md", "docs/stages/00/evidence.md"):
            with self.subTest(name=name):
                content = (ROOT / name).read_text(encoding="utf-8-sig")
                self.assertNotIn(chr(0xfffd), content)
                self.assertNotIn(chr(0xe2) + chr(0x20ac), content)

    def test_architecture_graph(self):
        adr = (ROOT / "docs/decisions/0001-architecture.md").read_text(encoding="utf-8")
        graph = re.search(r"```mermaid\s+(.*?)```", adr, re.DOTALL)
        self.assertIsNotNone(graph)
        edges = re.findall(r"^\s*(\w+)(?:\[.*?\])? --> (\w+)(?:\[.*?\])?\s*$",
                           graph.group(1), re.MULTILINE)
        self.assertIn(("Supervisor", "Workers"), edges)
        self.assertIn(("Broker", "Provider"), edges)
        self.assertFalse(any(a == "Workers" and b == "Provider" for a, b in edges))
        dependencies = {}
        for caller, dependency in edges:
            dependencies.setdefault(caller, set()).add(dependency)
        self.assertEqual(len(tuple(TopologicalSorter(dependencies).static_order())),
                         len(set(dependencies).union(*(set(v) for v in dependencies.values()))))


if __name__ == "__main__":
    unittest.main()
