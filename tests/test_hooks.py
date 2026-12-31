#!/usr/bin/python
# coding=utf-8
"""Tests for the workspace plugin's hooks (claude/hooks/hooks.py), run as Claude Code
runs them: the event's JSON on stdin, the project and the plugin's data folder in
the environment, a fresh interpreter in isolated mode.
"""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest
from datetime import date, timedelta
from pathlib import Path

HOOKS = Path(__file__).resolve().parent.parent / "claude" / "hooks"


class _HookCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.project = Path(self._tmp.name) / "project"
        self.data = Path(self._tmp.name) / "data"
        (self.project / ".claude").mkdir(parents=True)
        self.data.mkdir()

    def tearDown(self):
        self._tmp.cleanup()

    def hook(self, event: str, payload: dict, *args: str) -> dict:
        """Run *event* with *payload*; the JSON it printed, or ``{}``."""
        env = dict(os.environ, CLAUDE_PROJECT_DIR=str(self.project), CLAUDE_PLUGIN_DATA=str(self.data))
        done = subprocess.run(
            [sys.executable, "-I", str(HOOKS / "hooks.py"), event, *args],
            input=json.dumps(payload).encode(),
            capture_output=True,
            env=env,
            timeout=60,
        )
        self.assertEqual((done.returncode, done.stderr.decode()), (0, ""))
        return json.loads(done.stdout) if done.stdout.strip() else {}

    def context(self, event: str, payload: dict, *args: str) -> str:
        out = self.hook(event, payload, *args)
        return out.get("hookSpecificOutput", {}).get("additionalContext", "")

    def edit(self, path: str = None, command: str = None, session: str = "s1"):
        if command is not None:
            payload = {"tool_name": "Bash", "tool_input": {"command": command}}
        else:
            payload = {"tool_name": "Edit", "tool_input": {"file_path": path}}
        self.hook("edit", dict(payload, session_id=session))

    def marker(self, session: str = "s1") -> Path:
        return self.data / "critique" / f"{session}.txt"

    def log(self) -> list:
        """The decision log's records, oldest first."""
        path = self.data / "critique" / "log.jsonl"
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.is_file() else []


class TestHooksJson(unittest.TestCase):
    def test_every_event_runs_the_script_with_no_shell(self):
        config = json.loads((HOOKS / "hooks.json").read_text(encoding="utf-8"))["hooks"]
        self.assertEqual(set(config), {"SessionStart", "PreToolUse", "PermissionRequest", "PostToolUse", "Stop"})
        for event, groups in config.items():
            for hook in (h for g in groups for h in g["hooks"]):
                with self.subTest(event=event):
                    self.assertEqual(hook["command"], "uv")  # a real executable: no shell, every OS
                    self.assertIn("${CLAUDE_PLUGIN_ROOT}/hooks/hooks.py", hook["args"])
        (edit,) = config["PostToolUse"][0]["hooks"]
        self.assertTrue(edit["async"], "no tool call may wait on the marker")
        (stop,) = config["Stop"][0]["hooks"]
        budget = int(stop["args"][stop["args"].index("--budget") + 1])
        self.assertLess(budget, stop["timeout"], "a hook that times out has its output discarded: the gates end first")
        (guard,) = config["PreToolUse"]
        self.assertNotIn("async", guard["hooks"][0], "a guard answers before the tool call runs")
        for tool in ("Bash", "PowerShell", "mcp__plugin_m3trik_ops-apply__python_exec"):
            self.assertRegex(tool, f"^(?:{guard['matcher']})$")
        for tool in ("Edit", "Write", "Read"):
            self.assertNotRegex(tool, f"^(?:{guard['matcher']})$", "a file is not run by being written")


class TestSessionStart(_HookCase):
    @property
    def rule(self) -> str:
        return _load().REPORT_NOTE

    def _backlog(self, text: str):
        (self.project / ".claude" / "BACKLOG.md").write_text(textwrap.dedent(text), encoding="utf-8")

    def _git(self, *args: str) -> str:
        done = subprocess.run(
            ["git", "-C", str(self.project / ".claude"), *args], capture_output=True, text=True, check=True
        )
        return done.stdout

    def test_a_ledger_folder_that_is_a_repo_gets_one_local_commit_per_change(self):
        """``git init`` inside ``.claude/`` makes the ledgers' history: each
        session start commits what changed since the last, honoring the
        folder's ``.gitignore``, and commits nothing when nothing changed."""
        self._git("init", "-q")
        self._git("config", "user.name", "t")
        self._git("config", "user.email", "t@t")
        (self.project / ".claude" / ".gitignore").write_text("receipts.json\n", encoding="utf-8")
        (self.project / ".claude" / "receipts.json").write_text("{}", encoding="utf-8")
        self._backlog("# Backlog\n\nNothing open.\n")
        self.hook("session-start", {})
        self.assertEqual(self._git("log", "--format=%s").split(), ["Checkpoint"])
        self.assertEqual(sorted(self._git("ls-files").split()), [".gitignore", "BACKLOG.md"])
        self.hook("session-start", {})  # nothing changed: no second commit
        self.assertEqual(len(self._git("log", "--format=%s").split()), 1)
        self._backlog("# Backlog\n\nAn entry was deleted.\n")
        self.hook("session-start", {})
        self.assertEqual(len(self._git("log", "--format=%s").split()), 2)
        self.assertEqual(self._git("status", "--porcelain"), "")

    def test_a_ledger_folder_that_is_no_repo_is_never_made_one(self):
        self._backlog("# Backlog\n\nNothing open.\n")
        self.hook("session-start", {})
        self.assertFalse((self.project / ".claude" / ".git").exists())

    def test_a_marker_no_stop_will_read_is_removed(self):
        """A session that ends mid-turn leaves its marker, and only its own Stop reads
        one: thirteen had gathered. A session start removes those past their time."""
        folder = self.data / "critique"
        folder.mkdir()
        old, waited, fresh, log = (folder / name for name in ("gone.txt", "gone.waited", "live.txt", "log.jsonl"))
        for path in (old, waited, fresh, log):
            path.write_text("x\n", encoding="utf-8")
        long_ago = time.time() - 40 * 86400
        for path in (old, waited, log):
            os.utime(path, (long_ago, long_ago))
        self.hook("session-start", {})
        self.assertEqual(sorted(p.name for p in folder.iterdir()), ["live.txt", "log.jsonl"])

    def test_no_backlog_or_no_entry_costs_only_the_reports_rule(self):
        # The rule rode the prompt ledger's note: a ledger with nothing open took it away.
        self.assertEqual(self.context("session-start", {}), self.rule)
        self._backlog("# Backlog\n\nNothing open.\n")
        self.assertEqual(self.context("session-start", {}), self.rule)

    def test_open_prompt_items_are_counted_beside_the_backlog(self):
        """The /m3trik:prompts ledger's open asks, by state, in the same context:
        a plan agreed in a prompt is followed up until it is built and verified."""
        (self.project / ".claude" / "PROMPTS.md").write_text(
            "# Prompts\n\n"
            "## 2026-11-27 | answer | four decisions\n"
            "## 2026-11-27 | build | the behavior layer\n"
            "## 2026-11-27 | build | placement\n"
            "## 2026-11-27 | someday | no state\n",
            encoding="utf-8",
        )
        line = self.context("session-start", {})
        self.assertIn("3 prompt item(s) are open in .claude/PROMPTS.md", line)
        self.assertIn("1 wait on the user's answer, 2 to build, 0 to check", line)
        self.assertTrue(line.endswith(self.rule), "the report's rule closes the note, whatever the ledgers hold")
        self.assertIn("Every turn that changes a file ends with a `Still open` block or the line `✅ **Nothing open.**`", line)
        self.assertIn("the m3trik:report skill: load it before closing a turn of real work", line)
        self.assertIn("A question for the user goes in an option dialog during the turn, never in the report", line)
        self.assertIn("WARNING 1 PROMPTS.md heading(s) carry no state (line(s) 6)", line)
        self._backlog("# Backlog\n\n## 2026-11-27 | unitytk | S2 | ready | one\n")
        both = self.context("session-start", {})
        self.assertTrue(both.startswith("1 deferred issue(s)") and "3 prompt item(s)" in both, "one context, the backlog first")

    def test_the_backlog_is_graded_in_one_line(self):
        old = (date.today() - timedelta(days=30)).isoformat()
        fresh = date.today().isoformat()
        self._backlog(
            f"""\
            # Backlog

            ## {fresh} | mayatk | S1 | ready | one
            - Verified: {fresh} | reproduces | measured
            ## {old} | pythontk | S1 | decision | two
            ## {old} | uitk | S2 | ready | three
            - Verified: {fresh} | reproduces | re-measured, so alive
            ## {old} | uitk | S9 | someday | four
            """
        )
        line = self.context("session-start", {})
        self.assertIn("4 deferred issue(s) are open", line)
        self.assertIn("2 are S1, 1 of those actionable now", line)
        self.assertIn("1 wait on a maintainer decision", line)
        self.assertIn("2 entries are past the 14-day TTL", line)  # two (no stamp) and four
        self.assertIn("2/3 S1+S2 entries carry a measured Verified stamp", line)
        self.assertIn("WARNING 1 heading(s)", line)
        self.assertIn("(line(s) 8)", line)


class TestCritique(_HookCase):
    def test_a_file_tool_marks_its_path_and_a_shell_only_its_writes(self):
        self.edit(str(self.project / "pkg" / "a.py"))
        self.edit(command="ls -la && git status")
        self.edit(command="sed -i 's/a/b/' x.py")
        self.edit(command="python - <<'EOF'\nprint(1)\nEOF")
        lines = [line.split("\t")[0] for line in self.marker().read_text(encoding="utf-8").splitlines()]
        self.assertEqual(lines, [str(self.project / "pkg" / "a.py"), "(shell)", "(shell)"], "a write says when it was")

    def test_a_turn_that_changed_repo_files_gets_one_critique(self):
        (self.project / "pkg").mkdir()
        (self.project / "pkg" / "a.py").write_text("x = 1\ny = 2\n", encoding="utf-8")
        self.edit(str(self.project / "pkg" / "a.py"))
        self.edit(str(self.project / ".claude" / "BACKLOG.md"))
        self.edit(str(Path(self._tmp.name) / "scratch.py"))
        line = self.context("stop", {"session_id": "s1"})
        self.assertIn("This turn changed pkg/a.py (new, 2 lines).", line)  # in no repo: made this turn
        self.assertIn("affected_tests.py pkg/a.py --run", line)
        self.assertNotIn("BACKLOG", line)
        self.assertNotIn("scratch", line)
        self.assertFalse(self.marker().exists(), "the marker is spent")
        self.assertEqual(self.context("stop", {"session_id": "s1"}), "")  # nothing new

    def test_a_path_spelled_another_way_still_counts_and_a_sibling_folder_does_not(self):
        # The path is whatever the model typed: forward slashes and another drive
        # case were dropped silently (no critique), and a sibling sharing the
        # project's prefix was taken for one of its files.
        (self.project / "pkg").mkdir()
        (self.project / "pkg" / "a.py").write_text("x = 1\n", encoding="utf-8")
        spelled = (self.project / "pkg" / "a.py").as_posix()
        self.edit(spelled[0].swapcase() + spelled[1:] if spelled[1] == ":" else spelled)
        self.edit(str(Path(f"{self.project}_old") / "b.py"))
        line = self.context("stop", {"session_id": "s1"})
        self.assertIn("pkg/a.py", line)
        self.assertNotIn("b.py", line)

    def test_a_shell_write_names_no_file_but_still_asks(self):
        self.edit(command="echo x > out.txt")
        line = self.context("stop", {"session_id": "s1"})
        self.assertIn("files through the shell", line)
        self.assertIn("plus any file you changed through the shell", line)

    def test_no_critique_for_a_critique_or_a_turn_that_changed_nothing_of_the_repo(self):
        self.assertEqual(self.context("stop", {"session_id": "s1"}), "")
        self.edit(str(self.project / "pkg" / "a.py"))
        self.assertEqual(self.context("stop", {"session_id": "s1", "stop_hook_active": True}), "")
        self.assertFalse(self.marker().exists())
        self.edit(str(self.project / ".claude" / "notes.md"))
        self.assertEqual(self.context("stop", {"session_id": "s1"}), "")

    def test_a_turn_waiting_on_background_work_keeps_its_marker(self):
        self.edit(str(self.project / "pkg" / "a.py"))
        busy = {"session_id": "s1", "background_tasks": [{"id": "t1", "type": "shell", "status": "running"}]}
        self.assertEqual(self.context("stop", busy), "")
        waits = [(r["event"], r["session"], r["tasks"]) for r in self.log()]
        self.assertEqual(waits, [("waiting", "s1", ["shell:running"])], "a check put off says so, and names no command")
        self.assertIn("pkg/a.py", self.context("stop", {"session_id": "s1"}))

    def test_a_task_puts_the_check_off_once_so_one_that_never_ends_cannot_silence_it(self):
        """Any entry in flight put the check off, and nothing recorded it: a session
        with one that lasts its whole life (a watch, a monitor, a server) was never
        checked. Thirteen sessions held markers no Stop had read."""
        watch = {"id": "w1", "type": "monitor", "status": "running"}
        watching = {"session_id": "s1", "background_tasks": [watch]}
        self.edit(str(self.project / "pkg" / "a.py"))
        self.assertEqual(self.context("stop", watching), "")
        self.assertIn("pkg/a.py", self.context("stop", watching), "still in flight at the next stop: nothing this turn waits on")
        self.assertEqual(self.log()[-1]["in_flight"], ["monitor:running"], "the check that ran says what was in flight")
        self.edit(str(self.project / "pkg" / "b.py"))
        self.assertIn("pkg/b.py", self.context("stop", watching), "the watch had its wait: later changes are checked at once")
        self.edit(str(self.project / "pkg" / "c.py"))
        suite = {"id": "t2", "type": "shell", "status": "running"}
        both = {"session_id": "s1", "background_tasks": [watch, suite]}
        self.assertEqual(self.context("stop", both), "", "a job started since earns its own wait")
        self.assertIn("pkg/c.py", self.context("stop", both))

    def test_an_entry_of_any_shape_puts_the_check_off_once(self):
        # The payload is the harness's: an entry with no id or type, or one that is no object.
        for number, entry in enumerate(({"status": "running"}, "t9", None)):
            session = f"s{number}"
            with self.subTest(entry=entry):
                busy = {"session_id": session, "background_tasks": [entry]}
                self.edit(str(self.project / "pkg" / "a.py"), session=session)
                self.assertEqual(self.context("stop", busy), "")
                self.assertIn("pkg/a.py", self.context("stop", busy))

    def test_a_stop_with_nothing_in_flight_keeps_no_record_of_past_waits(self):
        self.edit(str(self.project / "pkg" / "a.py"))
        busy = {"session_id": "s1", "background_tasks": [{"id": "t1", "type": "shell", "status": "running"}]}
        self.context("stop", busy)
        self.context("stop", {"session_id": "s1"})
        self.assertEqual([p.name for p in (self.data / "critique").iterdir()], ["log.jsonl"])

    def test_sessions_keep_their_own_markers(self):
        self.edit(str(self.project / "pkg" / "a.py"), session="one")
        self.edit(str(self.project / "pkg" / "b.py"), session="two")
        line = self.context("stop", {"session_id": "two"})
        self.assertIn("pkg/b.py", line)
        self.assertNotIn("pkg/a.py", line)

    def test_a_malformed_input_is_ignored(self):
        env = dict(os.environ, CLAUDE_PROJECT_DIR=str(self.project), CLAUDE_PLUGIN_DATA=str(self.data))
        for event in ("session-start", "edit", "stop"):
            done = subprocess.run(
                [sys.executable, "-I", str(HOOKS / "hooks.py"), event],
                input=b"not json",
                capture_output=True,
                env=env,
                timeout=60,
            )
            with self.subTest(event=event):
                self.assertEqual(done.returncode, 0)
                if event == "session-start":  # read as no input: the session still gets the report's rule
                    said = json.loads(done.stdout)["hookSpecificOutput"]["additionalContext"]
                    self.assertEqual(said, _load().REPORT_NOTE)
                else:
                    self.assertEqual(done.stdout, b"")
        self.assertFalse((self.data / "critique" / "nosession.txt").exists(), "no event, no mark")


def _load():
    """The hook script as a module, for the parts that take their collaborators as arguments."""
    spec = importlib.util.spec_from_file_location("plugin_hooks", HOOKS / "hooks.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TestGates(_HookCase):
    """Stop runs what a machine can decide and asks the model only for the rest."""

    PLAIN = 'print("m3trik: 1 module(s), ~3 test(s)")'

    def selector(self, run: str = "", plan: str = PLAIN):
        """A stand-in for affected_tests.py: *plan* runs when it is asked for the plan,
        *run* when it is asked to run. It notes every call it gets."""
        folder = self.project / "m3trik" / "scripts"
        folder.mkdir(parents=True, exist_ok=True)
        body = (
            "import sys\n"
            "open('calls.txt', 'a').write(' '.join(sys.argv[1:]) + '\\n')\n"
            "if '--run' not in sys.argv:\n"
            + textwrap.indent(textwrap.dedent(plan).strip(), "    ")
            + "\n    sys.exit(0)\n"
            + textwrap.dedent(run)
        )
        (folder / "affected_tests.py").write_text(body, encoding="utf-8")
        (self.project / "calls.txt").unlink(missing_ok=True)

    def calls(self) -> list:
        path = self.project / "calls.txt"
        return path.read_text().splitlines() if path.is_file() else []

    def code(self, name: str = "a.py") -> Path:
        (self.project / "pkg").mkdir(exist_ok=True)
        path = self.project / "pkg" / name
        path.write_text("x = 1\n", encoding="utf-8")
        self.edit(str(path))
        return path

    def log(self) -> list:
        path = self.data / "critique" / "log.jsonl"
        if not path.is_file():
            return []
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]

    def stop(self, budget: int = 30) -> str:
        return self.context("stop", {"session_id": "s1"}, "--budget", str(budget))

    def test_a_turn_that_changed_only_docs_asks_nothing(self):
        (self.project / "docs").mkdir()
        for name in ("docs/guide.md", "CHANGELOG.md"):
            (self.project / name).write_text("text\n", encoding="utf-8")
            self.edit(str(self.project / name))
        self.assertEqual(self.context("stop", {"session_id": "s1"}), "")
        self.assertFalse(self.marker().exists(), "the marker is spent")
        (entry,) = self.log()
        self.assertEqual((entry["event"], entry["asked"], entry["docs"], entry["code"]), ("stop", False, 2, 0))

    def test_passing_tests_are_planned_then_run_by_the_hook_and_not_again(self):
        self.selector(run='print("=== affected tests: all passed ===")')
        self.code()
        line = self.stop()
        self.assertEqual(self.calls(), ["pkg/a.py --no-gui", "pkg/a.py --run --no-gui"])
        self.assertIn("This turn changed pkg/a.py", line)
        self.assertIn("passed", line)
        self.assertIn("do not rerun", line)
        self.assertNotIn("verify with", line)
        entry = self.log()[-1]
        self.assertEqual((entry["tests"], entry["asked"], entry["code"]), ("passed", True, 1))

    def test_a_selection_that_needs_an_application_is_never_started(self):
        # A headless Maya, Blender, Unity or dotnet run is a host: the hook plans, sees it and starts nothing.
        plans = {
            "a headless Maya": 'print("mayatk: 38 module(s), ~2858 test(s) (~153s last run)")',
            "Blender": 'print("blendertk: 78 module(s), ~22 test(s)")',
            "a whole-suite runner": 'print("unity_edit_mode: the package\'s Edit Mode tests, run whole")',
            "a plain runner beside a host": 'print("m3trik: 1 module(s), ~3 test(s)"); print("mayatk: 1 module(s), ~5 test(s)")',
            "a runner nobody listed": 'print("somepkg: 1 module(s), ~5 test(s)")',
        }
        for what, plan in plans.items():
            with self.subTest(what=what):
                self.selector(run='print("=== affected tests: all passed ===")', plan=plan)
                self.code()
                line = self.stop()
                self.assertEqual(self.calls(), ["pkg/a.py --no-gui"], "planned, never run")
                self.assertIn("verify with python m3trik/scripts/affected_tests.py pkg/a.py --run", line)
                self.assertEqual(self.log()[-1]["tests"], "host")

    def test_a_selection_too_large_for_the_hook_is_handed_back_unstarted(self):
        self.selector(run='print("=== affected tests: all passed ===")', plan='print("uitk: 26 module(s), ~2098 test(s)")')
        self.code()
        line = self.stop()
        self.assertEqual(self.calls(), ["pkg/a.py --no-gui"])
        self.assertIn("verify with", line)
        self.assertEqual(self.log()[-1]["tests"], "large")

    def test_a_pass_beside_a_shell_write_vouches_for_nothing_it_cannot_name(self):
        self.selector(run='print("=== affected tests: all passed ===")')
        self.code()
        self.edit(command="echo x > pkg/b.py")
        line = self.stop()
        self.assertIn("verify with python m3trik/scripts/affected_tests.py pkg/a.py plus any file", line)
        self.assertNotIn("do not rerun", line)
        self.assertEqual(self.log()[-1]["tests"], "partial")

    def test_failing_tests_reach_the_model_with_their_output(self):
        self.selector(run="""
            print("--- pkg: FAIL (exit 1) in 0s")
            print("    AssertionError: boom detail")
            print("=== affected tests: FAILED in pkg ===")
            sys.exit(1)
        """)
        self.code()
        line = self.stop()
        self.assertIn("FAILED", line)
        self.assertIn("boom detail", line)
        self.assertIn("Fix the cause", line)
        self.assertIn("affected_tests.py pkg/a.py --run", line)
        self.assertEqual(self.log()[-1]["tests"], "failed")

    def test_tests_the_hook_could_not_judge_are_handed_back(self):
        # Every selected test skipped, nothing selected, a selector that failed: the model runs them.
        cases = {
            "idle": dict(run='print("=== affected tests: RAN NOTHING in pkg ==="); sys.exit(1)'),
            "none": dict(plan='print("No test module reaches these changes.")'),
            "error": dict(plan="sys.exit(2)"),
        }
        for verdict, parts in cases.items():
            with self.subTest(verdict=verdict):
                self.selector(**parts)
                self.code()
                line = self.stop()
                self.assertIn("verify with python m3trik/scripts/affected_tests.py pkg/a.py --run", line)
                self.assertNotIn("do not rerun", line)
                self.assertEqual(self.log()[-1]["tests"], verdict)

    def test_a_plan_or_a_run_that_outlasts_the_budget_is_stopped_and_handed_back(self):
        for what, parts in {"plan": dict(plan="import time; time.sleep(60)"), "run": dict(run="import time; time.sleep(60)")}.items():
            with self.subTest(what=what):
                self.selector(**parts)
                self.code()
                started = time.monotonic()
                line = self.stop(budget=8)
                self.assertLess(time.monotonic() - started, 25)
                self.assertIn("verify with python m3trik/scripts/affected_tests.py pkg/a.py --run", line)
                self.assertEqual(self.log()[-1]["tests"], "timeout")

    def test_a_passing_run_that_leaves_a_child_behind_still_passes_in_time(self):
        # The run is judged by its own exit, never by a pipe a child of it still holds open.
        self.selector(run="""
            import subprocess, tempfile
            subprocess.Popen([sys.executable, "-c", "import time; time.sleep(12)"], cwd=tempfile.gettempdir())
            print("=== affected tests: all passed ===")
        """)
        self.code()
        started = time.monotonic()
        line = self.stop(budget=30)
        self.assertLess(time.monotonic() - started, 10)
        self.assertIn("do not rerun", line)
        self.assertEqual(self.log()[-1]["tests"], "passed")

    def test_a_workspace_with_no_selector_is_asked_as_before(self):
        self.code()
        line = self.stop()
        self.assertIn("verify with python m3trik/scripts/affected_tests.py pkg/a.py --run", line)
        self.assertEqual(self.log()[-1]["tests"], "skipped")

    def test_a_critique_that_changed_files_is_logged_as_one_that_found_something(self):
        self.code()
        self.context("stop", {"session_id": "s1"})
        self.edit(str(self.project / "pkg" / "a.py"))  # the critique pass fixes something
        self.context("stop", {"session_id": "s1", "stop_hook_active": True})
        self.code()
        self.context("stop", {"session_id": "s1"})
        self.context("stop", {"session_id": "s1", "stop_hook_active": True})  # and this one nothing
        found = [entry["changed"] for entry in self.log() if entry["event"] == "critique"]
        self.assertEqual(found, [True, False])

    # -- a turn that checked itself before its report ------------------------------
    TESTS_PASSED = "--- m3trik: PASS in 3s\n\n=== affected tests: all passed ==="
    GATES_PASSED = "=== affected gates: all passed (english, docs) ==="

    def ran(self, command: str, out: str, tool: str = "Bash"):
        """The turn ran *command* and it printed *out* (the edit hook's PostToolUse)."""
        payload = {"tool_name": tool, "tool_input": {"command": command}, "tool_response": {"stdout": out, "stderr": ""}}
        self.hook("edit", dict(payload, session_id="s1"))

    def aged(self, *paths: Path):
        """Date *paths* a minute back: written before the run that follows."""
        stamp = time.time() - 60
        for path in paths:
            os.utime(path, (stamp, stamp))

    def test_a_turn_that_ran_its_tests_after_its_last_change_gets_no_second_pass(self):
        # USER: "I am getting repeat messages because of the review hook pass that runs at the end":
        # 16 of 24 passes after a report with every check green changed nothing.
        self.selector(run='print("=== affected tests: all passed ===")')
        self.gate_selector()
        self.aged(self.code())
        self.ran("cd /o/proj && python m3trik/scripts/affected_tests.py pkg/a.py --run 2>&1 | tail -5", self.TESTS_PASSED)
        self.assertEqual(self.ended(self.REPORT), "")
        self.assertNotIn("--run --no-gui", " ".join(self.calls()), "the turn ran them: the hook does not again")
        self.assertEqual(len(self.gate_calls()), 1, "its own gates are seconds, and still run")
        entry = self.log()[-1]
        self.assertEqual((entry["asked"], entry["critique"], entry["tests"], entry["gates"]), (False, False, "turn", "passed"))
        self.assertFalse(self.marker().exists(), "the marker is spent")

    def test_a_checked_turn_is_still_held_to_its_report(self):
        self.gate_selector()
        self.aged(self.code())
        self.ran("python m3trik/scripts/affected_tests.py pkg/a.py --run", self.TESTS_PASSED)
        line = self.ended("All done.")
        self.assertIn("does not close as a report", line)
        self.assertNotIn("for bugs", line, "a report is owed, never a second check")

    def test_a_checked_turn_whose_gates_or_lint_fail_is_told(self):
        self.gate_selector(self.FAILING_GATE)
        self.aged(self.code())
        self.ran("python m3trik/scripts/affected_tests.py pkg/a.py --run", self.TESTS_PASSED)
        line = self.ended(self.REPORT)
        self.assertIn("static gates FAILED", line)
        self.assertNotIn("for bugs", line)
        self.assertEqual(self.log()[-1]["asked"], True)

    def test_a_change_after_the_turns_run_still_gets_the_pass(self):
        self.gate_selector()
        self.aged(self.code())
        self.ran("python m3trik/scripts/affected_tests.py pkg/a.py --run", self.TESTS_PASSED)
        self.code()  # changed again after the run
        line = self.ended(self.REPORT)
        self.assertIn("for bugs", line)
        self.assertIn("before the report", line, "the ask says how to spare the next turn this pass")
        self.assertEqual(self.log()[-1]["critique"], True)

    def test_a_run_that_did_not_pass_or_did_not_name_the_change_checks_nothing(self):
        self.gate_selector()
        runs = {
            "failed": ("python m3trik/scripts/affected_tests.py pkg/a.py --run", "=== affected tests: FAILED in m3trik ==="),
            "ran nothing": ("python m3trik/scripts/affected_tests.py pkg/a.py --run", "=== affected tests: RAN NOTHING in x ==="),
            "planned only": ("python m3trik/scripts/affected_tests.py pkg/a.py", "m3trik: 1 module(s), ~3 test(s)"),
            "another file": ("python m3trik/scripts/affected_tests.py pkg/b.py --run", self.TESTS_PASSED),
            "plain pytest": ("python -m pytest pkg -q", "3 passed in 0.1s\n=== affected tests: all passed ==="),
        }
        for what, (command, out) in runs.items():
            with self.subTest(what=what):
                self.aged(self.code())
                self.ran(command, out)
                self.assertIn("for bugs", self.ended(self.REPORT))

    def test_a_run_that_names_no_file_or_every_file_checks_them_all(self):
        self.gate_selector()
        commands = (
            "python m3trik/scripts/affected_tests.py --run",  # the dirty files of the last hours
            'python "O:/x/project/m3trik/scripts/affected_tests.py" "O:/x/project/pkg/a.py" pkg/b.py --run --no-gui',
            r"python m3trik\scripts\affected_tests.py pkg\a.py pkg\b.py --run",
        )
        for command in commands:
            with self.subTest(command=command):
                self.aged(self.code("a.py"), self.code("b.py"))
                self.ran(command, self.TESTS_PASSED)
                self.assertEqual(self.ended(self.REPORT), "")
        self.aged(self.code("a.py"))
        self.ran("python m3trik/scripts/affected_tests.py pkg/a.py --run", "No test module reaches these changes.")
        self.assertEqual(self.ended(self.REPORT), "", "a change no test reaches is checked by the run that says so")

    def test_a_turn_that_only_ran_tests_is_asked_nothing(self):
        self.ran("python m3trik/scripts/affected_tests.py pkg/a.py --run", self.TESTS_PASSED)
        self.assertEqual(self.ended("They pass."), "")
        self.assertEqual(self.log(), [], "no change, no stop to log")

    def _repo(self) -> Path:
        """``pkg`` as a git repo holding a.py and b.py, both committed."""
        repo = self.project / "pkg"
        repo.mkdir(exist_ok=True)
        for name in ("a.py", "b.py"):
            (repo / name).write_text("x = 0\n", encoding="utf-8")
        git = ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t", "-c", "core.autocrlf=false"]
        for args in (["init", "-q"], ["add", "-A"], ["commit", "-q", "-m", "start"]):
            subprocess.run(git + args, check=True, capture_output=True)
        return repo

    def test_a_shell_command_after_the_run_that_changed_no_repo_file_keeps_the_check(self):
        # Most commands after a run read: a probe, a scratch script, a log removed. Git says what changed.
        self.gate_selector()
        self._repo()
        self.aged(self.code("a.py"))
        self.ran(
            "python m3trik/scripts/affected_gates.py pkg/a.py --run; python m3trik/scripts/affected_tests.py pkg/a.py --run",
            self.GATES_PASSED + "\n" + self.TESTS_PASSED,
        )
        self.ran("cat > /tmp/probe.py <<'EOF'\nprint(1)\nEOF\npython - <<'EOF'\nprint(2)\nEOF", "1\n2")
        self.assertEqual(self.ended(self.REPORT), "")
        self.aged(self.code("a.py"))
        self.ran("python m3trik/scripts/affected_tests.py pkg/a.py --run", self.TESTS_PASSED)
        (self.project / "pkg" / "b.py").write_text("x = 2\n", encoding="utf-8")
        self.ran("echo 'x = 2' > pkg/b.py", "")
        self.assertIn("for bugs", self.ended(self.REPORT), "a repo file the shell changed after the run is unchecked")

    def test_a_shell_write_before_the_run_needs_the_turns_gates_too(self):
        # The hook's own gates cannot name what the shell wrote: the turn's run of them can.
        self.gate_selector()
        self._repo()
        self.aged(self.code("a.py"))
        self.ran("echo 'x = 1' > pkg/b.py", "")
        self.aged(self.project / "pkg" / "b.py")
        self.ran("python m3trik/scripts/affected_tests.py pkg/a.py pkg/b.py --run", self.TESTS_PASSED)
        line = self.ended(self.REPORT)
        self.assertIn("affected_gates.py", line)
        self.assertNotIn("for bugs", line)
        self.aged(self.code("a.py"))
        self.ran("echo 'x = 1' > pkg/b.py", "")
        self.aged(self.project / "pkg" / "b.py")
        self.ran(
            "python m3trik/scripts/affected_gates.py pkg/a.py pkg/b.py --run && "
            "python m3trik/scripts/affected_tests.py pkg/a.py pkg/b.py --run",
            self.GATES_PASSED + "\n" + self.TESTS_PASSED,
        )
        self.assertEqual(self.ended(self.REPORT), "")

    def test_the_hooks_own_slow_gates_leave_git_time_to_answer(self):
        # Git's wait counted from the hook's start, so a gate run of the hook's own that took most
        # of it left none: a turn that had checked itself was asked again (11.1 s, logged 2026-12-11).
        self.gate_selector('import time\ntime.sleep(6)\nprint("=== affected gates: all passed (docs) ===")')
        self._repo()
        self.aged(self.code("a.py"))
        self.ran("echo 'x = 1' > pkg/b.py", "")
        self.aged(self.project / "pkg" / "b.py")
        self.ran(
            "python m3trik/scripts/affected_gates.py pkg/a.py pkg/b.py --run && "
            "python m3trik/scripts/affected_tests.py pkg/a.py pkg/b.py --run",
            self.GATES_PASSED + "\n" + self.TESTS_PASSED,
        )
        self.assertEqual(self.ended(self.REPORT, budget=12), "")
        entry = self.log()[-1]
        self.assertEqual((entry["tests"], entry["gates"], entry["asked"]), ("turn", "turn", False))

    def test_a_failed_run_that_quotes_the_pass_line_checks_nothing(self):
        # The hook and its tests hold the pass line: a failing run over them prints it in a
        # traceback or a captured output, and only the selector's own verdict, its last, counts.
        self.gate_selector()
        quoted = {
            "in a traceback": '  File "hooks.py", line 133\n    "tests": ("=== affected tests: all passed",\n',
            "as captured output": "----- Captured stdout -----\n=== affected tests: all passed ===\n",
        }
        for what, quote in quoted.items():
            with self.subTest(what=what):
                self.aged(self.code())
                self.ran(
                    "python m3trik/scripts/affected_tests.py pkg/a.py --run",
                    quote + "--- m3trik: FAILED in 3s\n\n=== affected tests: FAILED in m3trik ===",
                )
                self.assertIn("for bugs", self.ended(self.REPORT))

    def test_a_shell_write_the_run_did_not_name_is_unchecked(self):
        # Written before the run, so not after it: still no run reached it.
        self.gate_selector()
        self._repo()
        self.aged(self.code("a.py"))
        (self.project / "pkg" / "b.py").write_text("x = 1\n", encoding="utf-8")
        self.ran("echo 'x = 1' > pkg/b.py", "")
        self.aged(self.project / "pkg" / "b.py")
        self.ran("python m3trik/scripts/affected_tests.py pkg/a.py --run", self.TESTS_PASSED)
        self.assertIn("for bugs", self.ended(self.REPORT))

    def test_a_run_names_a_file_by_its_whole_path(self):
        covers = _load()._covers
        root = self.project
        self.assertTrue(covers([".github/workflows/ci.yml"], ".github/workflows/ci.yml", root))
        self.assertTrue(covers(["./pkg/a.py"], "pkg/a.py", root))
        self.assertFalse(covers(["thub/workflows/ci.yml"], ".github/workflows/ci.yml", root))

    def test_a_critique_that_only_ran_checks_changed_nothing(self):
        self.gate_selector()
        self.aged(self.code())
        self.ended(self.REPORT)
        self.ran("python m3trik/scripts/affected_tests.py pkg/a.py --run", self.TESTS_PASSED)
        self.context("stop", {"session_id": "s1", "stop_hook_active": True})
        self.assertEqual([entry["changed"] for entry in self.log() if entry["event"] == "critique"], [False])

    # -- the static gates a change reaches (affected_gates.py) ---------------------
    FAILING_GATE = """
        print("--- docs: FAILED (exit 1): python m3trik/scripts/check_docs.py --workspace .")
        print("    docs/guide.md: broken link to missing.md")
        print("=== affected gates: FAILED: docs ===")
        sys.exit(1)
    """

    def gate_selector(self, body: str = 'print("=== affected gates: all passed (docs) ===")'):
        """A stand-in for affected_gates.py: it notes its call, then runs *body*."""
        folder = self.project / "m3trik" / "scripts"
        folder.mkdir(parents=True, exist_ok=True)
        text = "import sys\nopen('gate_calls.txt', 'a').write(' '.join(sys.argv[1:]) + '\\n')\n" + textwrap.dedent(body)
        (folder / "affected_gates.py").write_text(text, encoding="utf-8")
        (self.project / "gate_calls.txt").unlink(missing_ok=True)

    def gate_calls(self) -> list:
        path = self.project / "gate_calls.txt"
        return path.read_text().splitlines() if path.is_file() else []

    def doc(self, name: str = "docs/guide.md"):
        path = self.project / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("text\n", encoding="utf-8")
        self.edit(str(path))

    def test_a_docs_turn_whose_gates_pass_still_asks_nothing(self):
        self.gate_selector()
        self.doc()
        self.assertEqual(self.stop(), "")
        (call,) = self.gate_calls()
        self.assertTrue(call.startswith("docs/guide.md --run"), call)
        entry = self.log()[-1]
        self.assertEqual((entry["asked"], entry["gates"], entry["tests"]), (False, "passed", "docs"))

    def test_a_docs_turn_with_a_failing_gate_is_asked_to_fix_only_that(self):
        self.gate_selector(self.FAILING_GATE)
        self.doc()
        line = self.stop()
        self.assertIn("static gates FAILED", line)
        self.assertIn("broken link to missing.md", line)
        self.assertIn("python m3trik/scripts/affected_gates.py docs/guide.md --run", line)
        self.assertNotIn("affected_tests.py", line, "documents have no tests to run")
        entry = self.log()[-1]
        self.assertEqual((entry["asked"], entry["gates"], entry["tests"]), (True, "failed", "docs"))

    def test_a_failing_gate_leads_the_ask_of_a_code_turn(self):
        self.selector(run='print("=== affected tests: all passed ===")')
        self.gate_selector(self.FAILING_GATE)
        self.code()
        line = self.stop()
        self.assertIn("static gates FAILED", line)
        self.assertLess(line.index("static gates FAILED"), line.index("affected tests"))
        self.assertIn("python m3trik/scripts/affected_gates.py pkg/a.py --run", line)
        self.assertEqual(self.calls(), ["pkg/a.py --no-gui", "pkg/a.py --run --no-gui"], "the tests still run")
        self.assertEqual(self.log()[-1]["gates"], "failed")

    def test_passing_gates_are_settled_and_the_ask_says_so(self):
        self.selector(run='print("=== affected tests: all passed ===")')
        self.gate_selector()
        self.code()
        line = self.stop()
        self.assertIn("static gates they reach passed", line)
        self.assertNotIn("affected_gates.py", line, "nothing to run again")
        self.assertEqual(self.log()[-1]["gates"], "passed")

    def test_gates_the_hook_could_not_judge_are_handed_back(self):
        cases = {
            "error": ("sys.exit(3)", 30),
            "timeout": ("import time\ntime.sleep(60)", 6),
        }
        for verdict, (body, budget) in cases.items():
            with self.subTest(verdict=verdict):
                self.gate_selector(body)
                self.code()
                line = self.stop(budget=budget)
                self.assertIn("python m3trik/scripts/affected_gates.py pkg/a.py --run", line)
                self.assertNotIn("static gates FAILED", line)
                self.assertEqual(self.log()[-1]["gates"], verdict)

    def test_a_docs_turn_whose_gates_could_not_run_is_told(self):
        # It was told nothing: the log alone held the verdict, and the turn read as checked.
        cases = {
            "error": ("sys.exit(3)", 30),
            "timeout": ("import time\ntime.sleep(60)", 6),
        }
        for verdict, (body, budget) in cases.items():
            with self.subTest(verdict=verdict):
                self.gate_selector(body)
                self.doc()
                line = self.stop(budget=budget)
                self.assertIn("python m3trik/scripts/affected_gates.py docs/guide.md --run", line)
                self.assertNotIn("affected_tests.py", line, "documents have no tests to run")
                entry = self.log()[-1]
                self.assertEqual((entry["asked"], entry["gates"]), (True, verdict))

    def test_gates_that_pass_beside_a_shell_write_vouch_for_nothing_they_cannot_name(self):
        # The ask said "passed; do not rerun them" of files the gates were never handed.
        self.selector(run='print("=== affected tests: all passed ===")')
        self.gate_selector()
        self.code()
        self.edit(command="sed -i 's/a/b/' pkg/b.py")
        line = self.stop()
        self.assertNotIn("static gates they reach passed", line)
        self.assertIn("affected_gates.py pkg/a.py plus any file you changed through the shell --run", line)
        self.assertEqual(self.log()[-1]["gates"], "partial")

    def test_a_turn_that_wrote_only_through_the_shell_is_pointed_at_its_gates(self):
        self.gate_selector()
        self.edit(command="sed -i 's/a/b/' pkg/b.py")
        line = self.stop()
        self.assertIn("affected_gates.py <the files you changed> plus any file you changed through the shell --run", line)
        self.assertEqual(self.gate_calls(), [], "the selector has no file to be handed")
        self.assertEqual(self.log()[-1]["gates"], "partial")

    # -- a turn that wrote only through the shell: git says what it changed ---------
    def test_a_shell_only_turn_that_changed_no_repo_file_is_asked_nothing(self):
        # 117 of 146 passes after a turn that wrote only through the shell changed nothing (the
        # hook's log, four weeks): a probe, a log, a scratch file. Git says what changed.
        self.gate_selector()
        repo = self._repo()
        (repo / "a.py").write_text("x = 5\n", encoding="utf-8")  # dirty since an hour before this turn
        stamp = time.time() - 3600
        os.utime(repo / "a.py", (stamp, stamp))
        self.ran("python - <<'EOF'\nprint(1)\nEOF\necho done > /tmp/probe.log", "1")
        self.assertEqual(self.ended("They pass."), "", "a turn that ran: no check, and no report owed")
        self.assertEqual(self.gate_calls(), [])
        entry = self.log()[-1]
        self.assertEqual(
            (entry["asked"], entry["critique"], entry["shell"], entry["tests"], entry["gates"]),
            (False, False, True, "skipped", "skipped"),
        )
        self.assertFalse(self.marker().exists(), "the marker is spent")

    def test_a_shell_turn_that_also_wrote_a_ledger_is_still_held_to_its_report(self):
        # A ledger or a file outside the project is work to report, with the shell or without it.
        self.gate_selector()
        self._repo()
        self.edit(str(self.project / ".claude" / "PROMPTS.md"))
        self.ran("echo done > /tmp/probe.log", "")
        line = self.ended("Logged it.")
        self.assertIn("a ledger or files outside the project", line)
        self.assertNotIn("for bugs", line)
        entry = self.log()[-1]
        self.assertEqual((entry["asked"], entry["critique"], entry["shell"]), (True, False, True))
        self.edit(str(self.project / ".claude" / "PROMPTS.md"))
        self.ran("echo done > /tmp/probe.log", "")
        self.assertEqual(self.ended(self.REPORT), "", "reported: nothing is owed")

    def test_a_shell_only_turn_that_changed_a_code_file_still_gets_the_pass(self):
        self.gate_selector()
        repo = self._repo()
        for name in ("b.py", "new.py"):  # one git tracks, one it has never seen
            with self.subTest(name=name):
                (repo / name).write_text("x = 2\n", encoding="utf-8")
                self.ran(f"echo 'x = 2' > pkg/{name}", "")
                self.assertIn("for bugs", self.ended(self.REPORT))
                self.assertIs(self.log()[-1]["critique"], True)

    def test_a_shell_only_turn_that_changed_only_documents_is_pointed_at_their_gates(self):
        self.gate_selector()
        repo = self._repo()
        (repo / "guide.md").write_text("text\n", encoding="utf-8")
        self.ran("echo text > pkg/guide.md", "")
        line = self.ended(self.REPORT)
        self.assertIn("affected_gates.py", line)
        self.assertNotIn("for bugs", line, "documents: their gates are their whole check")
        self.assertNotIn("affected_tests.py", line)
        entry = self.log()[-1]
        self.assertEqual((entry["asked"], entry["critique"], entry["tests"], entry["gates"]), (True, False, "docs", "partial"))

    def test_a_shell_only_turn_whose_own_gates_reached_its_documents_is_asked_nothing(self):
        # A turn that wrote documents through the shell and ran their gates after them was
        # still asked to run them: the hook cannot name the files, so its own run is partial.
        self.gate_selector()
        repo = self._repo()
        (repo / "guide.md").write_text("text\n", encoding="utf-8")
        self.ran("echo text > pkg/guide.md", "")
        self.aged(repo / "guide.md")
        self.ran("python m3trik/scripts/affected_gates.py pkg/guide.md --run", self.GATES_PASSED)
        self.assertEqual(self.ended(self.REPORT), "")
        entry = self.log()[-1]
        self.assertEqual((entry["asked"], entry["critique"], entry["tests"], entry["gates"]), (False, False, "docs", "turn"))

    DOCS_LINE = "docs that describe what changed (read each against the change): docs/guide.md (Bake)"

    def test_the_ask_names_the_docs_that_describe_the_change(self):
        # The gates' run names the docs a change touched; the ask that follows it carries them to the turn.
        self.gate_selector(
            f'print("{self.DOCS_LINE}")\nprint("=== affected gates: all passed (docs); 1 doc describes what changed, named above ===")'
        )
        self.code()
        line = self.stop()
        self.assertIn("The static gates they reach passed", line)
        self.assertIn("The " + self.DOCS_LINE + ".", line)

    def test_the_docs_line_the_hook_relays_is_the_one_the_selector_prints(self):
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
        import affected_docs

        printed = affected_docs.line([affected_docs.Described("docs/guide.md", ("Bake",), 1)])
        self.assertEqual(printed, self.DOCS_LINE)
        self.assertTrue(printed.startswith(_load().DOCS_LEAD))

    def test_a_change_no_gate_reaches_says_nothing_of_gates(self):
        self.gate_selector('print("No gate reaches these changes.")')
        self.code()
        line = self.stop()
        self.assertNotIn("static gates", line)
        self.assertEqual(self.log()[-1]["gates"], "none")

    # -- the turn's report (the report skill) -------------------------------------
    REPORT = (
        "Built the reader.\n\n## Still open\n"
        "\U0001f534 **1 \u00b7 Needs you** (a step: a minute in the store): the plugin's license: sign in. Reply `1 done`.\n"
    )
    PARKED = "Built the reader.\n\n## Still open\n\U0001f534 **1 \u00b7 Needs you** (a word): the folder's name. Reply `1 a` or `1 b`.\n"
    LOOK = "Built the reader.\n\n## Still open\n\U0001f534 **1 \u00b7 Needs you** (a look: a minute in Maya): the rig's new lines: open the scene.\n"
    HELD = "Built the reader.\n\n## Still open\n\U0001f7e1 **Not finished:** two local commits on `dev` are not pushed. They go out on your word.\n"

    def ended(self, last: str, budget: int = 30, **more) -> str:
        """Stop, the turn's last message being *last*."""
        return self.context("stop", dict({"session_id": "s1", "last_assistant_message": last}, **more), "--budget", str(budget))

    def test_a_turn_that_ends_without_a_report_is_asked_for_one(self):
        # Four in ten turns of work ended on a note with nothing said of what stayed open.
        self.gate_selector()
        self.doc()
        line = self.ended("Done: the guide is updated.")
        self.assertIn("This turn changed docs/guide.md", line)
        self.assertIn("Load the m3trik:report skill", line)  # a fresh session wrote its close from the ask alone
        self.assertIn("`Still open`", line)
        self.assertIn("✅ **Nothing open.**", line, "the ask carries the marks: a session may never load the skill")
        self.assertIn("`(a step: ...)`", line, "the kinds too: the pass this ask starts is never checked")
        self.assertNotIn("a look", line, "a look is no kind: the turn tests, the user tests unasked")
        self.assertIn("never asked to test", line)
        self.assertIn("did not ask for", line, "nor is a commit, merge or push nobody asked for a line")
        for status in ("`Running`", "`Not finished`", "`Not started`", "`Blocked`", "`Not verified`"):
            self.assertIn(status, line, "a status the ask does not name is one a session never uses")
        self.assertIn("option dialog", line)
        self.assertNotIn("block again", line, "there is no block to give again")
        self.assertNotIn("static gates", line, "gates that passed earn no word")
        entry = self.log()[-1]
        self.assertIs(entry["critique"], False, "documents: a report was asked for, no critique")
        self.assertEqual((entry["asked"], entry["gates"], entry["report"]), (True, "passed", False))
        self.assertEqual(entry["report_lines"], 1, "how long a turn's last message ran is what one screen is held to later")

    def test_a_turn_that_closes_as_a_report_is_asked_nothing(self):
        closings = (self.REPORT, "Renamed it.\n\n**Still open**\n- one", "Renamed it.\n\n✅ **Nothing open.** The tests pass.")
        for last in closings:
            with self.subTest(last=last):
                self.gate_selector()
                self.doc()
                self.assertEqual(self.ended(last), "")
                self.assertIs(self.log()[-1]["report"], True)

    def test_words_inside_a_sentence_close_nothing(self):
        self.gate_selector()
        self.doc()
        self.assertIn("m3trik:report", self.ended("The naming question is still open, and nothing open-ended was left."))

    def test_a_turn_that_changed_only_ledgers_or_files_elsewhere_is_asked_too(self):
        self.edit(str(self.project / ".claude" / "PROMPTS.md"))
        self.edit(str(Path(self._tmp.name) / "elsewhere" / "settings.json"))
        line = self.ended("Logged it.")
        self.assertIn("m3trik:report", line)
        self.assertNotIn("PROMPTS", line, "a ledger is not named as a change to check")
        self.assertIs(self.log()[-1]["report"], False)
        self.edit(str(self.project / ".claude" / "PROMPTS.md"))
        self.assertEqual(self.ended(self.REPORT), "")

    def test_a_check_after_a_report_asks_for_one_line_and_the_block_only_where_it_changed(self):
        # USER: "Still open section is repeated twice": a check that changed nothing gave the same block again.
        self.selector(run='print("=== affected tests: all passed ===")')
        self.code()
        line = self.ended(self.REPORT)
        self.assertIn("do not rerun", line)
        self.assertIn("one line", line)
        self.assertIn("only if the check changed it", line)
        self.assertIn("never repeat", line)
        self.assertIn("is no line unless their prompt asked for that step", line)
        self.assertNotIn("does not close as a report", line)
        self.assertIs(self.log()[-1]["report"], True)
        self.code()
        line = self.ended("All done.")
        self.assertIn("does not close as a report", line)
        self.assertIn("m3trik:report", line)

    def test_a_question_parked_in_the_report_is_sent_to_a_dialog(self):
        # Half the reports that put something to the user parked a question no dialog had asked.
        self.gate_selector()
        self.doc()
        line = self.ended(self.PARKED)
        self.assertIn("This turn changed docs/guide.md", line)
        self.assertIn("1 `Needs you` line", line)
        self.assertIn("option dialog", line)
        self.assertNotIn("does not close as a report", line, "it closed: what it owes is the question")
        entry = self.log()[-1]
        self.assertEqual((entry["asked"], entry["report"], entry["parked"]), (True, True, 1))
        self.edit(str(self.project / ".claude" / "PROMPTS.md"))
        self.assertIn("option dialog", self.ended(self.PARKED), "a turn that changed only a ledger owes it too")

    def test_a_line_that_asks_the_user_to_test_is_sent_back(self):
        # USER: "assume I will test and do all the needed testing on your side": listed each time, it is noise.
        self.gate_selector()
        self.doc()
        line = self.ended(self.LOOK)
        self.assertIn("1 `Needs you` line", line)
        self.assertIn("do that testing now", line)
        self.assertIn("tests unasked", line)
        self.assertIn("`Not verified`", line, "what the turn could not reach has a status of its own")
        self.assertNotIn("a look", line, "the ask names no kind that asks for a look")
        self.assertEqual(self.log()[-1]["parked"], 1)

    def test_a_line_for_a_commit_or_a_push_nobody_asked_for_is_sent_back(self):
        # USER: "if I haven't asked to commit and merge anything, don't list that as a not finished".
        self.gate_selector()
        self.doc()
        line = self.ended(self.HELD)
        self.assertIn("1 line of the `Still open` block", line)
        self.assertIn("unless the user's prompt asked for that step", line)
        self.assertIn("about something else stays", line, "the words are read, not the meaning: one in 13 was no hold")
        self.assertNotIn("does not close as a report", line)
        entry = self.log()[-1]
        self.assertEqual((entry["asked"], entry["report"], entry["parked"], entry["held"]), (True, True, 0, 1))
        self.gate_selector()
        self.doc()
        self.assertEqual(self.ended(self.REPORT), "")
        self.assertEqual(self.log()[-1]["held"], 0)

    def test_what_a_dialog_cannot_carry_stays_a_line(self):
        kinds = ("a step: sign in to the store", "asked, no answer", "asked: no dialog in this run")
        for kind in kinds:
            with self.subTest(kind=kind):
                self.gate_selector()
                self.doc()
                last = f"Built it.\n\n## Still open\n\U0001f534 **1 \u00b7 Needs you** ({kind}): the thing: its step.\n"
                self.assertEqual(self.ended(last), "")
                self.assertEqual(self.log()[-1]["parked"], 0)

    def test_a_check_says_to_ask_what_was_parked_before_the_block_is_given_again(self):
        self.selector(run='print("=== affected tests: all passed ===")')
        self.code()
        line = self.ended(self.PARKED)
        self.assertLess(line.index("option dialog"), line.index("`Still open` block again"), "ask first, then the block")
        self.assertNotIn("never repeat", line, "the answer changes the block, so it is given again")
        self.assertIs(self.log()[-1]["critique"], True)
        self.code()
        self.assertNotIn("option dialog", self.ended(self.REPORT), "a step is no question")
        self.code()
        line = self.ended(self.HELD)
        self.assertIn("1 line of the `Still open` block", line)
        self.assertNotIn("never repeat", line, "the line goes, so the block is given again")
        self.code()
        line = self.ended("All done.\n\n🔴 **1 · Needs you** (a word): the folder's name.")
        self.assertIn("does not close as a report", line)
        self.assertNotIn("block again", line, "a turn with no close is asked for one, not for one again")

    def test_a_failing_docs_gate_says_how_the_turn_is_to_close(self):
        self.gate_selector(self.FAILING_GATE)
        self.doc()
        line = self.ended(self.REPORT)
        self.assertIn("static gates FAILED", line)
        self.assertIn("only if the check changed it", line)
        self.gate_selector(self.FAILING_GATE)
        self.doc()
        line = self.ended("Fixed the link.")
        self.assertIn("does not close as a report", line)
        self.assertNotIn("block again", line)

    def test_a_turn_that_saved_only_a_memory_note_is_asked_nothing(self):
        # An answer that saves a note is no turn of work: the skill says so, and the hook asked anyway.
        note = Path(self._tmp.name) / ".claude" / "projects" / "o--some-project" / "memory" / "feedback_x.md"
        self.edit(str(note))
        self.assertEqual(self.ended("You are right: noted."), "")
        self.assertFalse(self.marker().exists(), "the marker is spent")
        self.edit(str(note))
        self.edit(str(self.project / ".claude" / "PROMPTS.md"))
        self.assertIn("a ledger or files outside the project", self.ended("Logged it."))

    def test_a_stop_that_names_no_last_message_is_asked_as_before(self):
        # An older Claude Code hands Stop no last message: nothing is asked on a guess.
        self.gate_selector()
        self.doc()
        self.assertEqual(self.stop(), "")
        self.assertIsNone(self.log()[-1]["report"])
        self.assertIsNone(self.log()[-1]["report_lines"])
        self.edit(str(self.project / ".claude" / "PROMPTS.md"))
        self.assertEqual(self.stop(), "")

    def test_the_pass_a_check_asked_for_logs_how_the_turn_closed(self):
        self.code()
        self.ended("All done.")
        self.ended(self.REPORT, stop_hook_active=True)
        entry = self.log()[-1]
        self.assertEqual((entry["event"], entry["report"], entry["report_lines"]), ("critique", True, 4))


class TestReportWords(unittest.TestCase):
    """What closes a report, and what a line may put to the user, read from the words alone."""

    def setUp(self):
        self.hooks = _load()

    def closes(self, last: str):
        return self.hooks._reported({"last_assistant_message": last})

    def parked(self, last: str):
        return self.hooks._parked({"last_assistant_message": last})

    def held(self, last: str):
        return self.hooks._held({"last_assistant_message": last})

    def test_a_close_is_its_own_line_however_it_is_marked(self):
        closes = (
            "## Still open", "**Still open**", "_Still open_", "### 3. Still open", "Still open:",
            "## Still open - 2 items", "## Still open — one",
            "✅ **Nothing open.** The tests pass.", "__Nothing open.__", "Nothing open, as measured.",
        )
        for last in closes:
            with self.subTest(last=last):
                self.assertIs(self.closes("Did it.\n\n" + last), True)

    def test_a_close_above_the_report_closes_nothing(self):
        # The block is the report's last part: one at the top, with the report under it, is no close.
        report = "\n".join("Line %d of what was done." % n for n in range(60))
        self.assertIs(self.closes("## Still open\n- one\n\n## What changed\n" + report), False)
        self.assertIs(self.closes("## Still open\n- one\n\n" + report), False)
        self.assertIs(self.closes(report + "\n\n## Still open\n- one\n- two"), True)
        fenced = "\n```bash\n# run it again\npython run.py\n```\n"
        self.assertIs(self.closes(report + "\n\n## Still open\n- one, by:" + fenced + "- two"), True,
                      "a comment inside a fence is no section")
        block = "\n".join("- item %d" % n for n in range(30))
        self.assertIs(self.closes(report + "\n\n## Still open\n" + block), True, "a long block is still last")
        self.assertIs(self.closes(report + "\n\n## Still open\n- one\n\n# Appendix\nmore"), False)

    def test_a_sentence_that_begins_with_the_words_closes_nothing(self):
        sentences = (
            "Nothing open-ended about this design was left.", "Still open source licensing is unclear.",
            "The question is still open.", "Still opening the scene takes a minute.",
        )
        for last in sentences:
            with self.subTest(last=last):
                self.assertIs(self.closes("Did it.\n\n" + last), False)

    def test_a_kind_is_read_from_the_brackets_that_follow_the_words(self):
        mark = "🔴 **1 · Needs you** "
        self.assertEqual(self.parked(mark + "(a step: a minute in the store): the license: sign in."), 0)
        self.assertEqual(self.parked(mark + "(a look: a minute in Maya): the rig: open the scene."), 1,
                         "a look is the turn's own to take")
        self.assertEqual(self.parked(mark + "(a word): should I take (a step) first?"), 1, "a kind named later is no kind")
        self.assertEqual(self.parked("Needs you to confirm the name."), 1)
        self.assertEqual(self.parked(mark + "(a word): one\n" + mark.replace("1", "2") + "(a step: sign in): two"), 1)
        self.assertEqual(self.parked("Nothing here needs you."), 0, "the words inside a sentence are no line")
        self.assertEqual(self.parked("🔴 **Needs you 1** (a step: a minute in the store): the license."), 0,
                         "a number after the words")

    def test_a_hold_is_a_line_of_the_block_about_a_commit_a_merge_a_push_or_a_release(self):
        mark = "🟡 **Not finished:** "
        holds = (
            "six local commits on `dev` are not pushed. They go out on your word.", "the change is uncommitted.",
            "the branch is not yet merged.", "the fix has not been released.", "the work is unpushed.",
            "production is written only on your word.",
            # USER 12-09, a line a session wrote two days after the rule: no word of the first reader was in it.
            "nothing of this round is committed or released: it waits for your word",
            "nothing here was pushed.", "the round waits for your go-ahead.",
        )
        for line in holds:
            with self.subTest(line=line):
                self.assertEqual(self.held("Did it.\n\n## Still open\n" + mark + line), 1)
        for status in ("🔵 **Running:** ", "⚪ **Not started:** ", "🟠 **Blocked:** ", "🟣 **Not verified:** "):
            with self.subTest(status=status):
                self.assertEqual(self.held("Did it.\n\n## Still open\n" + status + "the commit: it waits for your word."), 1)
        # Open work that only names a commit or a release: of 19 such lines in 290 past reports, one was a hold.
        open_work = (
            "the week's measure: I read the log (PROMPTS.md, item 4).", "the reader's Blender half: next session.",
            "two tests fail in the shared tree: another session's lightmap work.",
            "tentacle's tests inside Maya: only uitk's have run since. I re-run them before any commit.",
            "the affected suites (running), then the commits, the full review pass and the release.",
            "two same-type lights merged in a GLB: the converters agent is fixing it at the conversion.",
            "the converters' brief: its agent starts when the split's suites release the tree.",
            "the USD shot ranges wait only on the reviewer's report, then the commit.",
            "the README's shadow line: another session has an uncommitted edit on it, so it is logged (BACKLOG).",
            "two tests fail. Another session's uncommitted lightmap work no longer matches the committed sample.",
        )
        for line in open_work:
            with self.subTest(line=line):
                self.assertEqual(self.held("Did it.\n\n## Still open\n" + mark + line), 0)
        self.assertEqual(self.held("Committed nothing: the change is not pushed, as usual.\n\n✅ **Nothing open.**"), 0,
                         "a sentence of the report is no line of the block")
        self.assertIsNone(self.held(""))

    def test_a_sentence_that_begins_with_a_status_word_is_no_line(self):
        # "Running" opens ordinary sentences: a status is its word and then a colon or a dash.
        sentence = "Did it.\n\nRunning the suite took a minute and nothing was pushed.\n\n✅ **Nothing open.**"
        self.assertEqual(self.held(sentence), 0)
        self.assertEqual(self.hooks._statuses({"last_assistant_message": sentence}), {})
        lines = (
            "🟡 **Not finished:** the fix is not pushed.", "Not finished: nothing was merged.",
            "**Not finished** - the fix is not pushed.", "🟠 Blocked — the fix: it waits for your word.",
        )
        for line in lines:
            with self.subTest(line=line):
                self.assertEqual(self.held("Did it.\n\n## Still open\n" + line), 1)

    def test_a_tables_row_is_no_line_of_the_block(self):
        # A report that explains the statuses lists them in a table: its rows put nothing to the user.
        table = (
            "Did it.\n\n| Mark | Status | True when |\n|:--|:--|:--|\n"
            "| 🔴 | `Needs you` | only you can move it |\n"
            "| 🟡 | `Not finished` | begun, and not pushed: it waits for your word |\n\n"
            "✅ **Nothing open.**"
        )
        self.assertEqual(self.parked(table), 0)
        self.assertEqual(self.held(table), 0)
        self.assertEqual(self.hooks._statuses({"last_assistant_message": table}), {})
        self.assertIs(self.closes(table), True)
        self.assertIs(self.closes("Did it.\n\n| Still open | 2 |"), False)

    def test_the_log_counts_the_blocks_lines_by_status(self):
        block = (
            "Did it.\n\n## Still open\n🔴 **1 · Needs you** (a step: a minute): the license: sign in.\n"
            "🔵 **Running:** the three builds: I verify each when it reports\n"
            "🔵 **Running:** the bake: I read its log\n"
            "⚪ **Not started:** the Unity reader's side: after the carrier build\n"
            "🟠 **Blocked:** the glTF branch: waits on another session's bridge work\n"
            "🟣 **Not verified:** in the headset: no device here\n"
        )
        ending = self.hooks._ending({"last_assistant_message": block})
        self.assertEqual(
            ending["statuses"],
            {"needs you": 1, "running": 2, "not started": 1, "blocked": 1, "not verified": 1},
        )
        self.assertEqual(self.hooks._ending({"last_assistant_message": "Did it.\n\n✅ **Nothing open.**"})["statuses"], {})
        self.assertIsNone(self.hooks._ending({})["statuses"])

    def test_a_long_run_of_lines_with_no_words_is_read_in_no_time(self):
        # Each line's search ran on through every line after it: 1,000 ruled lines took four seconds.
        ruled = "\n".join(["─" * 80] * 20000) + "\n## Still open\n"
        began = time.monotonic()
        self.assertIs(self.hooks._ending({"last_assistant_message": ruled})["report"], True)
        self.assertLess(time.monotonic() - began, 2)


class TestStopping(unittest.TestCase):
    def setUp(self):
        self.hooks = _load()

    def test_a_process_that_is_already_gone_stops_quietly(self):
        done = subprocess.Popen([sys.executable, "-c", "pass"])
        done.wait(timeout=30)
        self.hooks._stop(done)  # nothing to kill: no exception, no wait

    def test_a_run_gets_the_hooks_own_limit_however_large_the_budget(self):
        waits = []

        def run(command, cwd, timeout):
            waits.append(timeout)
            if "--run" in command:
                return 0, "=== affected tests: all passed ==="
            return 0, "m3trik: 1 module(s), ~3 test(s)"

        with tempfile.TemporaryDirectory() as folder:
            script = Path(folder) / "m3trik" / "scripts" / "affected_tests.py"
            script.parent.mkdir(parents=True)
            script.write_text("", encoding="utf-8")
            self.assertEqual(self.hooks._tests(Path(folder), ["pkg/a.py"], 600, run=run), ("passed", ""))
        self.assertEqual(waits, [self.hooks.PLAN_WAIT, self.hooks.RUN_WAIT])

    def test_the_change_of_a_file_costs_nothing_past_its_deadline(self):
        with tempfile.TemporaryDirectory() as folder:
            self.assertEqual(self.hooks._change(Path(folder), "pkg/a.py", time.monotonic() - 1), ("pkg/a.py", 0))

    def test_the_gates_get_the_hooks_own_limit_and_tell_each_gate_a_shorter_one(self):
        calls = []

        def run(command, cwd, timeout):
            calls.append((command, timeout))
            return 0, "=== affected gates: all passed (docs) ==="

        with tempfile.TemporaryDirectory() as folder:
            script = Path(folder) / "m3trik" / "scripts" / "affected_gates.py"
            script.parent.mkdir(parents=True)
            script.write_text("", encoding="utf-8")
            self.assertEqual(self.hooks._gates(Path(folder), ["docs/a.md"], 600, run=run), ("passed", ""))
            self.assertEqual(self.hooks._gates(Path(folder), [], 600, run=run), ("skipped", ""))
            self.assertEqual(self.hooks._gates(Path(folder), ["docs/a.md"], 1, run=run), ("timeout", ""))
        ((command, wait),) = calls
        self.assertEqual(wait, self.hooks.GATE_WAIT)
        each = float(command[command.index("--timeout") + 1])
        self.assertLess(each, wait, "a slow gate is named by the selector before the hook stops the whole run")


class TestLint(unittest.TestCase):
    def setUp(self):
        self.hooks = _load()
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        (self.root / "pkg").mkdir()
        (self.root / "pkg" / "a.py").write_text("x = 1\n", encoding="utf-8")

    def tearDown(self):
        self._tmp.cleanup()

    def linter(self):
        for rel in (".venv/Scripts/ruff.exe", ".venv/bin/ruff"):
            (self.root / rel).parent.mkdir(parents=True, exist_ok=True)
            (self.root / rel).write_text("", encoding="utf-8")

    def test_only_python_files_that_exist_are_linted_for_what_is_broken(self):
        self.linter()
        calls = []

        def run(command, cwd, timeout):
            calls.append(command)
            return 1, "pkg/a.py:3:5: F821 Undefined name `y`\n" * 14

        found = self.hooks._lint(self.root, ["pkg/a.py", "pkg/gone.py", "docs/x.md"], 5, run=run)
        (command,) = calls
        self.assertEqual(command[-1], "pkg/a.py")
        self.assertNotIn("pkg/gone.py", command)
        self.assertIn(self.hooks.LINT_RULES, command)
        self.assertEqual(len(found), self.hooks.LINT_SHOWN)
        self.assertTrue(all("F821" in line for line in found))

    def test_a_clean_file_and_a_workspace_with_no_linter_report_nothing(self):
        def never(command, cwd, timeout):
            raise AssertionError("no linter, no run")

        self.assertEqual(self.hooks._lint(self.root, ["pkg/a.py"], 5, run=never), [])
        self.linter()
        self.assertEqual(self.hooks._lint(self.root, ["pkg/a.py"], 5, run=lambda *a: (0, "")), [])
        self.assertEqual(self.hooks._lint(self.root, ["docs/x.md"], 5, run=never), [])

    def test_lint_findings_lead_the_ask(self):
        ask = self.hooks._ask("pkg/a.py (+1 -0)", "pkg/a.py", "", "passed", "", ["pkg/a.py:3:5: F821 Undefined name `y`"])
        self.assertIn("F821 Undefined name", ask)
        self.assertLess(ask.index("F821"), ask.index("do not rerun"))


class TestGuard(_HookCase):
    """PreToolUse: a command that would reach an application session a person may have
    open is refused, the agent told the safe way, and only one that would type or click
    over it is put to that person; nothing else is slowed or asked."""

    def setUp(self):
        super().setUp()
        self.hooks = _load()

    def verdict(self, text: str, processes=()):
        table = dict(processes)
        return self.hooks._guard(text, lambda: table)

    def assertAsks(self, text: str, processes=(), about: str = "session safety"):
        reason = self.verdict(text, processes)
        self.assertIsNotNone(reason, text)
        self.assertIn(about.lower(), reason.lower())

    def test_ending_an_application_by_name_is_put_to_the_person(self):
        for command in (
            "taskkill /F /IM maya.exe",
            "taskkill /IM blender.exe /T /F",
            "cd repo && taskkill /IM mayapy.exe /F",
            "Stop-Process -Name maya -Force",
            "Get-Process maya | Stop-Process",
            "Get-Process -Name 'Unity' | ForEach-Object { $_.Kill() }",
            "pkill -f blender",
            "killall maya.bin",
            'powershell -Command "Stop-Process -Name maya"',
            "python -c \"import os; os.system('taskkill /IM maya.exe /F')\"",
            "wmic process where \"name='maya.exe'\" delete",
            "python - <<'EOF'\nimport subprocess\nsubprocess.run(['taskkill', '/F', '/IM', 'Unity.exe'])\nEOF",
        ):
            with self.subTest(command=command):
                self.assertAsks(command)

    def test_a_script_of_several_lines_is_read_as_one(self):
        """A kill and the name it reaches were paired only inside one line. Code handed
        to an exec tool and a PowerShell block are several, so each of these ran unasked."""
        for command in (
            'import psutil\nfor p in psutil.process_iter():\n    if p.name().lower().startswith("maya"):\n        p.kill()',
            'import psutil\n[p.terminate() for p in psutil.process_iter() if "blender" in p.name()]',
            "foreach ($p in Get-Process maya) {\n  $p.Kill()\n}",
            "Get-Process maya |\n  Stop-Process -Force",
            "$id = (Get-Process maya).Id\nStop-Process -Id $id",
            "$p = Get-Process maya; $p.Kill()",
            'foreach (var p in Process.GetProcessesByName("Unity"))\n{\n    p.Kill();\n}',
            '$n = "maya"; Stop-Process -Name $n',
            "echo maya.exe | ForEach-Object { taskkill /F /IM $_ }",
            "pgrep -f blender | xargs kill -9",
        ):
            with self.subTest(command=command):
                self.assertAsks(command)

    def test_a_kill_is_read_in_each_form_a_shell_takes(self):
        for command in (
            "Get-Process maya | kill",
            "gps blender | kill",
            "(Get-Process maya).CloseMainWindow()",
            "Get-CimInstance Win32_Process -Filter \"name='maya.exe'\" | Invoke-CimMethod -MethodName Terminate",
            'Stop-Process -Name "ma*" -Force',
            "taskkill /F /IM *",
            'Get-Process | Where-Object { $_.Path -like "*Autodesk*" } | Stop-Process',
        ):
            with self.subTest(command=command):
                self.assertAsks(command)
        processes = [(100, "maya.exe"), (99, "python.exe")]
        self.assertAsks("Stop-Process 100 -Force", processes, about="maya.exe")
        self.assertAsks("tskill 100", processes, about="maya.exe")
        self.assertIsNone(self.verdict("Stop-Process 99 -Force", processes))
        self.assertIsNone(self.verdict('Stop-Process -Name "py*" -Force', processes), "no application is named like it")

    def test_a_comment_or_a_heredoc_that_is_run_hides_nothing(self):
        # An apostrophe in a comment opened a quote that never closed, so the rest of the
        # call was one comment; a heredoc piped to an interpreter was taken for one written.
        for command in (
            "# don't wait\ntaskkill /F /IM maya.exe",
            "ls  # it's here\ntaskkill /F /IM maya.exe",
            '// don\'t wait\nforeach (var p in Process.GetProcessesByName("Unity")) p.Kill();',
            "cat <<'EOF' | python -\nimport os\nos.system('taskkill /F /IM maya.exe')\nEOF",
            "# don't attach twice\nconn = MayaConnection.get_instance()\nconn.connect(force_new_instance=False)",
        ):
            with self.subTest(command=command):
                self.assertAsks(command)

    def test_a_kill_behind_a_reader_an_apostrophe_or_a_lookup_is_put_to_the_person(self):
        """2026-12-04 review: each of these ran unasked. A single ``&`` ended no
        statement, so a reader first hid the kill after it; an apostrophe in a
        word opened a quote that swallowed the next line; ``find`` and ``awk``
        run commands; a lookup's own name or no name at all was never read."""
        processes = [(100, "maya.exe")]
        for command in (
            "echo done & taskkill /F /IM maya.exe",
            "tasklist | findstr maya & taskkill /F /IM maya.exe",
            "echo it's ok\ntaskkill /F /IM maya.exe",
            "find . -name x -exec taskkill /IM maya.exe \\;",
            "awk 'BEGIN{system(\"taskkill /IM maya.exe\")}'",
            'Get-Process -Name "ma*" | Stop-Process',
            "Get-Process | Where-Object { $_.MainWindowTitle } | Stop-Process",
            "echo $(taskkill /F /IM maya.exe)",
        ):
            with self.subTest(command=command):
                self.assertAsks(command, processes)
        self.assertAsks("git status & taskkill /F /PID 100", processes, about="maya.exe")
        self.assertAsks("Get-Process -Id 100 | Stop-Process", processes, about="maya.exe")
        self.assertIsNone(self.verdict("Get-Process -Name notepad | Stop-Process", processes))
        self.assertIsNone(self.verdict("pgrep -f run_tests.py | xargs kill", processes))

    def test_a_lookup_that_hands_on_its_whole_list_or_a_quote_that_hides_a_kill_is_put_to_the_person(self):
        """2026-12-04 release review: each of these but one ran unasked. An id or
        a name handed on (``-Id $_.Id``) passed as a process the call had
        started; ``tasklist`` and ``ps`` were no lookups; a kill with no target
        of its own was asked about only beside a lookup, though the call named an
        application; ``pkill``'s pattern was read as a glob; an escaped quote
        closed the string a reader printed, and a reader's double quotes hid the
        command they substitute. The one that asked already (a backslash before
        a closing single quote) holds the escape-aware reading to shells that
        read no escape."""
        processes = [(100, "maya.exe")]
        for command in (
            "Get-Process | ForEach-Object { Stop-Process -Id $_.Id -Force }",
            "Get-Process | ForEach-Object { Stop-Process -Name $_.Name }",
            "for /f \"tokens=2\" %p in ('tasklist /NH') do taskkill /F /PID %p",
            "ps -e -o pid= | xargs kill",
            "pid=$(cat /tmp/maya.pid); kill $pid",
            "pkill -f ay",
            'echo "\\"" ; taskkill /F /PID 100 ; echo "\\""',
            "echo 'C:\temp\' ; taskkill /F /PID 100 ; echo 'x'",
            'echo "$(taskkill /F /IM maya.exe)"',
        ):
            with self.subTest(command=command):
                self.assertAsks(command, processes)
        # What a lookup narrows to decides, and a process the call started is its own.
        self.assertAsks("Get-Process | Where-Object { $_.ProcessName -like 'ma*' } | Stop-Process", processes)
        for command in (
            "$p = Start-Process notepad -PassThru; Stop-Process -Id $p.Id",
            "$p = Start-Process notepad -PassThru; Get-Process -Id $p.Id | Stop-Process",
            "Get-Process | Where-Object { $_.Name -eq 'notepad' } | Stop-Process",
            "Get-CimInstance Win32_Process -Filter \"Name='notepad.exe'\" | Invoke-CimMethod -MethodName Terminate",
            "Get-Process notepad | Stop-Process",
            "proc = subprocess.Popen(['mayapy', 'x.py'])\nos.kill(proc.pid, 9)",
            # a reader's own words never run, wherever they stand
            'grep -rn "Get-Process" docs; grep -rn Stop-Process docs',
            "grep -rn pyautogui .",
            "grep -rn force_new_instance=False mayatk/",
        ):
            with self.subTest(command=command):
                self.assertIsNone(self.verdict(command, processes))

    def test_a_name_that_only_begins_like_an_application_asks_nothing(self):
        for command in (
            'pkill -f "pytest mayatk"',
            "Stop-Process -Name python  # clean up the mayatk test run",
            'Get-ChildItem -r *.py | Select-String "Stop-Process -Name maya"',
            'gci -r | sls "taskkill /IM maya.exe"',
            "taskkill /IM python.exe /F; python mayatk/tests/run_tests.py",
            'Stop-Process -Name python -Force\nblender --background --python-expr "print(1)"',
            "proc = subprocess.Popen(['mayapy', 'x.py'])\nproc.wait(5)\nproc.kill()",
            "python unitytk/tests/run_tests.py; kill %1",
            # a process the call itself started is its own to end
            "$p = Start-Process mayapy -ArgumentList 'x.py' -PassThru\nStart-Sleep 5\nStop-Process -Id $p.Id",
            "mayapy x.py &\nsleep 5\nkill $!",
            # a query about the machine lists no process
            'sleep 60 & T=$!\npowershell -c "(Get-CimInstance Win32_Processor).LoadPercentage"\nkill $T',
            'sleep 60 & T=$!\npowershell -c "Get-WmiObject -ClassName Win32_LogicalDisk"\nkill $T',
        ):
            with self.subTest(command=command):
                self.assertIsNone(self.verdict(command))

    def test_a_query_that_can_list_processes_is_still_a_lookup(self):
        for query in ("Get-CimInstance Win32_Process", "Get-CimInstance -ClassName Win32_Process", "Get-WmiObject $class"):
            with self.subTest(query=query):
                self.assertAsks(f"{query} | ForEach-Object {{ Stop-Process -Id $_.ProcessId }}", [(4321, "maya.exe")])

    def test_ending_a_process_by_its_id_asks_only_when_it_is_an_application(self):
        processes = [(4321, "maya.exe"), (99, "python.exe"), (7, "Adobe Substance 3D Painter.exe")]
        self.assertAsks("taskkill /PID 4321 /F", processes, about="4321")
        self.assertAsks("Stop-Process -Id 99, 4321", processes, about="maya.exe")
        self.assertAsks("kill -9 7", processes, about="Painter")
        self.assertAsks("python -c \"import os, signal; os.kill(4321, signal.SIGTERM)\"", processes, about="maya.exe")
        self.assertIsNone(self.verdict("taskkill /T /F /PID 99", processes), "the runner's own tree")
        self.assertIsNone(self.verdict("kill 12345", processes), "no longer running")
        batch = [(11, "mayapy.exe"), (12, "mayabatch.exe")]
        self.assertIsNone(self.verdict("taskkill /PID 11 /F; kill 12", batch), "neither ever has a window")
        self.assertAsks("taskkill /IM mayapy.exe /F", batch)  # by name it ends every other run's too

    def test_an_id_that_cannot_be_looked_up_is_put_to_the_person(self):
        reason = self.hooks._guard("taskkill /PID 4321 /F", lambda: None)
        self.assertIn("could not be read", reason)

    def test_reading_or_writing_about_a_kill_is_not_one(self):
        for command in (
            'grep -rn "taskkill /IM maya.exe" mayatk/',
            'rg "Stop-Process -Name maya" .',
            'git commit -m "never taskkill /IM maya.exe; ever"',
            'echo "taskkill /IM maya.exe"',
            "git log --grep kill mayatk",
            "python mayatk/tests/run_tests.py --reuse",
            "cat > note.txt <<'EOF'\ntaskkill /IM maya.exe\nEOF",
            "python m3trik/scripts/affected_tests.py mayatk/mayatk/core_utils/_core_utils.py --run",
            "Get-Process maya | Select-Object Id, MainWindowTitle",
            "tasklist /FI \"IMAGENAME eq maya.exe\"",
        ):
            with self.subTest(command=command):
                self.assertIsNone(self.verdict(command))

    def test_other_processes_may_be_ended(self):
        for command in ("taskkill /IM python.exe /F", "pkill -f run_tests.py", "Stop-Process -Name node", "kill %1"):
            with self.subTest(command=command):
                self.assertIsNone(self.verdict(command))

    def test_attaching_to_a_session_is_put_to_the_person(self):
        self.assertAsks('python -c "import mayatk as mtk; mtk.MayaConnection.get_instance().connect(force_new_instance=False)"')
        self.assertAsks("python - <<'EOF'\nfrom mayatk import MayaConnection\nconn = MayaConnection.get_instance()\nconn.connect(launch=False)\nEOF")
        self.assertIsNone(self.verdict('grep -rn "force_new_instance=False" mayatk/'))
        self.assertIsNone(self.verdict('python -c "app.start(launch=False)"'), "another API's launch flag")

    def test_real_input_is_put_to_the_person_only_while_an_application_is_open(self):
        command = 'python -c "import pyautogui; pyautogui.click(10, 10)"'
        self.assertIsNone(self.verdict(command, [(99, "python.exe"), (5, "mayapy.exe")]), "nothing with a window is open")
        self.assertAsks(command, [(4321, "maya.exe")], about="maya.exe")
        self.assertAsks("[System.Windows.Forms.SendKeys]::SendWait('{ENTER}')", [(8, "blender.exe")], about="blender.exe")
        self.assertIsNone(self.verdict('grep -rn "pyautogui" .', [(4321, "maya.exe")]))
        for focus in (  # the rule names focus too: taking it moves a person's keys to another window
            'python -c "from pywinauto import Application; Application().connect(title=\'x\').top_window().set_focus()"',
            'python -c "import ctypes; ctypes.windll.user32.SetForegroundWindow(hwnd)"',
            "(New-Object -ComObject WScript.Shell).AppActivate('Untitled')",
            'python -c "from pynput.keyboard import Controller; Controller().type(\'a\')"',
        ):
            with self.subTest(command=focus):
                self.assertAsks(focus, [(4321, "maya.exe")], about="maya.exe")

    def test_a_command_with_nothing_to_guard_never_reads_the_process_list(self):
        def never():
            raise AssertionError("no lookup for an ordinary command")

        for command in ("git status", "python -m pytest tests -q", "ls -la", "taskkill /IM python.exe /F"):
            with self.subTest(command=command):
                self.assertIsNone(self.hooks._guard(command, never))

    def test_the_hook_refuses_in_the_shape_claude_code_reads_and_names_the_safe_way(self):
        out = self.hook("guard", {"tool_name": "Bash", "tool_input": {"command": "taskkill /F /IM maya.exe"}, "session_id": "s1"})
        decision = out["hookSpecificOutput"]
        self.assertEqual((decision["hookEventName"], decision["permissionDecision"]), ("PreToolUse", "deny"))
        self.assertIn("maya", decision["permissionDecisionReason"].lower())
        self.assertIn("stop_runs.py --pid", decision["permissionDecisionReason"])
        self.assertEqual(self.hook("guard", {"tool_name": "Bash", "tool_input": {"command": "git status"}}), {})
        code = "import os\nos.system('taskkill /IM maya.exe')"
        out = self.hook("guard", {"tool_name": "mcp__x__python_exec", "tool_input": {"code": code}})
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny", "code handed to an exec tool is read the same way")
        code = "from mayatk import MayaConnection\nMayaConnection.get_instance().connect(force_new_instance=False)"
        reason = self.hook("guard", {"tool_name": "mcp__x__python_exec", "tool_input": {"code": code}})["hookSpecificOutput"]
        self.assertEqual(reason["permissionDecision"], "deny")
        self.assertNotIn("stop_runs", reason["permissionDecisionReason"], "nothing here is to be ended")
        log = (self.data / "critique" / "log.jsonl").read_text(encoding="utf-8").splitlines()
        self.assertEqual([json.loads(line)["event"] for line in log], ["guard"] * 3)

    def test_only_real_input_over_an_open_application_is_put_to_the_person(self):
        """97 asks in three weeks, 90 of them about a leftover process, were answered yes unread:
        a prompt is kept for what takes the person's own mouse and keys."""
        hooks = self.hooks
        for command, table, want in (
            ("taskkill /F /IM maya.exe", {}, "deny"),
            ("taskkill /PID 5 /F", {5: "blender.exe"}, "deny"),
            ('python -c "import pyautogui; pyautogui.click(1, 1)"', {5: "maya.exe"}, "ask"),
        ):
            for mode in ("default", "acceptEdits", "auto", ""):
                with self.subTest(command=command, mode=mode):
                    self.assertEqual(hooks._answer(hooks._guard(command, lambda: table), mode)[0], want)
        answer, reason = hooks._answer(hooks._guard(command, lambda: table), "bypassPermissions")
        self.assertEqual(answer, "deny", "no prompt is shown there, so an ask would reach nobody")
        self.assertIn("nobody is asked", reason.lower())
        self.assertEqual(self.hook("guard", {"tool_name": "Bash", "tool_input": {"command": "git status"}, "permission_mode": "bypassPermissions"}), {})

    def test_every_prompt_is_noted_and_none_is_answered(self):
        long = "python - <<'E'\n" + "x = 1\n" * 400 + "E"
        out = self.hook("prompted", {"tool_name": "Bash", "tool_input": {"command": long}, "session_id": "s1", "permission_mode": "auto"})
        self.assertEqual(out, {}, "the person answers, not the hook")
        self.hook("prompted", {"tool_name": "Write", "tool_input": {"file_path": "a.txt", "content": "secret"}})
        first, second = self.log()
        self.assertEqual((first["event"], first["tool"], first["mode"], first["length"]), ("prompted", "Bash", "auto", len(long)))
        self.assertTrue(long.startswith(first["what"]) and len(first["what"]) < 500)
        self.assertEqual(second["what"], "a.txt")

    def test_the_process_list_names_this_process(self):
        table = self.hooks._processes()
        self.assertIsNotNone(table)
        self.assertIn(os.getpid(), table)
        # The OS names the process after what was started: the interpreter, or a
        # console script (CI starts `pytest`, and Linux names its process `pytest`).
        started = {Path(path).name.lower()[:15] for path in (sys.executable, sys.argv[0])}
        self.assertIn(table[os.getpid()].lower()[:15], started)


if __name__ == "__main__":
    unittest.main()
