# coding=utf-8
"""The WebXR Preview demo, one GIF for its guide (``extapps/docs/tools/webxr_preview.md``): the panel opened from Maya as
tentacle opens it, the example's room (flat look, its lightmaps baked off camera) pushed to the live page, orbited,
then changed in Maya and pushed again, the open page swapping to the new version.

The page is rendered by a headless Edge and shown on the stage (``demos.page_view``), every ``webbrowser`` open routed
there: never a browser on the person's desktop.
"""
import os

from qtpy import QtCore

from demos.maya_host import MayaHost
from demos.stage import Scenario, Stage

HOST = "maya"
Qt = QtCore.Qt

ORIGIN = (40, 40)
VIEW = (ORIGIN[0], ORIGIN[1], 760, 720)
PANEL = (ORIGIN[0] + 760, ORIGIN[1], 520, 720)
SOURCE = "Visible Only"
#: How long a push is given to reach the page and draw (s); the orbit dragged across the page after (from, to:
#: fractions of it; about 25 degrees).
PAGE_LOAD, ORBIT = 25.0, ((0.56, 0.55), (0.49, 0.55))
#: The door opened between the two pushes: its rotateY (``example.animate`` opens it to -112), in steps.
DOOR_OPEN, DOOR_STEPS = -112.0, 16


def s_setup(run):
    """The flat-look room with its lightmaps baked (off camera), the viewport and the hosted panel on the stage."""
    import maya.cmds as cmds
    import mayatk as mtk
    from uitk.testing import TestSandbox

    from demos import example
    from demos.page_view import PageView

    os.environ["PYTHONTK_TEMP_ROOT"] = os.path.join(run.work, "tmp")
    TestSandbox.activate()
    MayaHost.workspace(run.work)
    example.build_scene(look="flat")
    os.makedirs(os.path.join(run.work, "scene"), exist_ok=True)
    cmds.file(rename=os.path.join(run.work, "scene", "webxr_demo.ma"))
    view = MayaHost.viewport(VIEW, camera=example.camera(name="user_pos"))  # the page opens through user_pos
    # The door swings open on camera: a part that moves is left out of a bake, and the room's probe lights it. Baked
    # closed, the door's inside was black and streaked as it opened, and the cabinet behind it dark.
    out = ("DOOR",) + tuple(example.LED_START)
    baked = example.bake_lightmaps(objects=example.parts(out), out=out)
    run.log("baked", maps=len(baked.maps), verdict=baked.verdict, probe=baked.probe)
    cmds.file(save=True, type="mayaAscii")  # its maps and its probe are the scene's from here
    example.show_baked(result=baked)
    ui = MayaHost.app("webxr_preview", engine=mtk.WebXrPreview, rect=PANEL)
    page = PageView(VIEW, os.path.join(run.work, "page")).route_browser(lambda url: run.log("page", url=url))
    run.state.update(ui=ui, view=view, page=page)
    run.stage = Stage(os.path.join(run.work, "frames"), ORIGIN + (1280, 720), gpu_windows=[view],
                      windows=[ui, page.window])
    run.stage.before_frame = MayaHost.refresh


def _showing(stage, page):
    """Frames from here read the page too."""
    stage.before_frame = lambda: (MayaHost.refresh(), page.refresh() if page.window.isVisible() else None)


def _push(stage, ui):
    """*Push to Preview* clicked: the scene's own materials go out, the viewport holding the picture it shows."""
    import maya.cmds as cmds

    from demos import example

    cmds.refresh(suspend=True)
    example.wear_baked(False)
    try:
        stage.click(ui.b000, None, seconds=0.5, hold=0.1)
    finally:
        example.wear_baked(True)
        cmds.refresh(suspend=False)


def s_webxr_preview(run):
    import maya.cmds as cmds

    stage, ui, page = run.stage, run.state["ui"], run.state["page"]
    stage.begin("webxr_preview", "WebXR Preview")
    stage.say("WebXR Preview: the scene on a live page that any browser or headset opens")
    stage.cursor_visible = False
    stage.wait(1.4)
    stage.cursor_visible = True
    stage.say("Pick the Source, then Push to Preview: a tab opens on the scene, lightmaps and all")
    run.log("source", how=stage.pick(ui.cmb000, SOURCE), items=[ui.cmb000.itemText(i) for i in range(ui.cmb000.count())])
    _push(stage, ui)
    page.wait(PAGE_LOAD)
    _showing(stage, page)
    stage.settle(0.5)
    stage.wait(1.6)
    page.drag(stage, *ORBIT)
    stage.wait(1.0)
    stage.say("Change the scene, push again: the open page swaps to the new version, no reload")
    page.window.hide()
    stage.wait(0.6)
    for step in range(1, DOOR_STEPS + 1):
        cmds.setAttr("DOOR.rotateY", DOOR_OPEN * step / DOOR_STEPS)
        stage.frame()
    stage.wait(0.6)
    _push(stage, ui)
    page.wait(8.0)  # the page polls, then swaps the model in
    page.window.show()
    stage.settle(0.5)
    stage.wait(2.4)
    run.log("pushed", footer=ui.footer.text() if hasattr(ui.footer, "text") else "")
    preview = getattr(ui.slots, "engine", None)
    if preview is not None and hasattr(preview, "stop"):
        try:
            preview().stop()
        except Exception as error:  # noqa: BLE001 -- the run ends either way
            run.log("stop", error=str(error))
    page.close()


def start(work):
    run = Scenario(work, [s_setup, s_webxr_preview])
    start.keep = run
    run.start()
