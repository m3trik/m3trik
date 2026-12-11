# coding=utf-8
"""The Emissive Groups demo, one GIF for its guide (``tentacle/docs/tools/emissive_groups.md``): the controller's two
status lights, each a group (``example.led_states``), on the example's flat look with the unit's door open. Their
states keyed from the table's menu at frame 1, picked again at frame 40 (a keyed group keys each pick), the timeline
played through the switch, then a weight scrubbed.
"""
import os

from qtpy import QtCore

from demos.maya_host import MayaHost
from demos.stage import Scenario, Stage

HOST = "maya"
Qt = QtCore.Qt

ORIGIN = (40, 40)
VIEW = (ORIGIN[0], ORIGIN[1], 760, 720)
PANEL = (ORIGIN[0] + 760, ORIGIN[1], 520, 360)


def s_setup(run):
    """The flat-look scene with the door open, a camera on the controller's lights, the panel on the stage."""
    import maya.cmds as cmds
    from uitk.testing import TestSandbox

    from demos import example, example_models

    os.environ["PYTHONTK_TEMP_ROOT"] = os.path.join(run.work, "tmp")
    TestSandbox.activate()
    MayaHost.workspace(run.work)
    example.build_scene(look="flat")
    example.show_baked(out=example.MOVES, resolution=1024)
    cmds.setAttr("DOOR.rotateY", -112.0)  # open, as A01 leaves it
    spots = [example_models.LED_SPOTS[name] for name in ("FAULT_LED", "OK_LED")]
    mid = [(spots[0][i] + spots[1][i]) / 2.0 + (0.0, example.UNIT_Y, 0.0)[i] for i in range(3)]
    camera = example.camera(name="leds_cam", eye=(mid[0] + 16.0, mid[1] + 6.0, mid[2] + 52.0), aim=tuple(mid),
                            focal=45.0)
    view = MayaHost.viewport(VIEW, camera=camera)
    ui = MayaHost.panel("emissive_groups")
    header = getattr(ui, "header", None)
    if header is not None and not header.isVisible() and hasattr(header, "_apply_auto_hide_with_os_frame"):
        header._apply_auto_hide_with_os_frame()
    ui.setGeometry(*PANEL)
    slots = MayaHost._mm.sb.get_slots_instance(ui)
    if hasattr(slots, "refresh"):
        slots.refresh()
    run.state.update(ui=ui, view=view, slots=slots)
    run.stage = Stage(os.path.join(run.work, "frames"), ORIGIN + (1280, 720), gpu_windows=[view], windows=[ui])
    run.stage.before_frame = MayaHost.refresh


def _row(table, group):
    for row in range(table.rowCount()):
        item = table.item(row, 0)
        if item is not None and item.text() == group:
            return row
    raise LookupError("%s is not in the table: %s" % (group, [table.item(r, 0).text() for r in range(table.rowCount())]))


def _pick_state(run, group, state):
    """Click *group*'s State box and its *state* row, as a person picks it: the clip shows the list open."""
    table = run.state["ui"].tbl000
    box = table.cellWidget(_row(table, group), run.state["slots"].STATE_COL)
    if run.stage.pick(box, state) != "clicked":
        raise RuntimeError("%s's State list did not open" % group)
    # The panel builds the row's box again on a change: read the new one.
    now = table.cellWidget(_row(table, group), run.state["slots"].STATE_COL)
    run.log("state", group=group, now=now.currentText() if now is not None else None)


def _table_menu(run, item):
    """Right-click the table below its rows (no row highlighted: the menu acts on every group) and click its *item*."""
    stage, table = run.stage, run.state["ui"].tbl000
    table.clearSelection()
    port = table.viewport()
    spot = QtCore.QPoint(port.width() // 2, port.height() - 24)
    table.menu.hide_on_leave = False  # it opens at the desktop's own pointer, which the recording never moves
    stage.click(port, (spot.x(), spot.y()), button=Qt.RightButton, seconds=0.5, hold=0)
    if not table.menu.isVisible():
        table.customContextMenuRequested.emit(spot)  # what a person's right-click raises
    table.menu.move(port.mapToGlobal(spot))
    stage.settle(0.3)
    stage.wait(0.7)
    stage.click(getattr(table.menu, item), seconds=0.5, hold=0.1)
    stage.settle(0.3)
    table.menu.hide()  # as the pointer leaving it would


def _play(run, first, last, step=2):
    """The timeline played from *first* to *last*, a frame on camera per *step*."""
    import maya.cmds as cmds

    for frame in range(first, last + 1, step):
        cmds.currentTime(frame)
        MayaHost.idle(0.05, redraw=True)
        run.stage.frame()


def s_emissive_groups(run):
    import maya.cmds as cmds

    stage, ui, slots = run.stage, run.state["ui"], run.state["slots"]
    table = ui.tbl000
    cmds.playbackOptions(minTime=1, maxTime=60)
    cmds.currentTime(1)
    stage.begin("emissive_groups", "Emissive Groups")
    stage.say("Emissive Groups: each status light a group whose glow the engine plays as it shows here")
    stage.cursor_visible = False
    stage.wait(1.2)
    stage.cursor_visible = True
    stage.say("Frame 1: the fault light red. Key States @ Current Frame, from the table's menu")
    run.hold_dialog("OK", 1.6)  # its report says what was keyed
    _table_menu(run, "key_states")
    stage.wait(0.6)
    cmds.currentTime(40)
    MayaHost.idle(0.2, redraw=True)
    stage.say("Frame 40: pick new states, and a keyed group keys each pick itself")
    _pick_state(run, "FAULT_LED_IND", "off")
    stage.wait(0.4)
    _pick_state(run, "OK_LED_IND", "green")
    stage.wait(0.8)
    stage.say("Play: each light switches at its key, no fade between, as the engine plays it")
    _play(run, 1, 60)
    stage.wait(1.0)
    run.log("keyed", states={g: cmds.keyframe(g + "_MAT", query=True, timeChange=True) for g in ("FAULT_LED", "OK_LED")
                             if cmds.objExists(g + "_MAT")})
    stage.say("Scrub a group's Weight with the middle button: its glow follows")
    cell = table.visualItemRect(table.item(_row(table, "OK_LED_IND"), slots.WEIGHT_COL)).center()
    port = table.viewport()
    stage.drag(port, (cell.x(), cell.y()), (cell.x() - 110, cell.y()), seconds=0.8, button=Qt.MiddleButton)
    stage.settle(0.4)
    stage.wait(0.8)
    stage.drag(port, (cell.x(), cell.y()), (cell.x() + 150, cell.y()), seconds=0.8, button=Qt.MiddleButton)
    stage.settle(0.4)
    stage.wait(1.0)
    run.log("weights", rows=[[table.item(r, c).text() if table.item(r, c) else "" for c in (0, 1)]
                             for r in range(table.rowCount())])


def start(work):
    run = Scenario(work, [s_setup, s_emissive_groups])
    start.keep = run
    run.start()
