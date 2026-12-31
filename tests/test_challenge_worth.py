#!/usr/bin/python
# coding=utf-8
"""Tests for claude-challenge/skills/challenge/worth.py -- what a run's findings were worth once somebody
tried them, and how the next run reads it.

A run's own numbers say what its reviewers could argue. Whether acting on a finding helped is known only once
it is built or measured, and nothing kept that: each test here holds one link of the loop from a finding, to
what came of it, to the next run's frame. All on canned answers, in a cache folder of its own.
"""

import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from test_challenge import FRAME, FakeRunner, Scripted, _always, _args, _write, challenge  # noqa: E402

import worth  # noqa: E402  (beside challenge.py, which test_challenge puts on the path)

RESULT = {
    "mode": "run", "verdict": "holds-with-changes", "cost": {"usd": 6.0},
    "run": {"title": "The importer", "template": "design", "models": {"critic": "sonnet"}, "at": "2026-01-02"},
    "defects": [
        {"id": "F1", "severity": "S1", "verified": "VERIFIED", "seat": "Facts", "claim": "It loses names.",
         "settled": {"verdict": "CONFIRMED"}},
        {"id": "F2", "severity": "S2", "verified": "VERIFIED", "seat": "Facts", "claim": "It is slow."},
        {"id": "F3", "severity": "S2", "verified": "VERIFIED", "seat": "Builder", "claim": "It drifts."},
        {"id": "F4", "severity": "S2", "verified": "SUSPECTED", "seat": "Builder", "claim": "It may lock."},
    ],
}


class Kept(unittest.TestCase):
    """A test with a cache folder of its own, so none reads or writes the person's record."""

    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.folder, True)
        patched = mock.patch.dict(os.environ, {"LOCALAPPDATA": os.path.join(self.folder, "cache")})
        patched.start()
        self.addCleanup(patched.stop)

    def result(self, name="result.json", **more):
        return _write(self.folder, name, json.dumps(dict(RESULT, **more)))

    def say(self, *argv):
        """What the command prints when it is given *argv*."""
        with mock.patch("sys.stdout", new_callable=io.StringIO) as said:
            self.assertEqual(worth.main(list(argv)), 0)
        return said.getvalue()

    def refused(self, *argv):
        with mock.patch("sys.stderr", new_callable=io.StringIO) as said, self.assertRaises(SystemExit) as stop:
            worth.main(list(argv))
        return "%s%s" % (said.getvalue(), stop.exception)

    def challenge(self, mode, frame=None, runner=None, out="out.json", more=(), subject="The subject."):
        """``(exit code, result, stdout)`` of the challenge command."""
        argv = ["--subject", _write(self.folder, "design.txt", subject),
                "--frame", _write(self.folder, "frame.json", json.dumps(frame or FRAME)),
                "--out", os.path.join(self.folder, out), "--mode", mode, "--ignore-usage"] + list(more)
        runner = runner or FakeRunner()
        runner.close = lambda: None
        with mock.patch("sys.stdout", new_callable=io.StringIO) as said, mock.patch("sys.stderr", new_callable=io.StringIO), \
                mock.patch.object(challenge, "ClaudeCli", return_value=runner):
            code = challenge.main(argv)
        with open(os.path.join(self.folder, out), encoding="utf-8") as handle:
            return code, json.load(handle), said.getvalue()


class TestRecord(Kept):
    def test_one_command_records_what_came_of_a_finding_and_takes_the_rest_from_the_result(self):
        said = self.say(self.result(), "f1", "worked", "test_names_survive passes,\n 3 of 3 files")
        self.assertIn("F1", said)
        self.assertIn("It loses names.", said, "the claim is shown, so a wrong id is seen")
        (run,) = worth.Worth().runs()
        self.assertEqual((run["title"], run["template"], run["models"], run["usd"], run["at"]),
                         ("The importer", "design", {"critic": "sonnet"}, 6.0, "2026-01-02"))
        self.assertEqual(run["findings"][0], {
            "id": "F1", "severity": "S1", "basis": "files", "seat": "Facts", "claim": "It loses names.",
            "worth": "worked", "evidence": "test_names_survive passes, 3 of 3 files"})
        self.assertNotIn("worth", run["findings"][1])

    def test_what_the_run_missed_is_recorded_with_who_would_have_caught_it(self):
        self.say(self.result(), "missed", "Two objects may share a name.", "--seat", "Someone who opens a real file")
        self.assertEqual(worth.Worth().runs()[0]["missed"],
                         [{"what": "Two objects may share a name.", "seat": "Someone who opens a real file"}])
        self.assertEqual(worth.Worth().unclosed(), [], "a miss is a word on the run")

    def test_what_is_not_an_answer_is_refused_and_nothing_is_recorded(self):
        path = self.result()
        self.assertIn("worked, changed, wrong, needless", self.refused(path, "F1", "fixed", "a test"))
        self.assertIn("F1, F2, F3, F4", self.refused(path, "F9", "worked", "a test"))
        self.assertIn("evidence", self.refused(path, "F1", "worked", "  "))
        self.assertIn("--seat", self.refused(path, "missed", "Something."))
        self.assertIn("usage", self.refused(path, "F1", "worked"))
        self.assertIn("nonesuch", self.refused(os.path.join(self.folder, "nonesuch.json"), "F1", "worked", "a test"))
        for mode in ("stub", "plan", "frame"):  # canned answers are nobody's findings
            self.assertIn("no paid run", self.refused(self.result("other.json", mode=mode), "F1", "worked", "a test"))
        self.assertFalse([f for run in worth.Worth().runs() for f in run["findings"] if "worth" in f])
        self.assertFalse([run for run in worth.Worth().runs() if run["missed"]])

    def test_a_rival_the_frame_check_named_is_recorded_once_it_was_tried(self):
        """A frame check costs cents, and building what it named settles more than an argument over it."""
        check = {"mode": "frame", "cost": {"usd": 0.2}, "frame": {"missing_rivals": ["In meters: the data is scaled.", "One root."]}}
        self.say(_write(self.folder, "check.json", json.dumps(check)), "r1", "wrong", "18 of 73 scenes came out wrong")
        (run,) = worth.Worth().runs()
        self.assertEqual([(f["id"], f["seat"], f["basis"], f.get("worth")) for f in run["findings"]],
                         [("R1", "The frame check", "frame", "wrong"), ("R2", "The frame check", "frame", None)])
        self.assertIn("named by the frame check: 1 wrong, 1 not tried", "\n".join(worth.Worth().fared()))
        stopped = dict(check, mode="run", verdict="frame-findings", cost={"usd": 0.3})  # a paid run that went no further
        self.say(_write(self.folder, "stopped.json", json.dumps(stopped)), "R1", "worked", "built")
        self.assertEqual([f["id"] for f in worth.Worth().runs()[1]["findings"]], ["R1", "R2"])
        self.say(self.result(frame=check["frame"]), "R2", "worked", "half the lines")
        self.assertEqual([f["id"] for f in worth.Worth().runs()[2]["findings"]], ["F1", "F2", "F3", "F4", "R1", "R2"])

    def test_the_last_word_on_a_finding_stands(self):
        path = self.result()
        self.say(path, "F1", "worked", "first look")
        self.say(path, "F1", "changed", "the smaller fix was enough")
        (run,) = worth.Worth().runs()
        self.assertEqual((run["findings"][0]["worth"], run["findings"][0]["evidence"]),
                         ("changed", "the smaller fix was enough"))

    def test_a_result_that_moved_is_the_same_run_and_its_id_serves_once_the_file_is_gone(self):
        path = self.result()
        self.say(path, "F1", "worked", "a test")
        moved = os.path.join(self.folder, "kept.json")
        os.replace(path, moved)
        self.say(moved, "F2", "wrong", "0.2 s on the largest file")
        (run,) = worth.Worth().runs()
        os.remove(moved)
        self.say(run["run"], "F3", "needless", "nobody edits both")
        (run,) = worth.Worth().runs()
        self.assertEqual([f.get("worth") for f in run["findings"]], ["worked", "wrong", "needless", None])

    def test_a_result_from_before_it_named_its_run_is_read_too(self):
        path = self.result(run=None, totals=[{"design": "A rival"}, {"design": "The old one", "subject": True}])
        self.say(path, "F1", "worked", "a test")
        (run,) = worth.Worth().runs()
        self.assertEqual((run["title"], run["template"]), ("The old one", None))
        self.assertRegex(run["at"], r"^\d{4}-\d\d-\d\d$")
        self.assertEqual([f["basis"] for f in run["findings"]], ["files", "text", "text", "open"])

    def test_a_line_that_cannot_be_read_is_said_and_the_rest_count(self):
        self.say(self.result(), "F1", "worked", "a test")
        with open(worth.Worth().path, "a", encoding="utf-8") as handle:
            handle.write('{"run": "cut sho\n{"run": "nobody", "finding": "F1", "worth": "worked", "evidence": "e"}\n')
        self.assertIn("2 lines", self.say())
        self.assertIn("1 worked", self.say())

    def test_the_command_alone_shows_the_record_and_a_run_alone_what_is_left_to_try(self):
        self.assertIn("nothing", self.say())
        path = self.result()
        listed = self.say(path)
        for finding in RESULT["defects"]:
            self.assertIn(finding["claim"], listed)
        self.say(path, "F1", "worked", "a test")
        self.assertIn("worked: a test", self.say(path))
        self.assertIn("confirmed in the files: 1 worked", self.say())


class TestNextRun(Kept):
    """What came of earlier findings reaches the person before a run is paid for and the check of its frame,
    and never a reviewer."""

    def tried(self):
        path = self.result()
        self.say(path, "F1", "worked", "a test")
        self.say(path, "F2", "changed", "a cache was enough")
        self.say(path, "F3", "wrong", "0 of 40 drifted")
        self.say(path, "missed", "Two objects may share a name.", "--seat", "Someone who opens a real file")

    def test_a_plan_counts_what_earlier_findings_came_to_and_never_gives_a_percent(self):
        self.tried()
        self.say(self.result("untried.json", run=dict(RESULT["run"], title="One nobody tried")))
        _, result, said = self.challenge("plan", dict(FRAME, seats=[{"name": "Facts", "lens": "Look."}]))
        text = "\n".join(result["worth"])
        self.assertIn("confirmed in the files: 1 worked", text)
        self.assertIn("argued from the text: 1 changed, 1 wrong", text)
        self.assertIn("S2: 1 changed, 1 wrong, 1 not tried", text)
        self.assertIn("the seat Facts: 1 worked, 1 changed", text)
        self.assertNotIn("Builder", text, "only this frame's seats")
        self.assertNotIn("left open", text, "nobody tried one: nothing to say")
        self.assertIn("$6.00, $3.00 for each of the 2 that worked or changed", text)
        self.assertIn("Two objects may share a name.", text)
        self.assertNotIn("%", text)
        self.assertNotIn("One nobody tried", text, "it counts in none of these: the warnings name it")
        for line in result["worth"]:
            self.assertIn(line, said, "the person reads it where the plan is printed")

    def test_a_run_whose_findings_came_to_nothing_says_what_that_cost(self):
        self.say(self.result(), "F1", "wrong", "a test")
        self.assertIn("$6.00, and none of its 4 findings worked or changed yet", self.say())

    def test_the_frame_check_is_held_against_it_and_every_reviewer_is_blind_to_it(self):
        self.tried()
        runner = FakeRunner()
        self.challenge("run", dict(FRAME, roots=[self.folder], limits={"settle": 2}), runner, more=["--accept-frame"])
        told = [prompt for prompt, spec in runner.calls if "halt" in spec["schema"]["properties"]]
        others = [prompt + spec["system"] for prompt, spec in runner.calls if "halt" not in spec["schema"]["properties"]]
        self.assertEqual(len(told), 1)
        self.assertGreater(len(others), 5)
        for part in ("confirmed in the files: 1 worked", "Two objects may share a name.", "Someone who opens a real file"):
            self.assertIn(part, told[0])
            self.assertFalse([p for p in others if part in p], "a reviewer told what paid would raise what paid")
        self.assertNotIn("$6.00", told[0], "what a run cost is the person's to weigh")

    def test_a_result_shows_its_findings_beside_what_such_findings_came_to(self):
        self.tried()
        _, result, _ = self.challenge("run", more=["--accept-frame"])
        self.assertIn("confirmed in the files: 1 worked", "\n".join(result["worth"]))

    def test_a_run_of_another_kind_is_left_out(self):
        self.tried()
        for kind, seen in (("design", True), ("ground", False), (None, True)):
            with self.subTest(kind=kind):
                frame = {"title": "T", "brief": "b", "seats": FRAME["seats"], "template": kind}
                self.assertEqual(bool(self.challenge("plan", frame)[1]["worth"]), seen)
        self.say(self.result("kindless.json", run=None), "F1", "needless", "a test")
        self.assertIn("confirmed in the files: 1 needless", worth.Worth().lines("ground"), "one of no kind bears on all")

    def test_with_nothing_on_record_nothing_is_said_or_asked_otherwise(self):
        _, result, said = self.challenge("plan")
        self.assertEqual((result["worth"], result["warnings"]), ([], []))
        self.assertNotIn("earlier", said)
        self.assertEqual(challenge.Challenge(_args(), worth=worth.Worth()).frame_tail(), challenge.Challenge(_args()).frame_tail())


class TestTheLoopCloses(Kept):
    """The record is worth something only when somebody fills it, so a run nobody tried is named."""

    def test_a_finished_run_joins_the_record_and_says_how_to_close_it(self):
        _, result, said = self.challenge("run", dict(FRAME, title="The importer", template="design"), more=["--accept-frame"])
        (run,) = worth.Worth().runs()
        self.assertEqual((run["title"], run["template"], run["usd"]), ("The importer", "design", result["cost"]["usd"]))
        self.assertEqual([f["id"] for f in run["findings"]], [d["id"] for d in result["defects"]])
        self.assertIn("worth.py\" %s <finding> worked|changed|wrong|needless" % run["run"], said)

    def test_what_found_nothing_does_not_join_it(self):
        self.challenge("stub")
        self.challenge("plan")
        self.challenge("frame")
        self.challenge("run", runner=FakeRunner(fail=("findings",)))
        self.assertEqual(worth.Worth().runs(), [])

    def test_a_run_that_goes_on_from_an_earlier_one_takes_its_place_and_its_cost(self):
        with mock.patch.dict(challenge.WRITES, {"critic": 1, "senior": 1}):  # planned small, it runs past its limit
            code, first, said = self.challenge("run", dict(FRAME, limits={"output_tokens": 500}))
        self.assertEqual((code, len(worth.Worth().runs())), (challenge.INCOMPLETE, 1))
        self.assertNotIn("worth.py", said, "it is run again first")
        _, second, _ = self.challenge("run")
        self.assertGreater(second["cost"]["reused"], 0)
        (run,) = worth.Worth().runs()
        self.assertAlmostEqual(run["usd"], first["cost"]["usd"] + second["cost"]["usd"])
        self.say(run["run"], "F1", "worked", "a test")
        self.challenge("run")
        self.assertEqual(len(worth.Worth().runs()), 2, "a run somebody tried keeps its place")
        self.challenge("run", subject="Another subject.")
        self.assertEqual(len(worth.Worth().runs()), 3, "another subject, another run")

    def test_a_run_nobody_tried_is_named_in_the_next_plan_and_the_next_result(self):
        self.challenge("run", dict(FRAME, title="The first"), out="first.json")
        (run,) = worth.Worth().runs()
        for mode, key in (("plan", "warnings"), ("run", "checks")):
            _, result, _ = self.challenge(mode, dict(FRAME, title="The second"), out="%s.json" % mode, subject="Another.")
            said = [line for line in result[key] if "The first" in line]
            self.assertEqual(len(said), 1, result[key])
            self.assertIn(run["run"], said[0])
            self.assertIn("worth.py", said[0])
        self.say(run["run"], "F1", "needless", "the design was dropped")
        _, result, _ = self.challenge("plan", out="plan.json")
        self.assertFalse([line for line in result["warnings"] if "The first" in line])

    def test_a_run_on_record_alone_changes_nothing_the_frame_check_was_asked(self):
        """A stopped run is run again by the same command: a new line in the record must not ask its kept answer anew."""
        before = challenge.Challenge(_args(), worth=worth.Worth()).frame_tail()
        self.say(self.result())
        self.assertEqual(len(worth.Worth().runs()), 1)
        self.assertEqual(challenge.Challenge(_args(), worth=worth.Worth()).frame_tail(), before)


class TestUntried(Kept):
    """The cure for a result that is true on paper is a trial before the run: the frame check, which costs
    cents, names the claims nobody tried, and a paid run waits for them."""

    CLAIMS = dict(challenge.STUB["frame"](None), untried=["It loads in a second: time the largest file."])

    def test_the_frame_check_names_the_claims_nobody_tried(self):
        self.assertIn("untried", challenge.S_FRAME["properties"])
        tail = challenge.Challenge(_args()).frame_tail()
        self.assertIn("untried (", tail)

    def test_a_paid_run_waits_for_a_trial_and_an_accepted_one_says_what_it_argued(self):
        runner = Scripted({"halt": _always(self.CLAIMS)})
        code, result, _ = self.challenge("run", runner=runner)
        self.assertEqual((code, len(runner.calls)), (challenge.FRAME_STOP, 1))
        self.assertIn("untried", result["checks"][0])
        self.assertIn("brief", result["checks"][0])
        self.assertEqual(result["frame"]["untried"], self.CLAIMS["untried"])
        _, result, _ = self.challenge("run", runner=Scripted({"halt": _always(self.CLAIMS)}), more=["--accept-frame"])
        self.assertEqual(result["frame"]["untried"], self.CLAIMS["untried"])
        self.assertTrue([check for check in result["checks"] if "frame.untried" in check], result["checks"])


if __name__ == "__main__":
    unittest.main()
