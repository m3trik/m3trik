#!/usr/bin/python
# coding=utf-8
"""Tests for the challenge's method: what makes its result work toward the owner's goal.

Three runs on one design (2026-12-05) were assessed on their own: the findings confirmed in the files were
real, the scores were not evidence, the subject doubled in length, and the agents shared no cached context.
Each test here holds one answer to that, on canned answers and a fake runner, so nothing is spent.
"""

import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from test_challenge import FRAME, FakeRunner, Scripted, _always, _write, challenge  # noqa: E402
from test_challenge import setUpModule, tearDownModule  # noqa: E402,F401  (a cache folder of its own)

SEATS = {"title": "T", "brief": "b", "seats": FRAME["seats"]}
LONG = "A fact every reviewer is told. " * 400  # past the smallest context worth sharing
GOALS = [{"name": "Plug and play", "means": "A stock importer opens it."}, "One shape"]


def _args(frame, subject="The subject.", previous=None, mode="stub"):
    with tempfile.TemporaryDirectory() as folder:
        before = _write(folder, "previous.txt", previous) if previous else None
        return challenge.load_args(_write(folder, "design.txt", subject), dict(frame), before, mode)


def _run(frame, runner, **more):
    return challenge.Challenge(_args(frame, mode="run", **more), runner=runner, log=lambda line: None).run()


def _props(spec):
    return set(spec["schema"]["properties"])


class Warming(FakeRunner):
    """FakeRunner that can prepare a shared context, and records the order of what it was asked."""

    def __init__(self):
        super().__init__()
        self.warmed, self.order = [], []

    def warm(self, spec):
        self.warmed.append(spec)
        self.order.append(("warm", _props(spec)))
        return {"cache_creation_input_tokens": 50, "output_tokens": 3, "usd": 0.001}, None

    def __call__(self, prompt, spec):
        self.order.append(("call", _props(spec)))
        return super().__call__(prompt, spec)


class FailingWarm(Warming):
    """A runner whose warm-up fails as the command fails: an error, and what it spent."""

    def warm(self, spec):
        super().warm(spec)
        return {"output_tokens": 1}, "timed out after 900s"


class TestSharedContext(unittest.TestCase):
    """Measured 2026-12-05: two headless sessions share a cached context only when their system prompt and
    answer schema are the same bytes, and only once the first has answered; text that heads the message is
    shared by nobody. So the shared part is the system prompt, and a stage's agents wait for one warm-up."""

    def test_the_shared_part_is_the_system_prompt_and_the_task_is_the_message(self):
        runner = FakeRunner()
        _run(SEATS, runner)
        seats = [(prompt, spec) for prompt, spec in runner.calls if "findings" in _props(spec)]
        self.assertEqual(len(seats), 2)
        self.assertEqual(seats[0][1]["system"], seats[1][1]["system"], "one context, the same bytes for both")
        for prompt, spec in seats:
            self.assertIn("BRIEF\nb", spec["system"])
            self.assertIn("PROPOSAL: T", spec["system"])
            self.assertIn("YOUR SEAT: ", prompt)
            self.assertNotIn("PROPOSAL: T", prompt)

    def test_a_stage_gets_one_warm_up_before_its_agents(self):
        runner = Warming()
        _run(dict(SEATS, brief=LONG, limits={"waves": 1}), runner)
        kinds = [_props(spec) for spec in runner.warmed]
        self.assertEqual(sum("findings" in kind for kind in kinds), 1, "the two seats share one context")
        self.assertFalse(any("halt" in kind for kind in kinds), "one agent alone needs no warm-up")
        first_seat = runner.order.index(("call", _props({"schema": challenge.S_FINDINGS})))
        self.assertLess(runner.order.index(("warm", _props({"schema": challenge.S_FINDINGS}))), first_seat)

    def test_a_context_too_short_to_cache_is_not_warmed(self):
        runner = Warming()
        _run(dict(SEATS, limits={"waves": 1}), runner)
        self.assertEqual(runner.warmed, [])

    def test_a_context_already_sent_is_not_warmed_again(self):
        runner = Warming()
        four = [{"name": "Seat %s" % n, "lens": "Look."} for n in ("one", "two", "three", "four")]
        _run(dict(SEATS, brief=LONG, seats=four, limits={"waves": 2}), runner)
        self.assertEqual(sum("findings" in _props(spec) for spec in runner.warmed), 1)

    def test_what_was_read_from_the_cache_and_written_to_it_is_counted_apart(self):
        runner = Warming()
        result = _run(dict(SEATS, brief=LONG, limits={"waves": 1}), runner)
        cost = result["cost"]
        self.assertEqual(cost["cache_read_tokens"], 5 * len(runner.calls))
        self.assertEqual(cost["cache_write_tokens"], 50 * len(runner.warmed))
        self.assertEqual(cost["warm_ups"], len(runner.warmed))
        self.assertEqual(cost["agents"], len(runner.calls), "a warm-up is no agent")

    def test_a_warm_up_that_fails_is_said_and_not_counted(self):
        runner, lines = FailingWarm(), []
        frame = dict(SEATS, brief=LONG, limits={"waves": 1})
        result = challenge.Challenge(_args(frame, mode="run"), runner=runner, log=lines.append).run()
        self.assertTrue(runner.warmed)
        self.assertEqual(result["cost"]["warm_ups"], 0)
        failed = [line for line in lines if "warm-up failed" in line]
        self.assertTrue(failed and "timed out after 900s" in failed[0], lines)
        self.assertFalse([line for line in lines if "shared context prepared" in line])

    def test_a_warm_up_that_raises_is_said_too(self):
        class Raising(Warming):
            def warm(self, spec):
                raise OSError("no such command")

        lines = []
        challenge.Challenge(_args(dict(SEATS, brief=LONG, limits={"waves": 1}), mode="run"), runner=Raising(),
                            log=lines.append).run()
        self.assertTrue([line for line in lines if "warm-up failed (no such command)" in line], lines)

    def test_threads_that_write_system_prompts_at_once_share_one_folder(self):
        cli = challenge.ClaudeCli(exe="claude", workdir=tempfile.gettempdir())
        made = []
        slow = challenge.tempfile.mkdtemp

        def mkdtemp(*args, **kwargs):
            made.append(slow(*args, **kwargs))
            challenge.time.sleep(0.05)  # the window two threads met in
            return made[-1]

        try:
            with mock.patch.object(challenge.tempfile, "mkdtemp", side_effect=mkdtemp):
                with challenge.ThreadPoolExecutor(4) as pool:
                    paths = list(pool.map(cli.system_file, ["one", "two", "three", "four"]))
            self.assertEqual(len(made), 1, "one folder for every thread")
            self.assertEqual({os.path.dirname(p) for p in paths}, {made[0]})
        finally:
            cli.close()
        self.assertFalse([folder for folder in made if os.path.exists(folder)], "each folder goes with it")

    def test_the_system_prompt_goes_by_file_and_a_warm_up_uses_the_same_command(self):
        cli = challenge.ClaudeCli(exe="claude", workdir=tempfile.gettempdir())
        spec = {"schema": challenge.S_CASE, "model": "sonnet", "tools": "", "system": "rules\n" + LONG}
        try:
            cmd = cli.command(spec)
            self.assertNotIn("--system-prompt", cmd, "a long context is never a command line's")
            path = cmd[cmd.index("--system-prompt-file") + 1]
            with open(path, encoding="utf-8") as handle:
                self.assertEqual(handle.read(), spec["system"])
            self.assertEqual(cli.command(spec), cmd, "the same context, the same file")
            done = subprocess.CompletedProcess([], 0, stderr="", stdout=(
                '{"is_error": false, "structured_output": {"case": "", "take": []}, '
                '"usage": {"cache_creation_input_tokens": 9}, "total_cost_usd": 0.01}'))
            with mock.patch.object(challenge.subprocess, "run", return_value=done) as ran:
                usage, error = cli.warm(spec)
            self.assertEqual(ran.call_args.args[0], cmd)
            self.assertEqual((usage["cache_creation_input_tokens"], error), (9, None))
        finally:
            cli.close()
        self.assertFalse(os.path.exists(path), "the files it wrote go with it")


class TestGoals(unittest.TestCase):
    """The owner's goals, in their words and their order, are what a design is judged on: criteria an author
    writes tilt (a frame check found a fifth of the weight won by changing nothing)."""

    def test_goals_are_the_criteria_in_priority_order(self):
        made = challenge.Challenge(_args({"title": "T", "brief": "b", "goals": GOALS}))
        self.assertEqual([(c["name"], c["weight"]) for c in made.criteria], [("Plug and play", 2), ("One shape", 1)])
        self.assertIn("A stock importer opens it.", made.criteria[0]["question"])
        self.assertIn("GOALS", made.HEAD)
        self.assertIn("1. Plug and play: A stock importer opens it.", made.HEAD)
        self.assertIn("2. One shape", made.HEAD)

    def test_criteria_a_frame_gives_are_kept(self):
        made = challenge.Challenge(_args(dict(FRAME, goals=GOALS)))
        self.assertEqual([c["name"] for c in made.criteria], ["Simple", "Safe"])

    AUDIT = {"overturned": [], "narrowed": [], "conflicts": [], "overreach": [], "gaps": [], "duplicates": [],
             "goals": [{"goal": "Plug and play", "state": "traded", "reason": "A check was added for robustness."},
                       {"goal": "One shape", "state": "served", "reason": "r"}],
             "cuts": [{"part": "The fingerprint", "why": "Nothing reads it."}]}

    def test_the_audit_says_what_became_of_each_goal_and_what_can_be_cut(self):
        runner = Scripted({"overturned": _always(self.AUDIT)})
        result = _run(dict(SEATS, goals=GOALS, audit=True), runner)
        asked = next(prompt for prompt, spec in runner.calls if "overturned" in _props(spec))
        self.assertIn("goals", asked)
        self.assertIn("cuts", asked)
        self.assertEqual(result["goals"], self.AUDIT["goals"])
        self.assertEqual(result["cuts"], self.AUDIT["cuts"])
        self.assertTrue(any("Plug and play" in check and "traded" in check for check in result["checks"]),
                        result["checks"])

    def test_the_audit_runs_for_the_goals_when_no_finding_was_verified(self):
        refuted = {"verdicts": [{"id": i, "verdict": "REFUTED", "severity": "S2", "reason": "r", "same_as": ""}
                                for i in ("F1", "F2")]}
        runner = Scripted({"verdicts": _always(refuted), "overturned": _always(self.AUDIT)})
        result = _run(dict(SEATS, goals=GOALS, audit=True), runner)
        self.assertEqual(result["defects"], [])
        self.assertEqual(result["goals"], self.AUDIT["goals"])


class TestLearned(unittest.TestCase):
    """What a run learned of the real thing is said apart from what was argued from the text."""

    def test_each_defect_says_what_it_rests_on(self):
        with tempfile.TemporaryDirectory() as root:
            result = challenge.Challenge(_args(dict(FRAME, roots=[root]))).run()
        self.assertEqual(list(result)[:3], ["mode", "verdict", "learned"])
        ids = []
        for defect in result["defects"]:
            ids.append(defect["id"])
            settled = (defect.get("settled") or {}).get("verdict")
            want = "files" if settled == "CONFIRMED" else "text" if defect["verified"] == "VERIFIED" else "open"
            self.assertEqual(defect["basis"], want, defect)
        learned = result["learned"]
        self.assertTrue(learned["files"], "the stub settles what it searches for")
        self.assertEqual(sorted(learned["files"] + learned["text"] + learned["open"]), sorted(ids))
        self.assertEqual(learned["refuted"], result["refuted"])


class TestRevision(unittest.TestCase):
    """A revision is held against the last one on the same scenarios, and by its size: scores from two runs
    are not comparable (one text scored 3.89 in its own run and 2.94 as the previous revision of the next)."""

    def test_a_revision_is_compared_scenario_by_scenario(self):
        result = challenge.Challenge(_args(FRAME, previous="The last revision.")).run()
        walk = result["revision"]["walk"]
        self.assertEqual(set(walk), {"better", "worse", "same", "unknown", "changed"})
        self.assertEqual(walk["better"] + walk["worse"] + walk["same"] + walk["unknown"], len(result["walk"]))
        self.assertEqual(len(walk["changed"]), walk["better"] + walk["worse"])

    def test_a_revision_that_grew_is_flagged(self):
        result = challenge.Challenge(_args(FRAME, subject="word " * 300, previous="word " * 100)).run()
        self.assertEqual(result["revision"]["words"], {"subject": 300, "previous": 100, "growth": 200})
        self.assertTrue(any("longer" in check for check in result["checks"]), result["checks"])

    def test_a_revision_that_shrank_is_not(self):
        result = challenge.Challenge(_args(FRAME, subject="word " * 100, previous="word " * 300)).run()
        self.assertEqual(result["revision"]["words"]["growth"], -67)
        self.assertFalse(any("longer" in check for check in result["checks"]))

    def test_the_frame_check_looks_for_a_tilt_against_the_previous_revision(self):
        self.assertIn("previous revision's flaws", challenge.Challenge(_args(FRAME, previous="Last.")).frame_tail())
        self.assertNotIn("previous revision's flaws", challenge.Challenge(_args(FRAME)).frame_tail())


class TestRivals(unittest.TestCase):
    """Rivals an author writes as one-line stances are variants of the proposal, and their cases leave most
    scenarios unstated. Two kinds that are neither: one designed from the goals alone, one given whole."""

    def test_a_rival_from_the_goals_alone_never_sees_the_proposal(self):
        runner = FakeRunner()
        _run(dict(FRAME, rivals=[{"name": "From the goals alone", "blank": True}]), runner,
             subject="The subject's own words.")
        blind = [(prompt, spec) for prompt, spec in runner.calls if "from the BRIEF alone" in prompt]
        self.assertEqual(len(blind), 1)
        self.assertIn("BRIEF", blind[0][1]["system"])
        self.assertNotIn("PROPOSAL:", blind[0][1]["system"])
        self.assertNotIn("The subject's own words.", blind[0][1]["system"] + blind[0][0])

    def test_a_rival_given_whole_is_restated_not_invented(self):
        runner = FakeRunner()
        with tempfile.TemporaryDirectory() as folder:
            path = _write(folder, "rival.md", "The rival, a file's worth.")
            frame = dict(FRAME, rivals=[{"name": "In words", "text": "The rival's own full text."},
                                        {"name": "In a file", "file": path}])
            _run(frame, runner)
        prompts = [prompt for prompt, spec in runner.calls if "case" in _props(spec)]
        self.assertTrue(any("The rival's own full text." in prompt for prompt in prompts))
        self.assertTrue(any("The rival, a file's worth." in prompt for prompt in prompts))

    def test_the_frame_check_is_shown_every_rival(self):
        made = challenge.Challenge(_args(dict(FRAME, rivals=[{"name": "Blank one", "blank": True},
                                                             {"name": "Whole one", "text": "Its text."}])))
        self.assertIn("Blank one", made.frame_tail())
        self.assertIn("Whole one", made.frame_tail())


class TestTemplates(unittest.TestCase):
    """A kind of subject is a template: defaults as data over one process, which a frame overrides."""

    BARE = {"title": "T", "brief": "b"}

    def test_a_template_gives_the_defaults_and_the_frame_overrides(self):
        args = _args(dict(self.BARE, template="design"))
        self.assertIn("Facts", [seat["name"] for seat in args["seats"]])
        self.assertTrue(args["audit"])
        own = _args(dict(self.BARE, template="design", seats=FRAME["seats"], limits={"settle": 3}))
        self.assertEqual(own["seats"], FRAME["seats"])
        self.assertEqual(own["limits"]["settle"], 3)
        self.assertEqual({k: v for k, v in own["limits"].items() if k != "settle"},
                         {k: v for k, v in args["limits"].items() if k != "settle"}, "the other limits stay the template's")

    def test_a_frames_lessons_are_added_to_its_templates(self):
        template = _args(dict(self.BARE, template="design"))["lessons"]
        own = _args(dict(self.BARE, template="design", lessons=["A lesson of this frame's own."]))["lessons"]
        self.assertEqual(own, template + ["A lesson of this frame's own."])

    def test_an_unknown_template_is_refused_with_the_names_there_are(self):
        with self.assertRaises(SystemExit) as refused:
            _args(dict(self.BARE, template="nonesuch"))
        for name in challenge.templates():
            self.assertIn(name, str(refused.exception))

    def test_lessons_reach_the_frame_check(self):
        self.assertIn("LESSONS", challenge.Challenge(_args(dict(self.BARE, template="design"))).frame_tail())
        own = challenge.Challenge(_args(dict(FRAME, lessons=["A lesson of the frame's own."]))).frame_tail()
        self.assertIn("A lesson of the frame's own.", own)
        self.assertNotIn("LESSONS", challenge.Challenge(_args(FRAME)).frame_tail())

    def test_every_template_plans_and_runs_whole(self):
        self.assertGreaterEqual(len(challenge.templates()), 2)
        for name in challenge.templates():
            with self.subTest(template=name), tempfile.TemporaryDirectory() as root:
                frame = dict(self.BARE, template=name, goals=GOALS, scenarios=["Something happens."], roots=[root])
                plan = challenge.Challenge(_args(frame, mode="plan")).run()
                self.assertGreater(plan["estimate"]["agents_planned"], 1)
                self.assertEqual(plan["warnings"], [])
                result = challenge.Challenge(_args(frame)).run()
                self.assertNotIn("error", result)
                self.assertEqual(result["dropped"], [])


class TestFrameFindings(unittest.TestCase):
    """In a paid run the frame check's findings used to arrive with the result, after the spend."""

    TILTED = {"missing_criteria": [], "missing_scenarios": ["One more."], "missing_rivals": [], "tilt": ["A tilt."],
              "halt": False, "reason": ""}

    def test_a_paid_run_stops_at_frame_findings_until_they_are_accepted(self):
        runner = Scripted({"halt": _always(self.TILTED)})
        result = _run(SEATS, runner)
        self.assertEqual(result["verdict"], "frame-findings")
        self.assertEqual(len(runner.calls), 1, "nothing after the frame check was paid for")
        self.assertEqual(result["frame"]["tilt"], ["A tilt."])
        runner = Scripted({"halt": _always(self.TILTED)})
        accepted = _run(dict(SEATS, accept_frame=True), runner)
        self.assertNotEqual(accepted["verdict"], "frame-findings")
        self.assertGreater(len(runner.calls), 1)

    def test_scenarios_alone_do_not_stop_it(self):
        only = dict(self.TILTED, tilt=[])
        result = _run(SEATS, Scripted({"halt": _always(only)}))
        self.assertNotEqual(result["verdict"], "frame-findings")
        # A run with no comparison walks no scenario at all: nothing to say of one more.
        self.assertFalse([check for check in result["checks"] if "frame.missing_scenarios" in check])
        # In a comparison, one not walked (none is adopted by default) is said where a reader looks first,
        # where it came only in the frame's answer.
        compared = _run(dict(FRAME, audit=False), Scripted({"halt": _always(only)}))
        said = [check for check in compared["checks"] if "frame.missing_scenarios" in check]
        self.assertTrue(said and "1 scenario" in said[0], compared["checks"])

    def test_the_command_says_a_run_that_stopped_at_its_frame_check_and_exits_apart(self):
        stopped = {"mode": "run", "verdict": "frame-findings", "checks": ["the frame check found tilt: ..."],
                   "cost": {"agents": 1}}
        with tempfile.TemporaryDirectory() as folder:
            subject = _write(folder, "design.txt", "The subject.")
            frame = _write(folder, "frame.json", '{"title": "T", "brief": "b", "mode": "plan"}')
            out = os.path.join(folder, "out.json")
            fake = mock.Mock(return_value=mock.Mock(run=mock.Mock(return_value=stopped)))
            with mock.patch.object(challenge, "Challenge", fake), mock.patch("builtins.print") as said:
                code = challenge.main(["--subject", subject, "--frame", frame, "--out", out])
        self.assertEqual(code, challenge.FRAME_STOP)
        self.assertNotEqual(code, 0, "a run that did not happen never reads as finished")
        line = said.call_args.args[0]
        self.assertIn("--accept-frame", line)
        self.assertNotIn("verdict", line)

    def test_the_command_takes_the_acceptance(self):
        with tempfile.TemporaryDirectory() as folder:
            subject = _write(folder, "design.txt", "The subject.")
            frame = _write(folder, "frame.json", '{"title": "T", "brief": "b", "mode": "plan"}')
            out = os.path.join(folder, "out.json")
            with mock.patch.object(challenge, "Challenge", wraps=challenge.Challenge) as made, \
                    mock.patch("builtins.print"):
                challenge.main(["--subject", subject, "--frame", frame, "--out", out, "--accept-frame"])
            self.assertTrue(made.call_args.args[0]["accept_frame"])


if __name__ == "__main__":
    unittest.main()
