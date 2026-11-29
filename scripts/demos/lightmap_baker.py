# coding=utf-8
"""The Lightmap Baker demo, one GIF for its guide (``tentacle/docs/tools/lightmap_baker.md``): the example's room (flat
look) baked with Arnold at the Preview preset, its maps listed on the Manage page, then pushed to the WebXR preview,
where the maps light the room as a headset shows it.

A bake changes nothing in Maya's viewport (the engine composites the maps), so the clip ends in the preview: its page
opens in a web view on the stage, never in a browser on the person's desktop (``webbrowser`` is routed to it). The
bake is one blocking call; the footer's progress pumps Qt's loop at each object, and a timer takes a frame there.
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
PRESET, SCOPE = "preview", "Visible"
#: Stops of Arnold exposure the fixtures' spots get for the bake (``s_setup``).
BAKE_STOPS = 3.0
#: How long the page is given to load the pushed scene and draw it (s), and the orbit dragged across it after
#: (from, to: fractions of the page).
PAGE_LOAD, ORBIT = 25.0, ((0.56, 0.55), (0.49, 0.55))  # about 25 degrees: the room stays in view


def _page(run):
    """The preview's page on the stage over the viewport (``demos.page_view``), and every ``webbrowser`` open routed
    into it: never a browser on the person's desktop."""
    import webbrowser

    from demos.page_view import PageView

    page = PageView(VIEW, os.path.join(run.work, "page"))

    def open_here(url, *_args, **_kwargs):
        run.log("page", url=url)
        page.open(url)
        return True

    webbrowser.open = webbrowser.open_new = webbrowser.open_new_tab = open_here
    webbrowser.BackgroundBrowser.open = lambda _self, url, *a, **k: open_here(url)
    return page


def s_setup(run):
    """The flat-look room saved in the run's project, the viewport and the panel on the stage, the page view ready."""
    import maya.cmds as cmds
    from uitk.testing import TestSandbox

    from demos import example

    os.environ["PYTHONTK_TEMP_ROOT"] = os.path.join(run.work, "tmp")
    TestSandbox.activate()  # the panel's presets and settings are the sandbox's
    MayaHost.workspace(run.work)
    example.build_scene(look="flat")
    scene = os.path.join(run.work, "scene", "lightmap_demo.ma")
    os.makedirs(os.path.dirname(scene), exist_ok=True)
    cmds.file(rename=scene)
    # The fixtures' spots light Viewport 2.0 as they are; Arnold, which reads its own exposure, gets them 3 stops up
    # (at their own, the floor's map averaged 0.07 and the bake warned it was essentially unlit).
    for spot in cmds.ls("LIGHT_*_spot*", type="transform"):
        shape = cmds.listRelatives(spot, shapes=True, fullPath=True)[0]
        cmds.setAttr(shape + ".aiExposure", cmds.getAttr(shape + ".aiExposure") + BAKE_STOPS)
    # The preview's page opens through a camera named user_pos: the viewport's, so both show one view.
    view = MayaHost.viewport(VIEW, camera=example.camera(name="user_pos"))
    cmds.file(save=True, type="mayaAscii")
    ui = MayaHost.panel("lightmap_baker")
    header = getattr(ui, "header", None)
    if header is not None and not header.isVisible() and hasattr(header, "_apply_auto_hide_with_os_frame"):
        header._apply_auto_hide_with_os_frame()
    ui.setGeometry(*PANEL)
    page = _page(run)
    run.state.update(ui=ui, view=view, page=page)
    run.stage = Stage(os.path.join(run.work, "frames"), ORIGIN + (1280, 720), gpu_windows=[view],
                      windows=[ui, page.window])
    run.stage.before_frame = MayaHost.refresh


def _bake(run):
    """Bake Lightmaps clicked, a frame taken at each tick of its progress (the bake holds the loop between)."""
    from qtpy import QtTest

    stage, ui = run.stage, run.state["ui"]
    busy = []

    def tick():
        if busy:
            return  # a frame's own event pump fired the timer again
        busy.append(1)
        try:
            stage.frame(hold=6)
        finally:
            busy.pop()

    timer = QtCore.QTimer()
    timer.setInterval(150)
    timer.timeout.connect(tick)
    stage.glide(ui.b000, None, 0.5)
    stage.before_frame = None  # no viewport refresh while Arnold renders
    timer.start()
    stage.press(ui.b000)
    QtTest.QTest.qWait(80)
    stage.release()  # the click: the bake runs here, the timer taking its frames
    timer.stop()
    stage.before_frame = MayaHost.refresh


def s_lightmap_baker(run):
    import maya.cmds as cmds
    import mayatk as mtk

    stage, ui, page = run.stage, run.state["ui"], run.state["page"]
    stage.begin("lightmap_baker", "Lightmap Baker")
    stage.say("Lightmap Baker: the room's lighting baked with Arnold into maps the engine reads")
    stage.cursor_visible = False
    stage.wait(1.4)
    stage.cursor_visible = True
    stage.say("Pick a preset and a scope, then Bake Lightmaps")
    preset = next((ui.cmb000.itemText(i) for i in range(ui.cmb000.count())
                   if ui.cmb000.itemText(i).lower() == PRESET), None)
    run.log("presets", items=[ui.cmb000.itemText(i) for i in range(ui.cmb000.count())])
    if preset is None:
        raise RuntimeError("the Preset list has no %r" % PRESET)
    run.log("picked", preset=stage.pick(ui.cmb000, preset), scope=stage.pick(ui.cmb_scope, SCOPE))
    stage.say("Arnold bakes an atlas per material: the light, its bounce and its shadows")
    _bake(run)
    run.log("baked", footer=ui.footer.text() if hasattr(ui.footer, "text") else "")
    stage.settle(0.4)
    stage.wait(1.6)
    cmds.file(save=True)  # the maps land in the project's lightmaps folder
    stage.say("Manage: every map the scene reads, and its state")
    run.log("page", how=stage.pick(ui.cmb_page, "Manage"), maps=ui.tbl_maps.rowCount())
    stage.wait(2.2)
    stage.say("In the WebXR preview the maps light the room, as a headset or Unity shows it")
    stage.frame()
    preview = mtk.WebXrPreview()
    run.state["preview"] = preview
    preview.push(scope="visible")  # the page opens on the stage (``_page``)
    page.wait(PAGE_LOAD)
    page.refresh()
    run.log("pushed", url=getattr(preview, "url", None))
    stage.before_frame = lambda: (MayaHost.refresh(), page.refresh())
    stage.settle(0.5)
    stage.wait(1.5)
    _orbit(stage, page)
    stage.settle(0.5)
    stage.wait(1.6)
    preview.stop()
    page.close()


def _orbit(stage, page, beats=40):
    """The pointer pressed on the page and dragged across it (the viewer's orbit), relayed to the page a beat at a time."""
    from qtpy import QtCore

    window = page.window
    width, height = window.width(), window.height()
    (x0, y0), (x1, y1) = [(int(width * u), int(height * v)) for u, v in ORBIT]
    stage.glide(window, (x0, y0), 0.5)
    page.pointer("move", (x0, y0))
    page.pointer("down", (x0, y0))
    stage.buttons = Qt.LeftButton
    for beat in range(1, beats + 1):
        t = beat / float(beats)
        eased = t * t * (3.0 - 2.0 * t)
        here = (round(x0 + (x1 - x0) * eased), round(y0 + (y1 - y0) * eased))
        page.pointer("move", here)
        stage.cursor = window.mapToGlobal(QtCore.QPoint(*here))
        stage.frame()
    page.pointer("up", here)
    stage.buttons = Qt.NoButton


def start(work):
    run = Scenario(work, [s_setup, s_lightmap_baker])
    start.keep = run
    run.start()
