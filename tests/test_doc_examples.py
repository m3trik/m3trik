#!/usr/bin/python
# coding=utf-8
"""Gate: every Python example in the standards binds to the live API.

pythontk's ``DocAudit`` checks each fenced Python block of every page under ``docs/``
against the live objects: the block parses, every attribute chain rooted in a known
name resolves and every keyword binds where the call is rooted so. The standards show
pythontk's own classes by their bare names (``StatusBadge``, ``Operation``), so those
are roots here: a renamed method or parameter fails this, not a reader.
"""
import unittest
from pathlib import Path

DOCS = sorted((Path(__file__).resolve().parents[1] / "docs").rglob("*.md"))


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


if __name__ == "__main__":
    unittest.main()
