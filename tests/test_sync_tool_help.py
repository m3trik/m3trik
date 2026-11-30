#!/usr/bin/python
# coding=utf-8
"""Tests for sync_tool_help.py: a tool guide's help block is its panel's help, generated, never retyped."""

import os
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
WORKSPACE = SCRIPTS.parent.parent
sys.path.insert(0, str(SCRIPTS))
_path = str(WORKSPACE / "pythontk")
if os.path.isdir(_path) and _path not in sys.path:
    sys.path.insert(0, _path)

import sync_tool_help as sth  # noqa: E402

PANEL = '''from tentacle import DOCS_BASE_URL, Slots


class LightRigSlots(Slots):
    HELP_SPEC = {
        "title": "Light Rigs",
        "body": "Saves a scene's lights as a <b>rig</b> in its {group}.",
        "steps": ["Pick a rig.", "Press <b>Apply</b>."],
    }
    HELP_TERMS = {"group": "rig group"}
    DOCS_URL = DOCS_BASE_URL + "docs/tools/light_rig.md"
'''
GUIDE = """# Light Rigs

![Light Rigs at work](images/light_rig.gif)

<!-- help:light_rig -->
<!-- /help:light_rig -->

## What sets it apart
"""


class SyncToolHelpTest(unittest.TestCase):
    def setUp(self):
        self._folder = tempfile.TemporaryDirectory()
        self.root = Path(self._folder.name)
        package = self.root / "tentacle" / "tentacle"
        (package / "slots" / "tools").mkdir(parents=True)
        (package / "__init__.py").write_text('DOCS_BASE_URL = "https://github.com/m3trik/tentacle/blob/main/"\n')
        self.panel = package / "slots" / "tools" / "light_rig.py"
        self.panel.write_text(PANEL)
        self.guide = self.root / "tentacle" / "docs" / "tools" / "light_rig.md"
        self.guide.parent.mkdir(parents=True)
        self.guide.write_text(GUIDE)

    def tearDown(self):
        self._folder.cleanup()

    def test_the_guide_shares_the_panels_help_and_a_second_run_changes_nothing(self):
        wanted, failing, reported = sth.plan(self.root)
        self.assertEqual(failing, [])
        text = wanted[self.guide]
        self.assertIn(sth.GENERATED, text)
        self.assertIn("Saves a scene's lights as a **rig** in its rig group.\n\n1. Pick a rig.\n2. Press **Apply**.\n", text)
        self.assertNotIn("**Light Rigs**", text, "the card's title is the guide's own heading, not repeated")
        self.assertEqual(reported, [])
        self.guide.write_text(text)
        self.assertEqual(sth.plan(self.root)[0], {}, "a guide in step needs no write")

    def test_a_changed_card_is_drift(self):
        self.guide.write_text(sth.plan(self.root)[0][self.guide])
        self.panel.write_text(PANEL.replace("Pick a rig.", "Pick a rig in the dropdown."))
        wanted = sth.plan(self.root)[0]
        self.assertIn("Pick a rig in the dropdown.", wanted[self.guide])

    def test_what_cannot_be_shared_fails_the_check(self):
        # A spec built at run time cannot be read without importing the panel: it fails, never guessed.
        self.panel.write_text(PANEL.replace('"Pick a rig."', 'f"Pick a {1} rig."'))
        _, failing, _ = sth.plan(self.root)
        self.assertTrue(any("not a literal" in line for line in failing), failing)
        # A block naming no panel, and a tag with no markdown form, fail the check.
        self.panel.write_text(PANEL.replace("<b>rig</b>", "<span style='color:red'>rig</span>"))
        self.guide.write_text(GUIDE + "\n<!-- help:nothing -->\n<!-- /help:nothing -->\n")
        _, failing, _ = sth.plan(self.root)
        self.assertTrue(any("names no panel" in line for line in failing), failing)
        self.assertTrue(any("span" in line for line in failing), failing)

    def test_a_docs_url_that_names_no_guide_fails_the_check(self):
        """Bug: a DOCS_URL that did not parse (a mistyped owner) read as none, a note, and its guide went unchecked.
        Fixed: 2026-11-29."""
        mistyped = '"https://github.com/m3trk/tentacle/blob/main/docs/tools/light_rig.md"'
        self.panel.write_text(PANEL.replace('DOCS_BASE_URL + "docs/tools/light_rig.md"', mistyped))
        _, failing, reported = sth.plan(self.root)
        self.assertTrue(any("light_rig: its DOCS_URL" in line and "m3trk/" in line for line in failing), failing)
        self.assertEqual(reported, [])
        self.panel.write_text(PANEL.replace('    DOCS_URL = DOCS_BASE_URL + "docs/tools/light_rig.md"\n', ""))
        _, failing, reported = sth.plan(self.root)
        self.assertEqual(failing, [])
        self.assertTrue(any("light_rig: no DOCS_URL" in line for line in reported), reported)

    def test_a_panel_in_its_tools_private_folder_is_named_for_the_tool(self):
        """``slots/tools/_light_rig/header_menu.py`` is the Light Rigs panel's: the folder names it, not the module
        (the Shot Manifest's help sits there)."""
        private = self.panel.parent / "_light_rig"
        private.mkdir()
        (private / "header_menu.py").write_text(PANEL.replace("class LightRigSlots(Slots)", "class HeaderMenuMixin"))
        self.panel.unlink()
        self.assertEqual([panel.tool for panel in sth.panels(self.root)], ["light_rig"])

    def test_the_check_names_the_generator_only_for_what_it_writes(self):
        import contextlib
        import io as _io
        from unittest import mock

        guide = sth.plan(self.root)[0][self.guide]
        self.guide.write_text(guide)
        long_card = PANEL.replace('"Pick a rig."', '"' + "word " * 160 + '"')
        self.panel.write_text(long_card)
        self.guide.write_text(sth.plan(self.root)[0].get(self.guide, guide))
        out = _io.StringIO()
        with mock.patch.object(sth, "WORKSPACE", self.root), contextlib.redirect_stdout(out):
            self.assertEqual(sth.main(["--check"]), 1)
        self.assertIn("FAIL", out.getvalue())
        self.assertNotIn("Run: python", out.getvalue(), "the generator cannot fix a card too long")
        self.panel.write_text(PANEL)
        out = _io.StringIO()
        with mock.patch.object(sth, "WORKSPACE", self.root), contextlib.redirect_stdout(out):
            self.assertEqual(sth.main(["--check"]), 1)
        self.assertIn("DRIFT", out.getvalue())
        self.assertIn("Run: python", out.getvalue())

    def test_a_tool_list_needs_its_packages_categories(self):
        """The list is every tool by category, so one whose package declares none cannot be drawn."""
        index = self.guide.parent / "README.md"
        index.write_text("# Tools\n\n<!-- help:index -->\n<!-- /help:index -->\n")
        wanted, failing, _ = sth.plan(self.root)
        self.assertNotIn(index, wanted)
        self.assertTrue(any("declares no CATEGORIES" in line for line in failing), failing)

    def _categorized(self, table: str) -> Path:
        """A second panel with no guide, the package's category *table*, and an empty index; the index's path."""
        tools = self.panel.parent
        second = PANEL.replace("LightRigSlots", "TubeRigSlots").replace("Light Rigs", "Tube Rig")
        (tools / "tube_rig.py").write_text(second.replace('    DOCS_URL = DOCS_BASE_URL + "docs/tools/light_rig.md"\n', ""))
        (tools / "__init__.py").write_text(table)
        index = self.guide.parent / "README.md"
        index.write_text("# Tools\n\n<!-- help:index -->\n<!-- /help:index -->\n")
        return index

    def test_a_package_with_categories_lists_every_tool_under_its_heading(self):
        """The whole list, never the guides alone: each tool by its card under its category, in the table's order,
        its guide linked where it has one, and a tool whose card is computed by its row's own title and sentence."""
        index = self._categorized(
            "CATEGORIES = {\n"
            '    "Rigging": ("tube_rig",),\n'
            '    "Lighting": (("dcc_bridge", "DCC Bridge", "Sends the selection to the <b>other</b> DCC."), "light_rig"),\n'
            "}\n"
        )
        (self.panel.parent / "dcc_bridge.py").write_text("class DccBridgeSlots:\n    pass\n")
        wanted, failing, _ = sth.plan(self.root)
        self.assertEqual(failing, [])
        self.assertIn(
            "## Rigging\n\n"
            "- **Tube Rig**: Saves a scene's lights as a **rig** in its rig group.\n\n"
            "## Lighting\n\n"
            "- **DCC Bridge**: Sends the selection to the **other** DCC.\n"
            "- [Light Rigs](light_rig.md): Saves a scene's lights as a **rig** in its rig group.\n"
            "<!-- /help:index -->",
            wanted[index],
        )

    def test_a_category_table_that_disagrees_with_the_panels_fails_the_check(self):
        """A tool left out of the list is the drift this guards: a new panel must take a category to pass."""
        self._categorized(
            "CATEGORIES = {\n"
            '    "Lighting": ("light_rig", "light_rig", "gone", ("light_rig", "Light Rigs", "Said twice.")),\n'
            "}\n"
        )
        failing = " | ".join(sth.plan(self.root)[1])
        self.assertIn("tube_rig: in no category", failing)
        self.assertIn("light_rig: named more than once", failing)
        self.assertIn("gone: no panel declares a card of that name", failing)
        self.assertIn("light_rig: its panel declares its card", failing)

    def test_a_package_with_categories_fails_without_its_tool_list(self):
        """Bug: the category gate ran only inside the list's block, so a README without one, or no README, let a
        tool in no category pass. Fixed: 2026-11-29."""
        index = self._categorized('CATEGORIES = {"Lighting": ("light_rig",)}\n')
        for text in ("# Tools\n", None):
            if text is None:
                index.unlink()
            else:
                index.write_text(text)
            with self.subTest(index="missing" if text is None else "no block"):
                failing = " | ".join(sth.plan(self.root)[1])
                self.assertIn("declares CATEGORIES", failing)

    def test_a_computed_cards_row_names_a_panel_module(self):
        """Bug: a ``(tool, title, sentence)`` row was never checked against a panel, so it outlived its tool.
        Fixed: 2026-11-29. Its module must exist beside the table, as ``dcc_bridge.py`` does."""
        table = 'CATEGORIES = {"Lighting": (("dcc_bridge", "DCC Bridge", "Sends."), "light_rig", "tube_rig")}\n'
        self._categorized(table)
        self.assertIn("dcc_bridge: no panel module", " | ".join(sth.plan(self.root)[1]))
        (self.panel.parent / "dcc_bridge.py").write_text("class DccBridgeSlots:\n    pass\n")
        self.assertEqual(sth.plan(self.root)[1], [])

    def test_a_row_or_card_it_cannot_draw_is_named_never_a_crash(self):
        """Bug: a spec key ``fmt`` lacks raised an uncaught TypeError, a row of the wrong length an unpacking error,
        and a list line's error named no tool. Fixed: 2026-11-29."""
        self._categorized('CATEGORIES = {"Lighting": (("dcc_bridge", "DCC Bridge"), "light_rig", "tube_rig")}\n')
        (self.panel.parent / "dcc_bridge.py").write_text("class DccBridgeSlots:\n    pass\n")
        self.panel.write_text(PANEL.replace('"title": "Light Rigs",', '"title": "Light Rigs", "bogus": "y",'))
        failing = " | ".join(sth.plan(self.root)[1])
        self.assertIn("light_rig: ", failing)
        self.assertIn("bogus", failing)
        self.assertIn("dcc_bridge: a computed card's row is (tool, title, sentence)", failing)

    def test_a_list_line_ends_at_the_first_sentence_outside_a_tag(self):
        """Bug: the cut split inside a tag (``Run <b>pack. now</b>`` wrote ``Run **pack.``). Fixed: 2026-11-29."""
        self.panel.write_text(PANEL.replace(
            "Saves a scene's lights as a <b>rig</b> in its {group}.",
            "Run <b>pack. now</b> first. Then more.",
        ))
        index = self._categorized('CATEGORIES = {"Lighting": ("light_rig", "tube_rig")}\n')
        self.assertIn("- [Light Rigs](light_rig.md): Run **pack. now** first.\n", sth.plan(self.root)[0][index])

    def test_a_card_over_a_glance_fails_the_check(self):
        """Every card is a glance since 2026-11-29: one grown past it fails, where it was only said."""
        self.assertFalse(any("words" in line for line in sth.plan(self.root)[1]))
        long = " ".join(["word"] * (sth.CARD_WORDS + 1))
        self.panel.write_text(PANEL.replace('"Pick a rig."', '"%s"' % long))
        failing = sth.plan(self.root)[1]
        self.assertTrue(any("its card is" in line and "words" in line for line in failing), failing)

    def test_a_guide_off_the_template_fails_the_check(self):
        """Every linked guide is on the template since 2026-11-29: its title, its block and its length are held."""
        self.guide.write_text(GUIDE.replace("# Light Rigs", "# Light rigs: swap and restore"))
        self.assertTrue(any("is not its card's" in line for line in sth.plan(self.root)[1]))
        self.guide.write_text(GUIDE.replace("<!-- help:light_rig -->\n<!-- /help:light_rig -->\n", ""))
        self.assertTrue(any("no <!-- help:light_rig --> block" in line for line in sth.plan(self.root)[1]))
        self.guide.write_text(GUIDE + "\n".join(["Line."] * sth.GUIDE_LINES))
        self.assertTrue(any("lines (the template's guide" in line for line in sth.plan(self.root)[1]))
        # A panel with no guide is only said: most panels have none, their card is their help.
        self.panel.write_text(PANEL.replace('    DOCS_URL = DOCS_BASE_URL + "docs/tools/light_rig.md"\n', ""))
        failing, reported = sth.plan(self.root)[1:]
        self.assertFalse(any("DOCS_URL" in line for line in failing), failing)
        self.assertTrue(any("no DOCS_URL" in line for line in reported), reported)


if __name__ == "__main__":
    unittest.main()
