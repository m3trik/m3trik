#!/usr/bin/python
# coding=utf-8
"""Tests for scripts/american_spelling.py and the count the English gate holds with it:
which words are British, where a reader finds one (prose, never a name), what the fix
writes, and that a file may never hold more of them than were frozen for it.
"""
import io
import json
import os
import subprocess
import sys
import tempfile
import textwrap
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import american_spelling as sp  # noqa: E402
import check_english_only as gate  # noqa: E402


def swaps(rel: str, text: str) -> list:
    """``(category, old, new)`` for each finding in *text*, read as the file *rel*."""
    return [(category, old, new) for _, category, old, new in sp.convert(rel, textwrap.dedent(text))[0]]


def fixed(rel: str, text: str, strings: bool = False) -> str:
    return sp.convert(rel, textwrap.dedent(text), sp.SAFE + (sp.STRINGS if strings else ()))[1]


class TestTheWords(unittest.TestCase):
    def test_a_british_form_has_its_american_one_in_the_case_it_was_written(self):
        cases = {
            "colour": "color", "Behaviour": "Behavior", "GREY": "GRAY", "centred": "centered",
            "cancelled": "canceled", "modelling": "modeling", "organisation": "organization",
            "analyse": "analyze", "licence": "license", "metres": "meters", "colourise": "colorize",
        }
        for british, american in cases.items():
            with self.subTest(word=british):
                self.assertEqual(sp.american(british), american)

    def test_a_prefixed_or_compound_form_is_found_too(self):
        # Prose wrote these where the gate saw none (uitk's row tags, its color editor).
        cases = {"recoloured": "recolored", "Recolour": "Recolor", "recolouring": "recoloring",
                 "colourways": "colorways", "colourway": "colorway"}
        for british, american in cases.items():
            with self.subTest(word=british):
                self.assertEqual(sp.american(british), american)

    def test_a_word_american_keeps_is_no_finding(self):
        for word in ("analysis", "emphasis", "promise", "precise", "otherwise", "color", "exercise", "Polaris",
                     "kidnapped", "worshipped", "worshipper"):
            with self.subTest(word=word):
                self.assertIsNone(sp.american(word))

    def test_the_our_family_takes_ize_in_every_form(self):
        cases = {
            "colourising": "colorizing", "colourised": "colorized", "colourisation": "colorization",
            "colourisations": "colorizations", "colouriser": "colorizer", "vapourising": "vaporizing",
            "vapourise": "vaporize", "colourist": "colorist",
        }
        for british, american in cases.items():
            with self.subTest(word=british):
                self.assertEqual(sp.american(british), american)

    def test_an_american_form_is_whole(self):
        # A swap is made once: what it writes is never British itself, or half converted.
        for british, american in sp.TABLE.items():
            with self.subTest(word=british):
                self.assertNotIn(american, sp.TABLE)
                self.assertFalse([stem for stem in sp._OUR if stem in american])

    def test_a_word_in_mixed_case_is_a_name(self):
        self.assertIsNone(sp.american("setColour"))


class TestPython(unittest.TestCase):
    SOURCE = '''
        def paint(colour, mode="grey"):
            """Paint in the colour given; `colour` names the swatch."""
            # the grey level is normalised first
            table = {"colour": colour}
            if mode == "grey level":
                raise ValueError("Unrecognised mode: use a colour name")
            return table.get("the centre")
    '''

    def test_prose_is_found_by_its_kind(self):
        self.assertEqual(
            swaps("a.py", self.SOURCE),
            [("comment", "normalised", "normalized"), ("prose", "Unrecognised", "Unrecognized")],
        )

    def test_a_name_is_never_a_finding(self):
        # ``colour`` is a parameter here, so the docstring's and the message's mention of it
        # stay with the code; a key, a compared string and a looked-up one are names too,
        # and ``"grey"`` is a mode's value, so the comment that mentions it keeps it.
        found = [old for _, old, _ in swaps("a.py", self.SOURCE)]
        self.assertNotIn("colour", found)
        self.assertNotIn("centre", found)
        self.assertNotIn("grey", found)
        self.assertEqual(swaps("a.py", 'LABEL = "colour"\n'), [], "one word is a key")

    def test_a_word_quoted_or_spelled_by_another_api_is_a_name(self):
        # A word alone in quotes is a value, or the word itself; a literal that runs over a
        # line is still one literal; an operator's result is spelled as its API spells it;
        # a string of one word names something, and a comment that mentions it keeps it.
        source = '''
            def summary(rows):
                """One row each: ``{"region",
                "brightness", "colour"}``; the key "colour" holds the colour words.

                A second paragraph on the colour.
                """
                # the operator returns {'CANCELLED'}, and CANCELLED passes the key through
                state = rows["grey"]  # the grey row, the centre one
                return state
        '''
        self.assertEqual(
            swaps("a.py", source),
            [("doc", "colour", "color"), ("doc", "colour", "color"), ("comment", "centre", "center")],
        )
        self.assertIn('"brightness", "colour"}``; the key "colour" holds the color words.', fixed("a.py", source))

    def test_code_in_prose_is_left_as_written(self):
        # A flag, an assignment, and an example with the output under it are code.
        source = '''
            def paint(swatch):
                """Paint the swatch.

                Pass --no-colour to skip it; colour = pick() chooses one.

                    >>> paint("the grey swatch",
                    ...       "the centre one")
                    'a colour name'

                The colour is returned.
                """
                # run it with --no-colour, or set centre = (0, 0)
        '''
        self.assertEqual(swaps("a.py", source), [("doc", "colour", "color")])
        self.assertIn("The color is returned.", fixed("a.py", source))

    def test_a_form_feed_or_a_line_separator_moves_no_edit(self):
        # Neither ends a line for the tokenizer, so neither may move where an edit lands.
        for gap in ("\x0c\n", 'y = "a\u2028b"\n', "# \x1c\x1d\x85\n"):
            with self.subTest(gap=gap):
                source = f"x = 1\n{gap}# the colour\nz = 2\n"
                self.assertEqual(sp.convert("a.py", source, sp.SAFE)[1], f"x = 1\n{gap}# the color\nz = 2\n")
        self.assertEqual(sp.convert("docs/a.md", "one\x0ctwo\n\nthe colour\n")[0], [(3, "md", "colour", "color")])

    def test_prose_in_an_f_string_is_found_by_every_python(self):
        # Python 3.12 reads an f-string in parts; 3.11 as one string. One count for both:
        # a field is code, and the words of an f-string inside a field are prose again.
        source = '''
            def refuse(name, swatch):
                raise ValueError(f"Unrecognised colour for {name}: {swatch.grey!r} is no {f'{name} grey'} one")
        '''
        self.assertEqual([old for _, old, _ in swaps("a.py", source)], ["Unrecognised", "colour", "grey"])
        self.assertIn('f"Unrecognized color for {name}:', fixed("a.py", source, strings=True))

    def test_the_fix_writes_comments_and_docstrings_and_leaves_strings(self):
        source = '''
            def blur(radius):
                """Blur to the neighbouring pixels' average."""
                print("the centre of the blur")  # a centred kernel
        '''
        new = fixed("a.py", source)
        self.assertIn("neighboring pixels", new)
        self.assertIn("# a centered kernel", new)
        self.assertIn('"the centre of the blur"', new, "a string is behavior: only --strings swaps it")
        self.assertIn('"the center of the blur"', fixed("a.py", source, strings=True))

    def test_a_file_whose_british_words_are_all_names_is_not_tokenized(self):
        source = 'def paint(colour):\n    """Paint it."""\n    return {"colour": colour}  # the colour given\n'
        with mock.patch.object(sp.tokenize, "generate_tokens", side_effect=AssertionError("tokenized")):
            self.assertEqual(sp.convert("a.py", source, sp.SAFE), ([], source))
        # ... and the quick reader takes a quote in a comment and a hash in a string as they are.
        tricky = 'X = "# not a comment: colour_map"  # it\'s the grey one\nY = \'a "quoted" centre here\'\n'
        self.assertEqual([old for _, old, _ in swaps("a.py", tricky)], ["grey", "centre"])

    def test_a_file_that_does_not_parse_is_left_alone(self):
        source = "def broken(:\n    # the colour\n"
        self.assertEqual(sp.convert("a.py", source, sp.SAFE), ([], source))


class TestOtherFiles(unittest.TestCase):
    def test_markdown_prose_is_swapped_and_code_is_not(self):
        source = '''
            # The colour picker

            Pick a colour with `set_colour`, see [the centre](guide.md#the-colour-picker).

            ```
            colour = "grey"
            ```
            <https://example.com/colour>
        '''
        new = fixed("docs/a.md", source)
        self.assertIn("# The color picker", new)
        self.assertIn("Pick a color with `set_colour`", new)
        self.assertIn("[the center](guide.md#the-color-picker)", new, "a link's fragment follows its heading")
        self.assertIn('colour = "grey"', new)
        self.assertIn("example.com/colour", new)

    def test_a_word_a_page_quotes_is_the_word_itself(self):
        source = 'One word spelled two ways: "colour" in a guide whose panel says `color`.\n'
        self.assertEqual(sp.convert("docs/a.md", source, sp.SAFE), ([], source))

    def test_a_footnote_label_and_front_matter_are_data(self):
        source = "---\ntitle: colour\npaths: docs/colour/**\n---\n\nThe colour guide[^colour].\n\n---\n\nA grey rule.\n"
        self.assertEqual(
            sp.convert("docs/a.md", source, sp.SAFE)[1],
            source.replace("The colour guide", "The color guide").replace("A grey", "A gray"),
        )

    def test_unitys_behaviour_keeps_its_name_in_a_c_family_comment(self):
        source = "var end = Add<Light>();  // any Behaviour: its behaviour is a fade\n"
        self.assertEqual(swaps("a.cs", source), [("comment", "behaviour", "behavior")])
        self.assertEqual(swaps("a.py", "# Behaviour: a fade\n"), [("comment", "Behaviour", "Behavior")])

    def test_a_one_word_string_is_a_name_a_c_family_comment_keeps(self):
        source = 'var swatch = Find("grey"); // the grey swatch at the centre\n'
        self.assertEqual([old for _, old, _ in swaps("a.cs", source)], ["centre"])

    def test_a_block_a_generator_writes_is_its_sources_text(self):
        # A guide's help block is built from its panel's strings: swapped here, it would
        # no longer match what its generator writes.
        source = '''
            The colour guide.
            <!-- help:swatch -->
            Sets the colour of the swatch.
            <!-- /help:swatch -->
            <!-- records:begin -->
            | colour | the grey level |
            <!-- records:end -->
            <!-- a note about colour -->
            After the colour block.
        '''
        new = fixed("docs/a.md", source)
        self.assertIn("The color guide.", new)
        self.assertIn("Sets the colour of the swatch.", new)
        self.assertIn("| colour | the grey level |", new)
        self.assertIn("After the color block.", new)
        self.assertEqual(len(swaps("docs/a.md", source)), 2)

    def test_c_family_comments_are_swapped_and_a_name_in_the_code_is_kept(self):
        source = '''
            // The colour of the highlight, in metres from the centre.
            var centre = Find("the grey one");
            Debug.Log("No colour was given");
        '''
        new = fixed("a.cs", source)
        self.assertIn("// The color of the highlight, in meters from the centre.", new, "centre is a variable here")
        self.assertIn('"No colour was given"', new)
        self.assertIn('"No color was given"', fixed("a.cs", source, strings=True))
        self.assertIn('Find("the grey one")', fixed("a.cs", source, strings=True), "a looked-up string is a name")

    def test_a_panels_text_is_a_string(self):
        source = '<widget><property name="toolTip"><string>The colour of the label</string></property>'
        source += '<property name="text"><string>Colour</string></property></widget>'
        self.assertEqual(swaps("a.ui", source), [("prose", "colour", "color")])
        self.assertEqual(fixed("a.ui", source), source)
        self.assertIn("The color of the label", fixed("a.ui", source, strings=True))

    def test_a_file_that_says_it_is_generated_is_its_generators_text(self):
        source = "# The format\n\n<!-- GENERATED by sync_records.py -- do not edit -->\n\nValues are in metres.\n"
        self.assertEqual(sp.convert("docs/FORMAT.md", source, sp.SAFE), ([], source))
        self.assertEqual(len(swaps("docs/FORMAT.md", "# The format\n\nValues are in metres.\n")), 1)
        for banner in ("# Generated by sync.py. Do not edit.", "# GENERATED from the records", "// DO NOT EDIT"):
            with self.subTest(banner=banner):
                self.assertEqual(swaps("a.cs" if banner.startswith("/") else "a.py", banner + "\n# the colour\n"), [])
        # ... and a file that only speaks of generated things is read.
        self.assertEqual(len(swaps("a.py", '"""Tests for the generated records."""\n# the colour\n')), 1)

    def test_history_generated_files_and_the_words_themselves_are_not_read(self):
        for rel in ("CHANGELOG.md", "docs/CHANGELOG_2025.md", "Runtime/Records.g.cs", "ui/tools/a_ui.py",
                    "docs/archive/PLAN.md", "archive/old.py",
                    "scripts/american_spelling.py", "tests/test_american_spelling.py", "a.txt"):
            with self.subTest(rel=rel):
                self.assertFalse(sp.covered(rel))
                self.assertEqual(sp.convert(rel, "the colour\n", sp.SAFE), ([], "the colour\n"))
        self.assertTrue(sp.covered("docs/guide.md"))


class _Repo(unittest.TestCase):
    """A workspace of one git repo, ``demo``."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.workspace = Path(self._tmp.name)
        self.repo = self.workspace / "demo"
        self.repo.mkdir()
        self.git("init", "-q")
        self.baseline = self.workspace / "frozen.json"
        patcher = mock.patch.object(sp, "BASELINE", str(self.baseline))
        patcher.start()
        self.addCleanup(patcher.stop)

    def tearDown(self):
        self._tmp.cleanup()

    def git(self, *args):
        subprocess.run(
            ["git", "-C", str(self.repo), "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "core.autocrlf=false", *args],
            check=True, capture_output=True,
        )

    def write(self, rel: str, data: bytes, commit: bool = True) -> Path:
        path = self.repo / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        if commit:
            self.git("add", "-A")
            self.git("commit", "-q", "-m", "x")
        return path

    def run_main(self, module, *args) -> tuple:
        out = io.StringIO()
        with redirect_stdout(out):
            code = module.main([*args, "--workspace", str(self.workspace)])
        return code, out.getvalue()


class TestTheFix(_Repo):
    def test_a_committed_file_is_fixed_in_its_own_bytes(self):
        crlf = self.write("a.py", b"\xef\xbb\xbf# the colour\r\nX = 1\r\n")
        code, out = self.run_main(sp, "demo")
        self.assertEqual(code, 0, out)
        self.assertEqual(crlf.read_bytes(), b"\xef\xbb\xbf# the color\r\nX = 1\r\n")
        self.assertIn("swapped 1 in 1 file(s)", out)

    def test_a_file_of_mixed_line_endings_is_read_and_keeps_each_ending(self):
        mixed = self.write("a.cs", b"// the colour\r\nint x = 1;\n// the centre\r// a grey one\n")
        self.write("b.py", b'print("the colour here")\r\nX = 1\n')
        code, out = self.run_main(sp, "demo")
        self.assertEqual(code, 0, out)
        self.assertEqual(mixed.read_bytes(), b"// the color\r\nint x = 1;\n// the center\r// a gray one\n")
        self.assertEqual(json.loads(self.baseline.read_text())["demo"], {"b.py": 1})

    def test_a_file_with_an_uncommitted_change_or_under_a_skip_is_left_alone(self):
        self.write("kept.py", b"# the colour\n")
        self.write("skipped/b.py", b"# the colour\n")
        busy = self.write("busy.py", b"# the colour\n")
        busy.write_bytes(b"# the colour, and a change in flight\n")
        new = self.write("new.py", b"# the colour\n", commit=False)
        code, out = self.run_main(sp, "demo", "--skip", "skipped/*")
        self.assertEqual(code, 0, out)
        self.assertEqual((self.repo / "kept.py").read_bytes(), b"# the color\n")
        for path in (busy, new, self.repo / "skipped" / "b.py"):
            self.assertIn(b"colour", path.read_bytes(), path.name)
        self.assertEqual(json.loads(self.baseline.read_text())["demo"], {"busy.py": 1, "new.py": 1, "skipped/b.py": 1})

    def test_a_dry_run_writes_nothing(self):
        path = self.write("a.py", b"# the colour\n")
        code, out = self.run_main(sp, "demo", "--dry-run")
        self.assertEqual((code, path.read_bytes()), (0, b"# the colour\n"))
        self.assertIn("would swap 1", out)
        self.assertFalse(self.baseline.exists())

    def test_a_count_only_falls_when_it_is_refrozen(self):
        self.write("a.py", b'print("the colour here")\n')
        self.assertEqual(self.run_main(sp, "demo", "--freeze")[0], 0)
        self.write("a.py", b'print("the colour here")\nprint("a grey one")\n')
        code, out = self.run_main(sp, "demo", "--freeze")
        self.assertEqual(code, 1, out)
        self.assertIn("demo/a.py: 2 (frozen: 1)", out)
        self.assertEqual(json.loads(self.baseline.read_text())["demo"], {"a.py": 1})

    def test_a_repo_at_zero_stays_frozen_at_zero(self):
        self.write("a.py", b"X = 1\n")
        self.assertEqual(self.run_main(sp, "demo", "--freeze")[0], 0)
        self.assertEqual(json.loads(self.baseline.read_text()), {"demo": {}})
        self.write("a.py", b'print("the colour here")\n')
        code, out = self.run_main(sp, "demo", "--freeze")
        self.assertEqual(code, 1, out)
        self.assertIn("demo/a.py: 1 (frozen: 0)", out)


class TestTheGate(_Repo):
    def test_a_file_may_hold_what_was_frozen_and_no_more(self):
        self.write("a.py", b'print("the colour here")\n')
        self.baseline.write_text(json.dumps({"demo": {"a.py": 1}}), encoding="utf-8")
        code, out = self.run_main(gate, "demo")
        self.assertEqual(code, 0, out)
        self.write("a.py", b'print("the colour here")\n# the centre\n')
        code, out = self.run_main(gate, "demo")
        self.assertEqual(code, 1, out)
        self.assertIn("demo/a.py", out)
        self.assertIn("centre -> center (line 2)", out)
        self.assertIn("2 British spelling(s), 1 frozen", out)

    def test_a_damaged_baseline_is_named_not_read_as_empty(self):
        """A baseline that is not JSON read as no baseline, so the gate failed every file that holds
        a British word and never said why. Fixed: 2026-12-04"""
        self.baseline.write_text('{"demo": {"a.py": 1}', encoding="utf-8")
        with self.assertRaises(ValueError) as caught:
            sp.load_baseline(str(self.baseline))
        self.assertIn(str(self.baseline), str(caught.exception))
        # Bytes that are not UTF-8, or JSON that holds no counts, are damaged too
        # (release review: one raised a bare decode error, the other an AttributeError).
        for damaged in (b"\xff\xfe{}", b"[1, 2]", b'{"demo": [1]}'):
            with self.subTest(baseline=damaged):
                self.baseline.write_bytes(damaged)
                with self.assertRaises(ValueError) as caught:
                    sp.load_baseline(str(self.baseline))
                self.assertIn(str(self.baseline), str(caught.exception))
        # ...and the gate says so and stops (exit 2), never a traceback.
        self.write("a.py", b"# the colour\n")
        code, out = self.run_main(gate, "demo")
        self.assertEqual(code, 2, out)
        self.assertIn("not a valid baseline", out)

    def test_a_new_file_holds_none(self):
        self.write("docs/guide.md", b"Pick a colour.\n")
        code, out = self.run_main(gate, "demo")
        self.assertEqual(code, 1, out)
        self.assertIn("colour -> color (line 1)", out)
        self.assertIn("american_spelling.py demo", out, "the failure names the fix")

    def test_a_moved_file_brings_its_count_and_no_more(self):
        self.write("old/a.py", b'print("the colour here")\nprint("a grey one")\n')
        self.assertEqual(self.run_main(sp, "demo", "--freeze")[0], 0)
        self.git("mv", "old/a.py", "b.py")
        self.write("b.py", b'print("the colour here")\nprint("a grey one")\nprint("the centre one")\n')
        code, out = self.run_main(gate, "demo")
        self.assertEqual(code, 1, out)
        self.assertIn("demo/b.py: 3 British spelling(s), 0 frozen", out)
        self.write("b.py", b'print("the colour here")\nprint("a grey one")\n')
        code, out = self.run_main(gate, "demo")
        self.assertEqual(code, 0, out)
        code, out = self.run_main(sp, "demo", "--freeze")
        self.assertEqual(code, 0, out)
        self.assertEqual(json.loads(self.baseline.read_text())["demo"], {"b.py": 2})

    def test_several_repos_are_read_side_by_side_against_the_same_frozen_counts(self):
        # The whole workspace must answer inside the Stop hook's budget (measured: 29 s one
        # repo after another), so each repo is read in a process of its own. The frozen
        # counts go with the work, and the verdict and its lines are the same.
        demo, self.repo = self.repo, self.workspace / "other"
        self.repo.mkdir()
        self.git("init", "-q")
        self.write("b.py", b'print("a grey one")\n')
        self.repo = demo
        self.write("a.py", b'print("the colour here")\n')
        self.baseline.write_text(json.dumps({"demo": {"a.py": 1}, "other": {"b.py": 1}}), encoding="utf-8")
        # A read in this process fails. A forked worker (Linux) inherits the patch, so
        # the patch tells the processes apart and lets a worker's read through.
        parent, scan_repo = os.getpid(), gate.scan_repo

        def in_a_worker(*args, **kwargs):
            if os.getpid() == parent:
                raise AssertionError("read in this process")
            return scan_repo(*args, **kwargs)

        here = mock.patch.object(gate, "scan_repo", side_effect=in_a_worker)
        with here:
            code, out = self.run_main(gate, "demo", "other")
        self.assertEqual(code, 0, out)
        self.write("a.py", b'print("the colour here")\n# the centre\n')
        with here:
            code, out = self.run_main(gate, "other", "demo")
        self.assertEqual(code, 1, out)
        self.assertIn("demo/a.py: 2 British spelling(s), 1 frozen", out)
        self.assertNotIn("other/b.py", out)
        (self.workspace / "empty").mkdir()
        self.assertEqual(self.run_main(gate, "demo", "empty")[0], 2, "a folder that is no repo is no answer")

    def test_fewer_than_frozen_passes(self):
        self.write("a.py", b"X = 1\n")
        self.baseline.write_text(json.dumps({"demo": {"a.py": 3}}), encoding="utf-8")
        self.assertEqual(self.run_main(gate, "demo")[0], 0)


if __name__ == "__main__":
    unittest.main()
