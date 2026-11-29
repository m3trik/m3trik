# coding=utf-8
"""The Shot Manifest's demo: the example's sheet becoming shots, and the panel keeping the two in line.

Segments follow ``mayatk/docs/shot_manifest.md``: the sheet loaded, Assess and Build, behaviors, the
scene and the sheet moving on, Local Edits, Export. The stage: a viewport and the Shot Sequencer's
timeline along the top (so what Build makes is seen landing), the panel under them; for the first
segment the sheet itself stands where they do.
"""
import os
import shutil
import subprocess

from qtpy import QtCore, QtGui, QtWidgets

from demos.maya_host import MayaHost
from demos.stage import Scenario, Stage

HOST = "maya"
Qt = QtCore.Qt

ORIGIN = (40, 40)
TOP = 281  # the strip along the top (the Shot Sequencer's least height): the viewport and the timeline
VIEW = (ORIGIN[0], ORIGIN[1], 640, TOP)  # half the stage's width: the scene the shots are built in reads
SEQUENCER = (ORIGIN[0] + 640, ORIGIN[1], 640, TOP)
SHEET = (ORIGIN[0], ORIGIN[1], 1280, TOP)
PANEL = (ORIGIN[0], ORIGIN[1] + TOP, 1280, 720 - TOP)
EXPORT = (ORIGIN[0] + 170, ORIGIN[1] + 288, 940, 426)  # over the panel, clear of the top strip

#: The step the sheet's owner adds after A01: a look at the old filter, in a take of its own.
ADDED = (
    "A02,Inspect the filter,Check the old filter for damage before you take it out.,,,,,,,,,,,\n"
    ",,,,,highlight,FILTER,,A02,,,,,\n"
    ",,,,,play,,,A02,FILTER,,,,The filter is checked in place\n"
)


class Sheet:
    """The sheet's files: the one the panel reads first, and the copy its owner sends back."""

    @staticmethod
    def revised(work):
        """The sheet with :data:`ADDED`, under ``<work>/revised`` beside its settings and narration."""
        from demos import example

        sheets, folder = os.path.join(work, "sheets"), os.path.join(work, "revised")
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, example.NAME + ".csv")
        with open(path, "w", encoding="utf-8", newline="") as handle:
            handle.write(example.SHEET.replace("SECTION B:", ADDED + "SECTION B:", 1))
        shutil.copy(os.path.join(sheets, example.NAME + ".json"), folder)
        narration = os.path.join(sheets, "narration")
        if os.path.isdir(narration):
            shutil.copytree(narration, os.path.join(folder, "narration"), dirs_exist_ok=True)
        return path

    @staticmethod
    def narrate(sheet):
        """Render the narration *sheet* lacks (the launcher's own call, run outside the host)."""
        import json

        import demos

        python = os.path.join(demos.WORKSPACE, ".venv", "Scripts", "python.exe")
        env = {k: v for k, v in os.environ.items() if k not in ("PYTHONHOME", "PYTHONSTARTUP")}
        env["PYTHONPATH"] = os.pathsep.join(demos.package_paths("pythontk", "uitk", "mayatk"))
        command = [python, "-m", "pythontk", "ops", "apply", "narration.render", "sheet=" + sheet,
                   "mapping=interactive", "base=" + os.path.dirname(sheet), 'options={"audio": "narrate"}',
                   "prompt=false"]
        done = subprocess.run(command, env=env, capture_output=True, text=True, timeout=600,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        out = done.stdout.strip()
        return json.loads(out).get("status") if out.startswith("{") else (done.stderr or out)[-600:]


class SheetWindow(QtWidgets.QWidget):
    """The sheet as a spreadsheet shows it: its cells, read-only, under its file name."""

    STYLE = (
        "QWidget { background: #1f2124; color: #d4d7db; font-size: 12px; }"
        "QLabel#title { background: #2c2f33; color: #e8eaed; font-weight: 600; padding: 5px 10px; }"
        "QTableWidget { gridline-color: #34373c; border: none; }"
        "QHeaderView::section { background: #2a2c30; color: #9aa0a6; border: none;"
        " border-right: 1px solid #34373c; border-bottom: 1px solid #34373c; padding: 2px 6px; }"
    )

    def __init__(self, path, rect):
        import csv

        super().__init__(None, Qt.Window | Qt.FramelessWindowHint)
        with open(path, encoding="utf-8", newline="") as handle:
            rows = list(csv.reader(handle))
        head, body = rows[0], rows[1:]
        self.setStyleSheet(self.STYLE)
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        title = QtWidgets.QLabel(os.path.basename(path))
        title.setObjectName("title")
        layout.addWidget(title)
        table = QtWidgets.QTableWidget(len(body), len(head))
        table.setHorizontalHeaderLabels(head)
        table.setVerticalHeaderLabels([str(index + 2) for index in range(len(body))])
        table.verticalHeader().setMinimumSectionSize(16)
        table.verticalHeader().setDefaultSectionSize(18)
        table.setWordWrap(False)
        table.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        table.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        table.setFocusPolicy(Qt.NoFocus)
        for r, row in enumerate(body):
            for c, text in enumerate(row):
                item = QtWidgets.QTableWidgetItem(text.replace("\n", ", "))
                item.setFlags(Qt.ItemIsEnabled)
                table.setItem(r, c, item)
            if row and row[0] and not any(row[1:]):  # a section's title runs across, as a sheet shows it
                table.setSpan(r, 0, 1, len(head))
                table.item(r, 0).setForeground(QtGui.QColor("#e0b060"))
        table.resizeColumnsToContents()
        for c in range(len(head)):
            table.setColumnWidth(c, min(max(table.columnWidth(c), 44), 250))
        layout.addWidget(table)
        self.table = table
        self.setGeometry(*rect)


class Table:
    """Where the panel's rows, cells and chips are, in its table's viewport pixels."""

    def __init__(self, ui):
        from tentacle.slots.tools._shot_manifest import manifest_data as data

        self.data = data
        self.ui = ui
        self.ctrl = ui.slots.controller
        self.tree = ui.tbl_steps
        self.port = self.tree.viewport()

    def step(self, step_id):
        for index in range(self.tree.topLevelItemCount()):
            item = self.tree.topLevelItem(index)
            if getattr(item.data(0, Qt.UserRole), "step_id", None) == step_id:
                return item
        return None

    def obj(self, step_id, name):
        parent = self.step(step_id)
        for index in range(parent.childCount() if parent else 0):
            child = parent.child(index)
            if getattr(child.data(0, Qt.UserRole), "name", None) == name:
                return child
        return None

    def rect(self, item, column):
        return self.tree.visualRect(self.tree.indexFromItem(item, column))

    def cell(self, item, column, left=None):
        """A cell's middle, or *left* pixels in from its left edge."""
        rect = self.rect(item, column)
        x = rect.center().x() if left is None else rect.left() + left
        return (x, rect.center().y())

    def arrow(self, item):
        rect = self.rect(item, self.data.COL_STEP)
        return (rect.left() - self.tree.indentation() // 2, rect.center().y())

    def chips(self, item):
        return self.tree.itemWidget(item, self.data.COL_BEHAVIORS)

    def fit_behaviors(self):
        """Widen the Behaviors column to its widest row of chips (a marker's glyph widens its chips, which were cut short),
        taking the room from Description, whose sentence is cut first anyway."""
        widest = 0
        for index in range(self.tree.topLevelItemCount()):
            step = self.tree.topLevelItem(index)
            for item in [step] + [step.child(j) for j in range(step.childCount())]:
                cells = self.chips(item)
                if cells is not None:
                    widest = max(widest, cells.sizeHint().width())
        header = self.tree.header()
        now = header.sectionSize(self.data.COL_BEHAVIORS)
        grow = max(0, widest + 12 - now)
        if grow:
            header.resizeSection(self.data.COL_DESC, max(120, header.sectionSize(self.data.COL_DESC) - grow))
            header.resizeSection(self.data.COL_BEHAVIORS, now + grow)

    def chip(self, item, raw):
        chips = self.chips(item).chips
        found = next((b for b in chips if b.property("behavior_raw") == raw), None)
        if found is None:
            raise LookupError("%s has no %s chip, only %s" % (item.text(self.data.COL_DESC), raw,
                                                              [b.property("behavior_raw") for b in chips]))
        return found

    def statuses(self):
        found = []
        for index in range(self.tree.topLevelItemCount()):
            item = self.tree.topLevelItem(index)
            found.append((item.text(self.data.COL_STEP), item.text(self.data.COL_STATUS),
                          item.text(self.data.COL_START), item.text(self.data.COL_END),
                          [(item.child(j).text(self.data.COL_DESC), item.child(j).text(self.data.COL_STATUS))
                           for j in range(item.childCount())]))
        return found


class Beats:
    """What several segments do the same way: tips, menus, dialogs, the timeline framed."""

    @classmethod
    def tip(cls, stage, widget, pos, hold):
        """Ask *widget* for its tooltip at *pos*, as a hover does, and hold it up inside the stage."""
        point = stage._point(widget, pos)
        anchor = widget.mapToGlobal(point)

        def fit():  # before every frame: a tip shown late, or resized as it fills, is placed too
            for tip in [w for w in QtWidgets.QApplication.topLevelWidgets()
                        if w.isVisible() and w.windowType() == Qt.ToolTip]:
                cls._fit(stage, tip, anchor)
            MayaHost.refresh()

        stage.before_frame = fit
        try:
            QtWidgets.QApplication.sendEvent(widget, QtGui.QHelpEvent(QtCore.QEvent.ToolTip, point, anchor))
            stage.settle(0.25)
            stage.wait(hold)
            QtWidgets.QToolTip.hideText()
            stage.frame()
        finally:
            stage.before_frame = MayaHost.refresh

    @staticmethod
    def _fit(stage, tip, anchor):
        """Where the desktop has room past the stage, a tip opens there: stand it inside, above its anchor."""
        area = stage.rect.adjusted(6, 6, -6, -6)
        geo = tip.frameGeometry()
        x, y = geo.x(), geo.y()
        if geo.bottom() > area.bottom():
            y = anchor.y() - geo.height() - 12
        x = min(max(x, area.left()), area.right() - geo.width())
        y = min(max(y, area.top()), area.bottom() - geo.height())
        if (x, y) != (geo.x(), geo.y()):
            tip.move(x, y)

    @staticmethod
    def action(menu, text):
        for act in menu.actions():
            if act.text().replace("&", "") == text or act.text().replace("&", "").startswith(text):
                return act
        raise LookupError("no %r in %s" % (text, [a.text() for a in menu.actions()]))

    @classmethod
    def pick(cls, stage, menu, path, hold=0.5):
        """Glide down *path* (each a menu entry's text, a submenu's then its entry's) and click the last."""
        for index, text in enumerate(path):
            act = cls.action(menu, text)
            rect = menu.actionGeometry(act)
            spot = (rect.left() + min(40, rect.width() // 2), rect.center().y())  # on its words, inside the menu
            if index < len(path) - 1:
                stage.glide(menu, spot, 0.4)
                stage.settle(0.35)  # the submenu opens on the hover
                opened = QtWidgets.QApplication.activePopupWidget()
                if opened is None or Stage._id(opened) == Stage._id(menu):
                    stage.click(menu, spot, seconds=0.1, hold=0)
                    stage.settle(0.3)
                    opened = QtWidgets.QApplication.activePopupWidget()
                if opened is None or Stage._id(opened) == Stage._id(menu):
                    raise LookupError("the submenu %r did not open" % text)
                # Into the submenu along the row that opened it, then down: a slant across the
                # parent's next row would open that row instead, as it does under a hand.
                menu = opened
                level = min(max(menu.mapFromGlobal(stage.cursor).y(), 4), menu.height() - 4)
                stage.glide(menu, (spot[0], level), 0.25)
                continue
            stage.wait(hold)
            stage.click(menu, spot, seconds=0.3, hold=0)

    @classmethod
    def context_menu(cls, run, widget, pos, path, hold=0.6):
        """Right-click *widget* at *pos* and pick *path* from the menu it opens (which blocks in exec)."""
        stage = run.stage
        stage.glide(widget, pos, 0.5)
        stage.press(widget, pos, Qt.RightButton)
        stage.release(Qt.RightButton)
        local = stage._point(widget, pos)

        def inside():
            menu = QtWidgets.QApplication.activePopupWidget()
            if menu is None:
                QtCore.QTimer.singleShot(60, inside)
                return
            try:
                run.log("menu", items=[a.text() for a in menu.actions()])
                stage.wait(hold)
                cls.pick(stage, menu, path, hold=0.15)
            except Exception:  # noqa: BLE001 - a menu left open would hang the run
                import traceback

                run.log("menu_error", error=traceback.format_exc()[-1500:])
                menu.close()

        def guard():  # a wrong pick that opens a dialog would hold the run: refuse it, and say so
            modal = QtWidgets.QApplication.activeModalWidget()
            if isinstance(modal, QtWidgets.QDialog) and not isinstance(modal, QtWidgets.QMessageBox):
                run.log("menu_error", error="unexpected dialog: %s" % modal.windowTitle())
                modal.reject()

        watchdog = QtCore.QTimer()
        watchdog.timeout.connect(guard)
        watchdog.start(1500)
        QtCore.QTimer.singleShot(80, inside)
        event = QtGui.QContextMenuEvent(QtGui.QContextMenuEvent.Mouse, local, widget.mapToGlobal(local))
        try:
            QtWidgets.QApplication.sendEvent(widget, event)
        finally:
            watchdog.stop()

    @staticmethod
    def hold_dialog(run, answer, hold):
        """Hold the next message box up for *hold* seconds, then click *answer* on it."""
        stage = run.stage

        def handle():
            box = next((w for w in QtWidgets.QApplication.topLevelWidgets()
                        if isinstance(w, QtWidgets.QMessageBox) and w.isVisible()), None)
            if box is None:
                QtCore.QTimer.singleShot(80, handle)
                return
            stage._grabbed = None  # the press that opened it is spent
            run.log("dialog_held", text=box.text()[:400], buttons=[b.text() for b in box.buttons()],
                    geometry=[box.x(), box.y(), box.width(), box.height()])
            stage.add(box)
            try:
                stage.settle(0.2)
                stage.wait(hold)
                button = next(b for b in box.buttons() if b.text().replace("&", "") == answer)
                stage.click(button, seconds=0.5, hold=0)
            finally:
                stage.windows.remove(box)

        QtCore.QTimer.singleShot(120, handle)

    @staticmethod
    def menu_under(menu, anchor):
        """Stand a cursor-placed menu under *anchor* and keep it open while it is used.

        Such a menu opens at the desktop's own pointer and closes once that pointer is away from
        it; the recording's pointer is drawn, so the menu is placed where a person's click puts it.
        """
        menu.hide_on_leave = False
        spot = anchor.mapToGlobal(QtCore.QPoint(0, anchor.height()))
        menu.move(spot)

    @staticmethod
    def windows_now():
        return {Stage._id(w) for w in QtWidgets.QApplication.topLevelWidgets()}

    @staticmethod
    def new_window(before, kind="Menu"):
        """The visible top-level window of class *kind* not among *before* (``windows_now``)."""
        for widget in QtWidgets.QApplication.topLevelWidgets():
            if widget.isVisible() and type(widget).__name__ == kind and Stage._id(widget) not in before:
                return widget
        return None

    @staticmethod
    def scroll_tracks(sequencer, to_end):
        """The timeline's track rows scrolled to their end (the audio tracks) or back to their top."""
        bar = sequencer.sequencer_widget.timeline.verticalScrollBar()
        bar.setValue(bar.maximum() if to_end else 0)

    @staticmethod
    def frame_all(sequencer, pad=14):
        import mayatk as mtk

        shots = list(mtk.ShotStore.active().sorted_shots())
        if shots:
            sequencer.sequencer_widget.frame_time_range(shots[0].start - pad, shots[-1].end + pad)


def s_setup(run):
    import maya.cmds as cmds
    from uitk.testing import TestSandbox

    from demos import example

    TestSandbox.activate()
    work = run.work
    # The run's folder the workspace first: the scene's images are copied into its sourceimages as it is built.
    MayaHost.workspace(work)
    example.build_scene(gasket=False)
    scene = os.path.join(work, "scene", example.NAME + ".ma")
    os.makedirs(os.path.dirname(scene), exist_ok=True)
    cmds.file(rename=scene)
    cmds.file(type="mayaAscii")
    os.chdir(work)  # the path typed on camera is the project's own: sheets\filter_service.csv
    revised = Sheet.revised(work)
    run.log("narration", status=Sheet.narrate(revised), files=os.listdir(os.path.join(work, "revised", "narration")))

    # Closer and higher than the shared camera: the unit whole, and the cart's top, where the gasket is added.
    camera = example.camera(name="manifest_cam", eye=(80.0, 205.0, 350.0), aim=(16.0, 130.0, 40.0), focal=36.0)
    view = MayaHost.viewport(VIEW, camera=camera)
    cmds.modelPanel(view.property("demo_panel"), edit=True, menuBarVisible=False)
    sequencer = MayaHost.panel("shot_sequencer", SEQUENCER)
    seq = sequencer.slots.controller
    seq._set_view_mode("all")
    seq._set_view("compact")
    manifest = MayaHost.panel("shot_manifest", PANEL)
    for ui, rect in ((sequencer, SEQUENCER), (manifest, PANEL)):
        if not ui.isVisible():
            ui.show()
        ui.setGeometry(*rect)
        header = getattr(ui, "header", None)
        if header is not None and not header.isVisible():
            header._apply_auto_hide_with_os_frame()
    split = manifest.findChild(QtWidgets.QSplitter, "split_detail")
    if split is not None:
        split.setSizes([1000, 0])  # the detail folded away: the table has the room
    sheet = SheetWindow(os.path.join(work, "sheets", example.NAME + ".csv"), SHEET)
    sheet.show()
    run.state.update(view=view, sequencer=sequencer, manifest=manifest, sheet=sheet, table=Table(manifest),
                     revised=revised)
    run.stage = Stage(os.path.join(work, "frames"), ORIGIN + (1280, 720), gpu_windows=[view],
                      windows=[sequencer, manifest, sheet])
    run.stage.before_frame = MayaHost.refresh
    cmds.select(clear=True)
    run.stage.settle(0.5)
    run.log("stage", cwd=os.getcwd(), cursor=[QtGui.QCursor.pos().x(), QtGui.QCursor.pos().y()],
            manifest=[manifest.x(), manifest.y(), manifest.width(), manifest.height(), manifest.isVisible()],
            sequencer=[sequencer.x(), sequencer.y(), sequencer.width(), sequencer.height(), sequencer.isVisible()],
            headers=[getattr(manifest, "header", None) is not None and manifest.header.isVisible()],
            tree=[manifest.tbl_steps.width(), manifest.tbl_steps.height()])


def s_load(run):
    stage, table = run.stage, run.state["table"]
    ui = table.ui
    stage.begin("load", "A sheet becomes steps")
    stage.cursor_visible = False
    stage.say("The build sheet: a row for each step, then a row for each thing it does")
    stage.wait(1.7)
    stage.cursor_visible = True
    field = ui.txt_csv_path
    stage.say("Enter the sheet's path and press Enter")
    stage.click(field, (60, field.height() // 2), seconds=0.5, hold=0)
    field.setFocus()
    stage.type_text(field, "sheets\\filter_service.csv", per_key=0.03)
    stage.key(field, Qt.Key_Return, hold=0.2)
    stage.settle(0.3)
    stage.say("Its steps fill the table, each under its section")
    stage.glide(table.port, (420, 60), 0.4)
    stage.wait(1.0)
    stage.say("Expand a step: its objects, each behavior a chip")
    # The two steps whose rows fit the table as it stands: opened, they fill it. (B02 and B03 were asked for too: their
    # arrows stood under the table's lower edge by then, and the pointer went off it to press them, unseen.)
    for step_id in ("A01", "B01"):
        item = table.step(step_id)
        if item is not None and not item.isExpanded():
            stage.click(table.port, table.arrow(item), seconds=0.3, hold=0)
    stage.wait(0.9)
    stage.say("Each step reads as the sentence its cells mean")
    item = table.step("A01")
    spot = table.cell(item, table.data.COL_DESC, left=60)
    stage.glide(table.port, spot, 0.4)
    Beats.tip(stage, table.port, spot, 1.6)
    run.state["sheet"].hide()
    stage.say("Beside it, the scene and the Shot Sequencer's timeline: no shots yet")
    stage.settle(0.3)
    stage.wait(1.1)
    run.log("loaded", statuses=table.statuses(), path=field.text(),
            expanded=[table.step(s).isExpanded() for s in ("A01", "B01", "B02", "B03") if table.step(s)],
            descriptions=[(s.step_id, s.description) for s in table.ctrl._steps],
            audio=(table.ctrl._active_mapping or {}).get("audio"),
            set_clip=table.ctrl._behavior_mode("set_clip"))
    # What a person sets once for a narrated sheet: its Audio option and Set Clip at Key.
    if (table.ctrl._active_mapping or {}).get("audio") != "narrate":
        table.ctrl._on_option_changed("audio", "narrate")
    if table.ctrl._behavior_mode("set_clip") != "key":
        table.ctrl._set_behavior_mode("set_clip", "key")


def s_assess_build(run):
    import maya.cmds as cmds

    stage, table = run.stage, run.state["table"]
    ui = table.ui
    table.tree.clearSelection()
    cmds.select(clear=True)
    stage.begin("assess_build", "Assess, then Build")
    stage.say("Assess: each step gets an icon and a status")
    stage.click(ui.b002, seconds=0.6, hold=0.2)
    stage.settle(0.3)
    stage.wait(1.2)
    stage.say("Build counts the steps it would change; its tooltip says the plan")
    stage.glide(ui.b003, None, 0.5)
    Beats.tip(stage, ui.b003, None, 1.9)
    stage.say("Build: five shots land on the timeline, each Hide keyed")
    stage.click(ui.b003, seconds=0.3, hold=0)
    Beats.frame_all(run.state["sequencer"])
    stage.settle(0.4)
    stage.wait(1.4)
    stage.say("Each step's narration, keyed at its shot's start")
    Beats.scroll_tracks(run.state["sequencer"], True)
    stage.settle(0.2)
    stage.wait(1.4)
    gasket = table.obj("B02", "GASKET")
    if gasket is not None:
        table.tree.scrollToItem(gasket)
        stage.say("One row stays red: the sheet names a GASKET the scene does not have")
        spot = table.cell(gasket, table.data.COL_STATUS)
        stage.glide(table.port, spot, 0.5)
        stage.still()  # the page's still: the sheet built, the one object it names that the scene lacks flagged
        Beats.tip(stage, table.port, spot, 1.8)
    run.log("built", statuses=table.statuses(), build=[ui.b003.text(), ui.b003.isEnabled()],
            footer=ui.footer.text() if hasattr(ui.footer, "text") else "", takes=MayaHost.takes())


def s_animate(run):
    """Off camera: the animator keys each take; Assess judges the scene again."""
    import maya.cmds as cmds

    from demos import example

    table = run.state["table"]
    keyed = example.animate(MayaHost.takes())
    table.ui.b002.click()
    QtWidgets.QApplication.processEvents()
    # The keys made off camera are drawn now, not at the next segment's Build: unasked, the Shot
    # Sequencer (scope All) showed the new keys of B01's screws only after that Build.
    refresh = getattr(run.state["sequencer"].slots.controller, "refresh", None)
    if callable(refresh):
        refresh()
    Beats.scroll_tracks(run.state["sequencer"], False)
    cmds.currentTime(60)  # the playhead off frame 1, where the next segment's marker lands
    for step_id, open_ in (("A01", True), ("B01", False), ("B02", True), ("B03", False)):
        item = table.step(step_id)
        if item is not None:
            item.setExpanded(open_)
    run.log("animated", keyed=keyed, statuses=table.statuses(), build=table.ui.b003.text())


def s_behaviors(run):
    import maya.cmds as cmds

    stage, table = run.stage, run.state["table"]
    ui, tree = table.ui, table.tree
    tree.clearSelection()
    cmds.select(clear=True)
    tree.scrollToTop()
    stage.begin("behaviors", "Behaviors: Key, Marker, Off")
    # A look the Shot Manifest keys: under the Interactive template a step's own looks (its highlights) are the
    # tool's that runs the steps, and a look naming a take is keyed into it here (the first screw's Hide, take B01_1).
    # The steps above folded, so the row stands high and its chip's menu opens whole inside the window.
    for step_id, open_ in (("IN_01", False), ("A01", False), ("B01", True)):
        table.step(step_id).setExpanded(open_)
    table.fit_behaviors()
    part = table.obj("B01", "SCREW_1")
    table.tree.scrollToItem(part)
    chip = table.chip(part, "hide")
    stage.say("Click a behavior's chip: its menu holds Key, Marker and Off")
    stage.click(chip, seconds=0.6, hold=0)
    stage.settle(0.2)
    menu = QtWidgets.QApplication.activePopupWidget()
    run.log("chip_menu", items=[a.text() for a in menu.actions()] if menu else None,
            inside=bool(menu) and ui.geometry().contains(menu.geometry().bottomLeft()))
    stage.wait(1.4)
    stage.say("Marker: Build keys no Hide, and marks where its keys go")
    Beats.pick(stage, menu, ["Marker"], hold=0.3)
    stage.settle(0.5)
    stage.glide(ui.b003, None, 0.5)
    stage.wait(0.4)
    keys_before = cmds.keyframe("SCREW_1", attribute="opacity", query=True, timeChange=True) or []
    stage.say("Build: one marker on the timeline names every object it hides; their keys stay")
    stage.click(ui.b003, seconds=0.2, hold=0)
    stage.settle(0.4)
    table.fit_behaviors()  # the marker's glyph widens its chips
    stage.wait(1.6)
    keys_after = cmds.keyframe("SCREW_1", attribute="opacity", query=True, timeChange=True) or []
    run.log("marked", statuses=table.statuses(), build=ui.b003.text(), markers=_markers(),
            fade_keys=[len(keys_before), len(keys_after)], footer=ui.footer.text())
    table.step("A01").setExpanded(True)
    key = table.obj("A01", "KEY")
    table.tree.scrollToItem(key)
    cells = table.chips(key)
    if cells is not None and cells.plus is not None:
        stage.say("+ gives an object a behavior the sheet does not")
        before = Beats.windows_now()
        stage.click(cells.plus, seconds=0.6, hold=0)
        menu = Beats.new_window(before)
        boxes = menu.findChildren(QtWidgets.QCheckBox) if menu is not None else []
        run.log("add_menu", found=menu is not None, boxes=[(b.text(), b.property("behavior_raw")) for b in boxes])
        if menu is not None:
            Beats.menu_under(menu, cells.plus)
            stage.settle(0.2)
            stage.wait(0.4)
            # The sheet's word, plain (its "At once" variant follows it): a missing one fails the step, never ticks another.
            box = next(b for b in boxes if b.property("behavior_raw") == "show")
            stage.click(box, (10, box.height() // 2), seconds=0.35, hold=0.3)
            stage.glide(table.port, (700, 20), 0.3)
            menu.hide()  # the pointer has left it: it closes, and what was ticked is one Local Edit
            stage.settle(0.4)
            stage.wait(1.2)
    run.log("added", statuses=table.statuses(), build=ui.b003.text())


def _markers():
    import mayatk as mtk

    try:
        return [(m.get("time"), m.get("note")) for m in (mtk.ShotStore.active().markers or [])]
    except Exception as exc:  # noqa: BLE001 - a log line only
        return repr(exc)


def s_stays_current(run):
    import maya.cmds as cmds

    from demos import example

    stage, table = run.stage, run.state["table"]
    ui, tree = table.ui, table.tree
    tree.clearSelection()
    stage.begin("stays_current", "When the scene and the sheet move on")
    # B02 in view: the steps above it folded, its row and its objects showing.
    for step_id, open_ in (("IN_01", False), ("A01", False), ("B01", False), ("B02", True)):
        item = table.step(step_id)
        if item is not None:
            item.setExpanded(open_)
    tree.scrollToItem(table.step("B02"))
    stage.say("An artist adds the gasket to the scene, behind the new filter's flange")
    stage.cursor_visible = False
    gasket = example.add_gasket()
    cmds.select(gasket)  # selected, so the viewport outlines what was added
    stage.settle(0.5)
    stage.wait(1.4)
    cmds.select(clear=True)
    stage.cursor_visible = True
    row = table.step("B02")
    still = row is not None and "not in scene" in row.text(table.data.COL_STATUS)
    run.log("gasket_added", followed=not still, statuses=table.statuses())
    if still:
        stage.say("Assess again: the B02 row finds its gasket")
        stage.click(ui.b002, seconds=0.5, hold=0)
        stage.settle(0.3)
        stage.wait(0.8)
    field = ui.txt_csv_path
    stage.say("The sheet comes back with a step added: point the field at it")
    # Double-click the folder's name in the path, as a person picks one word of it.
    left = field.contentsRect().left() + field.textMargins().left() + 2  # where its text starts
    word = (left + field.fontMetrics().horizontalAdvance("she"), field.height() // 2)
    stage.double_click(field, word, seconds=0.5)
    field.setFocus()
    stage.type_text(field, "revised", per_key=0.04)
    stage.key(field, Qt.Key_Return, hold=0.1)
    stage.settle(0.5)
    added = table.step("A02")
    run.log("revised", statuses=table.statuses(), path=field.text())
    if added is not None:
        stage.say("Its Start reads insert: Build will make room for it")
        spot = table.cell(added, table.data.COL_START)
        stage.glide(table.port, spot, 0.4)
        Beats.tip(stage, table.port, spot, 1.5)
    stage.say("Build asks before it moves the shots after it")
    run._watcher.stop()
    Beats.hold_dialog(run, "Insert", 1.4)
    stage.click(ui.b003, seconds=0.4, hold=0)
    run._watcher.start(250)
    Beats.frame_all(run.state["sequencer"])
    stage.say("A02 lands after A01; the later shots move with their keys")
    stage.settle(0.3)
    stage.wait(1.5)
    run.log("inserted", statuses=table.statuses(), takes=MayaHost.takes())


def s_local_edits(run):
    stage, table = run.stage, run.state["table"]
    ui, tree = table.ui, table.tree
    tree.clearSelection()
    for step_id, open_ in (("A01", False), ("A02", True), ("B01", False), ("B02", False), ("B03", True)):
        item = table.step(step_id)
        if item is not None:
            item.setExpanded(open_)
    tree.scrollToTop()
    stage.begin("local_edits", "Local Edits")
    data = table.data
    item = table.step("A02")
    stage.say("Double-click a step's name to rename it: a Local Edit")
    stage.double_click(table.port, table.cell(item, data.COL_STEP), seconds=0.4)
    stage.settle(0.15)
    editors = [w for w in table.port.findChildren(QtWidgets.QLineEdit) if w.isVisible()]
    run.log("editor", found=len(editors), state=str(tree.state()))
    if editors:
        editor = editors[0]
        editor.selectAll()
        stage.type_text(editor, "A02_CHECK", per_key=0.03)
        stage.key(editor, Qt.Key_Return, hold=0.1)
    stage.settle(0.3)
    item = table.step("A02")
    stage.say("An edited cell reads in italic lavender; its tooltip keeps the sheet's value")
    spot = table.cell(item, data.COL_STEP)
    stage.glide(table.port, spot, 0.3)
    Beats.tip(stage, table.port, spot, 0.9)
    led = table.obj("B03", "OK_LED")
    target = table.step("A02")
    if led is not None and target is not None:
        stage.say("Right-click an object to move it to another step")
        Beats.context_menu(run, table.port, table.cell(led, data.COL_DESC, left=40),
                           ["Move 'OK_LED' To", target.text(data.COL_STEP)], hold=0.3)
        tree.clearSelection()
        stage.settle(0.3)
        stage.wait(0.5)
    stage.say("Lock a step once it is final: Build passes it by")
    first = table.step("A01")
    Beats.context_menu(run, table.port, table.cell(first, data.COL_DESC, left=60), ["Lock 'A01'"], hold=0.3)
    tree.clearSelection()
    stage.settle(0.3)
    stage.wait(0.5)
    run.log("edited", statuses=table.statuses())
    stage.say("Compare to Original Sheet: the sheet as delivered, read-only")
    header = ui.header
    button = header.findChild(QtWidgets.QPushButton, "hdr_menu")
    if button is not None:
        stage.click(button, seconds=0.35, hold=0)
        menu = header.menu
        Beats.menu_under(menu, button)
        menu.move(button.mapToGlobal(QtCore.QPoint(button.width(), button.height())) - QtCore.QPoint(menu.width(), 0))
        stage.settle(0.15)
        combo = table.ctrl._editor._cmb_edits
        stage.click(combo, seconds=0.25, hold=0)
        stage.settle(0.2)
        view = combo.view()
        index = combo.findData("compare")
        rect = view.visualRect(combo.model().index(index, 0))
        run.log("edits_combo", popup=view.isVisible(), index=index, rect=[rect.x(), rect.y(), rect.width(), rect.height()])
        if view.isVisible():
            stage.click(view.viewport(), rect.center(), seconds=0.25, hold=0)
        else:
            combo.setCurrentIndex(index)
        menu.hide()  # the pick made, the pointer leaves the menu and it closes
        stage.settle(0.3)
        stage.glide(table.port, (640, 30), 0.3)
        stage.wait(1.1)
    run.log("compared", statuses=table.statuses(), footer=ui.footer.text() if hasattr(ui.footer, "text") else "")
    # Off camera: back to the manifest with its edits.
    combo = table.ctrl._editor._cmb_edits
    combo.setCurrentIndex(combo.findData("keep"))
    QtWidgets.QApplication.processEvents()


def s_export(run):
    stage, table = run.stage, run.state["table"]
    ui, ctrl = table.ui, table.ctrl
    table.tree.clearSelection()
    stage.begin("export", "Export")
    stage.say("Export previews the manifest: frames, status and edits included")

    def place():  # the preview stands on the stage from its first frame
        shown = getattr(ctrl, "_export_preview", None)
        if shown is not None and shown.isVisible() and shown.geometry() != QtCore.QRect(*EXPORT):
            shown.setGeometry(*EXPORT)
        MayaHost.refresh()

    stage.before_frame = place
    stage.click(ui.b004, seconds=0.6, hold=0)
    stage.settle(0.3)
    stage.before_frame = MayaHost.refresh
    preview = ctrl._export_preview
    run.log("preview", widgets={k: type(w).__name__ for k, w in preview.preview_widgets.items()},
            geometry=[preview.x(), preview.y(), preview.width(), preview.height()])
    stage.wait(1.0)
    combo = preview.preview_widgets.get("format")
    if isinstance(combo, QtWidgets.QComboBox):
        stage.say("Pick JSON or Markdown: the preview follows")
        for label in ("JSON", "Markdown"):
            stage.click(combo, seconds=0.4, hold=0)
            stage.settle(0.2)
            view = combo.view()
            index = combo.findText(label)
            if view.isVisible() and index >= 0:
                stage.click(view.viewport(), view.visualRect(combo.model().index(index, 0)).center(),
                            seconds=0.3, hold=0)
            elif index >= 0:
                combo.setCurrentIndex(index)
            stage.settle(0.2)
            stage.wait(0.9)
    columns = preview.preview_widgets.get("columns")
    if isinstance(columns, QtWidgets.QListWidget):
        stage.say("Choose the columns it carries")
        for label in ("Section", "Status"):
            found = columns.findItems(label, Qt.MatchExactly)
            if found:
                columns.scrollToItem(found[0])
                rect = columns.visualItemRect(found[0])
                stage.click(columns.viewport(), (rect.left() + 11, rect.center().y()), seconds=0.35, hold=0.4)
        stage.wait(0.8)
    copy = next((b for b in preview.findChildren(QtWidgets.QPushButton) if b.text().replace("&", "") == "Copy"), None)
    if copy is not None:
        stage.say("Copy or Save As takes it away; the loaded sheet is never written")
        stage.glide(copy, None, 0.4)
        stage.wait(1.5)
    run.log("exported", text=preview.preview_text[:600], status=preview.footer.text())


def start(work):
    run = Scenario(work, [s_setup, s_load, s_assess_build, s_animate, s_behaviors, s_stays_current,
                          s_local_edits, s_export])
    start.keep = run
    run.start()
