#!/usr/bin/python
# coding=utf-8
"""Gate: every Python example in the standards binds to the live API.

pythontk's ``DocAudit`` checks each fenced Python block of every page under ``docs/``
against the live objects: the block parses, every attribute chain rooted in a known
name resolves and every keyword binds where the call is rooted so. The standards show
pythontk's own classes by their bare names (``StatusBadge``, ``Operation``), so those
are roots here: a renamed method or parameter fails this, not a reader.
"""
import re
import unittest
from pathlib import Path

DOCS = sorted((Path(__file__).resolve().parents[1] / "docs").rglob("*.md"))
WORKSPACE = Path(__file__).resolve().parents[2]
QA = Path(__file__).resolve().parents[1] / "docs" / "design" / "QA.md"


class TestDocExamples(unittest.TestCase):
    def test_the_docs_are_found(self):
        self.assertGreater(len(DOCS), 1, "no docs found: the gate would pass on nothing")

    def test_every_example_binds_to_the_live_api(self):
        import pythontk
        from pythontk import DocAudit

        roots = {"ptk": pythontk, "pythontk": pythontk, "StatusBadge": pythontk.StatusBadge, "Operation": pythontk.Operation}
        for path in DOCS:
            with self.subTest(doc=path.name):
                problems = DocAudit.audit_markdown(path.read_text(encoding="utf-8"), roots)
                self.assertEqual(problems, [], f"{path.name}: stale examples:\n" + "\n".join(problems))


class TestQaPage(unittest.TestCase):
    """QA.md lists every check, diagnostic and report: each name in its tables is public, and one of
    mayatk's is blendertk's too unless its row says Maya."""

    PACKAGES = {"ptk": "pythontk", "uitk": "uitk", "mtk": "mayatk"}

    @staticmethod
    def names(text: str) -> list:
        """``(root, name, in Maya alone)`` for each name in a table of *text*."""
        rows = [line for line in text.splitlines() if line.startswith("|")]
        return [
            (root, name, bool(maya))
            for line in rows
            for root, name, maya in re.findall(r"`(ptk|uitk|mtk)\.([\w.]+)`( \(Maya\))?", line)
        ]

    def public(self, package: str) -> set:
        """Every public qualified name of *package*, and each without its first part."""
        from pythontk import ApiSurface

        try:
            surface = ApiSurface.read(WORKSPACE / package / package)
        except FileNotFoundError:
            self.skipTest(f"{package} is not beside this repo")
        full = {getattr(item, "qualname", item.name) for _, item in surface.symbols()}
        return full | {name.split(".", 1)[1] for name in full if "." in name}

    def test_every_name_listed_is_public(self):
        listed = self.names(QA.read_text(encoding="utf-8"))
        self.assertGreater(len(listed), 20, "no names read: the test would pass on nothing")
        public = {package: self.public(package) for package in (*self.PACKAGES.values(), "blendertk")}
        for root, name, maya in listed:
            packages = [self.PACKAGES[root]] + (["blendertk"] if root == "mtk" and not maya else [])
            name = name[len("testing.") :] if name.startswith("testing.") else name
            for package in packages:
                with self.subTest(name=name, package=package):
                    self.assertIn(name, public[package])

    def test_a_name_that_is_gone_is_found(self):
        listed = self.names("| `mtk.compare_shape` (Maya) | x |\n| `ptk.NoSuchCheck` | y |\nnot a row `ptk.Other`")
        self.assertEqual(listed, [("mtk", "compare_shape", True), ("ptk", "NoSuchCheck", False)])
        self.assertNotIn("NoSuchCheck", self.public("pythontk"))


if __name__ == "__main__":
    unittest.main()
