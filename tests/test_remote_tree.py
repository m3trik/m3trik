#!/usr/bin/python
# coding=utf-8
"""``remote_tree.RemoteTree``, the workspace on another machine, and ``affected_tests.run`` over it.

The machine is a stand-in: what it is sent and told to run is read, nothing leaves this one.
"""
import contextlib
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import affected_tests as at  # noqa: E402
from remote_tree import RemoteTree  # noqa: E402


class _Machine:
    """A ``ptk.RemoteWorkspace`` that keeps what it is told, and answers *said* and *code*."""

    windows = True
    REPORT = "a tool: 3 scenes, 4 runs in 1.0 s, ok\n"
    #: Whether the connection to it drops while a command runs.
    lost = False

    def __init__(self, programs=("tests_python",), said="1 passed in 0.1s\n", code=0):
        self.programs = {name: f"M:/{name}.exe" for name in programs}
        self.said, self.code = said, code
        self.sends, self.runs, self.uses, self.screens, self.files, self.closed = [], [], [], [], {}, False

    def send_version(self, repos, folder, exclude=()):
        self.sends.append((repos, folder, tuple(exclude)))
        return SimpleNamespace(sent=["a.py", "b.py"], path=f"M:/jobs/{folder}/{len(self.sends)}")

    def write(self, path, text):
        self.files[path] = text

    def fetch(self, path, here):
        (Path(here) / Path(path).name).write_text(self.files[path], encoding="utf-8")

    def run(self, command, cwd, env, on_output=None, screen=False, uses=()):
        self.runs.append((command, cwd, env))
        self.uses.append(list(uses))
        report = env.get("TRIAL_REPORT")
        if report:  # a trial adds to the file it was named: one in a folder that is not there is an error
            self.files[report] += self.REPORT
        if self.lost:
            on_output("two tests in, ")
            raise ConnectionError("the connection dropped")
        self.screens.append(screen)
        if on_output:
            on_output(self.said)
        return self.code

    def __exit__(self, *_):
        self.closed = True


class TestRemoteTree(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory(prefix="remote_tree_")
        self.addCleanup(scratch.cleanup)
        self.workspace = Path(scratch.name).resolve()
        self.machine = _Machine()
        self.tree = RemoteTree("box", ["pythontk", "m3trik"], workspace=self.workspace, remote=self.machine)

    def test_the_repos_are_sent_side_by_side_without_history_or_scratch(self):
        self.assertEqual(self.tree.send(), 2)
        repos = {name: self.workspace / name for name in ("pythontk", "m3trik")}
        self.assertEqual([row[:2] for row in self.machine.sends], [(repos, "trees")], "as one: the machine is asked once")
        for left in (".git", "temp_tests", "__pycache__"):
            self.assertIn(left, self.machine.sends[0][2])
        # What a package declares (its operations) is found by its entry points, which its egg-info holds.
        self.assertFalse([p for p in self.machine.sends[0][2] if "egg-info" in p])

    def test_a_command_is_said_in_that_machines_paths_and_python(self):
        script = self.workspace / "pythontk" / "tests" / "run.py"
        self.tree.send()
        self.tree.run([sys.executable, script, "-k", "one"], {"REPORT": str(self.workspace / "m3trik" / "r.txt")})
        ((command, cwd, env),) = self.machine.runs
        self.assertEqual(command, ["{tests_python}", "M:/jobs/trees/1/pythontk/tests/run.py", "-k", "one"])
        self.assertEqual(cwd, "M:/jobs/trees/1")
        self.assertEqual(env["REPORT"], "M:/jobs/trees/1/m3trik/r.txt")
        self.assertEqual(env["PYTHONPATH"], "M:/jobs/trees/1/pythontk;M:/jobs/trees/1/m3trik")

    def test_a_run_stays_on_what_was_sent_for_it_whatever_is_sent_meanwhile(self):
        """Seen 12-25: a long run read a module late, after another session had sent a newer one into its folder."""
        self.tree.send()
        other = RemoteTree("box", ["pythontk", "m3trik"], workspace=self.workspace, remote=self.machine)
        other.send()
        for tree in (self.tree, other, self.tree):
            tree.run([sys.executable, "x.py"])
        self.assertEqual([cwd for _command, cwd, _env in self.machine.runs], ["M:/jobs/trees/%d" % n for n in (1, 2, 1)])
        self.assertEqual(self.machine.uses, [["M:/jobs/trees/%d" % n] for n in (1, 2, 1)], "kept while it runs")

    def test_a_machine_with_no_python_for_tests_is_refused_by_name(self):
        with self.assertRaisesRegex(ValueError, "box names no 'tests_python' program"):
            RemoteTree("box", ["pythontk"], workspace=self.workspace, remote=_Machine(programs=()))

    def test_it_takes_a_python_and_the_programs_it_names(self):
        self.assertTrue(self.tree.takes([sys.executable, "x.py"]))
        self.assertFalse(self.tree.takes(["dotnet", "test"]))
        self.machine.programs["dotnet"] = "M:/dotnet.exe"
        self.assertTrue(self.tree.takes(["dotnet", "test"]))
        self.tree.run(["dotnet", "test"])
        self.assertEqual(self.machine.runs[-1][0], ["{dotnet}", "test"])


class TestAffectedTestsOnAMachine(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory(prefix="remote_tree_")
        self.addCleanup(scratch.cleanup)
        self.workspace = Path(scratch.name).resolve()
        for repo in ("m3trik", "unitytk"):
            (self.workspace / repo / "tests").mkdir(parents=True)
        for cached in (at.packages,):
            clear = getattr(cached, "cache_clear", None)
            if clear:
                clear()
                self.addCleanup(clear)

    def _run(self, machine, argv, name="m3trik", sel=None):
        tree = RemoteTree("box", ["m3trik"], workspace=self.workspace, remote=machine)
        tree.send()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = at.run([(name, argv, ["test_tool"])], workspace=self.workspace, sel=sel, tree=tree)
        return code, out.getvalue()

    def test_a_trials_report_is_written_there_and_read_here(self):
        """Its folder is scratch, which never travels: on a machine that had run nothing yet, every trial failed on it."""
        with mock.patch.object(at.Selection, "trials_of", return_value=["a tool"]):
            code, said = self._run(_Machine(), [sys.executable, "x.py"], "unitytk", at.Selection())
        self.assertEqual(code, 0, said)
        (report,) = (self.workspace / "unitytk" / "tests" / "temp_tests").glob("affected_*_trials.txt")
        self.assertEqual(report.read_text(encoding="utf-8"), _Machine.REPORT)

    def test_a_machine_lost_as_a_suite_runs_fails_it_and_the_next_one_runs(self):
        machine = _Machine()
        machine.lost = True
        code, said = self._run(machine, [sys.executable, "x.py"])
        self.assertEqual(code, 1, said)
        (log,) = (self.workspace / "m3trik" / "tests" / "temp_tests").glob("affected_*.log")
        text = log.read_text(encoding="utf-8")
        self.assertIn("two tests in", text)
        self.assertIn("did not finish", text)
        self.assertIn("the connection dropped", text)

    def test_a_run_is_judged_by_what_the_machine_said_and_its_log_is_here(self):
        machine = _Machine()
        code, said = self._run(machine, [sys.executable, "x.py"])
        self.assertEqual((code, len(machine.runs)), (0, 1), said)
        (log,) = (self.workspace / "m3trik" / "tests" / "temp_tests").glob("affected_*.log")
        self.assertIn("1 passed", log.read_text(encoding="utf-8"))
        code, said = self._run(_Machine(said="1 failed in 0.1s\n", code=1), [sys.executable, "x.py"])
        self.assertEqual(code, 1, said)

    def test_a_suite_that_opens_windows_gets_that_machines_screen(self):
        """Seen 12-25: over a connection, Unity ends at the first editor window a test opens."""
        machine = _Machine()
        for name in ("m3trik", "unity_edit_mode"):
            self._run(machine, [sys.executable, "x.py"], name)
        machine.windows = False
        self._run(machine, [sys.executable, "x.py"], "unity_edit_mode")
        self.assertEqual(machine.screens, [False, True, False])

    def test_only_what_the_run_set_of_the_environment_travels(self):
        machine = _Machine()
        self._run(machine, [sys.executable, "x.py"])
        self.assertNotIn("PATH", machine.runs[0][2])
        self.assertLessEqual({"PATH", "Path"} & set(machine.runs[0][2]), set())

    def test_what_a_run_sets_travels_though_this_shell_has_it_set_the_same(self):
        machine = _Machine()
        kept = {"QT_QPA_PLATFORM": "offscreen", "PYTHONIOENCODING": "utf-8", "UNITYTK_PYTHON": "C:/here/python.exe"}
        with mock.patch.dict(os.environ, kept):
            self._run(machine, [sys.executable, "x.py"], "unity_models_dotnet")
        sent = machine.runs[0][2]
        self.assertEqual((sent["QT_QPA_PLATFORM"], sent["PYTHONIOENCODING"]), ("offscreen", "utf-8"))
        self.assertEqual(sent["UNITYTK_PYTHON"], "{tests_python}", "that machine's own, never a path of this one")

    def test_a_program_the_machine_lacks_runs_here_and_is_said(self):
        """Seen 12-24: ``dotnet test`` sent to a machine with an older SDK failed there."""
        machine = _Machine()
        # Any program here that is not this Python by name: its own path spelled another way.
        other = os.path.join(os.path.dirname(sys.executable), ".", os.path.basename(sys.executable))
        code, said = self._run(machine, [other, "-c", "print('1 passed in 0.1s')"])
        self.assertEqual((code, machine.runs), (0, []), said)
        self.assertIn("(here: box names no ", said)


if __name__ == "__main__":
    unittest.main()
