# coding=utf-8
"""The Articulated Rig demo, one GIF for its guide (``tentacle/docs/tools/articulated_rig.md``): a desk lamp on the
example's cart (``example_models.desk_lamp``, flat look) analyzed into its joints, built, posed by its end control
(moved, then turned) and put back at rest.

The end control is moved and turned by Maya's own Move and Rotate tools, their manipulators on screen and the
pointer pressed on them, a step a frame (the manipulators' drag is Maya's, not Qt's: it is set by ``cmds.move``).
"""
import os

from qtpy import QtCore, QtTest

from demos.maya_host import MayaHost
from demos.stage import Scenario, Stage

HOST = "maya"
Qt = QtCore.Qt

ORIGIN = (40, 40)
VIEW = (ORIGIN[0], ORIGIN[1], 700, 720)
PANEL = (ORIGIN[0] + 700, ORIGIN[1], 580, 720)  # the joints table whole, its Why column too
#: The lamp on the cart's top, left of the key, turned to reach over the tray (from ``example.CART_AT``).
LAMP_FROM_CART, LAMP_TURN = (-28.0, 6.0), 18.0
#: The end control's path from where it starts (cm, world): lower and nearer, lower still, then up.
PATH = [(0.0, 0.0, 0.0), (-4.0, -12.0, 10.0), (6.0, -19.0, 14.0), (10.0, 2.0, 6.0)]
STEPS = 14  # frames between two points of the path
TURN = 40.0  # degrees the head turns on its ball
#: What the analysis finds in the lamp (``example_models.desk_lamp``): the base's turn and tilt, the elbow, the head.
JOINTS = ("universal", "hinge", "ball")


def s_setup(run):
    """The flat-look scene with the lamp on the cart, a camera on it, the panel on the stage."""
    import maya.cmds as cmds
    from uitk.testing import TestSandbox

    from demos import example, example_models

    os.environ["PYTHONTK_TEMP_ROOT"] = os.path.join(run.work, "tmp")
    TestSandbox.activate()
    MayaHost.workspace(run.work)
    example.build_scene(look="flat", combine=False)
    x, z = example.CART_AT[0] + LAMP_FROM_CART[0], example.CART_AT[2] + LAMP_FROM_CART[1]
    lamp = example_models.desk_lamp((x, example._Parts.top("CART", x, z), z), example._Parts.material,
                                    turn=LAMP_TURN)
    camera = example.camera(name="lamp_cam", eye=(x + 64.0, 128.0, z + 92.0), aim=(x + 4.0, 103.0, z - 2.0),
                            focal=35.0)
    view = MayaHost.viewport(VIEW, camera=camera)
    # The rig's controls are curves, and the end control is moved by its manipulator: both drawn here.
    cmds.modelEditor(view.property("demo_panel"), edit=True, nurbsCurves=True, manipulators=True)
    cmds.select(clear=True)
    ui = MayaHost.panel("articulated_rig")
    header = getattr(ui, "header", None)
    if header is not None and not header.isVisible() and hasattr(header, "_apply_auto_hide_with_os_frame"):
        header._apply_auto_hide_with_os_frame()
    ui.setGeometry(*PANEL)
    slots = MayaHost._mm.sb.get_slots_instance(ui)
    run.state.update(ui=ui, view=view, slots=slots, lamp=lamp)
    run.stage = Stage(os.path.join(run.work, "frames"), ORIGIN + (1280, 720), gpu_windows=[view], windows=[ui])
    run.stage.before_frame = MayaHost.refresh


def _idle(seconds):
    """Let Maya's idle queue run (its scene events, a debounced redraw), no frame taken."""
    import maya.utils

    for _ in range(max(1, int(seconds / 0.1))):
        maya.utils.processIdleEvents()
        QtTest.QTest.qWait(100)


def _on_screen(view, point):
    """Where the world *point* is drawn in the viewport window *view*, as a global screen point."""
    import maya.api.OpenMaya as om
    import maya.api.OpenMayaUI as omui

    panel = view.property("demo_panel")
    m3d = omui.M3dView.getM3dViewFromModelPanel(panel)
    x, y, _ = m3d.worldToView(om.MPoint(*point))
    # The view's port fills the window (its bar collapsed): Maya counts up from the bottom.
    return view.mapToGlobal(QtCore.QPoint(int(x), int(m3d.portHeight() - y)))


def _drag(stage, view, node, moves, rotate=False):
    """The pointer pressed on *node*'s manipulator while *moves* (each a relative world move, or with *rotate* an
    object-space turn) carry it, a frame each."""
    import maya.cmds as cmds

    stage.buttons = Qt.LeftButton
    for move in moves:
        if rotate:
            cmds.rotate(*move, node, relative=True, objectSpace=True)
        else:
            cmds.move(*move, node, relative=True, worldSpace=True)
        stage.cursor = _on_screen(view, cmds.xform(node, query=True, translation=True, worldSpace=True))
        stage.frame()
    stage.buttons = Qt.NoButton


def s_articulated_rig(run):
    import maya.cmds as cmds

    stage, ui, view, slots = run.stage, run.state["ui"], run.state["view"], run.state["slots"]
    lamp = run.state["lamp"]
    stage.begin("articulated_rig", "Articulated Rig")
    stage.say("Articulated Rig: a prop of rigid parts on joints, for Maya, Unity and the WebXR preview")
    stage.cursor_visible = False
    stage.wait(1.4)
    stage.cursor_visible = True
    stage.say("Select the lamp and Analyze: one joint per moving part, and why")
    stage.glide(view, view.mapFromGlobal(_on_screen(view, cmds.xform("UPPER_ARM", query=True,
                                                                     translation=True, worldSpace=True))), 0.6)
    cmds.select(lamp)
    _idle(0.2)
    stage.click(ui.btn_analyze, None, seconds=0.5, hold=0.1)
    _idle(0.3)
    table = ui.tbl_joints
    types = [table.cellWidget(r, slots.TYPE_COLUMN).currentText() for r in range(table.rowCount())
             if table.cellWidget(r, slots.TYPE_COLUMN)]
    run.log("analyzed", types=types)
    if types != list(JOINTS):  # the clip and its captions show these: a lamp read otherwise is a wrong recording
        raise RuntimeError("the lamp analyzed as %s, not %s" % (types, list(JOINTS)))
    stage.settle(0.3)
    stage.wait(2.4)
    stage.say("Build Rig: a control on each joint, and the red end control around the head")
    stage.click(ui.btn_build, None, seconds=0.5, hold=0.1)
    _idle(0.4)
    rig = slots.rig
    end = rig.end_control if rig is not None else None
    run.log("built", rig=getattr(rig, "name", None), end=end, footer=ui.footer.text() if hasattr(ui.footer, "text")
            else "")
    stage.settle(0.3)
    stage.wait(1.6)
    if not end:
        return
    stage.say("Move the end control: the stand follows, as a hand would move it")
    cmds.select(end)
    cmds.setToolTo("moveSuperContext")
    _idle(0.2)
    stage.glide(view, view.mapFromGlobal(_on_screen(view, cmds.xform(end, query=True, translation=True,
                                                                     worldSpace=True))), 0.5)
    stage.wait(0.3)
    moves = []
    for here, there in zip(PATH, PATH[1:]):
        step = [(b - a) / STEPS for a, b in zip(here, there)]
        moves += [step] * STEPS
    _drag(stage, view, end, moves)
    stage.wait(0.8)
    stage.say("Turn it: the head turns on its ball, the arm holding it in place")
    cmds.setToolTo("RotateSuperContext")
    _idle(0.2)
    stage.wait(0.3)
    _drag(stage, view, end, [(0.0, 0.0, TURN / STEPS)] * STEPS, rotate=True)
    stage.wait(1.0)
    run.log("posed", head=cmds.xform("LAMP_HEAD", query=True, rotation=True, worldSpace=True))
    stage.say("Rest Pose: every control back where it started")
    cmds.setToolTo("selectSuperContext")
    stage.click(ui.btn_rest, None, seconds=0.5, hold=0.1)
    _idle(0.4)
    stage.settle(0.3)
    stage.wait(2.4)


def start(work):
    run = Scenario(work, [s_setup, s_articulated_rig])
    start.keep = run
    run.start()
