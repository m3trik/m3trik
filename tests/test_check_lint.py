#!/usr/bin/python
# coding=utf-8
"""Tests for scripts/check_lint.py: each repo's own CI lint commands, read from
its workflows and run before a release. A stand-in linter answers for the real
one, so the reading, the pin and the verdicts are tested without it; one test
then runs the real linter where this interpreter has it, and the real
workspace's packages are held to one pin.
"""
import io
import sys
import tempfile
import textwrap
import unittest
from contextlib import redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import check_lint as cl  # noqa: E402

#: A lint job as the packages write it: the pin in one step, the command in the next.
JOB = """\
jobs:
  lint:
    # ``ruff check`` only -- NOT ``ruff format --check``.
    name: Lint
    steps:
      - uses: actions/checkout@v4
      - name: Install ruff
        run: pip install ruff=={pin}
      - name: ruff check
        run: {command}
"""

#: The same, written as one step's block (blendertk's shape).
BLOCK = """\
jobs:
  static-analysis:
    steps:
      - name: Lint (ruff, declared rule set)
        run: |
          python -m pip install --upgrade pip
          # Pinned exactly: `ruff check .` still reports findings under tests/.
          pip install ruff=={pin}
          {command}
"""

#: A linter that answers as the files beside it say: its version, then per run
#: ``findings.txt`` (exit 1 with that text) or ``broken.txt`` (exit 2).
STAND_IN = """\
import os, sys
here = os.path.dirname(os.path.abspath(__file__))
args = sys.argv[1:]
if args == ["--version"]:
    print("ruff " + open(os.path.join(here, "version.txt")).read().strip())
    sys.exit(0)
with open(os.path.join(here, "calls.txt"), "a") as log:
    log.write(os.path.basename(os.getcwd()) + "|" + " ".join(args) + "\\n")
for name, code in (("findings.txt", 1), ("broken.txt", 2)):
    if os.path.exists(name):
        print(open(name).read().strip())
        sys.exit(code)
print("All checks passed!")
"""


class _Workspace(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.workspace = Path(self._tmp.name) / "ws"
        self.workspace.mkdir()
        tool = Path(self._tmp.name) / "tool"
        tool.mkdir()
        (tool / "ruff.py").write_text(STAND_IN, encoding="utf-8")
        (tool / "version.txt").write_text("0.15.17", encoding="utf-8")
        self.tool = tool
        self.ruff = [sys.executable, str(tool / "ruff.py")]

    def tearDown(self):
        self._tmp.cleanup()

    def repo(self, name: str, **workflows: str) -> Path:
        """A repo whose workflow files are *workflows* (stem -> text)."""
        repo = self.workspace / name
        (repo / ".git").mkdir(parents=True)
        for stem, text in workflows.items():
            target = repo / ".github" / "workflows" / f"{stem}.yml"
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(textwrap.dedent(text), encoding="utf-8")
        return repo

    def check(self, *names: str, ruff="stand-in") -> tuple:
        out = io.StringIO()
        with redirect_stdout(out):
            code = cl.check(list(names), self.workspace, ruff=self.ruff if ruff == "stand-in" else ruff)
        return code, out.getvalue()

    def calls(self) -> list:
        log = self.tool / "calls.txt"
        return log.read_text(encoding="utf-8").splitlines() if log.is_file() else []


class TestReading(_Workspace):
    def test_a_step_that_runs_the_linter_is_its_command(self):
        repo = self.repo("alpha", tests=JOB.format(pin="0.15.17", command="ruff check ."))
        self.assertEqual(cl.commands(repo), [("tests.yml", "ruff check .")])
        self.assertEqual(cl.pins(repo), ["0.15.17"])

    def test_a_line_of_a_steps_block_is_its_command(self):
        repo = self.repo("alpha", static=BLOCK.format(pin="0.15.17", command="ruff check alpha"))
        self.assertEqual(cl.commands(repo), [("static.yml", "ruff check alpha")])
        self.assertEqual(cl.pins(repo), ["0.15.17"])

    def test_a_steps_name_and_a_comment_are_not_commands(self):
        text = JOB.format(pin="0.15.17", command="echo nothing")
        repo = self.repo("alpha", tests=text)
        self.assertIn("- name: ruff check", text)
        self.assertIn("# ``ruff check`` only", text)
        self.assertEqual(cl.commands(repo), [])

    def test_a_trailing_comment_is_not_part_of_the_command(self):
        repo = self.repo("alpha", tests=JOB.format(pin="0.15.17", command="ruff check alpha  # the package only"))
        self.assertEqual(cl.commands(repo), [("tests.yml", "ruff check alpha")])

    def test_the_linter_run_as_a_module_is_the_same_command(self):
        repo = self.repo("alpha", tests=JOB.format(pin="0.15.17", command="python -m ruff check alpha"))
        self.assertEqual(cl.commands(repo), [("tests.yml", "ruff check alpha")])
        self.assertEqual(cl.unread(repo), [])

    def test_a_line_that_names_the_lint_and_is_no_command_is_unread(self):
        named = {
            '"ruff check ."': '"ruff check ."',
            "pip install ruff && ruff check .": "pip install ruff && ruff check .",
            "echo x  # then ruff check": None,  # a comment names nothing
        }
        for command, line in named.items():
            with self.subTest(command=command):
                repo = self.repo(f"r{abs(hash(command))}", tests=JOB.format(pin="0.15.17", command=command))
                self.assertEqual(cl.unread(repo), [("tests.yml", f"run: {line}")] if line else [])
        action = self.repo("action", lint="jobs:\n  lint:\n    steps:\n      - uses: astral-sh/ruff-action@v3\n")
        self.assertEqual(cl.unread(action), [("lint.yml", "uses: astral-sh/ruff-action@v3")])

    def test_each_command_is_read_once_in_file_order(self):
        repo = self.repo(
            "alpha",
            a_tests=JOB.format(pin="0.15.17", command="ruff check ."),
            b_publish=JOB.format(pin="0.15.17", command="ruff check ."),
            c_static=BLOCK.format(pin="0.15.17", command="ruff check alpha --select F"),
        )
        self.assertEqual(
            cl.commands(repo), [("a_tests.yml", "ruff check ."), ("c_static.yml", "ruff check alpha --select F")]
        )

    def test_a_repo_with_no_workflows_has_none(self):
        repo = self.repo("alpha")
        self.assertEqual(cl.commands(repo), [])
        self.assertEqual(cl.pins(repo), [])


class TestCheck(_Workspace):
    def test_a_clean_run_passes_and_is_run_from_the_repo_with_its_own_arguments(self):
        self.repo("alpha", tests=JOB.format(pin="0.15.17", command="ruff check ."))
        self.repo("beta", tests=JOB.format(pin="0.15.17", command="ruff check beta --select F"))
        code, out = self.check("alpha", "beta")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.calls(), ["alpha|check .", "beta|check beta --select F"])
        self.assertIn("[lint] OK", out)
        self.assertIn("alpha (ruff check .)", out)

    def test_a_finding_fails_with_the_linters_report(self):
        repo = self.repo("alpha", tests=JOB.format(pin="0.15.17", command="ruff check ."))
        (repo / "findings.txt").write_text("alpha/mod.py:3:5: E731 Do not assign a `lambda`\nFound 1 error.", encoding="utf-8")
        code, out = self.check("alpha")
        self.assertEqual(code, 1, out)
        self.assertIn("alpha/mod.py:3:5: E731", out)
        self.assertIn("[lint] FAIL: alpha: ruff check . (tests.yml)", out)

    def test_every_repo_is_checked_before_the_verdict(self):
        first = self.repo("alpha", tests=JOB.format(pin="0.15.17", command="ruff check ."))
        (first / "findings.txt").write_text("alpha/a.py:1:1: F401", encoding="utf-8")
        second = self.repo("beta", tests=JOB.format(pin="0.15.17", command="ruff check ."))
        (second / "findings.txt").write_text("beta/b.py:1:1: F401", encoding="utf-8")
        code, out = self.check("alpha", "beta")
        self.assertEqual(code, 1, out)
        self.assertIn("alpha/a.py", out)
        self.assertIn("beta/b.py", out)

    def test_a_repo_whose_workflows_run_no_linter_has_nothing_to_hold(self):
        self.repo("alpha", tests="jobs:\n  test:\n    steps:\n      - run: python -m pytest\n")
        code, out = self.check("alpha", ruff=None)  # and so needs no linter here
        self.assertEqual(code, 0, out)
        self.assertIn("alpha: no `ruff check` in its workflows", out)
        self.assertEqual(self.calls(), [])

    def test_another_version_than_the_pinned_one_is_no_answer(self):
        self.repo("alpha", tests=JOB.format(pin="0.15.17", command="ruff check ."))
        (self.tool / "version.txt").write_text("0.16.0", encoding="utf-8")
        code, out = self.check("alpha")
        self.assertEqual(code, 2, out)
        self.assertIn("pin ruff 0.15.17", out)
        self.assertIn("0.16.0", out)
        self.assertIn("pip install ruff==0.15.17", out)
        self.assertEqual(self.calls(), [], "a linter that is not CI's is not run: its answer is not CI's")

    def test_two_pins_in_one_repo_are_no_answer(self):
        self.repo(
            "alpha",
            tests=JOB.format(pin="0.15.17", command="ruff check ."),
            static=BLOCK.format(pin="0.14.0", command="ruff check alpha"),
        )
        code, out = self.check("alpha")
        self.assertEqual(code, 2, out)
        self.assertIn("0.14.0", out)
        self.assertIn("0.15.17", out)

    def test_an_unpinned_command_runs_with_the_linter_here(self):
        self.repo("alpha", tests="jobs:\n  lint:\n    steps:\n      - run: ruff check .\n")
        code, out = self.check("alpha")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.calls(), ["alpha|check ."])

    def test_no_linter_here_is_no_answer_and_names_the_install(self):
        self.repo("alpha", tests=JOB.format(pin="0.15.17", command="ruff check ."))
        code, out = self.check("alpha", ruff=None)
        self.assertEqual(code, 2, out)
        self.assertIn("pip install ruff==0.15.17", out)

    def test_a_linter_that_breaks_is_no_answer_never_a_pass(self):
        repo = self.repo("alpha", tests=JOB.format(pin="0.15.17", command="ruff check ."))
        (repo / "broken.txt").write_text("error: Failed to parse pyproject.toml", encoding="utf-8")
        code, out = self.check("alpha")
        self.assertEqual(code, 2, out)
        self.assertIn("Failed to parse pyproject.toml", out)

    def test_a_command_the_shell_would_have_to_read_is_no_answer(self):
        for command in ("ruff check . && echo done", "ruff check . | tee lint.txt", "ruff check $SCOPE"):
            with self.subTest(command=command):
                name = f"r{abs(hash(command))}"
                self.repo(name, tests=JOB.format(pin="0.15.17", command=command))
                code, out = self.check(name)
                self.assertEqual(code, 2, out)
                self.assertIn("cannot run", out)
        self.assertEqual(self.calls(), [])

    def test_a_command_nothing_could_split_is_no_answer(self):
        # A line continuation and an open quote: the reader raised, and the release saw a crash.
        for command in ("ruff check alpha \\", 'ruff check "alpha'):
            with self.subTest(command=command):
                name = f"r{abs(hash(command))}"
                self.repo(name, tests=JOB.format(pin="0.15.17", command=command))
                code, out = self.check(name)
                self.assertEqual(code, 2, out)
                self.assertIn("cannot run", out)
        self.assertEqual(self.calls(), [])

    def test_a_lint_named_in_a_form_this_cannot_run_is_no_answer(self):
        # Each read as "no `ruff check`, nothing to hold": a pass for a lint nobody ran.
        self.repo("quoted", tests=JOB.format(pin="0.15.17", command='"ruff check ."'))
        self.repo("action", lint="jobs:\n  lint:\n    steps:\n      - uses: astral-sh/ruff-action@v3\n")
        for name, workflow in (("quoted", "tests.yml"), ("action", "lint.yml")):
            with self.subTest(name=name):
                code, out = self.check(name)
                self.assertEqual(code, 2, out)
                self.assertIn(f"NO ANSWER for {name}", out)
                self.assertIn(workflow, out)
                self.assertNotIn("nothing to hold", out)
        self.assertEqual(self.calls(), [])

    def test_a_command_it_can_run_still_runs_beside_one_it_cannot(self):
        first = self.repo(
            "alpha",
            a_tests=JOB.format(pin="0.15.17", command="ruff check alpha"),
            b_static=JOB.format(pin="0.15.17", command="pip install x && ruff check tests"),
        )
        code, out = self.check("alpha")
        self.assertEqual(code, 2, out)
        self.assertEqual(self.calls(), ["alpha|check alpha"])
        (first / "findings.txt").write_text("alpha/a.py:1:1: F401", encoding="utf-8")
        self.assertEqual(self.check("alpha")[0], 1, "a finding outranks what could not be read")

    def test_a_version_asked_for_other_than_by_one_pin_is_no_answer(self):
        # A range or a matrix value read as no pin at all, so any linter here answered.
        for asked in ("ruff>=0.15", "ruff~=0.15.0", "ruff==${{ matrix.ruff }}"):
            with self.subTest(asked=asked):
                name = f"r{abs(hash(asked))}"
                self.repo(name, tests=JOB.format(pin="0.15.17", command="ruff check .").replace("ruff==0.15.17", asked))
                code, out = self.check(name)
                self.assertEqual(code, 2, out)
                self.assertIn(asked.split()[0], out)
        self.assertEqual(self.calls(), [])

    def test_a_finding_outranks_no_answer(self):
        first = self.repo("alpha", tests=JOB.format(pin="0.15.17", command="ruff check ."))
        (first / "findings.txt").write_text("alpha/a.py:1:1: F401", encoding="utf-8")
        self.repo("beta", tests=JOB.format(pin="0.1.0", command="ruff check ."))
        code, out = self.check("alpha", "beta")
        self.assertEqual(code, 1, out)

    def test_a_name_that_is_not_a_repo_is_no_answer(self):
        (self.workspace / "loose").mkdir()
        code, out = self.check("loose")
        self.assertEqual(code, 2, out)
        self.assertIn("not a git repo", out)


class TestMain(_Workspace):
    def test_no_name_checks_every_repo_of_the_workspace(self):
        self.repo("alpha", tests="jobs: {}\n")
        self.repo("beta", tests="jobs: {}\n")
        (self.workspace / "loose").mkdir()
        (self.workspace / ".claude" / ".git").mkdir(parents=True)  # tooling state, never a unit
        out = io.StringIO()
        with redirect_stdout(out):
            code = cl.main(["--workspace", str(self.workspace)])
        self.assertEqual(code, 0, out.getvalue())
        self.assertIn("alpha: no `ruff check`", out.getvalue())
        self.assertIn("beta: no `ruff check`", out.getvalue())
        self.assertNotIn("loose", out.getvalue())
        self.assertNotIn(".claude", out.getvalue())

    def test_an_empty_workspace_is_no_answer(self):
        out = io.StringIO()
        with redirect_stdout(out):
            code = cl.main(["--workspace", str(self.workspace)])
        self.assertEqual(code, 2, out.getvalue())


@unittest.skipUnless(cl.linter(), "needs ruff in this interpreter")
class TestTheRealLinter(_Workspace):
    def test_an_unused_import_fails_and_its_removal_passes(self):
        here = cl.version(cl.linter())
        repo = self.repo("alpha", tests=JOB.format(pin=here, command="ruff check ."))
        (repo / "pyproject.toml").write_text('[tool.ruff.lint]\nselect = ["F"]\n', encoding="utf-8")
        module = repo / "mod.py"
        module.write_text("import os\n", encoding="utf-8")
        code, out = self.check("alpha", ruff=cl.linter())
        self.assertEqual(code, 1, out)
        self.assertIn("F401", out)
        module.write_text("import os\n\nprint(os.sep)\n", encoding="utf-8")
        code, out = self.check("alpha", ruff=cl.linter())
        self.assertEqual(code, 0, out)


@unittest.skipUnless((cl.WORKSPACE / "pythontk" / ".git").exists(), "needs the workspace's repos")
class TestTheRealWorkspace(unittest.TestCase):
    """The ecosystem's packages, held to what the standard says of their lint."""

    @classmethod
    def setUpClass(cls):
        import sync_workspace as sync

        cls.packages = [name for name in sync.ecosystem_packages() if (cl.WORKSPACE / name / ".git").exists()]

    def test_every_package_runs_its_lint_in_a_workflow(self):
        for name in self.packages:
            with self.subTest(package=name):
                self.assertTrue(
                    cl.commands(cl.WORKSPACE / name),
                    f"{name}: no workflow runs `ruff check`, so nothing holds its lint at a release",
                )

    def test_the_packages_name_one_pin(self):
        # The pin is written in each package's workflow (a workflow reads no other repo), and
        # only there: the standard says lint is pinned in CI, not which version, so a bump
        # touches no standard. A bump is made in every workflow, or a release stops on a
        # linter that is not the one its pull request ran.
        pins = {name: cl.pins(cl.WORKSPACE / name) for name in self.packages}
        named = {pin for found in pins.values() for pin in found}
        self.assertEqual(len(named), 1, f"the workflows pin {sorted(named) or 'no ruff'}: {pins}")
        standard = (ROOT / "docs" / "design" / "CODE_STANDARD.md").read_text(encoding="utf-8")
        self.assertIn("pinned in CI", standard)


if __name__ == "__main__":
    unittest.main()
