#!/usr/bin/python
# coding=utf-8
"""Tests for scripts/affected_gates.py: which static gates a change reaches, and
their run. The selection is tested on a made-up workspace with stand-in gates;
the real table is then held to the scripts and the files it names.
"""
import io
import json
import shutil
import sys
import tempfile
import textwrap
import time
import unittest
from contextlib import redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import affected_docs as ad  # noqa: E402
import affected_gates as ag  # noqa: E402


class _Workspace(unittest.TestCase):
    """A workspace of two ecosystem packages, one other repo and a loose folder."""

    def setUp(self):
        self.workspace = Path(tempfile.mkdtemp())
        units = [
            {"path": "alpha", "release": "cascade"},
            {"path": "beta", "release": "standalone"},
            {"path": "tools", "release": "none"},
        ]
        for unit in units:
            (self.workspace / unit["path"] / ".git").mkdir(parents=True)
        (self.workspace / "loose").mkdir()
        manifest = self.workspace / "m3trik" / "workspace.json"
        manifest.parent.mkdir()
        manifest.write_text(json.dumps({"cascade": ["alpha"], "units": units}), encoding="utf-8")
        self.scripts = self.workspace / "m3trik" / "scripts"
        self.scripts.mkdir()

    def tearDown(self):
        # A stopped gate's processes hold the folder they ran in for a moment after their end.
        deadline = time.monotonic() + 20
        while self.workspace.exists():
            shutil.rmtree(self.workspace, ignore_errors=time.monotonic() < deadline)
            time.sleep(0.05)

    def gate(self, name: str, body: str = "") -> str:
        """A stand-in gate script that prints its arguments, then runs *body*."""
        script = f"{name}.py"
        text = "import sys\nprint('ran', ' '.join(sys.argv[1:]))\n" + textwrap.dedent(body)
        (self.scripts / script).write_text(text, encoding="utf-8")
        return script

    def select(self, files, gates):
        return ag.select(files, self.workspace, gates)

    def rows(self, files, gates) -> dict:
        """Gate name -> the arguments its run gets."""
        return {gate.name: argv for gate, argv in self.select(files, gates)}


class TestSelect(_Workspace):
    def test_a_gate_runs_only_for_a_change_under_one_of_its_patterns(self):
        gates = (
            ag.Gate("docs", "docs.py", ("*.md",)),
            ag.Gate("panels", "panels.py", ("*.ui",)),
            ag.Gate("one file", "one.py", ("alpha/alpha/core/records.py",)),
        )
        self.assertEqual(list(self.rows(["alpha/docs/guide.md"], gates)), ["docs"])
        self.assertEqual(list(self.rows(["alpha/alpha/core/records.py"], gates)), ["one file"])
        self.assertEqual(self.rows(["alpha/alpha/core/other.py"], gates), {})

    def test_a_pattern_with_no_folder_matches_the_file_name_anywhere(self):
        gates = (ag.Gate("rules", "rules.py", ("AGENTS.md", "*/.agents/*")),)
        for path in ("AGENTS.md", "alpha/AGENTS.md", "alpha/sub/AGENTS.md", "alpha/.agents/packs/python.md"):
            with self.subTest(path=path):
                self.assertEqual(list(self.rows([path], gates)), ["rules"])
        self.assertEqual(self.rows(["alpha/docs/AGENTS_NOTES.md"], gates), {})

    def test_a_package_gate_is_narrowed_to_the_ecosystem_packages_the_change_touched(self):
        gates = (ag.Gate("layers", "layers.py", ("*",), ("--check",), scope="package"),)
        self.assertEqual(self.rows(["alpha/alpha/a.py"], gates), {"layers": ["--check", "alpha"]})
        both = ["beta/beta/b.py", "alpha/alpha/a.py", "alpha/alpha/c.py"]
        self.assertEqual(self.rows(both, gates), {"layers": ["--check", "alpha", "beta"]})
        # A repo outside the ecosystem set, and a file in no repo: nothing to narrow to, so no run.
        self.assertEqual(self.rows(["tools/scripts/x.py", "loose/x.py"], gates), {})

    def test_a_repo_gate_is_narrowed_to_the_repos_the_change_touched(self):
        gates = (ag.Gate("english", "english.py", ("*",), scope="repo"),)
        self.assertEqual(self.rows(["tools/x.py", "alpha/a.py", "loose/x.py"], gates), {"english": ["alpha", "tools"]})
        self.assertEqual(self.rows(["loose/x.py", "root.txt"], gates), {})

    def test_a_hidden_folder_holding_a_repo_is_no_repo_of_a_repo_gate(self):
        # .claude keeps the ledgers' history in a git repo of its own: tooling state,
        # which no gate reads whole, so a ledger edit narrows a repo gate to nothing.
        (self.workspace / ".claude" / ".git").mkdir(parents=True)
        gates = (ag.Gate("english", "english.py", ("*",), scope="repo"),)
        self.assertEqual(self.rows([".claude/BACKLOG.md"], gates), {})
        self.assertEqual(self.rows([".claude/BACKLOG.md", "alpha/a.py"], gates), {"english": ["alpha"]})

    def test_a_change_to_a_gate_itself_runs_it_whole(self):
        # Its script, or a file it declares its own (a baseline), can change its verdict
        # everywhere and sits in no package: narrowed to what was touched, it ran nothing.
        gates = (
            ag.Gate("layers", "layers.py", ("*",), ("--check",), scope="package", own=("layers_baseline.json",)),
            ag.Gate("english", "english.py", ("*",), scope="repo"),
            ag.Gate("docs", "docs.py", ("*.md",)),
        )
        self.assertEqual(self.rows(["m3trik/scripts/layers_baseline.json"], gates), {"layers": ["--check"]})
        self.assertEqual(self.rows(["m3trik/scripts/docs.py"], gates), {"docs": []})
        self.assertEqual(self.rows(["tools/english.py"], gates)["english"], [], "every repo, not the one it sits in")
        beside = self.rows(["alpha/alpha/a.py", "m3trik/scripts/layers.py"], gates)
        self.assertEqual(beside["layers"], ["--check"], "whole, not the one package touched beside it")

    def test_the_workspace_is_handed_to_a_gate_that_asks_for_it(self):
        gates = (ag.Gate("docs", "docs.py", ("*.md",), ("--workspace", "{workspace}")),)
        self.assertEqual(self.rows(["alpha/README.md"], gates), {"docs": ["--workspace", str(self.workspace)]})

    def test_paths_are_read_as_the_shell_gave_them(self):
        gates = (ag.Gate("layers", "layers.py", ("*.py",), scope="package"),)
        absolute = str(self.workspace / "alpha" / "alpha" / "a.py")
        windows = "alpha\\alpha\\a.py"
        for path in (absolute, windows, "./alpha/alpha/a.py"):
            with self.subTest(path=path):
                self.assertEqual(self.rows([path], gates), {"layers": ["alpha"]})
        outside = str(self.workspace.parent / "elsewhere" / "a.py")
        self.assertEqual(self.rows([outside], gates), {})


class TestRun(_Workspace):
    def run_main(self, *argv: str) -> tuple:
        out = io.StringIO()
        with redirect_stdout(out):
            code = ag.main(list(argv), workspace=self.workspace, gates=self.gates, scripts=self.scripts)
        return code, out.getvalue()

    def test_the_plan_names_each_gate_and_its_command_and_runs_nothing(self):
        self.gates = (ag.Gate("layers", self.gate("layers"), ("*.py",), ("--check",), scope="package"),)
        code, out = self.run_main("alpha/alpha/a.py")
        self.assertEqual(code, 0)
        self.assertIn("layers: python m3trik/scripts/layers.py --check alpha", out)
        self.assertNotIn("ran", out)

    def test_no_gate_reached_says_so(self):
        self.gates = (ag.Gate("docs", self.gate("docs"), ("*.md",)),)
        for flag in ((), ("--run",)):
            with self.subTest(flag=flag):
                code, out = self.run_main("alpha/alpha/a.py", *flag)
                self.assertEqual(code, 0)
                self.assertIn("No gate reaches these changes.", out)

    def test_passing_gates_are_one_line(self):
        self.gates = (
            ag.Gate("layers", self.gate("layers"), ("*.py",), scope="package"),
            ag.Gate("english", self.gate("english"), ("*",), scope="repo"),
        )
        code, out = self.run_main("alpha/alpha/a.py", "--run")
        self.assertEqual(code, 0)
        self.assertEqual(out.strip(), "=== affected gates: all passed (layers, english) ===")

    def run_described(self, *argv: str, docs) -> tuple:
        out = io.StringIO()
        with redirect_stdout(out):
            code = ag.main(list(argv), workspace=self.workspace, gates=self.gates, scripts=self.scripts, docs=docs)
        return code, out.getvalue().strip().splitlines()

    def test_the_docs_that_describe_the_change_are_named_above_the_verdict(self):
        # A page goes wrong when its code changes and nothing points at it: the run that checks a change names them.
        self.gates = (ag.Gate("layers", self.gate("layers"), ("*.py",), scope="package"),)
        found = [ad.Described("alpha/docs/a.md", ("Bake",), 3), ad.Described("alpha/docs/b.md", (), 1)]
        code, lines = self.run_described("alpha/alpha/a.py", "--run", docs=lambda files, workspace: found)
        self.assertEqual(code, 0)
        self.assertEqual(lines[-2], ad.line(found))
        self.assertEqual(lines[-1], "=== affected gates: all passed (layers); 2 docs describe what changed, named above ===")

    def test_a_change_no_gate_reaches_still_names_its_docs(self):
        self.gates = (ag.Gate("docs", self.gate("docs"), ("*.md",)),)
        found = [ad.Described("alpha/docs/a.md", ("Bake",), 3)]
        for flag in ((), ("--run",)):
            with self.subTest(flag=flag):
                code, lines = self.run_described("alpha/alpha/a.py", *flag, docs=lambda files, workspace: found)
                self.assertEqual((code, lines), (0, [ad.line(found), "No gate reaches these changes."]))

    def test_a_pointer_that_fails_never_fails_the_gates(self):
        self.gates = (ag.Gate("layers", self.gate("layers"), ("*.py",), scope="package"),)

        def broken(files, workspace):
            raise RuntimeError("git is away")

        code, lines = self.run_described("alpha/alpha/a.py", "--run", docs=broken)
        self.assertEqual((code, lines), (0, ["=== affected gates: all passed (layers) ==="]))

    def test_a_failing_gate_fails_the_run_with_its_output(self):
        self.gates = (
            ag.Gate("layers", self.gate("layers", "print('alpha/a.py imports up: beta')\nsys.exit(1)\n"), ("*.py",), scope="package"),
            ag.Gate("english", self.gate("english"), ("*",), scope="repo"),
        )
        code, out = self.run_main("alpha/alpha/a.py", "--run")
        self.assertEqual(code, 1)
        self.assertIn("--- layers: FAILED (exit 1): python m3trik/scripts/layers.py alpha", out)
        self.assertIn("alpha/a.py imports up: beta", out)
        self.assertNotIn("--- english", out, "a passing gate adds nothing")
        self.assertTrue(out.strip().endswith("=== affected gates: FAILED: layers ==="))

    def test_a_long_failure_keeps_its_last_lines(self):
        body = f"for i in range({ag.TAIL + 20}): print('finding', i)\nsys.exit(1)\n"
        self.gates = (ag.Gate("layers", self.gate("layers", body), ("*.py",), scope="package"),)
        code, out = self.run_main("alpha/alpha/a.py", "--run")
        self.assertEqual(code, 1)
        self.assertIn(f"finding {ag.TAIL + 19}", out)
        self.assertNotIn("finding 0\n", out)

    def test_a_gate_that_outlasts_its_time_fails_by_name(self):
        self.gates = (ag.Gate("slow", self.gate("slow", "import time\ntime.sleep(30)\n"), ("*.py",), scope="package"),)
        out = io.StringIO()
        with redirect_stdout(out):
            code = ag.main(
                ["alpha/alpha/a.py", "--run", "--timeout", "1"],
                workspace=self.workspace, gates=self.gates, scripts=self.scripts,
            )
        self.assertEqual(code, 1)
        self.assertIn("--- slow: FAILED (no answer in 1s)", out.getvalue())

    def test_a_stopped_gate_takes_what_it_started_with_it(self):
        """Bug: a gate stopped at its time was ended alone, and the run then waited for its
        output to close, which a process it had started still held: for good when the gate
        was stopped as it started one (Windows leaves that one suspended).
        Fixed: 2026-12-24"""
        held = "import subprocess, sys, time\nsubprocess.Popen([sys.executable, '-c', 'import time; time.sleep(90)'])\ntime.sleep(90)\n"
        self.gates = (ag.Gate("slow", self.gate("slow", held), ("*.py",), scope="package"),)
        began = time.monotonic()
        with redirect_stdout(io.StringIO()):
            code = ag.main(
                ["alpha/alpha/a.py", "--run", "--timeout", "5"],
                workspace=self.workspace, gates=self.gates, scripts=self.scripts,
            )
        self.assertEqual(code, 1)
        self.assertLess(time.monotonic() - began, 45, "it waited for what the gate had started")

    def test_a_missing_gate_script_fails_by_name(self):
        self.gates = (ag.Gate("gone", "gone.py", ("*.py",), scope="package"),)
        code, out = self.run_main("alpha/alpha/a.py", "--run")
        self.assertEqual(code, 1)
        self.assertIn("--- gone: FAILED", out)


@unittest.skipUnless((ag.WORKSPACE / "pythontk" / ".git").exists(), "needs the workspace's repos")
class TestTheRealTable(unittest.TestCase):
    """The declared gates, held to the workspace they are declared for."""

    def test_every_gate_is_a_script_the_gates_table_already_names(self):
        table = (ag.SCRIPTS / "AGENTS.md").read_text(encoding="utf-8")
        for gate in ag.GATES:
            with self.subTest(gate=gate.name):
                self.assertTrue((ag.SCRIPTS / gate.script).is_file(), f"scripts/{gate.script} does not exist")
                self.assertIn(f"`{gate.script}", table, "an edit-time gate adds no check: the gates table names it")

    def test_gate_names_are_unique(self):
        names = [gate.name for gate in ag.GATES]
        self.assertEqual(len(names), len(set(names)))

    def test_a_pattern_naming_one_file_or_folder_still_finds_it(self):
        # A wildcard-only pattern cannot go stale; one that names a file or a folder can, when that moves.
        import fnmatch
        import subprocess

        if not ag.sync.repos(ag.WORKSPACE):
            self.skipTest("a copy with no history (affected_tests.py --on): git names no file in it")
        listed = []
        for repo in (ag.WORKSPACE / name for name in ag.sync.repos(ag.WORKSPACE)):
            # Tracked files and new ones not yet committed (never an ignored file): the tree as it stands.
            done = subprocess.run(
                ["git", "-C", str(repo), "ls-files", "--cached", "--others", "--exclude-standard"],
                capture_output=True, text=True, encoding="utf-8", errors="replace",
            )
            listed += [f"{repo.name}/{line}" for line in done.stdout.splitlines()]
        self.assertTrue(listed, "git listed nothing")
        for gate in ag.GATES:
            for pattern in gate.patterns + gate.own:
                if not any(ch.isalnum() for ch in pattern.replace("*", "").split(".")[0]):
                    continue  # ``*``, ``*.py``: a kind of file, never one place
                with self.subTest(gate=gate.name, pattern=pattern):
                    self.assertTrue(
                        any(ag.matches(path, pattern) for path in listed),
                        f"{gate.name}: nothing in the workspace matches {pattern!r} (fnmatch: {fnmatch.translate(pattern)})",
                    )

    def test_a_script_a_gate_imports_runs_it_whole(self):
        """``check_docs`` and ``check_english_only`` call ``sync_workspace.repos``,
        and the English gate reads files through ``check_public_hygiene``: a
        change to either can change their verdict everywhere (2026-12-04 review:
        ``docs`` was not run, ``english`` ran narrowed to m3trik)."""
        reached = {gate.name: argv for gate, argv in ag.select(["m3trik/scripts/sync_workspace.py"])}
        self.assertEqual(reached.get("docs"), ["--workspace", str(ag.WORKSPACE)])
        self.assertEqual(reached.get("english"), [])
        reached = {gate.name: argv for gate, argv in ag.select(["m3trik/scripts/check_public_hygiene.py"])}
        self.assertEqual(reached.get("english"), [])

    def test_a_python_edit_in_a_package_reaches_the_gates_that_read_it(self):
        reached = {gate.name: argv for gate, argv in ag.select(["pythontk/pythontk/core_utils/_core_utils.py"])}
        self.assertEqual(reached["layers"], ["--check", "pythontk"])
        self.assertEqual(reached["english"], ["pythontk"])
        self.assertNotIn("docs", reached)

    def test_a_file_a_gate_reads_reaches_it(self):
        # Each is read by its gate's script, and its change reached no run of it.
        format_folder = "pythontk/pythontk/core_utils/engines/scene_export"
        reads = {
            "m3trik/scripts/check_layers_baseline.json": ("layers", ["--check"]),
            "m3trik/scripts/check_layers.py": ("layers", ["--check"]),
            "m3trik/scripts/saved_names_baseline.json": ("saved names", []),
            "m3trik/scripts/check_idioms_baseline.json": ("idioms", ["--check"]),
            "m3trik/scripts/check_csharp_baseline.json": ("csharp", ["--check"]),
            "m3trik/scripts/check_english_only.py": ("english", []),
            "m3trik/scripts/american_spelling.py": ("english", []),
            "m3trik/scripts/american_spelling_baseline.json": ("english", []),
            "m3trik/scripts/check_ui_spacers.py": ("ui spacers", []),
            "m3trik/docs/design/CODEBASE_MANIFEST.md": ("workspace", ["--check"]),
            "mayatk/docs/reference/data_nodes.md": ("scene records", ["--check"]),
            "mayatk/mayatk/env_utils/fbx_utils.py": ("scene records", ["--check"]),
            "blendertk/blendertk/env_utils/fbx_utils.py": ("scene records", ["--check"]),
            "pythontk/docs/reference/formats/deliverable_format.md": ("scene records", ["--check"]),
            f"{format_folder}/scene_records.schema.json": ("scene records", ["--check"]),
            "tentacle/pyproject.toml": ("scene records", ["--check"]),
            "m3trik/pm_doctor.py": ("shared bat", ["--check"]),
            "mayatk/mayatk/env_utils/pm_doctor.py": ("shared bat", ["--check"]),
            "uitk/AGENTS.md": ("context budget", ["--no-runtime", "--no-memory"]),
            "m3trik/workspace.json": ("context budget", ["--no-runtime", "--no-memory"]),
        }
        for path, (name, argv) in reads.items():
            with self.subTest(path=path):
                reached = {gate.name: args for gate, args in ag.select([path])}
                self.assertEqual(reached.get(name), argv)

    def test_an_instruction_file_reaches_the_workspace_check(self):
        for path in ("pythontk/AGENTS.md", "m3trik/agents/packs/python.md", "uitk/.agents/packs/principles.md"):
            with self.subTest(path=path):
                reached = [gate.name for gate, _ in ag.select([path])]
                self.assertIn("workspace", reached)
                self.assertIn("docs", reached)


if __name__ == "__main__":
    unittest.main()
