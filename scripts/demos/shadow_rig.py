# coding=utf-8
"""The Shadow Rig demo, one GIF for its guide (``tentacle/docs/tools/shadow_rig.md``): the cart given a projected
shadow on the example's flat look, its source moved lower and aside so the shadow stretches, then committed.
"""
import os

from qtpy import QtCore, QtTest

from demos.maya_host import MayaHost
from demos.stage import Scenario, Stage

HOST = "maya"
Qt = QtCore.Qt

ORIGIN = (40, 40)
VIEW = (ORIGIN[0], ORIGIN[1], 800, 720)
PANEL = (ORIGIN[0] + 800, ORIGIN[1], 480, 720)
#: The source's path: overhead to lower and to the side (cm, world), in a few steps the silhouette redraws at. It ends
#: where the stretch reads and the shadow still shows: the rig fades a shadow as it stretches, and a swing out to
#: (145, 212, 138) faded it to nothing on camera (its plane there, 3 m long).
PATH = [(40.0, 260.0, 80.0), (55.0, 256.0, 88.0), (70.0, 251.0, 96.0), (85.0, 246.0, 104.0)]


def s_setup(run):
    """The flat-look scene, a camera on the cart and the floor round it, the panel on the stage."""
    from uitk.testing import TestSandbox

    from demos import example

    os.environ["PYTHONTK_TEMP_ROOT"] = os.path.join(run.work, "tmp")
    TestSandbox.activate()
    MayaHost.workspace(run.work)
    example.build_scene(look="flat")
    at = example.CART_AT
    camera = example.camera(name="shadow_cam", eye=(at[0] - 150.0, 210.0, at[2] + 260.0),
                            aim=(at[0] + 20.0, 35.0, at[2]), focal=32.0)
    view = MayaHost.viewport(VIEW, camera=camera)
    ui = MayaHost.panel("shadow_rig")
    header = getattr(ui, "header", None)
    if header is not None and not header.isVisible() and hasattr(header, "_apply_auto_hide_with_os_frame"):
        header._apply_auto_hide_with_os_frame()
    ui.setGeometry(*PANEL)
    run.state.update(ui=ui, view=view)
    run.stage = Stage(os.path.join(run.work, "frames"), ORIGIN + (1280, 720), gpu_windows=[view], windows=[ui])
    run.stage.before_frame = MayaHost.refresh


def _idle(seconds):
    """Let Maya's idle queue run (its scene events, a debounced redraw), no frame taken."""
    import maya.utils

    for _ in range(max(1, int(seconds / 0.1))):
        maya.utils.processIdleEvents()
        QtTest.QTest.qWait(100)


def s_shadow_rig(run):
    import maya.cmds as cmds

    stage, ui, view = run.stage, run.state["ui"], run.state["view"]
    stage.begin("shadow_rig", "Shadow Rig")
    stage.say("Shadow Rig: a projected shadow that plays in a game engine")
    stage.cursor_visible = False
    stage.wait(1.0)
    stage.cursor_visible = True
    stage.say("Select the cart and turn on Preview: its shadow builds live, with a source to move")
    stage.glide(view, (view.width() // 2, view.height() // 2 + 60), 0.5)
    cmds.select("CART")
    _idle(0.3)
    # On its box: a check box toggles from its indicator and label, not the empty width it spans.
    stage.click(ui.chk_preview, (12, ui.chk_preview.height() // 2), seconds=0.5, hold=0.1)
    run.log("preview", checked=ui.chk_preview.isChecked())
    _idle(1.0)
    stage.settle(0.5)
    stage.wait(1.0)
    source = ui.txt_source.text().split(",")[0].strip()
    run.log("built", source=source, exists=bool(source) and cmds.objExists(source),
            planes=cmds.ls("*shadow*", type="transform")[:8], footer=ui.footer.text() if hasattr(ui.footer, "text") else "")
    if source and cmds.objExists(source):
        stage.say("Move the source lower and aside: the shadow stretches, its silhouette redrawn as it goes")
        for at in PATH:
            cmds.xform(source, translation=at, worldSpace=True)
            _idle(0.6)  # Follow Source redraws the silhouette once the move settles
            stage.settle(0.3)
        stage.wait(0.8)
    stage.say("Create Shadow commits it; the Scene Exporter carries it to the engine")
    stage.click(ui.b000, None, seconds=0.5, hold=0.1)
    _idle(0.8)
    stage.settle(0.4)
    stage.wait(1.4)
    run.log("committed", planes=cmds.ls("*_shadow*", type="transform"))


def start(work):
    run = Scenario(work, [s_setup, s_shadow_rig])
    start.keep = run
    run.start()
