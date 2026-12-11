# coding=utf-8
"""The Light Rigs demo, one GIF for its guide (``tentacle/docs/tools/light_rig.md``): the tool's features on the
example's room, in its flat look.

Off camera, two rigs go into the library (a sandbox's, never a person's): *Room*, the scene's lights as built, and
*Inspection*, a work lamp on the unit with the room's fixtures dimmed by its overrides (lights the rig does not own).
On camera: the list, each rig with its lights; **Apply** relights the room; the lamp changed in the scene, and the
footer says the scene's rig was edited since it went in; **＋** saves the change as a rig of its own; **Swap Back**
returns to Room.
"""
import os

from qtpy import QtCore, QtWidgets

from demos.maya_host import MayaHost
from demos.stage import Scenario, Stage

HOST = "maya"
Qt = QtCore.Qt

ORIGIN = (40, 40)
VIEW = (ORIGIN[0], ORIGIN[1], 1280, 720)
#: The panel floats over the viewport's top right at its own height, as a person keeps a small panel.
PANEL_WIDTH, PANEL_MARGIN = 400, 16
#: The rig the demo swaps in: a warm work lamp on the unit's front, the room's light at :data:`DIMMED` of its own.
LAMP = {"name": "INSPECT_LAMP", "type": "spot", "pos": [60, 175, 140], "aim": [0, 141, -5], "cone": 34,
        "penumbra": 8, "attrs": {"intensity": 0.6, "color": [1.0, 0.86, 0.66]}}
DIMMED = 0.12
GROUP = "LIGHT_RIG"


def s_setup(run):
    """The flat-look room, the two rigs in a sandboxed library, the viewport and the panel on the stage."""
    import maya.cmds as cmds
    import mayatk as mtk
    from uitk.testing import TestSandbox

    from demos import example

    os.environ["PYTHONTK_TEMP_ROOT"] = os.path.join(run.work, "tmp")
    TestSandbox.activate()  # the rig library is the sandbox's
    MayaHost.workspace(run.work)
    example.build_scene(look="flat")
    example.show_baked(live=True)
    camera = example.camera()
    # The room's light: its fixtures' lamps, whose level drives the room's baked light and their lenses' glow.
    fixtures = [cmds.listRelatives(s, shapes=True)[0] for s in sorted(cmds.ls("LIGHT_*_lamp", type="transform"))]
    level = cmds.createNode("multDoubleLinear")
    cmds.setAttr(level + ".input2", 1.0 / example._Lights.INTENSITY)
    cmds.connectAttr(fixtures[0] + ".intensity", level + ".input1")
    for plug in ["DIFFUSER_MAT.emission"] + [f + ".colorGain" + c for f in cmds.ls("*_baked", type="file") for c in "RGB"]:
        cmds.connectAttr(level + ".output", plug)
    cmds.group(empty=True, name=GROUP)
    rig = mtk.LightRig(group=GROUP)
    rig.save("Room", description="The room's fixtures, as built")
    inspection = {"version": 1, "host": "maya", "group": GROUP, "lights": [LAMP],
                  "existing": {s: {"intensity": round(cmds.getAttr(s + ".intensity") * DIMMED, 3)} for s in fixtures}}
    rig.apply(inspection, name="Inspection")
    rig.save("Inspection", description="A work lamp on the unit, the fixtures dimmed")
    rig.swap_back()
    run.log("rigs", names=rig.names(), applied=rig.applied(), fixtures=len(fixtures))
    view = MayaHost.viewport(VIEW, camera=camera)
    ui = MayaHost.panel("light_rig")
    header = getattr(ui, "header", None)
    if header is not None and not header.isVisible() and hasattr(header, "_apply_auto_hide_with_os_frame"):
        header._apply_auto_hide_with_os_frame()
    height = ui.sizeHint().height()
    ui.setGeometry(ORIGIN[0] + VIEW[2] - PANEL_WIDTH - PANEL_MARGIN, ORIGIN[1] + PANEL_MARGIN, PANEL_WIDTH, height)
    run.state.update(ui=ui, rig=rig)
    run.stage = Stage(os.path.join(run.work, "frames"), ORIGIN + (1280, 720), gpu_windows=[view], windows=[ui])
    run.stage.before_frame = MayaHost.refresh


def s_light_rig(run):
    import maya.cmds as cmds

    stage, ui = run.stage, run.state["ui"]
    stage.begin("light_rig", "Light Rigs")
    stage.say("Light Rigs: lighting saved as named rigs, swapped in and out of any scene")
    stage.cursor_visible = False
    stage.wait(1.2)
    stage.cursor_visible = True
    stage.say("The library: every rig with its lights; picking one only shows it")
    run.log("picked", how=stage.pick(ui.cmb000, "Inspection"), now=ui.cmb000.currentText())
    stage.wait(0.8)
    stage.say("Apply: a work lamp on the unit, and the room's own fixtures dimmed by the rig's overrides")
    stage.click(ui.b000, None, seconds=0.5, hold=0.15)
    stage.settle(0.5)
    stage.wait(1.6)
    run.log("applied", rig=run.state["rig"].applied())
    stage.say("Turn the lamp up in the scene: the panel knows its rig was edited since it went in")
    lamp = cmds.listRelatives(LAMP["name"], shapes=True)[0]
    for value in (0.9, 1.2, 1.5, 1.8):
        cmds.setAttr(lamp + ".intensity", value)
        MayaHost.idle(0.2, redraw=True)
        stage.wait(0.25)
    stage.click(ui.header.buttons["refresh"], None, seconds=0.5, hold=0.1)
    stage.settle(0.4)
    stage.wait(1.4)
    run.log("edited", footer=ui.footer.text() if hasattr(ui.footer, "text") else None)
    stage.say("+ saves it as a rig of its own, named and described")  # the caption font has no fullwidth ＋
    save = next(b for b in ui.findChildren(QtWidgets.QAbstractButton) if b.toolTip().startswith("Save the scene's rig"))
    run.fill_form({"name": "Inspection Bright", "description": "The work lamp at 1.8"})
    stage.click(save, None, seconds=0.5, hold=0.1)
    stage.settle(0.5)
    stage.wait(1.2)
    run.log("saved", names=run.state["rig"].names())
    stage.say("Swap Back returns to Room, exactly as it was")
    stage.click(ui.b001, None, seconds=0.5, hold=0.15)
    stage.settle(0.5)
    stage.wait(1.6)
    run.log("swapped_back", rig=run.state["rig"].applied())


def start(work):
    run = Scenario(work, [s_setup, s_light_rig])
    start.keep = run
    run.start()
