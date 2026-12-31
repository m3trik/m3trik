#!/usr/bin/python
# coding=utf-8
"""Tests for scripts/check_temp_artifacts.py -- the temp-leak drift gate.

A gate needs its own tests more than most code: when it silently stops detecting,
every run reports OK and that reads as proof of compliance. The alias cases below
are not hypothetical -- the first version of the script matched only a literal
``tempfile.mkdtemp`` attribute and passed a file that leaked through
``from tempfile import mkdtemp``.
"""

import ast
import os
import sys
import shutil
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(os.path.dirname(HERE), "scripts")
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

import check_temp_artifacts as gate  # noqa: E402


class _ScanCase(unittest.TestCase):
    """Scan a synthetic package tree instead of the real repo."""

    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="tempgate_test_")
        self.pkg = os.path.join(self.root, "fakepkg")
        os.makedirs(self.pkg)
        self._orig_repo = gate.REPO
        self._orig_pkgs = dict(gate.PACKAGES)
        gate.REPO = self.root
        gate.PACKAGES.clear()
        gate.PACKAGES["fakepkg"] = "fakepkg"

    def tearDown(self):
        gate.REPO = self._orig_repo
        gate.PACKAGES.clear()
        gate.PACKAGES.update(self._orig_pkgs)
        shutil.rmtree(self.root, ignore_errors=True)

    def write(self, name, body):
        path = os.path.join(self.pkg, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(body)
        return path

    def scan(self):
        return gate.scan(["fakepkg"])


class DetectionTest(_ScanCase):
    def test_plain_attribute_call_is_flagged(self):
        self.write(
            "a.py", "import tempfile\n\ndef f():\n    return tempfile.mkdtemp()\n"
        )
        self.assertEqual(len(self.scan()), 1, self.scan())

    def test_from_import_is_flagged(self):
        """``from tempfile import mkdtemp`` -- the spelling that defeated v1."""
        self.write(
            "b.py", "from tempfile import mkdtemp\n\ndef f():\n    return mkdtemp()\n"
        )
        found = self.scan()
        self.assertEqual(len(found), 1, found)
        self.assertIn("mkdtemp", found[0])

    def test_aliased_module_is_flagged(self):
        self.write(
            "c.py", "import tempfile as tf\n\ndef f():\n    return tf.mkstemp()\n"
        )
        found = self.scan()
        self.assertEqual(len(found), 1, found)

    def test_aliased_function_is_flagged(self):
        self.write(
            "d.py",
            "from tempfile import mkdtemp as md\n\ndef f():\n    return md()\n",
        )
        self.assertEqual(len(self.scan()), 1, self.scan())

    def test_enclosing_function_is_reported(self):
        self.write(
            "e.py", "import tempfile\n\ndef outer():\n    return tempfile.mkdtemp()\n"
        )
        self.assertIn("outer()", self.scan()[0])


class SelfCleaningFormsTest(_ScanCase):
    """Forms that already guarantee reclamation must NOT be flagged -- a gate that
    cries wolf on correct code gets suppressed."""

    def test_temporary_directory_is_not_flagged(self):
        self.write(
            "a.py",
            "import tempfile\n\ndef f():\n"
            "    with tempfile.TemporaryDirectory() as d:\n        return d\n",
        )
        self.assertEqual(self.scan(), [])

    def test_named_temporary_file_default_is_not_flagged(self):
        self.write(
            "b.py",
            "import tempfile\n\ndef f():\n"
            "    with tempfile.NamedTemporaryFile() as fh:\n        return fh.name\n",
        )
        self.assertEqual(self.scan(), [])

    def test_named_temporary_file_delete_false_IS_flagged(self):
        """delete=False opts out of the auto-delete this gate exists to require."""
        self.write(
            "c.py",
            "import tempfile\n\ndef f():\n"
            "    return tempfile.NamedTemporaryFile(delete=False)\n",
        )
        found = self.scan()
        self.assertEqual(len(found), 1, found)
        self.assertIn("delete=False", found[0])


class TempNamingTest(_ScanCase):
    """Outside pythontk, the system temp folder is named only through
    ``TempArtifacts.root()`` -- a hand-joined folder escapes the sandbox, the
    ``PYTHONTK_TEMP_ROOT`` override and the store sweep."""

    def test_gettempdir_is_flagged_outside_the_owner(self):
        self.write(
            "d.py",
            "import os, tempfile\n\ndef f():\n"
            '    return os.path.join(tempfile.gettempdir(), "my_output_dir")\n',
        )
        found = self.scan()
        self.assertEqual(len(found), 1, found)
        self.assertIn("gettempdir()", found[0])

    def test_the_owner_package_may_name_it(self):
        self.write(
            "d.py", "import tempfile\n\ndef root():\n    return tempfile.gettempdir()\n"
        )
        gate.TEMP_OWNERS.add("fakepkg")
        try:
            self.assertEqual(self.scan(), [])
        finally:
            gate.TEMP_OWNERS.discard("fakepkg")

    def test_environment_reads_are_flagged(self):
        self.write(
            "e.py",
            "import os\nfrom os import environ as env, getenv\n\ndef f():\n"
            '    a = os.environ["TEMP"]\n'
            '    b = os.environ.get("TMP")\n'
            '    c = getenv("TMPDIR")\n'
            '    d = env.get("TEMP")\n'
            "    return a, b, c, d\n",
        )
        found = self.scan()
        self.assertEqual(len(found), 4, found)

    def test_every_environment_read_spelling_is_flagged(self):
        """``import os.path`` binds ``os``; Windows reads the name in any case;
        ``setdefault`` / ``pop`` / ``key=`` read it too."""
        self.write(
            "g.py",
            "import os.path\n\ndef f():\n"
            '    a = os.environ.get("tmp")\n'
            '    b = os.environ.setdefault("TEMP", "x")\n'
            '    c = os.environ.pop("TMPDIR", None)\n'
            '    d = os.getenv(key="Temp")\n'
            "    return a, b, c, d\n",
        )
        found = self.scan()
        self.assertEqual(len(found), 4, found)

    def test_a_string_spelling_a_temp_variable_is_flagged(self):
        self.write(
            "h.py",
            'def f():\n    """Writes under ${TEMP} (prose: not flagged)."""\n'
            '    return {"root": "${TEMP}/x", "win": "%temp%\\\\y"}\n',
        )
        found = self.scan()
        self.assertEqual(len(found), 2, found)

    def test_a_mel_local_variable_is_not_a_temp_token(self):
        """MEL's ``$tmp`` is a local; POSIX env names are case-sensitive."""
        self.write("i.py", "def f():\n    return 'string $tmp = `ls`; print $temp;'\n")
        self.assertEqual(self.scan(), [])

    def test_setting_a_childs_temp_is_not_flagged(self):
        """A store points a child process's temp at ours -- not a read."""
        self.write(
            "f.py",
            "import os\n\ndef f(path):\n"
            '    os.environ["TEMP"] = path\n'
            '    return os.environ.get("HOME")\n',
        )
        self.assertEqual(self.scan(), [])


class ScopeTest(_ScanCase):
    def test_test_directories_are_skipped(self):
        self.write(
            "tests/test_thing.py",
            "import tempfile\n\ndef f():\n    return tempfile.mkdtemp()\n",
        )
        self.assertEqual(self.scan(), [])

    def test_allowlist_suppresses_a_named_function(self):
        self.write(
            "g.py", "import tempfile\n\ndef ok():\n    return tempfile.mkdtemp()\n"
        )
        self.assertEqual(len(self.scan()), 1)
        gate.ALLOWLIST["fakepkg/g.py::ok"] = "test"
        try:
            self.assertEqual(self.scan(), [])
        finally:
            gate.ALLOWLIST.pop("fakepkg/g.py::ok", None)

    def test_unparsable_file_is_reported_and_does_not_abort_the_scan(self):
        """An unscanned file is not a clean one; the rest still scans."""
        self.write("broken.py", "import tempfile\ndef f(:\n")
        self.write(
            "h.py", "import tempfile\n\ndef f():\n    return tempfile.mkdtemp()\n"
        )
        found = self.scan()
        self.assertEqual(len(found), 2, found)
        self.assertTrue(any("could not be scanned" in v for v in found), found)

    def test_a_file_is_parsed_only_where_its_text_mentions_temp(self):
        """Parsing is what the scan costs; each spelling it flags is text that shows."""
        self.write("plain.py", "TEMPLATE = 'attempt'\n\ndef temp():\n    return tmp\n")
        spelled = [
            "import tempfile",
            "import os; os.environ['temp']",
            'import os; os.getenv("TMPDIR")',
            "A = '%Temp%/x'",
            "A = '${TMP}/x'",
        ]
        for number, line in enumerate(spelled):
            self.write(f"s{number}.py", line + "\n")
        with mock.patch.object(gate.ast, "parse", wraps=ast.parse) as parse:
            found = self.scan()
        self.assertEqual(parse.call_count, len(spelled))
        self.assertEqual(len(found), len(spelled) - 1, found)  # an import alone is fine

    def test_a_bom_file_is_scanned_like_python_reads_it(self):
        """Windows PowerShell 5.1's Out-File writes a BOM; Python runs the file."""
        path = os.path.join(self.pkg, "bom.py")
        with open(path, "wb") as fh:
            fh.write(b"\xef\xbb\xbfimport tempfile\n\ndef f():\n")
            fh.write(b"    return tempfile.mkdtemp()\n")
        found = self.scan()
        self.assertEqual(len(found), 1, found)
        self.assertIn("mkdtemp", found[0])

    def test_token_placeholders_parse(self):
        """Exec templates' __TOKEN__ placeholders are plain names: scanned."""
        self.write(
            "tpl.py",
            "import tempfile\nOUT = __OUTPUT__\n\ndef f():\n"
            "    return tempfile.mkdtemp()\n",
        )
        found = self.scan()
        self.assertEqual(len(found), 1, found)
        self.assertIn("mkdtemp", found[0])

    def test_an_allowlist_entry_matching_nothing_is_stale(self):
        self.write("i.py", "def f():\n    return 1\n")
        gate.ALLOWLIST["fakepkg/i.py::f"] = "test"
        try:
            found = self.scan()
        finally:
            gate.ALLOWLIST.pop("fakepkg/i.py::f", None)
        self.assertEqual(len(found), 1, found)
        self.assertIn("stale", found[0])

    def test_an_entry_for_an_unscanned_package_is_never_judged(self):
        """A CI runner that never cloned a repo must not call its entries stale."""
        gate.ALLOWLIST["otherpkg/x.py::f"] = "test"
        try:
            self.assertEqual(self.scan(), [])
        finally:
            gate.ALLOWLIST.pop("otherpkg/x.py::f", None)


class StrayArtifactTest(_ScanCase):
    """The filesystem half: files nothing loads, ships, or excuses.

    Declaration is read from BOTH sites on purpose. An earlier draft read only
    ``[tool.setuptools.package-data]`` and flagged all 154 of uitk's icons, which
    are declared solely in its ``MANIFEST.in`` -- a gate that noisy gets ignored.
    """

    def declare(self, pyproject="", manifest=""):
        for name, body in (("pyproject.toml", pyproject), ("MANIFEST.in", manifest)):
            if body:
                with open(os.path.join(self.root, name), "w", encoding="utf-8") as fh:
                    fh.write(body)

    def strays(self):
        return gate.scan_strays(["fakepkg"])

    def test_undeclared_file_in_the_package_is_flagged(self):
        self.declare(manifest="recursive-include fakepkg *.ui")
        self.write("prof", "profile dump")
        self.assertEqual(len(self.strays()), 1, self.strays())

    def test_package_data_declaration_passes(self):
        self.declare(
            pyproject="""
[tool.setuptools.package-data]
"*" = ["*.json"]
"""
        )
        self.write("config.json", "{}")
        self.assertEqual(self.strays(), [])

    def test_a_subpackage_glob_with_a_folder_declares_its_files(self):
        """setuptools reads ``"pkg.sub" = ["data/*.cs"]`` as files under
        ``pkg/sub/data/``: matching the glob against a basename never could
        (extapps' Unity Scripts package: its ``templates/*.cs``)."""
        self.declare(
            pyproject="""
[tool.setuptools.package-data]
"fakepkg.app" = ["templates/*.cs", "unity_package/Editor/*.asmdef"]
"""
        )
        self.write("app/templates/Send.cs", "class Send {}")
        self.write("app/unity_package/Editor/A.asmdef", "{}")
        self.assertEqual(self.strays(), [])

    def test_a_subpackage_glob_declares_nothing_elsewhere(self):
        self.declare(
            pyproject="""
[tool.setuptools.package-data]
"fakepkg.app" = ["templates/*.cs"]
"""
        )
        self.write("app/templates/Send.cs", "class Send {}")
        self.write("other/templates/Stray.cs", "class Stray {}")
        self.write("app/Loose.cs", "class Loose {}")
        found = self.strays()
        self.assertEqual(len(found), 2, found)
        self.assertTrue(any("other/templates/Stray.cs" in f for f in found), found)
        self.assertTrue(any("app/Loose.cs" in f for f in found), found)

    def test_manifest_only_declaration_passes(self):
        """uitk's icons ship via the manifest alone -- reading pyproject only lies."""
        self.declare(manifest="recursive-include fakepkg *.svg")
        self.write("icons/add.svg", "<svg/>")
        self.assertEqual(self.strays(), [])

    def test_manifest_subtree_does_not_whitelist_the_whole_package(self):
        self.declare(manifest="recursive-include fakepkg/icons *.svg")
        self.write("icons/ok.svg", "<svg/>")
        self.write("elsewhere/stray.svg", "<svg/>")
        found = self.strays()
        self.assertEqual(len(found), 1, found)
        self.assertIn("elsewhere/stray.svg", found[0])

    def test_python_files_are_never_strays(self):
        self.declare(manifest="recursive-include fakepkg *.ui")
        self.write("module.py", "x = 1")
        self.write("module.pyi", "x: int")
        self.write("py.typed", "")
        self.assertEqual(self.strays(), [])

    def test_package_declaring_nothing_is_skipped(self):
        """No contract to check against; inventing one produces noise."""
        self.write("prof", "profile dump")
        self.assertEqual(self.strays(), [])

    def test_skipped_directories_are_not_swept(self):
        self.declare(manifest="recursive-include fakepkg *.ui")
        self.write("__pycache__/module.cpython-311.pyc", "bytecode")
        self.write("tests/fixture.bin", "fixture")
        self.assertEqual(self.strays(), [])

    def test_extensionless_file_at_the_repo_root_is_flagged(self):
        """`python -m cProfile -o p` run one directory up lands exactly here."""
        self.declare(manifest="recursive-include fakepkg *.ui")
        with open(os.path.join(self.root, "p"), "w", encoding="utf-8") as fh:
            fh.write("profile dump")
        found = self.strays()
        self.assertEqual(len(found), 1, found)
        self.assertTrue(found[0].startswith("p "), found[0])

    def test_root_sentinel_is_not_flagged(self):
        self.declare(manifest="recursive-include fakepkg *.ui")
        with open(os.path.join(self.root, "LICENSE"), "w", encoding="utf-8") as fh:
            fh.write("MIT")
        self.assertEqual(self.strays(), [])

    def test_stray_allowlist_directory_key_excuses_its_tree(self):
        self.declare(manifest="recursive-include fakepkg *.ui")
        self.write("bin/tools/adb.exe", "x")
        self.assertEqual(len(self.strays()), 1)
        gate.STRAY_ALLOWLIST["fakepkg/bin/tools/"] = "test"
        try:
            self.assertEqual(self.strays(), [])
        finally:
            gate.STRAY_ALLOWLIST.pop("fakepkg/bin/tools/", None)

    def test_stray_allowlist_suppresses(self):
        self.declare(manifest="recursive-include fakepkg *.ui")
        self.write("prof", "profile dump")
        self.assertEqual(len(self.strays()), 1)
        gate.STRAY_ALLOWLIST["fakepkg/prof"] = "test"
        try:
            self.assertEqual(self.strays(), [])
        finally:
            gate.STRAY_ALLOWLIST.pop("fakepkg/prof", None)


class WorkspaceRootTest(unittest.TestCase):
    """The workspace root: the one place no repo's .gitignore or CI can see.

    Scanned against a synthetic root, never the developer's real one -- the real
    tree has a .venv the size of a small OS, and a test that walks it is a test
    nobody runs twice.
    """

    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="wsroot_test_")
        self._saved = gate.REPO
        gate.REPO = self.root

    def tearDown(self):
        gate.REPO = self._saved
        shutil.rmtree(self.root, ignore_errors=True)

    def repo(self, name):
        """Create a directory that looks like a repo checkout (it has a .git)."""
        os.makedirs(os.path.join(self.root, name, ".git"))

    def touch(self, name, body="x"):
        with open(os.path.join(self.root, name), "w", encoding="utf-8") as fh:
            fh.write(body)

    def test_repo_checkouts_are_allowed_without_being_named(self):
        """Adding a repo must not require editing this gate."""
        for name in ("pythontk", "uitk", "a_repo_invented_next_year"):
            self.repo(name)
        self.assertEqual(gate.scan_workspace_root(), [])

    def test_a_loose_file_is_flagged(self):
        self.repo("pythontk")
        self.touch("mat_updater.py", "# a drifted copy\n")
        found = gate.scan_workspace_root()
        self.assertEqual(len(found), 1)
        self.assertIn("mat_updater.py", found[0])

    def test_a_non_repo_directory_is_flagged(self):
        self.repo("pythontk")
        os.makedirs(os.path.join(self.root, "leftover_output"))
        found = gate.scan_workspace_root()
        self.assertEqual(len(found), 1)
        self.assertIn("leftover_output/", found[0])

    def test_allowed_dirs_and_files_pass(self):
        self.repo("pythontk")
        for name in gate.WORKSPACE_DIRS_ALLOWED:
            os.makedirs(os.path.join(self.root, name), exist_ok=True)
        for name in gate.WORKSPACE_FILES_ALLOWED:
            self.touch(name)
        self.assertEqual(gate.scan_workspace_root(), [])

    def test_every_file_exemption_carries_a_reason(self):
        """An exemption without a reason is just a hole with a name in it."""
        for name, reason in gate.WORKSPACE_FILES_ALLOWED.items():
            with self.subTest(entry=name):
                self.assertTrue(
                    reason and len(reason.split()) >= 5,
                    "WORKSPACE_FILES_ALLOWED[%r] needs a real reason" % name,
                )


class RealRepoTest(unittest.TestCase):
    def test_the_repo_is_currently_clean(self):
        """The gate must pass on the tree that ships."""
        self.assertEqual(gate.scan(list(gate.PACKAGES)), [])

    def test_the_repo_has_no_stray_artifacts(self):
        self.assertEqual(gate.scan_strays(list(gate.PACKAGES)), [])

    def test_the_workspace_root_is_currently_clean(self):
        """Skipped in CI: a runner checkout has no workspace root to sweep."""
        if not os.path.isdir(os.path.join(gate.REPO, "pythontk", ".git")):
            self.skipTest("not a full monorepo checkout")
        self.assertEqual(gate.scan_workspace_root(), [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
