"""Tests for sync_doc_blocks.py: an embedded passage is its owner's section, re-pointed for where it lands, and a
package table is the packages' maps (DOCS_STANDARD section 8, *Declared once*)."""

import re
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

import sync_doc_blocks as blocks  # noqa: E402

GUIDE = """# Pkg user guide

What this page covers.

## Quick start

```bash
pip install pkg
```

Then read [the tools](tools/README.md).

---

## Links
"""


class TestEmbeds(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.ws = Path(self._td.name)
        self.repo = self.ws / "pkg"
        (self.repo / ".git").mkdir(parents=True)
        (self.repo / "docs" / "tools").mkdir(parents=True)
        (self.repo / "docs" / "tools" / "README.md").write_text("# Tools\n", encoding="utf-8")
        (self.repo / "docs" / "USER_GUIDE.md").write_text(GUIDE, encoding="utf-8")

    def tearDown(self):
        self._td.cleanup()

    def _page(self, rel: str, body: str) -> Path:
        page = self.repo / rel
        page.parent.mkdir(parents=True, exist_ok=True)
        page.write_text(f"# Pkg\n\n## Install\n\n<!-- embed:docs/USER_GUIDE.md#quick-start -->\n{body}<!-- /embed -->\n", encoding="utf-8")
        return page

    def test_a_stale_copy_is_rewritten_to_the_owners_section(self):
        page = self._page("docs/OTHER.md", "pip install pkg==0.1\n")
        wanted, failing = blocks.plan(self.ws)
        self.assertEqual(failing, [])
        text = wanted[page]
        self.assertIn("pip install pkg\n```", text)
        self.assertNotIn("0.1", text)
        self.assertNotIn("## Quick start", text, "the copy is the section's body, not its heading")
        self.assertNotIn("---", text.split("<!-- /embed -->")[0].split("-->", 2)[2], "a closing divider is the page's")

    def test_a_copy_in_sync_asks_for_nothing(self):
        page = self._page("docs/OTHER.md", "x\n")
        wanted, _ = blocks.plan(self.ws)
        page.write_text(wanted[page], encoding="utf-8")
        self.assertEqual(blocks.plan(self.ws), ({}, []))

    def test_a_hand_edit_in_the_copy_is_drift(self):
        page = self._page("docs/OTHER.md", "x\n")
        wanted, _ = blocks.plan(self.ws)
        page.write_text(wanted[page].replace("pip install pkg", "pip install pkg --pre"), encoding="utf-8")
        self.assertIn(page, blocks.plan(self.ws)[0])

    def test_links_are_re_pointed_for_where_the_copy_lands(self):
        page = self._page("NOTES.md", "x\n")
        wanted, _ = blocks.plan(self.ws)
        self.assertIn("[the tools](docs/tools/README.md)", wanted[page])

    def test_on_the_front_page_links_are_absolute(self):
        (self.repo / "pyproject.toml").write_text('[project]\nname = "pkg"\nreadme = "docs/README.md"\n', encoding="utf-8")
        page = self._page("docs/README.md", "x\n")
        wanted, _ = blocks.plan(self.ws)
        self.assertIn("[the tools](https://github.com/m3trik/pkg/blob/main/docs/tools/README.md)", wanted[page])

    def _front(self, **replaced: str) -> Path:
        """A front page embedding the guide's quick start, its text edited as *replaced* says."""
        (self.repo / "pyproject.toml").write_text('[project]\nname = "pkg"\nreadme = "docs/README.md"\n', encoding="utf-8")
        guide = GUIDE.replace(replaced["old"], replaced["new"])
        (self.repo / "docs" / "USER_GUIDE.md").write_text(guide, encoding="utf-8")
        return self._page("docs/README.md", "x\n")

    def test_on_the_front_page_an_image_shows_and_a_sibling_repos_page_is_its_own(self):
        page = self._front(old="Then read", new="![Shot](images/a.gif) and [the twin](../../twin/docs/x.md). Then read")
        text = blocks.plan(self.ws)[0][page]
        self.assertIn("![Shot](https://raw.githubusercontent.com/m3trik/pkg/main/docs/images/a.gif)", text)
        self.assertIn("[the twin](https://github.com/m3trik/twin/blob/main/docs/x.md)", text)

    def test_on_the_front_page_a_link_out_of_the_workspace_fails_by_name(self):
        self._front(old="(tools/README.md)", new="(../../../away.md)")
        wanted, failing = blocks.plan(self.ws)
        self.assertEqual(wanted, {})
        self.assertIn("away.md", "\n".join(failing))

    def test_a_marker_spaced_otherwise_fails(self):
        page = self.repo / "docs" / "OTHER.md"
        page.write_text("# x\n\n<!--embed:docs/USER_GUIDE.md#quick-start-->\nold\n<!--/embed-->\n", encoding="utf-8")
        self.assertIn("malformed marker", "\n".join(blocks.plan(self.ws)[1]))

    def test_a_section_that_is_not_there_fails(self):
        page = self.repo / "docs" / "OTHER.md"
        page.write_text("<!-- embed:docs/USER_GUIDE.md#install -->\nx\n<!-- /embed -->\n", encoding="utf-8")
        failing = blocks.plan(self.ws)[1]
        self.assertTrue(any("#install" in f for f in failing), failing)

    def test_an_unclosed_marker_fails_and_one_in_code_is_no_marker(self):
        page = self.repo / "docs" / "OTHER.md"
        page.write_text("Write `<!-- embed:a.md#b -->` to embed.\n\n<!-- embed:docs/USER_GUIDE.md#quick-start -->\nx\n", encoding="utf-8")
        failing = blocks.plan(self.ws)[1]
        self.assertEqual(len(failing), 1, failing)
        self.assertIn("has no <!-- /embed -->", failing[0])


class TestMaps(unittest.TestCase):
    """A library page's What's in it is its subpackages' maps: each docstring's first paragraph, each page it names
    by title linked (DOCS_STANDARD section 5, *Package map*)."""

    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.ws = Path(self._td.name)
        self.repo = self.ws / "pkg"
        (self.repo / ".git").mkdir(parents=True)
        (self.repo / "pyproject.toml").write_text('[project]\nname = "pkg"\nreadme = "docs/README.md"\n', encoding="utf-8")
        for rel, doc in {
            "pkg/__init__.py": "The root.",
            "pkg/b_utils/__init__.py": "Beta: ``Beta`` and :mod:`.gamma`,\nfolded on two lines.\n\n- ``Beta``: the body.",
            "pkg/a_utils/__init__.py": "Alpha: the shot sequencer's engine.",
            "pkg/a_utils/deep/__init__.py": "Deep: below alpha.",
            "pkg/_private/__init__.py": "Internal.",
        }.items():
            (self.repo / rel).parent.mkdir(parents=True, exist_ok=True)
            (self.repo / rel).write_text(f'"""{doc}"""\n', encoding="utf-8")
        tools = self.ws / "tentacle" / "docs" / "tools"
        tools.mkdir(parents=True)
        (self.ws / "tentacle" / ".git").mkdir()
        (tools / "shot_sequencer.md").write_text("# Shot Sequencer\n", encoding="utf-8")

    def tearDown(self):
        self._td.cleanup()

    def _page(self, name: str = "pkg", body: str = "x\n") -> Path:
        page = self.repo / "docs" / "README.md"
        page.parent.mkdir(parents=True, exist_ok=True)
        page.write_text(f"# pkg\n\n## What's in it\n\n<!-- map:{name} -->\n{body}<!-- /map -->\n", encoding="utf-8")
        return page

    def test_each_public_subpackage_is_a_row_of_its_first_paragraph(self):
        page = self._page()
        wanted, failing = blocks.plan(self.ws)
        self.assertEqual(failing, [])
        rows = [line for line in wanted[page].splitlines() if line.startswith("| `")]
        self.assertEqual(rows[1], "| `b_utils` | Beta: `Beta` and `gamma`, folded on two lines |")
        self.assertEqual(len(rows), 2, "a private package and a deeper one are no rows of their own")

    def test_a_page_the_line_names_by_its_title_is_linked(self):
        page = self._page()
        row = next(line for line in blocks.plan(self.ws)[0][page].splitlines() if "`a_utils`" in line)
        self.assertIn("[shot sequencer](https://github.com/m3trik/tentacle/blob/main/docs/tools/shot_sequencer.md)", row)

    def test_another_repos_one_word_title_links_only_an_item_of_its_own(self):
        """Bug: a tool titled with a common word was linked wherever the word stood, so "Channel packing" opened the
        Channels tool and "the MASH bridge" the Bridge tool. Fixed: 2026-12-10."""
        for tool in ("bridge", "channels"):
            (self.ws / "tentacle" / "docs" / "tools" / f"{tool}.md").write_text(f"# {tool.title()}\n", encoding="utf-8")
        own = self.repo / "docs" / "reference" / "gadgets.md"
        own.parent.mkdir(parents=True)
        own.write_text("# Gadgets\n", encoding="utf-8")
        page = self._page()
        package = self.repo / "pkg" / "a_utils" / "__init__.py"

        def row(doc: str) -> str:
            package.write_text(f'"""{doc}"""\n', encoding="utf-8")
            return next(line for line in blocks.plan(self.ws)[0][page].splitlines() if "`a_utils`" in line)

        for doc in ("Channel packing, the MASH bridge", "The bridge rig", "A bridge"):
            self.assertNotIn("](", row(doc), doc)
        self.assertIn("gadgets.md", row("Its gadgets by name"), "a repo's own page is its own word")
        for doc in ("Bridge, x", "x, bridge", "x (bridge, y)", "x, bridge (y)", "x and bridge; y", "bridges"):
            self.assertIn("/bridge.md)", row(doc), doc)

    def test_the_marker_may_name_its_rows(self):
        page = self._page("pkg:a_utils/*,b_utils")
        rows = [line for line in blocks.plan(self.ws)[0][page].splitlines() if line.startswith("| `")]
        self.assertEqual([r.split("`")[1] for r in rows], ["a_utils/deep", "b_utils"])

    def test_a_hand_edit_is_drift_and_a_missing_package_fails(self):
        page = self._page()
        page.write_text(blocks.plan(self.ws)[0][page].replace("Beta:", "Bets:"), encoding="utf-8")
        self.assertIn(page, blocks.plan(self.ws)[0])
        self._page("pkg:nothing_here")
        self.assertTrue(any("nothing_here" in f for f in blocks.plan(self.ws)[1]))


class TestMarkers(unittest.TestCase):
    def test_a_close_with_nothing_open_fails(self):
        with self.assertRaises(blocks.BlockError):
            blocks.markers("<!-- /help:x -->", "help", "page")

    def test_pairs_are_found_outside_fences(self):
        text = "```\n<!-- diagram:a -->\n```\n<!-- diagram:b -->\nold\n<!-- /diagram:b -->\n"
        self.assertEqual([name for _, _, name in blocks.markers(text, "diagram", "page")], ["b"])

    def test_a_stray_backtick_hides_no_marker_past_its_paragraph(self):
        text = "A lone ` here.\n\n<!-- help:a -->\nold\n<!-- /help:a -->\n\nAnd ` there.\n"
        self.assertEqual([name for _, _, name in blocks.markers(text, "help", "page")], ["a"])
        self.assertEqual(blocks.markers("``<!-- help:a -->``\n", "help", "page"), [])

    def test_a_name_outside_the_kinds_pattern_is_malformed(self):
        with self.assertRaisesRegex(blocks.BlockError, "malformed marker"):
            blocks.markers("<!-- diagram:One -->\n<!-- /diagram:One -->", "diagram", "page", names=re.compile("[a-z]+"))


if __name__ == "__main__":
    unittest.main()
