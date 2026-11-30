# coding=utf-8
"""The Scene Exporter's demo: the example's three shots written as one FBX delivery.

Segments follow ``mayatk/docs/scene_exporter.md``: the panel set up (the folder, a versioned file
name, Format, the Tasks and Validation Checks lists, a preset saved), an export a check stops at
its dialog, then the export that ships: progress, the log, the file's takes and the scene as it was.

The export button blocks the event loop for the whole run, so its frames are taken where the run
hands control back: each tick of the ``progress_callback`` the panel's ``b000`` passes, and the
check-failure dialog's own modal loop.
"""
import hashlib
import json
import os

from qtpy import QtCore, QtGui, QtTest, QtWidgets

from demos.maya_host import MayaHost
from demos.stage import Scenario, Stage, WindowGrab

HOST = "maya"
Qt = QtCore.Qt

# The panel on the left: its lists and its tooltip open rightward, over the viewport, inside the stage.
ORIGIN = (40, 40)
PANEL = (ORIGIN[0], ORIGIN[1], 600, 720)
VIEW = (ORIGIN[0] + 600, ORIGIN[1], 680, 720)
NAME = "{scene}_v{n:02d}"  # the Output Filename typed in the demo
PRESET = "Unity Delivery"
SCREW = "SCREW_2"
EYE, AIM = (24.0, 151.0, 122.0), (0.0, 142.0, -6.0)


class DemoStage(Stage):
    """The stage, with the viewport held while ``frozen``: shown as it last drew.

    The export suspends the viewport's refresh for its whole run, so a person sees it hold still;
    ``PrintWindow`` would make it draw the scene mid-run (at rest, at another frame) instead.
    """

    frozen = False
    _held = None

    def _compose(self):
        if not self.frozen or self._held is None:
            self._held = [(w, WindowGrab.client(int(w.winId()))) for w in self.gpu_windows if w.isVisible()]
        gpu = self._held
        if self._scale is None:
            ratios = [img.width() / float(max(1, w.width())) for w, img in gpu]
            screen = QtWidgets.QApplication.primaryScreen()
            self._scale = ratios[0] if ratios else float(screen.devicePixelRatio())
        scale = self._scale
        canvas = QtGui.QImage(round(self.rect.width() * scale), round(self.rect.height() * scale),
                              QtGui.QImage.Format_RGB32)
        canvas.fill(self.BACKGROUND)
        painter = QtGui.QPainter(canvas)
        painter.setRenderHint(QtGui.QPainter.SmoothPixmapTransform, True)
        origin = self.rect.topLeft()

        def place(widget):
            spot = widget.mapToGlobal(QtCore.QPoint(0, 0)) - origin
            return QtCore.QRectF(spot.x() * scale, spot.y() * scale, widget.width() * scale, widget.height() * scale)

        for widget, image in gpu:
            painter.drawImage(place(widget), image)
        for widget in self._qt_windows():
            painter.drawPixmap(place(widget).toRect(), widget.grab())
        painter.end()
        return canvas


class Panel:
    """The Scene Exporter panel's parts a demo points at, and what it reads off them."""

    def __init__(self, ui):
        self.ui = ui
        self.exporter = ui.slots.exporter

    def rows(self):
        """Every Tasks and Validation Checks row as built: group, label, objectName, value, choices."""
        import pythontk as ptk

        tasks, checks = self.exporter.definition_tables()
        found = []
        for table, definitions in (("tasks", tasks), ("checks", checks)):
            for name, spec in definitions.items():
                key = ptk.ExportProfile.widget_key(name, spec)
                widget = getattr(self.ui, key, None)
                row = {"table": table, "group": spec.get("group") or spec.get("panel"), "key": key,
                       "label": spec.get("setText") or spec.get("set_row_label") or name}
                if widget is None:
                    row["missing"] = True
                elif isinstance(widget, QtWidgets.QComboBox):
                    row.update(value=widget.currentText(), choices=[widget.itemText(i) for i in range(widget.count())])
                elif isinstance(widget, QtWidgets.QAbstractButton):
                    row["value"] = widget.isChecked()
                elif hasattr(widget, "value"):
                    row["value"] = widget.value()
                elif hasattr(widget, "text"):
                    row["value"] = widget.text()
                if widget is not None:
                    row["hidden"] = widget.isHidden()
                found.append(row)
        return found

    def save_button(self):
        """The preset combo's Save action (``wire_combo``'s toolbar), found by its tooltip."""
        for button in self.ui.findChildren(QtWidgets.QAbstractButton):
            if "Save the current settings" in (button.toolTip() or "") and button.isVisible():
                return button
        return None

    def tooltip(self, field, run, pos=(40, 9)):
        """Show *field*'s tooltip as Qt does when the pointer rests on it.

        Qt arms its tooltip timer only for the window system's own mouse moves, never for a sent
        one, so the ``ToolTip`` event that timer would send is sent here instead; the field's
        presenter answers it as it answers a person's hover.
        """
        local = QtCore.QPoint(*pos)
        event = QtGui.QHelpEvent(QtCore.QEvent.ToolTip, local, field.mapToGlobal(local))
        QtWidgets.QApplication.sendEvent(field, event)
        QtWidgets.QApplication.processEvents()
        text = QtWidgets.QToolTip.text()
        run.log("tooltip", field=field.objectName(), shown=QtWidgets.QToolTip.isVisible(),
                text=QtGui.QTextDocumentFragment.fromHtml(text).toPlainText()[:1500] if text else "")
        return text


class ExportBeats:
    """A frame per progress tick of the export the panel runs (see the module docstring)."""

    def __init__(self, run, exporter):
        self.run = run
        self.exporter = exporter
        self.ticks = []

    def arm(self, hold=2, caption=None):
        """Record each tick, held *hold* beats; *caption(message)* may reword the strip."""
        stage, ticks = self.run.stage, self.ticks
        exporter = self.exporter
        original = type(exporter).perform_export

        def recorded(*args, progress_callback=None, **kwargs):
            def tick(*values):
                answer = progress_callback(*values) if progress_callback else True
                ticks.append([str(v) for v in values])
                text = caption(str(values[2]) if len(values) > 2 else "") if caption else None
                if text:
                    stage.say(text)
                stage.frame(hold=max(hold, 10) if text else hold)
                return answer

            return original(exporter, *args, progress_callback=tick, **kwargs)

        del ticks[:]
        exporter.perform_export = recorded

    def disarm(self):
        self.exporter.__dict__.pop("perform_export", None)
        self.run.log("ticks", count=len(self.ticks), ticks=self.ticks[:80])


class CheckDialog:
    """The check-failure dialog, held while it is up: framed, then answered by a click.

    The scenario's own watcher answers a dialog by its affirmative button (Override All), so it is
    stopped while this one is armed and started again once the dialog is answered.
    """

    def __init__(self, run):
        self.run = run
        self.timer = QtCore.QTimer()
        self.timer.timeout.connect(self._poll)
        self.answered = None
        self.answer, self.captions = "Cancel", ("", "")

    def arm(self, answer, shown, answering):
        """Answer the next dialog *answer*, captioned *shown* while it is read, *answering* as it is."""
        self.run._watcher.stop()
        self.answered = None
        self.answer, self.captions = answer, (shown, answering)
        self.timer.start(100)

    def disarm(self):
        self.timer.stop()
        self.run._watcher.start(250)

    def _poll(self):
        for widget in QtWidgets.QApplication.topLevelWidgets():
            if isinstance(widget, QtWidgets.QMessageBox) and widget.isVisible() and widget.buttons():
                self.timer.stop()
                self._hold(widget)
                return

    def _hold(self, box):
        run, stage = self.run, self.run.stage
        run.log("check_dialog", text=QtGui.QTextDocumentFragment.fromHtml(box.text()).toPlainText()[:2000],
                buttons=[b.text() for b in box.buttons()],
                geometry=[box.x(), box.y(), box.width(), box.height()])
        stage.add(box)
        stage.say(self.captions[0])
        stage.frame(hold=25)
        button = [b for b in box.buttons() if b.text().replace("&", "") == self.answer]
        if button:
            stage.glide(button[0], None, 0.5)
            stage.say(self.captions[1])
            stage.wait(0.7)
            stage.press(button[0])
            stage.wait(0.1)
            stage.release()
            self.answered = self.answer
        else:  # not expected: the dialog's buttons are logged above
            box.reject()
            self.answered = "rejected"
        stage.windows.remove(box)


class Scene:
    """What the demo reads of the Maya scene: a point on screen, a digest to compare."""

    @staticmethod
    def aim_persp(eye=EYE, aim=AIM, focal=35.0):
        """Put Maya's own ``persp`` camera at *eye*, looking at *aim* (a startup camera never exports)."""
        import maya.cmds as cmds

        cmds.setAttr("persp.focalLength", focal)
        cmds.xform("persp", translation=eye, worldSpace=True)
        target = cmds.spaceLocator(name="demo_aim")[0]
        cmds.xform(target, translation=aim, worldSpace=True)
        cmds.delete(cmds.aimConstraint(target, "persp", aimVector=(0, 0, -1), upVector=(0, 1, 0),
                                       worldUpType="scene"))
        cmds.delete(target)

    @staticmethod
    def point(view, node, beside=(14, 12)):
        """A point *beside* *node*'s pivot in the viewport window *view*'s pixels (the arrow's tip
        rests next to the part, not over it)."""
        import maya.api.OpenMaya as om
        import maya.api.OpenMayaUI as omui
        import maya.cmds as cmds

        try:
            from shiboken6 import wrapInstance
        except ImportError:  # pragma: no cover - older hosts
            from shiboken2 import wrapInstance

        world = cmds.xform(node, query=True, worldSpace=True, rotatePivot=True)
        try:
            m3d = omui.M3dView.getM3dViewFromModelPanel(view.property("demo_panel"))
            x, y, _clipped = m3d.worldToView(om.MPoint(*world))
            port = wrapInstance(int(m3d.widget()), QtWidgets.QWidget)
            spot = view.mapFromGlobal(port.mapToGlobal(QtCore.QPoint(int(x), int(port.height() - y))))
            return (spot.x() + beside[0], spot.y() + beside[1])
        except Exception:  # noqa: BLE001 - the pointer then rests at the view's centre
            return (view.width() // 2, view.height() // 2)

    @staticmethod
    def digest():
        """The scene's state an export must hand back: nodes, keys, materials, time, selection."""
        import maya.cmds as cmds

        curves = sorted(cmds.ls(type="animCurve") or [])
        keys = {curve: [cmds.keyframe(curve, query=True, timeChange=True) or [],
                        [round(v, 5) for v in cmds.keyframe(curve, query=True, valueChange=True) or []]]
                for curve in curves}
        shading = {shape: sorted(cmds.listConnections(shape, type="shadingEngine") or [])
                   for shape in sorted(cmds.ls(type="mesh", long=True, noIntermediate=True) or [])}
        dag = sorted(cmds.ls(dag=True, long=True) or [])

        def sha(value):
            return hashlib.sha1(json.dumps(value, sort_keys=True).encode("utf-8")).hexdigest()[:12]

        return {"dag": len(dag), "dag_sha": sha(dag), "nodes": len(cmds.ls() or []), "curves": len(curves),
                "keys": sum(len(times) for times, _values in keys.values()), "keys_sha": sha(keys),
                "shading_sha": sha(shading), "time": cmds.currentTime(query=True),
                "range": [cmds.playbackOptions(query=True, minTime=True),
                          cmds.playbackOptions(query=True, maxTime=True)],
                "selection": cmds.ls(selection=True) or [], "unit": cmds.currentUnit(query=True, linear=True),
                "workspace": cmds.workspace(query=True, rootDirectory=True)}

    @staticmethod
    def dag():
        import maya.cmds as cmds

        return set(cmds.ls(dag=True, long=True) or [])

    @staticmethod
    def audio():
        """The narration's tracks as the export resolves them: the stored map, its base, the files found."""
        import mayatk as mtk

        stored = mtk.AudioUtils._load_stored_file_map()
        resolved = mtk.AudioUtils.load_file_map()
        return {"base": mtk.AudioUtils._file_map_base(), "stored": stored, "resolved": resolved,
                "found": mtk.AudioUtils.track_files(sorted(stored))}

    @staticmethod
    def read_back(path):
        """The written FBX's takes (with their windows in frames) and its ``data_export`` records."""
        import pythontk as ptk

        fbx = ptk.FbxFile.load(path)
        found = {"takes": fbx.take_names()}
        try:
            found["windows"] = {take: [round(a * 30.0, 2), round(b * 30.0, 2)]
                                for take, (a, b) in fbx.take_windows().items()}
        except Exception as error:  # noqa: BLE001 - reported, the takes still read
            found["windows_error"] = str(error)
        found["records"] = sorted({name for owner, name, _value in fbx.user_property_items()
                                   if owner and owner.split("|")[-1].split(":")[-1] == "data_export"})
        return found


def s_prepare(run):
    import maya.cmds as cmds
    from uitk.testing import TestSandbox

    # What the frames show stays free of this machine's user: the sandbox's stores and the run log
    # live under the work folder, and the {user} token (in the file name's tooltip) reads a neutral
    # login. Both are environment the libraries read (``TempArtifacts.ROOT_ENV_VAR``, ``getpass``).
    os.environ["PYTHONTK_TEMP_ROOT"] = os.path.join(run.work, "tmp")
    os.environ["LOGNAME"] = "artist"
    TestSandbox.activate()
    # The per-user cache (where the run's log is kept, which the panel links) a plain folder of the run's: in the
    # sandbox's root, the link read "tmp\ptk_test_sandbox_<id>\user_cache\logs\..." (scripts-6a's review).
    os.environ["PYTHONTK_CACHE_ROOT"] = os.path.join(run.work, "cache")
    made = MayaHost.build_example(run.work, look="flat")
    made["ui"].hide()
    # The scene stays unsaved (named, as build_example leaves it): a first save re-spells the
    # narration's file map relative to a folder the export then reads it against one level too
    # high, and the FBX ships without its sounds (a finding, recorded around).
    run.log("built", takes=made["takes"], keyed=made["keyed"], shots=made["shots"], scene=made["scene"])
    export_dir = os.path.normpath(os.path.join(run.work, "export"))
    os.makedirs(export_dir, exist_ok=True)

    Scene.aim_persp()
    # B01 starting: the door open, the screws still in.
    cmds.currentTime(next(start for name, start, _end in made["shots"] if name == "B01"))
    view = MayaHost.viewport(VIEW, camera="persp")
    ui = MayaHost.panel("scene_exporter", PANEL)
    panel = Panel(ui)
    if not ui.output_grp.isChecked():
        ui.output_grp.setChecked(True)
    ui.setGeometry(*PANEL)
    header = getattr(ui, "header", None)
    if header is not None and not header.isVisible() and hasattr(header, "_apply_auto_hide_with_os_frame"):
        header._apply_auto_hide_with_os_frame()
    ui.txt000.setText(export_dir)
    ui.txt001.setText("")
    ui.txt003.clear()
    run.state.update(view=view, ui=ui, panel=panel, export_dir=export_dir, shots=made["shots"],
                     beats=ExportBeats(run, panel.exporter), dialog=CheckDialog(run))
    run.stage = DemoStage(os.path.join(run.work, "frames"), ORIGIN + (1280, 720), gpu_windows=[view], windows=[ui])
    run.stage.before_frame = MayaHost.refresh
    cmds.select(clear=True)
    run.stage.settle(0.5)
    run.log("panel", geometry=[ui.x(), ui.y(), ui.width(), ui.height()],
            header=bool(header is not None and header.isVisible()),
            widgets={name: [w.mapToGlobal(QtCore.QPoint(0, 0)).x(), w.mapToGlobal(QtCore.QPoint(0, 0)).y(),
                            w.width(), w.height()]
                     for name, w in (("txt000", ui.txt000), ("txt001", ui.txt001), ("cmb007", ui.cmb007),
                                     ("cmb008", ui.cmb008), ("cmb001", ui.cmb001), ("cmb002", ui.cmb002),
                                     ("b000", ui.b000), ("txt003", ui.txt003))},
            formats=[ui.cmb004.itemText(i) for i in range(ui.cmb004.count())],
            fbx_preset=ui.cmb000.currentText(), save=bool(panel.save_button()))
    run.log("rows", rows=panel.rows())
    run.log("digest", when="prepared", digest=Scene.digest())
    try:
        run.log("audio", when="prepared", **Scene.audio())
    except Exception as error:  # noqa: BLE001 - a probe of the delivery's sounds, said in the log
        run.log("audio", when="prepared", error=str(error))


def _popup_close(combo):
    """Esc to an open combo's list, as a person closes it; its own ``hidePopup`` if that left it up."""
    view = combo.view()
    QtTest.QTest.keyClick(view, Qt.Key_Escape)
    QtWidgets.QApplication.processEvents()
    if view.isVisible():
        combo.hidePopup()
        return False
    return True


def s_setup(run):
    import maya.cmds as cmds

    stage, ui, panel = run.stage, run.state["ui"], run.state["panel"]
    cmds.select(clear=True)
    closed = {}
    stage.begin("setup", "Set up the export")
    stage.say("Where the file goes, and what it is called")
    stage.cursor_visible = False
    stage.wait(0.4)
    stage.cursor_visible = True

    stage.say("Name it: {scene} is the scene's own name, {n} the next free version")
    stage.click(ui.txt001, (60, 9), seconds=0.4, hold=0.1)
    ui.txt001.setFocus()
    stage.type_text(ui.txt001, NAME, per_key=0.025)
    stage.glide(ui.txt001, (44, 9), 0.2)
    panel.tooltip(ui.txt001, run, (44, 9))
    stage.say("Its tooltip lists the tokens and the file the next export writes")
    stage.wait(1.7)
    QtWidgets.QToolTip.hideText()

    stage.say("Settings: Format writes FBX, GLB, FBX + GLB or USD")
    stage.click(ui.cmb008, seconds=0.35, hold=0.1)
    if ui.cmb004.isVisible():
        stage.click(ui.cmb004, seconds=0.3, hold=0.8)
        active = QtWidgets.QApplication.activePopupWidget()
        closed["format_open"] = [ui.cmb004.view().isVisible(), active.metaObject().className() if active else None]
        closed["format"] = _popup_close(ui.cmb004)
    closed["settings"] = _popup_close(ui.cmb008)

    stage.say("Tasks fix the scene first, grouped by what they work on")
    stage.click(ui.cmb001, seconds=0.3, hold=0.9)
    closed["tasks"] = _popup_close(ui.cmb001)
    stage.say("Validation Checks gate the write; a failure asks before anything ships")
    stage.click(ui.cmb002, seconds=0.3, hold=0.9)
    closed["checks"] = _popup_close(ui.cmb002)

    stage.say("Save all of it as a preset: Save, type a name, Enter")
    save = panel.save_button()
    if save is not None:
        stage.click(save, seconds=0.3, hold=0.1)
        editor = ui.cmb007.lineEdit()
        if editor is not None:
            stage.type_text(editor, PRESET, per_key=0.02)
            stage.key(editor, Qt.Key_Return, hold=0)
            closed["save_log"] = ui.txt003.toPlainText()[-400:]
            stage.wait(0.3)
    stage.say("The preset is listed, to pick for the next export")
    stage.click(ui.cmb007, seconds=0.3, hold=0.3)
    row = ui.cmb007.findText(PRESET, Qt.MatchStartsWith)
    picked = False
    if row >= 0 and ui.cmb007.view().isVisible():
        view = ui.cmb007.view()
        spot = view.visualRect(ui.cmb007.model().index(row, 0)).center()
        stage.click(view.viewport(), spot, seconds=0.25, hold=0.4)
        picked = not view.isVisible()
    if ui.cmb007.view().isVisible():
        closed["preset"] = _popup_close(ui.cmb007)
    stage.wait(0.2)
    presets = ui.presets
    run.log("setup", name=ui.txt001.text(), preset=ui.cmb007.currentText(), picked=picked, closed=closed,
            saved=sorted(str(p) for p in os.listdir(str(presets.preset_dir))) if os.path.isdir(str(presets.preset_dir)) else [],
            preset_dir=str(presets.preset_dir))


def _scroll_to(stage, browser, text, steps=30):
    """Wheel the log until the line holding *text* is in view; True when it is."""
    cursor = browser.document().find(text, 0, QtGui.QTextDocument.FindCaseSensitively)
    if cursor.isNull():
        return False
    for _ in range(steps):
        rect = browser.cursorRect(cursor)
        if 0 <= rect.top() and rect.bottom() <= browser.viewport().height():
            return True
        stage.wheel(browser.viewport(), (browser.viewport().width() // 2, 60), 1 if rect.top() < 0 else -1)
    return False


def s_checks(run):
    import maya.cmds as cmds

    stage, ui, view = run.stage, run.state["ui"], run.state["view"]
    beats, dialog = run.state["beats"], run.state["dialog"]
    cmds.select(clear=True)
    # The screw's own shape: a transform's assignment reaches its children too, and its Phillips cross stays black.
    shape = cmds.listRelatives(SCREW, shapes=True, fullPath=True)[0]
    cmds.sets(shape, edit=True, forceElement="initialShadingGroup")
    stage.begin("checks", "A check stops the export")
    stage.say("One screw is left on Maya's default material")
    stage.glide(view, Scene.point(view, SCREW), 0.8)
    stage.wait(1.0)

    stage.say("Export: the tasks run, then the checks")
    dialog.arm("Cancel", "A check failed: Override All, Override this one, or Cancel",
               "Cancel: the export stops before anything is written")
    beats.arm(hold=2)
    stage.before_frame, stage.frozen = None, True  # the run suspends the viewport's refresh
    try:
        stage.click(ui.b000, seconds=0.7, hold=0)
    finally:
        beats.disarm()
        dialog.disarm()
        stage.before_frame, stage.frozen = MayaHost.refresh, False
    run.log("checked", answered=dialog.answered, footer=ui.footer.text() if hasattr(ui.footer, "text") else "",
            log=ui.txt003.toPlainText()[-3000:], written=os.listdir(run.state["export_dir"]))
    stage.say("Nothing was written; the log names the shape on the default")
    stage.wait(0.6)
    found = _scroll_to(stage, ui.txt003, "Default material")
    stage.wait(1.6)

    stage.say("Give the screw its brass material back")
    # Asked again: the export's name repair, a change it keeps and reports, renamed it in Maya's own pattern
    # (SCREW_2Shape to SCREW_Shape2).
    shape = cmds.listRelatives(SCREW, shapes=True, fullPath=True)[0]
    cmds.sets(shape, edit=True, forceElement="BRASS_SG")
    stage.glide(view, Scene.point(view, SCREW), 0.5)
    stage.wait(1.2)
    run.log("fixed", scrolled=found, shading=cmds.listConnections(shape, type="shadingEngine"))


def _export_caption(message):
    lowered = message.lower()
    if lowered.startswith("writing"):
        return "Every check passed: the FBX is written"
    return None


def s_export(run):
    import maya.cmds as cmds

    stage, ui, view = run.stage, run.state["ui"], run.state["view"]
    beats, dialog = run.state["beats"], run.state["dialog"]
    cmds.select(clear=True)
    before, dag = Scene.digest(), Scene.dag()
    stage.begin("export", "The export that ships")
    stage.say("Export again: the tasks run in order, then every check")
    # Every check passes on the example: a failure here is a finding, stopped (Cancel), never overridden.
    dialog.arm("Cancel", "A check failed that the example should pass", "Stopped: see the log")
    beats.arm(hold=2, caption=_export_caption)
    stage.before_frame, stage.frozen = None, True
    try:
        stage.click(ui.b000, seconds=0.6, hold=0)
    finally:
        beats.disarm()
        dialog.disarm()
        stage.before_frame, stage.frozen = MayaHost.refresh, False
    after, dag_after = Scene.digest(), Scene.dag()
    changed = sorted(key for key in before if before[key] != after[key])
    written = sorted(os.listdir(run.state["export_dir"]))
    run.log("exported", written=written, changed=changed, answered=dialog.answered,
            added=sorted(dag_after - dag), removed=sorted(dag - dag_after), before=before, after=after,
            log=ui.txt003.toPlainText()[-4000:])
    try:
        run.log("audio", when="exported", **Scene.audio())
    except Exception as error:  # noqa: BLE001
        run.log("audio", when="exported", error=str(error))
    if dialog.answered:
        raise RuntimeError("a check failed on the example: see the check_dialog entry")
    stage.say("EXPORT SUCCESSFUL: the path, the time, the tasks run, every check passed")
    stage.wait(2.0)

    fbx = [name for name in written if name.lower().endswith(".fbx")]
    if fbx:
        path = os.path.join(run.state["export_dir"], fbx[0])
        try:
            found = Scene.read_back(path)
        except Exception as error:  # noqa: BLE001 - logged; the caption then says nothing it did not read
            found = {"error": str(error)}
        run.log("read_back", path=path, size=os.path.getsize(path), **found)
        takes = found.get("takes") or []
        shots = [name for name, _start, _end in run.state.get("shots") or []]
        if takes:
            lead = "one take per shot" if sorted(takes) == sorted(shots) else "the shots' takes"
            stage.say("Read back, the FBX holds %s: %s" % (lead, ", ".join(takes)))
            stage.wait(1.8)
    # What the run left: the same keys, materials, frame, range and selection, and one node more
    # when the scene had no records carrier yet (the export publishes its records there).
    carrier = all(node.split("|")[-1].startswith("data_export") for node in dag_after - dag)
    if not (dag - dag_after) and carrier and not set(changed) - {"dag", "dag_sha", "nodes"}:
        stage.say("The scene's keys, materials and frame are as they were" if not changed else
                  "Keys, materials and frame as they were; data_export now holds its records")
        stage.glide(view, Scene.point(view, SCREW), 0.5)
        stage.wait(1.2)


def start(work):
    run = Scenario(work, [s_prepare, s_setup, s_checks, s_export])
    start.keep = run
    run.start()
