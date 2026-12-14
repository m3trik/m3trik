# coding=utf-8
"""The Scene Exporter's demo: the example's shots held to the export's checks, then written as FBX and GLB.

The panel alone is the stage: nothing an export does shows in a viewport (it suspends the viewport's refresh, and
hands the scene back as it was), so a view of the scene would hold still for the whole demo (USER 11-30: "When
nothing is happening in the scene, show only the tool panel").

Segments follow ``tentacle/docs/tools/scene_exporter.md``: the panel set up for a target (a versioned file name, a format
Maya does not write itself, the target's texture layout, the checks, all saved as a preset); an export a check
stops, its dialog and its log naming the shape, the fix, and the export that passes; then that run's log, read for
what it changed for the file alone and put back. Each segment starts from what the one before it left (the panel as
set up, the run to read), so a part of the demo is recorded from its start: ``--steps panel,checks``.

The export button blocks the event loop for the whole run, so its frames are taken where the run hands control back:
each tick of the ``progress_callback`` the panel's ``b000`` passes, and the check-failure dialog's own modal loop.
"""
import hashlib
import json
import os

from qtpy import QtCore, QtGui, QtTest, QtWidgets

from demos.maya_host import MayaHost
from demos.stage import Scenario, Stage

HOST = "maya"
Qt = QtCore.Qt

#: The panel, and the stage: its lists, its dialog and its log all open inside it. While it is set up its log is
#: empty, so the panel stands shorter (its lists still open inside it).
PANEL = (40, 40, 720, 720)
SETUP = (40, 40, 720, 540)
NAME = "{scene}_v{n:02d}"  # the Output Filename typed in the demo
PRESET = "Unity Delivery"
FORMAT = "FBX + GLB"
TEMPLATE = "Unity URP Lit"
SCREW = "SCREW_2"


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

    def row(self, label):
        """The widget of the Tasks or Checks row *label*; an error naming the rows where there is none."""
        rows = self.rows()
        found = next((r for r in rows if r["label"] == label and not r.get("missing")), None)
        if found is None:
            raise KeyError("the panel has no row %r: %s" % (label, ", ".join(sorted(r["label"] for r in rows))))
        return getattr(self.ui, found["key"])

    def save_button(self):
        """The preset combo's Save action (``wire_combo``'s toolbar), found by its tooltip."""
        for button in self.ui.findChildren(QtWidgets.QAbstractButton):
            if "Save the current settings" in (button.toolTip() or "") and button.isVisible():
                return button
        return None

    def log(self):
        return self.ui.txt003.toPlainText()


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
        self.answers = []  # each dialog's answer, in the order they opened
        self.answer, self.captions, self.read = "Cancel", ("", ""), 2.3
        self.then = []

    def arm(self, answer, shown, answering, read=2.3, then=()):
        """Answer the next dialog *answer*, captioned *shown* while it is read (*read* seconds), *answering* as it
        is; *then*: ``(answer, shown, answering, read)`` for each dialog that follows it, in order (a check failing
        after one overridden raises its own)."""
        self.run._watcher.stop()
        self.answered = None
        self.answers = []
        self.answer, self.captions, self.read = answer, (shown, answering), read
        self.then = list(then)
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
        # Over the panel it was raised from, as it stands on a desktop the panel fills: the stage is the panel alone.
        middle = stage.rect.center()
        box.move(middle.x() - box.width() // 2, middle.y() - box.height() // 2 + 40)
        stage.keep_inside(box)
        run.log("check_dialog", text=QtGui.QTextDocumentFragment.fromHtml(box.text()).toPlainText()[:2000],
                buttons=[b.text() for b in box.buttons()],
                geometry=[box.x(), box.y(), box.width(), box.height()])
        stage.add(box)
        stage.say(self.captions[0])
        stage.wait(self.read)
        button = [b for b in box.buttons() if b.text().replace("&", "") == self.answer]
        if button:
            stage.glide(button[0], None, 0.5)
            stage.say(self.captions[1])
            stage.wait(0.9 if self.captions[1] != self.captions[0] else 0.2)  # a new line is read; the same, not again
            stage.press(button[0])
            stage.wait(0.1)
            stage.release()
            self.answered = self.answer
        else:  # not expected: the dialog's buttons are logged above
            box.reject()
            self.answered = "rejected"
        stage.windows.remove(box)
        self.answers.append(self.answered)
        if self.then:
            self.answer, shown, answering, self.read = self.then.pop(0)
            self.captions = (shown, answering)
            self.timer.start(100)


class Scene:
    """What the demo reads of the Maya scene: a digest to compare, the written file's takes."""

    @staticmethod
    def digest():
        """The scene's state an export must hand back: nodes, keys, layers, constraints, materials and their texture
        files, time, selection."""
        import maya.cmds as cmds

        curves = sorted(cmds.ls(type="animCurve") or [])
        keys = {curve: [cmds.keyframe(curve, query=True, timeChange=True) or [],
                        [round(v, 5) for v in cmds.keyframe(curve, query=True, valueChange=True) or []]]
                for curve in curves}
        shading = {shape: sorted(cmds.listConnections(shape, type="shadingEngine") or [])
                   for shape in sorted(cmds.ls(type="mesh", long=True, noIntermediate=True) or [])}
        # Each texture by the file it resolves to: an export's Convert To Relative Paths re-spells a path under the
        # project (a repair it keeps and says), the file the same.
        files = {node: Scene.resolved(cmds.getAttr(node + ".fileTextureName"))
                 for node in sorted(cmds.ls(type="file") or [])}
        dag = sorted(cmds.ls(dag=True, long=True) or [])

        def sha(value):
            return hashlib.sha1(json.dumps(value, sort_keys=True).encode("utf-8")).hexdigest()[:12]

        return {"dag": len(dag), "dag_sha": sha(dag), "nodes": len(cmds.ls() or []), "curves": len(curves),
                "keys": sum(len(times) for times, _values in keys.values()), "keys_sha": sha(keys),
                "shading_sha": sha(shading), "files": len(files), "files_sha": sha(files),
                "layers": sorted(cmds.ls(type="animLayer") or []),
                "constraints": sorted(cmds.ls(type="parentConstraint") or []),
                "time": cmds.currentTime(query=True),
                "range": [cmds.playbackOptions(query=True, minTime=True),
                          cmds.playbackOptions(query=True, maxTime=True)],
                "selection": cmds.ls(selection=True) or [], "unit": cmds.currentUnit(query=True, linear=True),
                "workspace": cmds.workspace(query=True, rootDirectory=True)}

    @staticmethod
    def resolved(path):
        """*path* as the file it names on disk: a project-relative one read against the open workspace."""
        import maya.cmds as cmds

        full = path if os.path.isabs(path) else cmds.workspace(expandName=path)
        return os.path.normcase(os.path.normpath(full))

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


def s_setup(run):
    import maya.cmds as cmds
    from uitk.testing import TestSandbox

    from demos import example

    # What the frames show stays free of this machine's user: the sandbox's stores and the run log
    # live under the work folder, and the {user} token reads a neutral login. Both are environment
    # the libraries read (``TempArtifacts.ROOT_ENV_VAR``, ``getpass``).
    os.environ["PYTHONTK_TEMP_ROOT"] = os.path.join(run.work, "tmp")
    os.environ["LOGNAME"] = "artist"
    TestSandbox.activate()
    # The per-user cache (where the run's log is kept, which the panel links) a plain folder of the run's: in the
    # sandbox's root, the link read "tmp\ptk_test_sandbox_<id>\user_cache\logs\..." (scripts-6a's review).
    os.environ["PYTHONTK_CACHE_ROOT"] = os.path.join(run.work, "cache")
    made = MayaHost.build_example(run.work, look="flat")
    made["ui"].hide()
    # What an export converts for the file alone: the tools in their own four maps (the target's layout packs them),
    # and the gasket following the new filter by a constraint (the write bakes it).
    example.texture_tools()
    example.constrain_gasket()
    # The scene stays unsaved (named, as build_example leaves it): a first save re-spells the
    # narration's file map relative to a folder the export then reads it against one level too
    # high, and the FBX ships without its sounds (a finding, recorded around).
    run.log("built", takes=made["takes"], keyed=made["keyed"], shots=made["shots"], scene=made["scene"])
    export_dir = os.path.normpath(os.path.join(run.work, "export"))
    os.makedirs(export_dir, exist_ok=True)

    cmds.currentTime(next(start for name, start, _end in made["shots"] if name == "B01"))
    ui = MayaHost.panel("scene_exporter", SETUP)
    panel = Panel(ui)
    if not ui.output_grp.isChecked():
        ui.output_grp.setChecked(True)
    ui.setGeometry(*SETUP)
    header = getattr(ui, "header", None)
    if header is not None and not header.isVisible() and hasattr(header, "_apply_auto_hide_with_os_frame"):
        header._apply_auto_hide_with_os_frame()
    ui.txt000.setText(export_dir)
    ui.txt001.setText("")
    ui.txt003.clear()
    run.state.update(ui=ui, panel=panel, export_dir=export_dir, shots=made["shots"],
                     beats=ExportBeats(run, panel.exporter), dialog=CheckDialog(run))
    run.stage = Stage(os.path.join(run.work, "frames"), SETUP, windows=[ui])
    cmds.select(clear=True)
    run.stage.settle(0.5)
    run.log("panel", geometry=[ui.x(), ui.y(), ui.width(), ui.height()],
            header=bool(header is not None and header.isVisible()),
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


def s_panel(run):
    import maya.cmds as cmds

    stage, ui, panel = run.stage, run.state["ui"], run.state["panel"]
    cmds.select(clear=True)
    said = {}
    stage.begin("setup", "Set up the export")
    stage.say("One panel takes a scene to its target: what to write, how, and what it must pass")
    stage.cursor_visible = False
    stage.wait(0.9)
    stage.cursor_visible = True

    stage.say("The file's name: {n} is its next free version")
    stage.click(ui.txt001, (60, 9), seconds=0.4, hold=0.1)
    ui.txt001.setFocus()
    stage.type_text(ui.txt001, NAME, per_key=0.025)
    stage.wait(0.6)

    stage.say("Format: FBX, GLB (which Maya does not write itself), both, or USD")
    stage.click(ui.cmb008, seconds=0.4, hold=0.3)
    said["format"] = stage.pick(ui.cmb004, FORMAT) if ui.cmb004.isVisible() else "hidden"
    stage.wait(0.5)
    said["settings_closed"] = _popup_close(ui.cmb008)

    stage.say("Tasks prepare the file. Texture Template packs the maps as the target reads them")
    stage.click(ui.cmb001, seconds=0.4, hold=0.5)
    said["template"] = stage.pick(ui.cmb005, TEMPLATE) if ui.cmb005.isVisible() else "hidden"
    stage.wait(0.4)
    stage.say("Packed maps and baked keys are export copies: the scene is untouched")
    for label in ("Texture Output", "Animation Output"):
        row = panel.row(label)
        if row.isVisible():
            stage.glide(row, None, 0.4)
            stage.wait(0.8)
        said[label] = [row.isVisible(), row.currentText() if hasattr(row, "currentText") else None]
    said["tasks_closed"] = _popup_close(ui.cmb001)

    stage.say("Validation Checks: what the scene must pass before a file is written")
    stage.click(ui.cmb002, seconds=0.4, hold=1.6)
    said["checks_closed"] = _popup_close(ui.cmb002)

    stage.say("Save it all as a preset: one per target, picked for the next export")
    save = panel.save_button()
    if save is not None:
        stage.click(save, seconds=0.4, hold=0.1)
        editor = ui.cmb007.lineEdit()
        if editor is not None:
            stage.type_text(editor, PRESET, per_key=0.02)
            stage.key(editor, Qt.Key_Return, hold=0)
            stage.wait(0.4)
    stage.click(ui.cmb007, seconds=0.3, hold=0.6)
    if ui.cmb007.view().isVisible():
        said["preset_closed"] = _popup_close(ui.cmb007)
    stage.wait(0.6)
    presets = ui.presets
    run.log("setup", name=ui.txt001.text(), preset=ui.cmb007.currentText(), format=ui.cmb004.currentText(),
            template=ui.cmb005.currentText(), said=said,
            saved=sorted(str(p) for p in os.listdir(str(presets.preset_dir))) if os.path.isdir(str(presets.preset_dir)) else [])
    if ui.cmb004.currentText() != FORMAT or ui.cmb005.currentText() != TEMPLATE:
        raise RuntimeError("the panel is not set as the demo says: Format %r, Texture Template %r"
                           % (ui.cmb004.currentText(), ui.cmb005.currentText()))


def _find(browser, text):
    cursor = browser.document().find(text, 0, QtGui.QTextDocument.FindCaseSensitively)
    return None if cursor.isNull() else cursor


def _point_at(stage, browser, text, seconds=0.5, steps=60, select=False, through=None):
    """Wheel the log until the line holding *text* is in view, then rest the pointer on it; True when it was found.
    *select*: the line is selected by a drag along it, as a person marks one to read (through the line holding
    *through* where given): in a log of a hundred lines a pointer alone marks none."""
    cursor = _find(browser, text)
    if cursor is None:
        return False
    last = (_find(browser, through) if through else None) or cursor
    port = browser.viewport()
    margin = 28
    for _ in range(steps):
        top, bottom = browser.cursorRect(cursor), browser.cursorRect(last)
        if margin <= top.top() and bottom.bottom() <= port.height() - margin:
            break
        stage.wheel(port, (port.width() // 2, port.height() // 2), 1 if top.top() < margin else -1)
    if not select:
        rect = browser.cursorRect(cursor)
        stage.glide(port, (min(max(rect.left() - 30, 40), port.width() - 20), rect.center().y()), seconds)
        return True
    start, end = QtGui.QTextCursor(cursor.block()), QtGui.QTextCursor(last.block())
    end.movePosition(QtGui.QTextCursor.EndOfBlock)
    a, b = browser.cursorRect(start), browser.cursorRect(end)
    stage.drag(port, (max(a.left(), 2), a.center().y()), (min(b.right(), port.width() - 6), b.center().y()),
               seconds=0.5, approach=seconds, linger=0.1)
    return True


def _export(run, hold, caption=None, finding="A check failed that the example should pass"):
    """Click Export and take its frames; what it wrote and what its dialog (if any) was answered."""
    stage, ui = run.stage, run.state["ui"]
    beats, dialog = run.state["beats"], run.state["dialog"]
    beats.arm(hold=hold, caption=caption)
    try:
        stage.click(ui.b000, seconds=0.6, hold=0)
    finally:
        beats.disarm()
        dialog.disarm()
    return sorted(os.listdir(run.state["export_dir"])), dialog.answered


def s_checks(run):
    import maya.cmds as cmds

    stage, ui, panel, dialog = run.stage, run.state["ui"], run.state["panel"], run.state["dialog"]
    cmds.select(clear=True)
    # The screw's own shape: a transform's assignment reaches its children too, and its Phillips cross stays black.
    shape = cmds.listRelatives(SCREW, shapes=True, fullPath=True)[0]
    cmds.sets(shape, edit=True, forceElement="initialShadingGroup")
    stage.begin("checks", "A check stops the export")
    ui.setGeometry(*PANEL)  # its log shows from here
    stage.reframe(PANEL)
    stage.say("Validation Checks: what a scene must pass before a file is written")
    stage.settle(0.3)
    stage.cursor_visible = False
    stage.wait(0.5)
    stage.cursor_visible = True
    stage.click(ui.cmb002, seconds=0.5, hold=1.7)
    _popup_close(ui.cmb002)
    stage.say("Export runs its tasks, then holds the scene to each check")
    dialog.arm("Cancel", "A check failed. It names the shape, and what is still to run",
               "Cancel: the export stops before anything is written")
    written, answered = _export(run, hold=2)
    run.log("checked", answered=answered, footer=ui.footer.text() if hasattr(ui.footer, "text") else "",
            log=panel.log()[-3000:], written=written)
    if answered != "Cancel" or written:
        raise RuntimeError("the planted screw did not stop the export: answered %r, wrote %r" % (answered, written))
    stage.say("The log names it too: one screw is on Maya's default material")
    found = _point_at(stage, ui.txt003, "Default material", select=True)
    stage.wait(1.9)

    stage.say("The screw given its material, Export again")
    # Asked again: the export's name repair, a change it keeps and reports, renamed it in Maya's own pattern
    # (SCREW_2Shape to SCREW_Shape2).
    shape = cmds.listRelatives(SCREW, shapes=True, fullPath=True)[0]
    cmds.sets(shape, edit=True, forceElement="BRASS_SG")
    stage.wait(0.8)
    run.log("fixed", pointed=found, shading=cmds.listConnections(shape, type="shadingEngine"))

    before, dag = Scene.digest(), Scene.dag()
    # Every check passes on the example now: a failure here is a finding, stopped (Cancel), never overridden.
    dialog.arm("Cancel", "A check failed that the example should pass", "Stopped: see the log")
    written, answered = _export(run, hold=1)
    after, dag_after = Scene.digest(), Scene.dag()
    changed = sorted(key for key in before if before[key] != after[key])
    run.state.update(written=written, changed=changed, added=sorted(dag_after - dag), removed=sorted(dag - dag_after))
    run.log("exported", written=written, changed=changed, answered=answered, added=sorted(dag_after - dag),
            removed=sorted(dag - dag_after), before=before, after=after, log=panel.log())
    try:
        run.log("audio", when="exported", **Scene.audio())
    except Exception as error:  # noqa: BLE001
        run.log("audio", when="exported", error=str(error))
    if answered:
        raise RuntimeError("a check failed on the example: see the check_dialog entry")
    kinds = sorted({os.path.splitext(name)[1].lstrip(".").upper() for name in written})
    if kinds != ["FBX", "GLB"]:
        raise RuntimeError("the export wrote %s, not an FBX and a GLB" % (written,))
    stage.say("Every check passed: the FBX is written, and the GLB made from it")
    _point_at(stage, ui.txt003, "EXPORT SUCCESSFUL", through="GLB created")
    stage.wait(2.4)


def s_export(run):
    """The passing run's log, read for what the export did for the file alone, and that it put it back."""
    stage, ui, state = run.stage, run.state["ui"], run.state
    log = ui.txt003
    stage.begin("export", "For the file only")
    stage.say("The same run's log: what it changed for the file, and put back")
    stage.cursor_visible = False
    stage.wait(1.0)
    stage.cursor_visible = True
    fbx = [name for name in state.get("written") or [] if name.lower().endswith(".fbx")]
    if not fbx:  # recorded alone (--steps export): there is no run to read
        raise RuntimeError("the export segment reads the log of the run the checks segment made: record panel and "
                           "checks with it (--steps panel,checks,export)")
    path = os.path.join(state["export_dir"], fbx[0])
    try:
        found = Scene.read_back(path)
    except Exception as error:  # noqa: BLE001 - logged; the caption then says nothing it did not read
        found = {"error": str(error)}
    run.log("read_back", path=path, size=os.path.getsize(path), **found)
    takes = found.get("takes") or []
    # Read from the written FBX: the tools' metallic and roughness maps ship as the one map the template packs, and
    # no packed copy lands beside the scene's own four.
    packed = "TOOLS_Metallic_Smoothness.png"
    with open(path, "rb") as handle:
        embedded = packed.encode("ascii") in handle.read()
    sources = sorted(os.listdir(os.path.join(run.work, "sourceimages")))
    run.log("packed", name=packed, in_fbx=embedded, beside_sources=packed in sources)
    if not embedded or packed in sources:
        raise RuntimeError("the %s template's packed map: in the FBX %s, written beside the scene's sources %s"
                           % (TEMPLATE, embedded, packed in sources))
    tour = [
        ("Converting textures", "Metallic and roughness packed into one map for Unity, in staged copies", True),
        ("Smart bake completed", "The gasket's constraint baked to keys, on a layer of its own", True),
        ("Animation takes", "Each shot ships as named takes: %d here, read back from the FBX" % len(takes), True),
        ("EXPORT SUCCESSFUL", "Written: the FBX, and the GLB converted from it", False),
    ]
    shown = {}
    for text, caption, select in tour:
        if _find(log, text) is None:
            shown[text] = False
            continue
        stage.say(caption)
        # The banner with what follows it in view: the GLB's own lines stand under it.
        shown[text] = _point_at(stage, log, text, seconds=0.6, select=select, through=None if select else "GLB created")
        stage.wait(1.8)
    run.log("tour", shown=shown, takes=takes)
    missing = [text for text, was in shown.items() if not was]
    if missing:
        raise RuntimeError("the export's log does not say: %s" % ", ".join(missing))
    # What the run left: the same keys, layers, constraint, materials and texture files, frame, range and selection,
    # and one node more when the scene had no records carrier yet (the export publishes its records there).
    carrier = all(node.split("|")[-1].startswith("data_export") for node in state.get("added") or [])
    extra = set(state.get("changed") or []) - {"dag", "dag_sha", "nodes"}
    if state.get("removed") or not carrier or extra:
        raise RuntimeError("the export did not hand the scene back: changed %s, removed %s, added %s"
                           % (sorted(extra), state.get("removed"), state.get("added")))
    stage.say("Then it put the scene back: the constraint live, the maps its own, no key moved")
    if not _point_at(stage, log, "Restored pre-bake", seconds=0.6, select=True, through="Restored 26"):
        raise RuntimeError("the export's log does not say what it restored")
    stage.wait(2.6)


def start(work):
    run = Scenario(work, [s_setup, s_panel, s_checks, s_export])
    start.keep = run
    run.start()
