#!/usr/bin/python
# coding=utf-8
"""Tests for check_idioms.py -- an idiom a library function owns, written by hand.

Each row of the table is held to a line it must catch, a line it must not, and an
owner that exists. Fixture trees prove what a place is, what excuses one and how
the frozen list falls; the real workspace must hold.
"""

import ast
import contextlib
import fnmatch
import io
import json
import re
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))

import check_idioms as gate  # noqa: E402
import check_layers as layers  # noqa: E402

#: The name a package is imported by, where that is not its own.
ALIASES = {"ptk": "pythontk", "mtk": "mayatk", "btk": "blendertk"}

#: ``{idiom: (code it must catch, code it must not)}``.
SAMPLES = {
    "replace": (
        ["os.replace(tmp, path)", "from os import path, replace"],
        ["text.replace(a, b)", "FileUtils.replace_file(tmp, path)", "dataclasses.replace(row, name=1)"],
    ),
    "json-write": (
        [
            """
            with open(path, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
            """,
            """
            with open(self.path, 'w') as handle:
                handle.write(json.dumps(data))
            """,
            """
            with path.open("w") as f:  # the whole file
                # Sorted, so a diff of it is short.
                json.dump(data, f)
            """,
            """
            with open(path, encoding="utf-8", mode="w") as f:
                json.dump(data, f)
            """,
            """
            with open(
                self.folder / name, "w", encoding="utf-8"
            ) as f:
                json.dump(data, f)
            """,
            """
            with open(
                self.folder / name,
                "w",
                encoding="utf-8",
            ) as f:
                json.dump(data, f)
            """,
            'path.write_text(json.dumps(data), encoding="utf-8")',
        ],
        [
            "json.dump(data, sys.stdout)",
            "text = json.dumps(data)",
            'path.write_text(text, encoding="utf-8")',
            """
            with open(path, "w") as f:
                f.write(text)
            """,
        ],
    ),
    "json-read": (
        [
            """
            try:
                with open(path, encoding="utf-8") as f:
                    return json.load(f)
            except (OSError, ValueError):
                return {}
            """,
            """
            try:
                with open(path) as f:
                    data = json.load(f)
            except Exception:
                data = None
            """,
            """
            try:
                with path.open(encoding="utf-8") as f:
                    return json.load(f)
            except json.JSONDecodeError:
                return {}
            """,
            """
            try:
                self.data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                self.data = {}
            """,
        ],
        [
            # The error is said to someone.
            """
            try:
                with open(path) as f:
                    data = json.load(f)
            except ValueError as error:
                raise SystemExit(f"{path}: {error}")
            """,
            """
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError) as error:
                return str(error)
            """,
            """
            with open(path) as f:
                return json.load(f)
            """,
            # A missing file is one thing, and a broken one another.
            """
            try:
                with open(path) as f:
                    data = json.load(f)
            except FileNotFoundError:
                return {}
            except (OSError, ValueError) as e:
                logger.warning(e)
            """,
        ],
    ),
    "file-digest": (
        [
            """
            with open(path, "rb") as f:
                for block in iter(lambda: f.read(1 << 20), b""):
                    digest.update(block)
            """,
            "return hashlib.sha256(path.read_bytes()).hexdigest()",
            "key = hashlib.md5(f.read()).hexdigest()",
        ],
        [
            'hashlib.sha1(text.encode("utf-8")).hexdigest()',
            # A decompressor's loop: the blocks are no digest.
            """
            for block in iter(lambda: f.read(1 << 20), b""):
                out.write(block)
            """,
        ],
    ),
    "same-file": (
        [
            "os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))",
            "normcase(normpath(a)) != normcase(normpath(b))",
        ],
        ["key = os.path.normcase(os.path.abspath(path))", "os.path.basename(a) == os.path.basename(b)"],
    ),
    "is-under": (
        [
            "path.startswith(root + os.sep)",
            "os.path.commonpath([root, path]) == root",
        ],
        ['path.startswith("//")', "root = os.path.commonpath(paths)", "name.startswith(prefix)"],
    ),
    "open-folder": (
        [
            "QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(folder))",
            "os.startfile(folder)",
            'subprocess.Popen(["xdg-open", folder])',
            "subprocess.Popen(['explorer', folder])",
        ],
        ['QDesktopServices.openUrl(QUrl("https://example.com"))', "mime.setUrls([QUrl.fromLocalFile(path)])"],
    ),
    "natural-sort": (
        [r'[int(t) if t.isdigit() else t for t in re.split(r"(\d+)", name)]', r"_split = re.compile(r'(\d+)').split"],
        [r're.split(r"\d+", name)', r're.sub(r"(\d+)", "", name)', r're.compile(r"(\d+)$").search(name)'],
    ),
    "union-find": (
        [
            """
            while parent[item] != item:
                parent[item] = parent[parent[item]]
                item = parent[item]
            """,
            """
            while parent[item] is not item:
                item = parent[item]
            """,
            """
            while links.setdefault(item, item) != item:
                item = links[item]
            """,
            """
            if parent[item] != item:
                parent[item] = find(parent[item])
            """,
        ],
        [
            """
            while item in parent:
                item = parent[item]
            """,
            "if order[index] != index: moved.append(index)",
            "while order[index] != first: index = order[index]",
            "groups.setdefault(key, []).append(item)",
        ],
    ),
    "cross": (
        [
            "(a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])",
            """
            n = [
                u[1]*v[2] - u[2]*v[1],
                u[2]*v[0] - u[0]*v[2],
                u[0]*v[1] - u[1]*v[0],
            ]
            """,
        ],
        [
            # A 3x3 determinant, by its rows.
            "a[0] * (b[1] * c[2] - b[2] * c[1]) - a[1] * (b[0] * c[2] - b[2] * c[0])",
            "a[0] * b[0] + a[1] * b[1] + a[2] * b[2]",
            "u[0] * v[1] - u[1] * v[0]",
        ],
    ),
    "matrix-product": (
        [
            "[[sum(a[i][k] * b[k][j] for k in range(4)) for j in range(4)] for i in range(4)]",
            "[sum(a[r * 4 + k] * b[k * 4 + c] for k in range(4)) for r in range(4) for c in range(4)]",
            "a[r * 4] * b[c] + a[r * 4 + 1] * b[4 + c] + a[r * 4 + 2] * b[8 + c] + a[r * 4 + 3] * b[12 + c]",
        ],
        [
            "[sum(m[r * 4 + c] * v[c] for c in range(3)) for r in range(3)]",
            # A matrix by a vector, and one element.
            "[sum(m[i][k] * v[k] for k in range(3)) for i in range(3)]",
            "value = sum(a[i][k] * b[k][j] for k in range(4))",
        ],
    ),
    "srgb": (
        ["c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4", "c * 12.92 if c <= 0.0031308 else 1.0"],
        ["value = 0.0404", "gamma = 2.4"],
    ),
    "undo-chunk": (
        ['cmds.undoInfo(openChunk=True, chunkName="Move")', "pm.undoInfo( openChunk = True )"],
        ["cmds.undoInfo(closeChunk=True)", "cmds.undoInfo(stateWithoutFlush=False)", 'CoreUtils.undo_chunk("Move")'],
    ),
    "world-matrix": (
        [
            "cmds.xform(node, worldSpace=True, matrix=m)",
            "cmds.xform(leaf(node), m=list(m), ws=True)",
        ],
        [
            "cmds.xform(node, query=True, worldSpace=True, matrix=True)",
            "cmds.xform(node, matrix=m)",
            "cmds.xform(node, worldSpace=True, translation=p)",
            "XformUtils.set_object_matrix(node, m)",
        ],
    ),
    "frame-rate": (
        [
            "fps = scene.render.fps / scene.render.fps_base",
            "fps = float(render.fps) / float(render.fps_base or 1.0)",
            "rate = scene.render.fps_base / scene.render.fps",
            "render.fps_base = render.fps / fps",
        ],
        [
            "was = render.fps, render.fps_base",
            "render.fps, render.fps_base = was",
            "seconds = frames / self.fps",
            "CoreUtils.set_frame_rate(fps, scene)",
        ],
    ),
    "busy-cursor": (
        ["QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)"],
        ["QApplication.restoreOverrideCursor()", "widget.setCursor(QtCore.Qt.WaitCursor)"],
    ),
}

REPLACE = gate.Idiom("replace", ("ptk.FileUtils.replace_file",), "waits for a reader", (r"os\.replace\(",))
MODULE = """\
import os


class Store:
    def save(self, tmp, path):
        os.replace(tmp, path)
"""
SAVE = "uitk/uitk/store.py::Store.save"


class Rows(unittest.TestCase):
    """The table itself."""

    def test_each_row_has_a_line_it_catches_and_a_line_it_passes(self):
        self.assertEqual(sorted(idiom.name for idiom in gate.IDIOMS), sorted(SAMPLES))
        for idiom in gate.IDIOMS:
            caught, passed = SAMPLES[idiom.name]
            self.assertTrue(caught and passed, idiom.name)
            for code, expected in [(code, True) for code in caught] + [(code, False) for code in passed]:
                code = textwrap.dedent(code).strip()
                with self.subTest(idiom=idiom.name, code=code):
                    self.assertIs(any(re.search(p, code) for p in idiom.patterns), expected)

    def test_each_pattern_catches_a_sample(self):
        for idiom in gate.IDIOMS:
            codes = [textwrap.dedent(code) for code in SAMPLES[idiom.name][0]]
            for pattern in idiom.patterns:
                with self.subTest(idiom=idiom.name, pattern=pattern):
                    self.assertTrue(any(re.search(pattern, code) for code in codes))

    def test_each_owner_is_a_public_function(self):
        for idiom in gate.IDIOMS:
            for owner in idiom.owners:
                with self.subTest(owner=owner):
                    alias, cls, method = owner.split(".")
                    package = ALIASES.get(alias, alias)
                    module = layers.root_exports(gate.WORKSPACE / package, package).get(cls)
                    self.assertIsNotNone(module, f"{package} exports no {cls}")
                    source = gate.WORKSPACE.joinpath(package, *module.split("."))
                    source = source / "__init__.py" if source.is_dir() else source.with_suffix(".py")
                    held = [
                        item.name
                        for node in ast.parse(source.read_text(encoding="utf-8")).body
                        if isinstance(node, ast.ClassDef) and node.name == cls
                        for item in node.body
                        if isinstance(item, ast.FunctionDef)
                    ]
                    self.assertIn(method, held)

    def test_each_exception_is_of_a_row_and_says_why(self):
        self.assertLessEqual(set(gate.EXCEPTIONS), {idiom.name for idiom in gate.IDIOMS})
        for name, held in gate.EXCEPTIONS.items():
            for key, why in held.items():
                with self.subTest(idiom=name, place=key):
                    self.assertTrue(why.strip())
                    self.assertTrue((gate.WORKSPACE / key.split("::")[0]).is_file())

    def test_each_standalone_pattern_names_a_file(self):
        files = [
            file.relative_to(gate.WORKSPACE).as_posix()
            for package in gate.sync.ecosystem_packages()
            for file in (gate.WORKSPACE / package / package).rglob("*.py")
        ]
        for pattern in gate.STANDALONE:
            with self.subTest(pattern=pattern):
                self.assertTrue(fnmatch.filter(files, pattern))


class _Tree(unittest.TestCase):
    """A workspace of fixture files."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def write(self, files):
        for rel, text in files.items():
            path = self.root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(textwrap.dedent(text), encoding="utf-8")

    def places(self, idioms=(REPLACE,)):
        return gate.places(self.root, ["uitk", "pythontk"], idioms)

    def run_gate(self, *argv, idioms=(REPLACE,), exceptions=None):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = gate.main([*argv, "--workspace", str(self.root)], idioms, exceptions or {})
        return code, out.getvalue()

    def frozen(self):
        rows = json.loads(gate.baseline_file(self.root).read_text(encoding="utf-8"))
        rows.pop("_doc")
        return rows


class Places(_Tree):
    def test_a_place_is_its_file_and_function(self):
        self.write({"uitk/uitk/store.py": MODULE, "uitk/uitk/top.py": "import os\nos.replace(1, 2)\n"})
        self.assertEqual(self.places(), {"replace": {SAVE: 6, "uitk/uitk/top.py::<module>": 2}})

    def test_a_second_place_in_a_function_is_numbered(self):
        self.write({"uitk/uitk/store.py": MODULE + "        os.replace(path, tmp)\n"})
        self.assertEqual(self.places()["replace"], {SAVE: 6, f"{SAVE} #2": 7})

    def test_prose_is_no_place(self):
        self.write(
            {
                "uitk/uitk/prose.py": '''\
                """Never os.replace(a, b)."""


                def save():
                    """Unlike os.replace(a, b),

                    os.replace(a, b) is not called.
                    """
                    # os.replace(a, b)
                '''
            }
        )
        self.assertEqual(self.places()["replace"], {})

    def test_a_comment_or_a_message_is_no_place(self):
        self.write(
            {
                "uitk/uitk/said.py": """\
                import os


                def save(store):
                    store.save()  # not os.replace(), which fails on Windows
                    print("os.replace() failed", f"{store}: os.replace()")


                def swap(tmp, path):
                    print("moving"), os.replace(tmp, path)  # os.replace() again
                """
            }
        )
        self.assertEqual(self.places()["replace"], {"uitk/uitk/said.py::swap": 10})

    def test_the_owner_is_no_place_and_its_neighbor_is(self):
        self.write(
            {
                "pythontk/pythontk/file_utils/_file_utils.py": """\
                import os


                class FileUtils:
                    def replace_file(self, tmp, path):
                        def attempt():
                            os.replace(tmp, path)

                    def replace_file_now(self, tmp, path):
                        os.replace(tmp, path)
                """
            }
        )
        self.assertEqual(
            list(self.places()["replace"]),
            ["pythontk/pythontk/file_utils/_file_utils.py::FileUtils.replace_file_now"],
        )

    def test_tests_and_what_runs_without_the_libraries_are_not_read(self):
        self.write(
            {
                "uitk/test/test_store.py": MODULE,
                "uitk/uitk/tests/store.py": MODULE,
                "uitk/uitk/bridge/plugin_src/store.py": MODULE,
            }
        )
        self.assertEqual(self.places()["replace"], {})

    def test_a_module_that_does_not_parse_still_counts(self):
        self.write({"uitk/uitk/half.py": "def save(:\n    os.replace(1, 2)\n"})
        self.assertEqual(list(self.places()["replace"].values()), [2])


class Verdict(_Tree):
    def test_a_planted_place_fails_and_names_the_owner(self):
        """With the real table: red on ``os.replace(``, and the message is enough to act on."""
        self.write({"uitk/uitk/store.py": "X = 1\n"})
        self.assertEqual(self.run_gate("--check", idioms=gate.IDIOMS)[0], 0)
        self.write({"uitk/uitk/store.py": MODULE})
        code, out = self.run_gate("--check", idioms=gate.IDIOMS)
        self.assertEqual(code, 1)
        line = next(line for line in out.splitlines() if SAVE in line)
        for part in ("[FAIL] replace", "line 6", "ptk.FileUtils.replace_file", "Windows", 'EXCEPTIONS["replace"]'):
            self.assertIn(part, line)

    def test_an_exception_excuses_its_place_or_its_file(self):
        self.write({"uitk/uitk/store.py": MODULE + "        os.replace(path, tmp)\n"})
        whole = {"replace": {"uitk/uitk/store.py::*": "why"}}
        self.assertEqual(self.run_gate(exceptions=whole)[0], 0)
        one = {"replace": {SAVE: "why"}}
        code, out = self.run_gate(exceptions=one)
        self.assertEqual((code, f"{SAVE} #2" in out), (1, True), "it excuses each later copy in the function")
        one["replace"][f"{SAVE} #2"] = "why"
        self.assertEqual(self.run_gate(exceptions=one)[0], 0)
        self.assertEqual(self.run_gate(exceptions={"replace": {"uitk/uitk/store.py::Store.load": "why"}})[0], 1)
        self.assertEqual(self.run_gate(exceptions={"cross": {SAVE: "why"}})[0], 1)

    def test_an_exception_that_excuses_nothing_is_stale(self):
        held = {"replace": {SAVE: "why", "mayatk/mayatk/store.py::save": "not checked out"}}
        self.assertEqual(gate.stale({"replace": {SAVE: 6}}, ["uitk"], held), [])
        self.assertEqual(gate.stale({"replace": {}}, ["uitk"], held), [f'EXCEPTIONS["replace"] "{SAVE}"'])

    def test_only_an_ecosystem_package_is_read(self):
        self.write({"elsewhere/elsewhere/store.py": MODULE, "uitk/uitk/__init__.py": ""})
        code, out = self.run_gate("--check", "elsewhere")
        self.assertEqual(code, 0)
        self.assertIn("none of these packages", out)
        self.assertEqual(self.run_gate("--check")[0], 0)

    def test_a_run_that_reads_nothing_is_no_pass(self):
        code, out = self.run_gate("--check")
        self.assertEqual((code, "nothing to read" in out), (1, True))

    def test_a_named_package_is_judged_alone(self):
        self.write({"uitk/uitk/store.py": MODULE, "pythontk/pythontk/__init__.py": ""})
        self.assertEqual(self.run_gate("--check", "pythontk")[0], 0)
        self.assertEqual(self.run_gate("--check", "uitk")[0], 1)


class Baseline(_Tree):
    def test_the_first_freeze_is_free_and_the_next_place_is_not(self):
        self.write({"uitk/uitk/store.py": MODULE})
        self.assertEqual(self.run_gate("--update")[0], 0)
        self.assertEqual(self.run_gate("--check")[0], 0)
        self.write({"uitk/uitk/other.py": MODULE})
        code, out = self.run_gate("--check")
        self.assertEqual(code, 1)
        self.assertIn("uitk/uitk/other.py::Store.save", out)
        self.assertNotIn(SAVE, out)
        self.assertEqual(self.run_gate("--update")[0], 1)
        self.assertEqual(self.frozen(), {"replace": [SAVE]})

    def test_a_paid_place_passes_and_the_update_drops_it_for_good(self):
        self.write({"uitk/uitk/store.py": MODULE})
        self.run_gate("--update")
        self.write({"uitk/uitk/store.py": "X = 1\n"})
        code, out = self.run_gate("--check")
        self.assertEqual(code, 0)
        self.assertIn("[PAID]", out)
        self.assertEqual(self.run_gate("--update")[0], 0)
        self.assertEqual(self.frozen(), {"replace": []})
        self.write({"uitk/uitk/store.py": MODULE})
        self.assertEqual(self.run_gate("--update")[0], 1)
        self.assertEqual(self.frozen(), {"replace": []})

    def test_a_moved_place_says_so_and_the_update_follows_it(self):
        self.write({"uitk/uitk/store.py": MODULE})
        self.run_gate("--update")
        (self.root / "uitk/uitk/store.py").unlink()
        self.write({"uitk/uitk/kept.py": MODULE})
        code, out = self.run_gate("--check")
        self.assertEqual(code, 1)
        self.assertIn("--update", out.splitlines()[-1])
        self.assertEqual(self.run_gate("--update")[0], 0)
        self.assertEqual(self.frozen(), {"replace": ["uitk/uitk/kept.py::Store.save"]})

    def test_a_renamed_function_is_followed_too(self):
        self.write({"uitk/uitk/store.py": MODULE})
        self.run_gate("--update")
        self.write({"uitk/uitk/store.py": MODULE.replace("def save", "def keep")})
        self.assertEqual(self.run_gate("--update")[0], 0)
        self.assertEqual(self.frozen(), {"replace": ["uitk/uitk/store.py::Store.keep"]})

    def test_a_new_place_is_not_taken_for_a_paid_one(self):
        """The count alone let any copy in for as many as were paid."""
        self.write({"uitk/uitk/store.py": MODULE})
        self.run_gate("--update")
        fresh = "import os\n\n\ndef fresh(a, b):\n    os.replace(a, b)\n"
        self.write({"uitk/uitk/store.py": "X = 1\n", "pythontk/pythontk/brand_new.py": fresh})
        code, out = self.run_gate("--check")
        self.assertEqual((code, "only moved" in out), (1, False))
        code, out = self.run_gate("--update")
        self.assertEqual(code, 1)
        self.assertIn("brand_new.py::fresh", out)
        self.assertEqual(self.frozen(), {"replace": [SAVE]})

    def test_a_module_caught_half_written_is_never_frozen(self):
        """Its places have no function to be named by: another session's edit once
        froze one as the module's, and the next run called the real place new."""
        self.write({"uitk/uitk/store.py": MODULE})
        self.run_gate("--update")
        self.write({"uitk/uitk/store.py": MODULE + "def half(:\n"})
        for mode in ("--check", "--update"):
            with self.subTest(mode=mode):
                code, out = self.run_gate(mode)
                self.assertEqual(code, 1)
                self.assertIn("uitk/uitk/store.py does not parse", out)
                self.assertNotIn("replace_file", out)
        self.assertEqual(self.frozen(), {"replace": [SAVE]})

    def test_a_package_that_is_not_checked_out_keeps_its_places(self):
        self.write({"uitk/uitk/store.py": MODULE, "pythontk/pythontk/store.py": MODULE})
        self.run_gate("--update")
        (self.root / "pythontk/pythontk/store.py").unlink()
        (self.root / "pythontk/pythontk").rmdir()
        self.assertNotIn("[PAID]", self.run_gate("--check")[1])
        self.run_gate("--update")
        self.assertEqual(self.frozen(), {"replace": ["pythontk/pythontk/store.py::Store.save", SAVE]})


class RealWorkspace(unittest.TestCase):
    def test_the_workspace_holds(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = gate.main(["--check"])
        self.assertEqual(code, 0, out.getvalue())


if __name__ == "__main__":
    unittest.main()
