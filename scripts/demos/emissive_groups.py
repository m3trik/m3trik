# coding=utf-8
"""The Emissive Groups demo, one GIF for its guide (``tentacle/docs/tools/emissive_groups.md``): the controller's two
status lights, each a group (``example.led_states``), switched by their states and dimmed by a weight scrub, on the
example's flat look with the unit's door open.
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
    """Click *group*'s State box and its *state* row, as a person picks it."""
    stage, table = run.stage, run.state["ui"].tbl000
    box = table.cellWidget(_row(table, group), run.state["slots"].STATE_COL)
    stage.click(box, None, seconds=0.5, hold=0.1)
    stage.settle(0.3)
    view = box.view()
    index = box.findText(state)
    if not view.isVisible() or index < 0:
        raise RuntimeError("%s's State list did not open, or holds no %r" % (group, state))
    port = view.viewport()
    row = view.visualRect(view.model().index(index, 0))
    run.log("state_list", width=port.width(), height=port.height(), row=[row.x(), row.y(), row.width(), row.height()])
    stage.click(port, (port.width() // 2, row.center().y()), seconds=0.4, hold=0.1)
    stage.settle(0.4)
    # The panel builds the row's box again on a change: read the new one.
    now = table.cellWidget(_row(table, group), run.state["slots"].STATE_COL)
    run.log("state", group=group, now=now.currentText() if now is not None else None)


def s_emissive_groups(run):
    stage, ui, slots = run.stage, run.state["ui"], run.state["slots"]
    table = ui.tbl000
    stage.begin("emissive_groups", "Emissive Groups")
    stage.say("Emissive Groups: each status light a group whose glow plays on its own")
    stage.cursor_visible = False
    stage.wait(1.3)
    stage.cursor_visible = True
    stage.say("An indicator's State: the fault light goes out")
    _pick_state(run, "FAULT_LED_IND", "off")
    stage.wait(0.6)
    stage.say("and the OK light comes on green")
    _pick_state(run, "OK_LED_IND", "green")
    stage.wait(1.0)
    stage.say("Scrub a group's Weight with the middle button: its glow follows")
    cell = table.visualItemRect(table.item(_row(table, "OK_LED_IND"), slots.WEIGHT_COL)).center()
    port = table.viewport()
    stage.drag(port, (cell.x(), cell.y()), (cell.x() - 110, cell.y()), seconds=0.8, button=Qt.MiddleButton)
    stage.settle(0.4)
    stage.wait(1.0)
    stage.drag(port, (cell.x(), cell.y()), (cell.x() + 150, cell.y()), seconds=0.8, button=Qt.MiddleButton)
    stage.settle(0.4)
    stage.wait(1.2)
    run.log("weights", rows=[[table.item(r, c).text() if table.item(r, c) else "" for c in (0, 1)]
                             for r in range(table.rowCount())])


def start(work):
    run = Scenario(work, [s_setup, s_emissive_groups])
    start.keep = run
    run.start()
