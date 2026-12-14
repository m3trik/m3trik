#!/usr/bin/python
# coding=utf-8
"""Tests for record_demos.py and its host-free half: the example's sheet and the encoder.

A recording is frames and one log; these build a tiny one by hand and hold the encoder to what the
docs embed: a clip per segment, the joined clip, the caption strip added under the stage. The half
that runs in a host (the stage, the scenarios) is proven by recording, not here.
"""

import io
import json
import os
import re
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
WORKSPACE = SCRIPTS.parent.parent
sys.path.insert(0, str(SCRIPTS))
for _name in ("pythontk",):
    _path = str(WORKSPACE / _name)
    if os.path.isdir(_path) and _path not in sys.path:
        sys.path.insert(0, _path)

try:
    from PIL import Image

    from demos import compose
except ImportError:  # the encoder draws with Pillow
    Image = compose = None

import record_demos  # noqa: E402
from demos import example, stills  # noqa: E402


def _recording(folder, size=(64, 40)):
    """Two segments of plain frames, logged as ``stage.Stage`` logs them."""
    lines = []
    index = 0
    for segment, title, count in (("first", "The first", 2), ("second", "", 3)):
        lines.append({"event": "segment", "segment": segment, "title": title})
        for _ in range(count):
            name = "f%05d.png" % index
            Image.new("RGB", size, (20 + index * 30, 60, 90)).save(os.path.join(folder, name))
            lines.append({"event": "frame", "file": name, "hold": 2, "segment": segment, "cursor": [10.0, 12.0],
                          "pressed": index % 2 == 0, "mods": ["Shift"] if index else [], "caption": "Beat %d" % index})
            index += 1
    lines.append({"event": "end"})
    with open(os.path.join(folder, "frames.jsonl"), "w", encoding="utf-8") as handle:
        handle.write("\n".join(json.dumps(line) for line in lines) + "\n")


class ExampleSheetTest(unittest.TestCase):
    @staticmethod
    def _rows(text):
        import csv

        return list(csv.DictReader(io.StringIO(text)))

    def test_the_sheet_alone_is_written_and_what_it_is_read_with_is_given(self):
        # What a sheet is read with is its manifest's, never a file beside it (the scene's data lives in its scene).
        with tempfile.TemporaryDirectory() as folder:
            sheet = example.write_sheet(os.path.join(folder, "sheets"))
            with open(sheet, encoding="utf-8", newline="") as handle:
                rows = self._rows(handle.read())
            beside = sorted(os.listdir(os.path.dirname(sheet)))
        steps = [row["Step"] for row in rows if row["Step Name"]]
        self.assertEqual(steps, ["IN_01", "A01", "B01", "B02", "B03"])
        self.assertTrue(all(row["Voice"] for row in rows if row["Step Name"]), "every step is narrated")
        self.assertEqual(beside, [os.path.basename(sheet)])
        given = example.inputs(sheet)
        self.assertEqual(given["sheet"], sheet)
        self.assertEqual(given["mapping"], "interactive")
        self.assertEqual(given["deliveries"],
                         [os.path.normpath(os.path.join(folder, "export", example.NAME + ".fbx"))])

    def test_every_word_the_sheet_writes_is_one_the_sheets_declare(self):
        # The words were renamed twice (teleport, arrow, take, fade_out) while this sheet kept the old ones: a recording
        # against the packages of another workspace hid it, and nothing here read the sheet as the check does.
        from unitytk.sheets import SheetCheck

        with tempfile.TemporaryDirectory() as folder:
            found = SheetCheck.check(sheet=example.write_sheet(os.path.join(folder, "sheets")))
        words = ["%s row %s: %s" % (item["step"], item["row"], item["reason"]) for item in found["items"]
                 if item["column"] == "Action"]
        self.assertEqual(words, [], "a row's word the sheets do not declare (the check alone; a delivery is not needed)")

    def test_every_take_the_sheet_names_is_animated(self):
        import inspect

        takes = sorted({row["Clip"] for row in self._rows(example.SHEET) if row["Clip"]})
        self.assertEqual(takes, ["A01_1", "A01_2", "B01_1", "B01_2", "B01_3", "B01_4", "B01_5", "B02"])
        source = inspect.getsource(example.animate)
        for take in takes:
            self.assertIn('"%s"' % take, source)


class ExampleLightsTest(unittest.TestCase):
    def test_the_fixtures_hang_as_the_office_hangs_them(self):
        """USER 12-11: "the overhead lighting is oddly placed in the room vs the placement in the office": one at the
        middle of each quarter of the room, the unit (x 0) midway between the two rows."""
        x0, _y0, z0, x1, _y1, z1 = example.ROOM
        quarters = [(x0 + (x1 - x0) * i, z0 + (z1 - z0) * k) for k in (0.25, 0.75) for i in (0.25, 0.75)]
        for hung, quarter in zip(example.FIXTURES, quarters):
            self.assertEqual([round(v, 1) for v in hung], [round(v, 1) for v in quarter])
        self.assertAlmostEqual(sum(x for x, _z in example.FIXTURES), 0.0)


class WaitForTest(unittest.TestCase):
    def test_a_host_that_ended_is_not_waited_out(self):
        """An app's process that dies at import (its package missing) ended the run only at the timeout, its traceback
        unprinted in host.log: a run sees the process end, and prints the log's tail."""
        with tempfile.TemporaryDirectory() as folder:
            host_log = os.path.join(folder, "host.log")
            with open(host_log, "w", encoding="utf-8") as handle:
                handle.write("Traceback (most recent call last):\nModuleNotFoundError: No module named 'extapps'\n")
            ended = mock.Mock(poll=mock.Mock(return_value=1))
            out = io.StringIO()
            with mock.patch.object(record_demos.time, "sleep"), mock.patch("sys.stdout", out):
                started = record_demos.time.time()
                ok = record_demos.wait_for(os.path.join(folder, "log.jsonl"), 900, process=ended, host_log=host_log)
            self.assertFalse(ok)
            self.assertLess(record_demos.time.time() - started, 5)
            self.assertIn("No module named 'extapps'", out.getvalue())


class ScenarioDialogTest(unittest.TestCase):
    """A step's message box is answered yes, but never one that would install software: a run that let tentacle's
    app handler pip-install extapps put a copy into the Python user site a person's own Maya reads (2026-11-29)."""

    def setUp(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from qtpy import QtWidgets

        self.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)

    def _answered(self, text):
        from qtpy import QtWidgets

        from demos.stage import Scenario

        box = QtWidgets.QMessageBox(QtWidgets.QMessageBox.Question, "Demo", text,
                                    QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No)
        box.show()
        self.addCleanup(box.deleteLater)
        Scenario(self.folder.name, [])._answer()
        return box.standardButton(box.clickedButton())

    def test_a_question_is_answered_yes(self):
        from qtpy import QtWidgets

        self.assertEqual(self._answered("Insert 1 new shot?"), QtWidgets.QMessageBox.Yes)

    def test_an_offer_to_install_is_declined(self):
        from qtpy import QtWidgets

        self.assertEqual(self._answered("Webxr Preview needs extapps. Install it now?"), QtWidgets.QMessageBox.No)

    def _held(self, opened):
        """``Scenario.hold_dialog("Fix All", then=[("Bake All", ...)])`` over a stage that reports each box *opened*
        (``True``: it opened and was answered): the holds asked for, and whether the auto-answer ran during each."""
        from demos.stage import Scenario

        run = Scenario(self.folder.name, [])
        calls, outcomes = [], iter(opened)

        class Stage:
            def hold_dialog(self, answer, hold, log=None, done=None, within=None, alive=None):
                calls.append((answer, within, run._watcher.isActive()))
                done(next(outcomes))

        run.stage = Stage()
        run._watcher.start(250)
        run.hold_dialog("Fix All", 2.0, then=[("Bake All", 2.0)])
        return calls, run._watcher.isActive()

    def test_a_held_chain_holds_each_box_that_follows_then_answers_again(self):
        """Fix All's plan, then the question an atlas that re-packs whole asks: the second was answered Cancel by the
        auto-answer while the first was held (2026-11-30)."""
        calls, resumed = self._held([True, True])
        self.assertEqual(calls, [("Fix All", None, False), ("Bake All", 4.0, False)])
        self.assertTrue(resumed)

    def test_a_follow_up_that_never_opens_gives_the_auto_answer_back(self):
        calls, resumed = self._held([True, False])
        self.assertEqual([c[0] for c in calls], ["Fix All", "Bake All"])
        self.assertTrue(resumed)
        with open(os.path.join(self.folder.name, "log.jsonl"), encoding="utf-8") as handle:
            missed = [json.loads(line) for line in handle if "dialog_missed" in line]
        self.assertEqual([m["answer"] for m in missed], ["Bake All"], "a box that never opened is said")

    def test_a_hold_whose_box_never_opens_ends_with_its_step(self):
        """A step's held box that never opened kept the auto-answer off for the rest of the run, its poller alive to
        answer a later, unrelated box (the review of 2026-11-30)."""
        from demos.stage import Scenario

        armed = []

        def step(run):
            run._watcher.stop()  # a hold armed, its box never opening
            armed.append(run._armed())

        run = Scenario(self.folder.name, [step])
        run._run(0)
        self.assertFalse(armed[0](), "the step's poller is let go")
        self.assertTrue(run._watcher.isActive(), "the auto-answer is back")

    def test_a_report_with_no_buttons_is_left_to_close_itself(self):
        """The auto-answer clicked buttons[0] of every box: a passive report raised IndexError at each tick."""
        from qtpy import QtWidgets

        from demos.stage import Scenario

        box = QtWidgets.QMessageBox()
        box.setText("Keyed 2 groups at the current frame.")
        box.setStandardButtons(QtWidgets.QMessageBox.NoButton)
        box.show()
        self.addCleanup(box.deleteLater)
        Scenario(self.folder.name, [])._answer()
        self.assertTrue(box.isVisible())

    def test_a_form_it_cannot_fill_is_closed_and_said(self):
        """A field the form lacks raised inside the form's own modal loop: the form stayed open, holding the run, and
        nothing reached the log (the review of 2026-11-30)."""
        from qtpy import QtCore

        from demos.stage import Stage
        from uitk.widgets.formPanel import FormPanel

        stage = Stage(os.path.join(self.folder.name, "frames"), (0, 0, 640, 480))
        self.addCleanup(stage.close)  # its frame log, before the folder goes
        said = []
        stage.fill_form({"nme": "x"}, hold=0, log=lambda event, **data: said.append(event))
        form = FormPanel([{"name": "name", "label": "Name"}], title="Save", output=False)
        self.addCleanup(form.deleteLater)
        QtCore.QTimer.singleShot(5000, form.close)  # a guard: a form left open fails the test, not the run
        self.assertFalse(form.exec_panel())
        self.assertIn("form_error", said)

    def test_a_stage_reframed_records_its_new_rectangle(self):
        """USER 11-30: a clip shows the scene only while something happens in it. A scenario reframes its stage on
        the panel alone for such a segment; the frames from there are that rectangle's."""
        from qtpy import QtGui, QtWidgets

        from demos.stage import Stage

        panel, view = QtWidgets.QWidget(), QtWidgets.QWidget()
        for widget, rect in ((panel, (40, 40, 120, 90)), (view, (160, 40, 200, 90))):
            self.addCleanup(widget.deleteLater)
            widget.setGeometry(*rect)
            widget.show()
        folder = os.path.join(self.folder.name, "frames")
        stage = Stage(folder, (40, 40, 320, 90), windows=[panel, view])
        self.addCleanup(stage.close)
        stage.frame()
        stage.reframe((40, 40, 120, 90), windows=[panel])
        stage.frame()
        both, alone = (QtGui.QImage(os.path.join(folder, "f%05d.png" % index)) for index in (0, 1))
        scale = both.width() / 320.0
        self.assertEqual((alone.width(), alone.height()), (round(120 * scale), round(90 * scale)))
        self.assertEqual(stage.windows, [panel], "what is off the stage is no longer painted")
        self.assertTrue(stage.rect.contains(stage.cursor), "the pointer starts inside the new frame")

    def test_a_click_beside_a_popup_closes_it(self):
        """A color swatch's editor is a popup a click beside it closes: the press it takes is outside it, which a press
        sent to the widget under the pointer never reaches (the popup holds the mouse), and :meth:`Stage.press`
        refuses as out of view (2026-12-13)."""
        from qtpy import QtCore, QtWidgets

        from demos.stage import Stage

        popup = QtWidgets.QWidget(None, QtCore.Qt.Popup)
        self.addCleanup(popup.deleteLater)
        popup.setGeometry(100, 100, 120, 80)
        popup.show()
        stage = Stage(os.path.join(self.folder.name, "frames"), (0, 0, 640, 480))
        self.addCleanup(stage.close)
        stage.click_away(popup, (150, 40), seconds=0.1)
        self.assertFalse(popup.isVisible())
        self.assertEqual(stage.buttons, QtCore.Qt.NoButton, "the button is let go")

    def test_a_brisker_stage_glides_in_fewer_frames_and_holds_as_asked(self):
        """The workflow demo came out at 172 s against 103 planned, a glide as slow as the first demo's (2026-12-13):
        a stage's travel shortens every glide (the menu's gesture counts its beats by it too); a hold stays as a step
        asks it."""
        from qtpy import QtWidgets

        from demos.stage import Stage

        widget = QtWidgets.QWidget()
        self.addCleanup(widget.deleteLater)
        widget.setGeometry(100, 100, 200, 100)
        widget.show()
        stage = Stage(os.path.join(self.folder.name, "frames"), (0, 0, 640, 480))
        self.addCleanup(stage.close)
        counts = []
        for travel in (1.0, 0.5):
            stage.travel = travel
            start = stage.index
            stage.glide(widget, (10, 10), 1.0)
            stage.wait(1.0)
            counts.append((stage.index - start, stage.beats(1.0)))
        self.assertEqual(counts, [(20 + 1, 20), (10 + 1, 10)])

    def test_a_window_is_kept_inside_the_stage(self):
        """A form opened over a panel at the stage's top stood above the frame a clip shows (2026-11-30)."""
        from types import SimpleNamespace

        from qtpy import QtCore, QtWidgets

        from demos.stage import Stage

        window = QtWidgets.QWidget()
        self.addCleanup(window.deleteLater)
        window.setGeometry(1100, -100, 400, 300)
        window.show()
        stage = SimpleNamespace(rect=QtCore.QRect(40, 40, 1280, 720))
        Stage.keep_inside(stage, window)
        frame = window.frameGeometry()
        self.assertTrue(stage.rect.contains(frame), (frame, stage.rect))
        self.assertEqual(frame.x() + frame.width(), 40 + 1280, "flush with the stage's right edge")
        window.setGeometry(0, 0, 2000, 900)  # larger than the stage: its title and fields stay in it
        Stage.keep_inside(stage, window)
        self.assertEqual((window.x(), window.y()), (40, 40))


class HostOfTest(unittest.TestCase):
    def test_a_scenario_names_its_host(self):
        self.assertEqual(record_demos.host_of("shot_sequencer"), "maya")


class QtHostTest(unittest.TestCase):
    def test_an_apps_demo_runs_in_a_qt_process_of_its_own(self):
        """A host-free app (extapps) records in a hidden Qt process the run starts: its bootstrap is Python for any
        demo and work folder, and a scenario names the host."""
        source = record_demos.QT_BOOTSTRAP.format(paths=["/a", "/b"], demo="color_swap", work="C:/runs/color_swap")
        compile(source, "<bootstrap>", "exec")
        self.assertIn("import demos.color_swap as D", source)
        self.assertEqual(record_demos.host_of("color_swap"), "qt")
        self.assertIs(record_demos.HOSTS["qt"], record_demos.record_in_qt)

    def _record(self, process, waited=True, can_hide=True):
        """``record_in_qt`` in a temp work folder, the launcher, the wait and the maps stubbed: what it asked for."""
        import pythontk as ptk

        calls = {}

        def launch(*args, **kwargs):
            calls.update(kwargs)
            return process

        with tempfile.TemporaryDirectory() as work, mock.patch.object(
            ptk.AppLauncher, "launch", side_effect=launch
        ), mock.patch.object(ptk.AppLauncher, "can_hide", return_value=can_hide), mock.patch.object(
            example, "prepare_tools"
        ) as maps, mock.patch.object(record_demos, "prepare_example") as scene, mock.patch.object(
            record_demos, "wait_for", return_value=waited
        ) as wait:
            calls["result"] = record_demos.record_in_qt("color_swap", work, 5)
            calls["maps"], calls["scene"], calls["wait"] = maps.call_args, scene.called, wait.call_args
        return calls

    def test_the_qt_host_is_launched_hidden_and_ended_by_the_run(self):
        process = mock.Mock(**{"poll.return_value": None})
        calls = self._record(process)
        self.assertTrue(calls["result"])
        self.assertTrue(calls["hidden"])
        self.assertFalse(calls["detached"])
        process.kill.assert_called_once_with()  # still alive past the wait: this run's own, so it ends it
        self.assertIs(calls["wait"].kwargs["process"], process)
        self.assertTrue(calls["maps"].args[0].endswith("sourceimages"))
        self.assertFalse(calls["scene"], "an app's demo builds no scene, sheet or narration")
        paths = calls["env"]["PYTHONPATH"].split(os.pathsep)
        self.assertFalse([p for p in paths if os.path.basename(p) in ("mayatk", "tentacle")], "host-free: " + str(paths))

    def test_a_process_that_ended_is_left_alone(self):
        process = mock.Mock(**{"poll.return_value": 0})
        self._record(process, waited=False)
        process.kill.assert_not_called()

    def test_a_launch_that_fails_records_nothing(self):
        self.assertFalse(self._record(None)["result"])

    def test_off_windows_the_qt_host_draws_offscreen(self):
        """``hidden`` hides a window on Windows alone; elsewhere the run's window would reach the person's display."""
        process = mock.Mock(**{"poll.return_value": 0})
        self.assertEqual(self._record(process, can_hide=False)["env"].get("QT_QPA_PLATFORM"), "offscreen")
        self.assertEqual(self._record(process)["env"].get("QT_QPA_PLATFORM"), os.environ.get("QT_QPA_PLATFORM"))


class PackagesTest(unittest.TestCase):
    """A run with no ``--packages`` loads this workspace's packages (11-29: every folder it handed Maya was one level
    too deep, ``m3trik/pythontk``, so the host's bootstrap failed on ``import pythontk`` and the run timed out)."""

    def test_a_run_loads_the_packages_this_workspace_holds(self):
        import demos

        with mock.patch.dict(os.environ, {demos.PACKAGES_ENV: ""}):
            folders = demos.package_paths(*record_demos.PACKAGES + ("unitytk",))
        self.assertEqual(Path(demos.WORKSPACE), WORKSPACE)
        for folder in folders:
            name = os.path.basename(folder)
            self.assertTrue(os.path.isfile(os.path.join(folder, name, "__init__.py")), folder)


class ClaimTest(unittest.TestCase):
    """One run records at a time: a run empties its demo's folder as it starts, and a second one started while the
    first was live emptied it under the first (11-29: a recording left hanging on frames it could no longer write)."""

    def test_a_run_waits_out_a_live_one_and_takes_over_a_dead_ones_claim(self):
        import pythontk as ptk

        with tempfile.TemporaryDirectory() as root:
            claim = os.path.join(root, ".recording")
            with open(claim, "w", encoding="utf-8") as handle:
                handle.write("4242")
            with mock.patch.object(ptk.RpcInstances, "pid_alive", staticmethod(lambda pid: pid == 4242)):
                with self.assertRaises(SystemExit) as refused:
                    record_demos.claim(root)
            self.assertIn("4242", str(refused.exception))
            with open(claim, encoding="utf-8") as handle:
                self.assertEqual(handle.read(), "4242", "a live run's claim is left as it is")
            with mock.patch.object(ptk.RpcInstances, "pid_alive", staticmethod(lambda pid: False)):
                release = record_demos.claim(root)
            with open(claim, encoding="utf-8") as handle:
                self.assertEqual(handle.read(), str(os.getpid()))
            release()
            self.assertFalse(os.path.exists(claim))


@unittest.skipIf(compose is None, "Pillow is not installed")
class ChosenStepsTest(unittest.TestCase):
    """``--steps`` narrows the demo the launcher records, and no scenario that demo runs first."""

    @staticmethod
    def _steps(module):
        def s_setup(run):
            pass

        def s_tracks(run):
            pass

        def s_graph(run):
            pass

        steps = [s_setup, s_tracks, s_graph]
        for step in steps:
            step.__module__ = "demos." + module
        return steps

    def test_the_recorded_demo_takes_the_named_steps_and_another_runs_whole(self):
        import demos

        saved = {name: os.environ.get(name) for name in (demos.ONLY_ENV, demos.DEMO_ENV)}
        try:
            os.environ[demos.ONLY_ENV] = "s_setup,s_graph"
            os.environ[demos.DEMO_ENV] = "shot_sequencer"
            chosen = demos.chosen_steps(self._steps("shot_sequencer"))
            self.assertEqual([s.__name__ for s in chosen], ["s_setup", "s_graph"])
            delivery = demos.chosen_steps(self._steps("example_delivery"))
            self.assertEqual([s.__name__ for s in delivery], ["s_setup", "s_tracks", "s_graph"])
            del os.environ[demos.ONLY_ENV]
            self.assertEqual(len(demos.chosen_steps(self._steps("shot_sequencer"))), 3)
        finally:
            for name, value in saved.items():
                if value is None:
                    os.environ.pop(name, None)
                else:
                    os.environ[name] = value


class StillsTest(unittest.TestCase):
    """A panel's picture reaches its guide."""

    def test_a_picture_lands_where_a_guides_image_names_it_and_replaces_no_gif(self):
        with tempfile.TemporaryDirectory() as root:
            guides = Path(root, *stills.GUIDES["panels"].split("/"))
            taken = Path(root, "run", "stills")
            for folder in (guides, taken):
                folder.mkdir(parents=True)
            (guides / "bevel.md").write_text("![Bevel](images/bevel.png)", encoding="utf-8")
            (guides / "shots.md").write_text("![Shots](images/shots.gif)", encoding="utf-8")
            for name in ("bevel", "shots", "no_guide"):
                (taken / f"{name}.png").write_bytes(name.encode())

            written = stills.publish("panels", str(taken.parent), root)

            self.assertEqual([Path(path) for path in written], [guides / "images" / "bevel.png"])
            self.assertEqual((guides / "images" / "bevel.png").read_bytes(), b"bevel")

    def test_every_scenario_that_takes_pictures_names_a_folder_of_guides(self):
        for demo, folder in stills.GUIDES.items():
            self.assertTrue((SCRIPTS / "demos" / f"{demo}.py").is_file(), demo)
            self.assertTrue((SCRIPTS.parents[1] / folder).is_dir(), folder)


class ComposeTest(unittest.TestCase):
    def test_segments_are_read_in_order_with_their_frames(self):
        with tempfile.TemporaryDirectory() as folder:
            _recording(folder)
            segments = compose.read(folder)
        self.assertEqual([(s["name"], s["title"], len(s["frames"])) for s in segments],
                         [("first", "The first", 2), ("second", "", 3)])

    def test_a_segment_never_opens_on_an_empty_caption(self):
        """Review 11-28: five clips opened on a beat with no caption (the stage records as a segment begins, before
        its first line is said); a segment's leading beats take its first caption, and one said later stays its own."""
        with tempfile.TemporaryDirectory() as folder:
            _recording(folder)
            path = os.path.join(folder, "frames.jsonl")
            with open(path, encoding="utf-8") as handle:
                lines = [json.loads(line) for line in handle]
            frames = [line for line in lines if line["event"] == "frame"]
            frames[2]["caption"] = ""  # the second segment's first beat, before its first say
            frames[3]["caption"] = "Said"
            frames[4]["caption"] = ""
            with open(path, "w", encoding="utf-8") as handle:
                handle.write("\n".join(json.dumps(line) for line in lines) + "\n")
            segments = compose.read(folder)
        self.assertEqual([f["caption"] for f in segments[1]["frames"]], ["Said", "Said", ""],
                         "a caption cleared later in the segment stays cleared")

    def test_a_drawn_frame_is_the_stage_over_its_caption_strip(self):
        with tempfile.TemporaryDirectory() as folder:
            _recording(folder, size=(65, 41))
            record = compose.read(folder)[0]["frames"][0]
            fonts = {"key": compose._font(15, True), "caption": compose._font(20, True)}
            drawn = compose.draw(folder, record, fonts)
            stage = Image.open(os.path.join(folder, record["file"])).convert("RGB")
            self.assertEqual(drawn.crop((40, 30, 41, 31)).getpixel((0, 0)), stage.getpixel((40, 30)))
        # Even on both sides (the video codec's rule), the strip under the stage.
        self.assertEqual(drawn.size, (66, 41 + compose.STRIP + 1))

    def test_the_keys_chips_show_only_where_asked(self):
        """A segment that holds no modifier draws none (a legend of keys nobody presses beside a played task)."""
        with tempfile.TemporaryDirectory() as folder:
            _recording(folder, size=(300, 41))
            record = compose.read(folder)[0]["frames"][0]
            record["caption"] = ""
            fonts = {"key": compose._font(15, True), "caption": compose._font(20, True)}
            with_keys = compose.draw(folder, record, fonts)
            without = compose.draw(folder, record, fonts, keys=False)
        chip = (40, 41 + compose.STRIP // 2)  # inside the first chip's box
        self.assertNotEqual(with_keys.getpixel(chip), compose.PAPER)
        self.assertEqual(without.getpixel(chip), compose.PAPER)

    def test_a_run_of_frames_that_repeat_is_cut_and_a_held_frame_is_kept(self):
        """USER 12-13, of the front page's demo: "we can cut processing dead frames if we want to make this shorter".
        Dead time is a run of single-beat frames that repeat the one before (the stage settling while a menu opens or
        a tool works): cut to the beats asked. A frame a step holds is one record with its own count and stays whole,
        and a pointer, a button, a key or a caption that changes is a change."""
        with tempfile.TemporaryDirectory() as folder:
            def frame(index, shade, hold=1, cursor=(10.0, 12.0), pressed=False, caption="Said"):
                name = "f%05d.png" % index
                Image.new("RGB", (64, 40), (shade, 60, 90)).save(os.path.join(folder, name))
                return {"event": "frame", "file": name, "hold": hold, "segment": "only", "cursor": list(cursor),
                        "pressed": pressed, "mods": [], "caption": caption}

            frames = [
                frame(0, 20),                        # the picture
                frame(1, 20), frame(2, 20), frame(3, 20),   # three beats of nothing: dead time
                frame(4, 20, cursor=(30.0, 12.0)),   # the pointer moved: a change
                frame(5, 20, cursor=(30.0, 12.0), pressed=True),   # the button went down: a change
                frame(6, 20, cursor=(30.0, 12.0), pressed=True, hold=20),   # held by its step: kept whole
                frame(7, 20, cursor=(30.0, 12.0), pressed=True),   # two more beats of the same after the hold
                frame(8, 20, cursor=(30.0, 12.0), pressed=True),
                frame(9, 20, cursor=(30.0, 12.0), pressed=True, caption="Next"),   # a new line: a change
                frame(10, 200, cursor=(30.0, 12.0), pressed=True, caption="Next"),   # another picture
            ]
            kept = [record["file"][1:6] for record in compose.cut_stills(folder, frames, 1)]
            none = [record["file"][1:6] for record in compose.cut_stills(folder, frames, 0)]
            self.assertEqual(sum(r["hold"] for r in compose.cut_stills(folder, frames, 1)), 27)
        self.assertEqual(kept, ["00000", "00001", "00004", "00005", "00006", "00007", "00009", "00010"])
        self.assertEqual(none, ["00000", "00004", "00005", "00006", "00009", "00010"])
        self.assertEqual(len(frames), 11, "the recording's own list is left as it was")

    def test_only_a_demo_that_asks_has_its_repeats_cut(self):
        self.assertIn("front_page", compose.STILL_BEATS)
        for demo in compose.STILL_BEATS:
            self.assertIn(demo, compose.TARGETS)
        self.assertNotIn("scene_exporter", compose.STILL_BEATS, "a tool's demo keeps every beat it recorded")

    def test_a_clip_with_a_look_of_its_own_is_drawn_by_it_and_every_other_as_before(self):
        # The walked task's GIF, a camera's render, weighed 12.5 MB at a window's look: too heavy for a docs page.
        plain = compose.gif_filter("unlisted_demo", "first", 1280)
        # The palette is counted over whole frames: counted over what changes it starved a viewport's still scene (review
        # 11-28: an orange door banded red-brown).
        self.assertEqual(plain, "fps=10,scale=1280:-1:flags=lanczos,split[a][b];[a]palettegen=stats_mode=full:max_colors=256[p];"
                                "[b][p]paletteuse=dither=bayer:bayer_scale=5:diff_mode=rectangle")
        own = compose.GIF_CLIPS[("unity_manifest", "play")]
        drawn = compose.gif_filter("unity_manifest", "play", 1280)
        self.assertIn("fps=%d,scale=%d:-1" % (own["fps"], own["width"]), drawn)
        self.assertIn("max_colors=%d" % own["colors"], drawn)
        self.assertLessEqual(own["width"], 960, "no wider than a docs page shows it")

    @staticmethod
    def _weighing_writer(tries, weigh):
        """A stand-in for ``_write`` that records each GIF's (width, fps, colors) in *tries* and weighs it by *weigh*."""
        def write(path, size, images, arguments):
            if path.endswith(".gif"):
                look = (int(re.search(r"scale=(\d+):", arguments[1]).group(1)),
                        int(re.search(r"fps=(\d+),", arguments[1]).group(1)),
                        int(re.search(r"max_colors=(\d+)", arguments[1]).group(1)))
                tries.append(look)
                with open(path, "wb") as handle:
                    handle.write(b"0" * weigh(*look))
            else:
                open(path, "wb").close()
            return path

        return write

    def test_a_clip_over_the_cap_is_compressed_at_its_width_before_it_is_narrowed(self):
        """USER 12-13, of the workflow demo narrowed to 704 wide by the cap: "We should be able to compress using
        ffmpeg without screwing up the resolution". A page that embeds another repository's image is served it up to
        about 5 MB: a clip over the cap is drawn again at its width at a lower frame rate, then on fewer colors, and only
        then narrower, a step at a time; a narrowed clip is said to be."""
        with tempfile.TemporaryDirectory() as folder:
            frames = os.path.join(folder, "frames")
            os.makedirs(frames)
            _recording(frames, size=(128, 72))
            tries = []
            # Weighed by frame rate and width: the lower frame rate fits, at the width asked.
            write = self._weighing_writer(tries, lambda width, fps, colors: width * fps)
            said = io.StringIO()
            with mock.patch.object(compose, "_write", write), mock.patch.object(compose, "GIF_LIMIT", 1100), \
                    mock.patch("sys.stdout", said):
                compose.encode(frames, "unlisted_demo", folder, gif_width=128)
            self.assertEqual(tries, [(128, 10, 256), (128, 8, 256)] * 2)
            self.assertNotIn("narrowed", said.getvalue())
            self.assertEqual(said.getvalue().count("compressed"), 2, said.getvalue())
            # Weighed by width alone: every compression is tried at the width asked, then the clip is narrowed.
            del tries[:]
            write = self._weighing_writer(tries, lambda width, fps, colors: width * 10)
            said = io.StringIO()
            with mock.patch.object(compose, "_write", write), mock.patch.object(compose, "GIF_LIMIT", 1000), \
                    mock.patch.object(compose, "GIF_FLOOR", 64), mock.patch("sys.stdout", said):
                written = compose.encode(frames, "unlisted_demo", folder, gif_width=128)
                sizes = [os.path.getsize(path) for path in written if path.endswith(".gif")]
            self.assertEqual(tries, [(128, 10, 256), (128, 8, 256), (128, 8, 128), (96, 8, 128)] * 2)
            self.assertTrue(all(size <= 1000 for size in sizes), sizes)
            self.assertEqual(said.getvalue().count("narrowed"), 2, said.getvalue())
            # No narrower than the floor, whatever the cap: a clip nobody can read is no clip; a clip still over at
            # its floor is said to be, never passed off as fitting.
            del tries[:]
            said = io.StringIO()
            with mock.patch.object(compose, "_write", write), mock.patch.object(compose, "GIF_LIMIT", 10), \
                    mock.patch.object(compose, "GIF_FLOOR", 64), mock.patch("sys.stdout", said):
                compose.encode(frames, "unlisted_demo", folder, gif_width=128)
            self.assertEqual(min(width for width, _, _ in tries), 64)
            self.assertEqual(said.getvalue().count("over the limit"), 2, said.getvalue())

    def test_a_pixel_that_barely_moves_keeps_the_value_shown(self):
        """A viewport redraws a still scene a level or two off; each such pixel breaks the GIF's run of unchanged ones
        (1,420,908 to 1,162,264 bytes on the front page's clip when held, 2 levels). A change of more than
        ``GIF["hold"]`` levels on any channel shows."""
        shown = Image.new("RGB", (3, 1), (100, 100, 100))
        image = Image.new("RGB", (3, 1))
        image.putdata([(102, 100, 98), (100, 103, 100), (40, 200, 10)])
        held = compose.held(shown, image, 2)
        self.assertEqual([held.getpixel((x, 0)) for x in range(3)], [(100, 100, 100), (100, 103, 100), (40, 200, 10)])
        self.assertIs(compose.held(None, image, 2), image, "the first frame is shown as drawn")
        self.assertIs(compose.held(shown, image, 0), image, "no hold: every frame as drawn")
        self.assertEqual(compose.GIF["hold"], 2)

    def test_encode_writes_a_clip_per_segment_and_the_joined_clip(self):
        try:
            compose._ffmpeg()
        except Exception as error:  # noqa: BLE001 - no encoder on this machine
            self.skipTest("ffmpeg is not available: %s" % error)
        with tempfile.TemporaryDirectory() as folder:
            frames = os.path.join(folder, "frames")
            os.makedirs(frames)
            _recording(frames, size=(128, 72))
            written = compose.encode(frames, "unlisted_demo", folder, gif_width=128)
            names = sorted(os.path.relpath(path, folder).replace(os.sep, "/") for path in written)
            sizes = [os.path.getsize(path) for path in written]
        self.assertEqual(names, ["m3trik/docs/demos/unlisted_demo.mp4", "m3trik/docs/demos/unlisted_demo_first.gif",
                                 "m3trik/docs/demos/unlisted_demo_second.gif"])
        self.assertTrue(all(size > 0 for size in sizes), sizes)

    def _two_sizes(self, frames, wide=(128, 72), narrow=(64, 72)):
        """A recording whose first segment is *wide* and whose second is *narrow*: a scene beside its panel, then the
        panel alone."""
        _recording(frames, size=wide)
        for index in (2, 3, 4):  # the second segment's frames
            Image.new("RGB", narrow, (90, 60, 20 + index * 30)).save(os.path.join(frames, "f%05d.png" % index))

    def test_a_segment_is_drawn_at_its_own_size_and_never_wider_than_its_frames(self):
        """USER 11-30: "When nothing is happening in the scene, show only the tool panel": a segment's frames are
        its own stage's. Drawn at the demo's first size, a panel-only clip was stretched to twice its pixels."""
        written = {}

        def write(path, size, images, arguments):
            name = os.path.basename(path)
            written[name] = {"size": size, "sizes": {image.size for image, _beats in images},
                             "scale": re.search(r"scale=(\d+):", arguments[1]) if name.endswith(".gif") else None}
            open(path, "wb").close()
            return path

        with tempfile.TemporaryDirectory() as folder:
            frames = os.path.join(folder, "frames")
            os.makedirs(frames)
            self._two_sizes(frames)
            with mock.patch.object(compose, "_write", write):
                compose.encode(frames, "unlisted_demo", folder, gif_width=128)
        tall = 72 + compose.STRIP
        wide, narrow, joined = (written[name] for name in ("unlisted_demo_first.gif", "unlisted_demo_second.gif",
                                                           "unlisted_demo.mp4"))
        self.assertEqual((wide["size"], wide["sizes"]), ((128, tall), {(128, tall)}))
        self.assertEqual((narrow["size"], narrow["sizes"]), ((64, tall), {(64, tall)}), "its own frames' size")
        self.assertEqual(int(narrow["scale"].group(1)), 64, "never drawn wider than its frames")
        self.assertEqual(int(wide["scale"].group(1)), 128)
        # The joined clip is one size, its largest segment's: a narrower one stands centered on the paper.
        self.assertEqual((joined["size"], joined["sizes"]), ((128, tall), {(128, tall)}))

    def test_a_segment_whose_frames_change_size_is_refused_by_name(self):
        """A stage reframed before its next segment began left six frames of the new size at the old segment's end
        (2026-11-30): the encoder failed inside ffmpeg with a buffer size, naming neither."""
        with tempfile.TemporaryDirectory() as folder:
            frames = os.path.join(folder, "frames")
            os.makedirs(frames)
            _recording(frames, size=(128, 72))
            Image.new("RGB", (128, 96), (0, 0, 0)).save(os.path.join(frames, "f00004.png"))  # the second's last
            with mock.patch.object(compose, "_write", lambda path, *rest: path):
                with self.assertRaises(ValueError) as raised:
                    compose.encode(frames, "unlisted_demo", folder, gif_width=128)
        said = str(raised.exception)
        self.assertIn("second", said)
        self.assertIn("f00004.png", said)
        self.assertIn("128x96", said)

    def test_a_narrower_segment_stands_centered_in_the_joined_clip(self):
        with tempfile.TemporaryDirectory() as folder:
            self._two_sizes(folder)
            record = compose.read(folder)[1]["frames"][0]
            fonts = {"key": compose._font(15, True), "caption": compose._font(20, True)}
            drawn = compose.draw(folder, record, fonts, keys=False)
            fitted = compose.fit(drawn, (128, 72 + compose.STRIP))
        self.assertEqual(fitted.size, (128, 72 + compose.STRIP))
        self.assertEqual(fitted.getpixel((2, 10)), compose.PAPER, "paper beside it")
        self.assertEqual(fitted.getpixel((32 + 40, 30)), drawn.getpixel((40, 30)), "the frame, 32 pixels in")
        self.assertIs(compose.fit(drawn, drawn.size), drawn, "a frame already that size is handed back")

    def test_a_caption_wider_than_its_strip_is_set_smaller_until_it_fits(self):
        """A panel alone is a narrow frame: a line that fit under a scene and its panel ran off the strip's edge."""
        long = "Read back, the FBX holds the shots' takes: A01_1, A01_2, B01_1, B01_2, B01_3"
        plain = compose.caption_font("Export", 600)
        self.assertEqual(plain.size, compose.CAPTION, "a line that fits keeps its size")
        fitted = compose.caption_font(long, 600)
        self.assertLess(fitted.size, compose.CAPTION)
        self.assertLessEqual(fitted.getlength(long), 600)
        self.assertGreater(compose._font(fitted.size + 1, True).getlength(long), 600, "the largest size that fits")
        self.assertEqual(compose.caption_font(long * 4, 600).size, compose.CAPTION_FLOOR, "no smaller than reads")

    def test_a_machine_with_none_of_the_named_fonts_still_sets_a_font_at_the_size_asked(self):
        """A Linux runner has none of the named fonts: the fallback came at one fixed size, so a caption that fit was
        still set at 10 pixels and no size was ever the largest that fits."""
        real = compose.ImageFont.truetype

        def named_fonts_missing(font=None, *args, **kwargs):
            if isinstance(font, str):
                raise OSError("cannot open resource")
            return real(font, *args, **kwargs)

        with mock.patch.object(compose.ImageFont, "truetype", side_effect=named_fonts_missing):
            self.assertEqual(compose._font(20, True).size, 20, "the fallback is set at the size asked for")
            self.assertEqual(compose._font(13).size, 13)
            self.assertEqual(compose.caption_font("Export", 600).size, compose.CAPTION, "a line that fits keeps its size")

    def test_a_one_segment_demo_is_one_gif_named_for_its_tool(self):
        """A tool's guide leads with one GIF (USER 11-29: "One GIF per page"): a demo of one segment writes
        ``<demo>.gif`` and no joined MP4, which would only repeat it."""
        written_paths = []

        def write(path, size, images, arguments):
            written_paths.append(os.path.basename(path))
            open(path, "wb").close()
            return path

        with tempfile.TemporaryDirectory() as folder:
            frames = os.path.join(folder, "frames")
            os.makedirs(frames)
            _recording(frames, size=(64, 40))
            path = os.path.join(frames, "frames.jsonl")
            with open(path, encoding="utf-8") as handle:
                lines = [json.loads(line) for line in handle]
            kept = [line for line in lines if line.get("segment") != "second"]  # one segment left
            with open(path, "w", encoding="utf-8") as handle:
                handle.write("\n".join(json.dumps(line) for line in kept) + "\n")
            with mock.patch.object(compose, "_write", write):
                compose.encode(frames, "unlisted_demo", folder, gif_width=64)
        self.assertEqual(written_paths, ["unlisted_demo.gif"])

    def test_a_marked_frame_is_written_as_its_pages_still(self):
        """A page's still is the recording's own frame (11-29: the guides led with stills hand-shot on 11-07, of a UI
        three revisions old): ``<demo>.png``, or ``<demo>_<name>.png``, the bare stage, rewritten by every run."""
        def write(path, size, images, arguments):
            open(path, "wb").close()  # the clips: not what this holds
            return path

        with tempfile.TemporaryDirectory() as folder:
            frames = os.path.join(folder, "frames")
            os.makedirs(frames)
            _recording(frames, size=(64, 40))
            with open(os.path.join(frames, "frames.jsonl"), "a", encoding="utf-8") as handle:
                handle.write(json.dumps({"event": "still", "name": "", "file": "f00001.png"}) + "\n")
                handle.write(json.dumps({"event": "still", "name": "graph", "file": "f00003.png"}) + "\n")
            with mock.patch.object(compose, "_write", write):
                written = compose.encode(frames, "unlisted_demo", folder, gif_width=64)
            stills = sorted(os.path.basename(path) for path in written if path.endswith(".png"))
            self.assertEqual(stills, ["unlisted_demo.png", "unlisted_demo_graph.png"])
            for name, frame in (("unlisted_demo.png", "f00001.png"), ("unlisted_demo_graph.png", "f00003.png")):
                kept = Image.open(os.path.join(folder, "m3trik", "docs", "demos", name)).convert("RGB")
                bare = Image.open(os.path.join(frames, frame)).convert("RGB")
                self.assertEqual(kept.tobytes(), bare.tobytes(), name)


def _front_page():
    """``demos.front_page``, imported without Maya: its host module's ``maya`` imports are stubbed for the import
    alone, and ``sys.modules`` is put back after it."""
    stubs = {name: types.ModuleType(name) for name in ("maya", "maya.cmds", "maya.OpenMayaUI")}
    with mock.patch.dict(sys.modules, stubs):
        from demos import front_page
    return front_page


class TestTheScenesPrivateCheck(unittest.TestCase):
    """``front_page.Project.private``: the guard between a production scene and a public recording."""

    def test_counts_the_places_the_denylist_matches(self):
        front_page = _front_page()

        with tempfile.TemporaryDirectory() as folder:
            denylist = os.path.join(folder, "public_hygiene.txt")
            with open(denylist, "w", encoding="utf-8") as handle:
                handle.write("zebra_fixture\n")
            with mock.patch("check_public_hygiene.DEFAULT_DENYLIST", denylist):
                self.assertEqual(front_page.Project.private("a zebra_fixture and a ZEBRA_FIXTURE"), 2)
                self.assertEqual(front_page.Project.private("nothing here"), 0)

    def test_no_denylist_refuses_rather_than_passing(self):
        front_page = _front_page()

        with tempfile.TemporaryDirectory() as folder:
            missing = os.path.join(folder, "public_hygiene.txt")
            with mock.patch("check_public_hygiene.DEFAULT_DENYLIST", missing):
                with self.assertRaises(RuntimeError):
                    front_page.Project.private("any scene text")


if __name__ == "__main__":
    unittest.main()
