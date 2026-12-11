# coding=utf-8
"""The Texture Combine demo, one GIF for its guide (``tentacle/docs/tools/texture_combine.md``): the example's textured
parts (the cart, the key set, the screwdriver and the printed labels) merged into one atlas and one material, in place,
on the photo look the tool is about.

The scene is built with each part keeping its own material (``build_scene(combine=False)``); on camera the parts are
selected (the panel follows the selection), the table shows each source's share and what it keeps, **Combine** runs,
and the scene reads as before while the atlas it wrote is shown beside it; then **Restore** puts every mesh back.
"""
import glob
import os

from qtpy import QtCore, QtGui, QtWidgets

from demos.maya_host import MayaHost
from demos.stage import Scenario, Stage

HOST = "maya"
Qt = QtCore.Qt

ORIGIN = (40, 40)
VIEW = (ORIGIN[0], ORIGIN[1], 760, 720)
PANEL = (ORIGIN[0] + 760, ORIGIN[1], 520, 720)
ATLAS = (ORIGIN[0] + 16, ORIGIN[1] + 16, 300, 300)  # the written atlas, over the viewport's top left
NAME = "TOOLS"


def s_setup(run):
    """The photo-look scene, its parts uncombined; the viewport and the panel on the stage."""
    from uitk.testing import TestSandbox

    from demos import example

    os.environ["PYTHONTK_TEMP_ROOT"] = os.path.join(run.work, "tmp")
    TestSandbox.activate()
    MayaHost.workspace(run.work)
    example.build_scene(look="photo", combine=False)
    example.show_baked(plain=("CART", "KEY", "SCREWDRIVER", "DECAL_*"))
    # Close on what it combines: the unit's labels and the tools on the cart's top.
    camera = example.camera(name="combine_cam", eye=(80.0, 190.0, 235.0), aim=(12.0, 118.0, 28.0), focal=35.0)
    view = MayaHost.viewport(VIEW, camera=camera)
    ui = MayaHost.panel("texture_combine")
    header = getattr(ui, "header", None)
    if header is not None and not header.isVisible() and hasattr(header, "_apply_auto_hide_with_os_frame"):
        header._apply_auto_hide_with_os_frame()
    ui.setGeometry(*PANEL)
    ui.t_name.setText(NAME)
    index = ui.cmb_atlas.findData(example.TEXTURE_SET_SIZE)
    if index >= 0:
        ui.cmb_atlas.setCurrentIndex(index)
    run.state.update(ui=ui, view=view)
    run.stage = Stage(os.path.join(run.work, "frames"), ORIGIN + (1280, 720), gpu_windows=[view], windows=[ui])
    run.stage.before_frame = MayaHost.refresh


def _textures_loaded(*_args, seconds=2.0):
    """Let the viewport load the scene's maps (Maya streams them over its idle time), no frame taken meanwhile."""
    MayaHost.idle(seconds, redraw=True)


def _atlas_window(run):
    """The Base Color map the combine wrote, shown as an image over the viewport (the file itself, scaled)."""
    # The combine's own folder: the tools' source map, under sourceimages, carries the same name.
    found = sorted(glob.glob(os.path.join(run.work, "sourceimages", "uv_transfer", NAME + "_BaseColor.png")))
    run.log("atlas", found=[os.path.relpath(f, run.work) for f in found])
    if not found:
        return None
    label = QtWidgets.QLabel()
    label.setWindowFlags(Qt.Window | Qt.FramelessWindowHint)
    label.setStyleSheet("background:#1e1e1e; border:2px solid #555;")
    pixmap = QtGui.QPixmap(found[-1]).scaled(ATLAS[2] - 4, ATLAS[3] - 4, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    label.setPixmap(pixmap)
    label.setAlignment(Qt.AlignCenter)
    label.setGeometry(*ATLAS)
    label.show()
    return label


def s_texture_combine(run):
    import maya.cmds as cmds

    stage, ui, view = run.stage, run.state["ui"], run.state["view"]
    parts = ["CART", "KEY", "SCREWDRIVER"] + sorted(cmds.ls("DECAL_*", type="transform") or [])
    _textures_loaded()  # the viewport draws its maps before the first frame (a gray door otherwise)
    stage.begin("texture_combine", "Texture Combine")
    stage.say("Texture Combine: several materials merged into one atlas and one material, in place")
    stage.cursor_visible = False
    stage.wait(1.2)
    stage.cursor_visible = True
    stage.say("Select the meshes: the table shows each source's share of the atlas and what it keeps")
    stage.glide(view, (view.width() // 2, view.height() // 2), 0.5)
    cmds.select(parts)  # the viewport's selection, which the panel follows
    MayaHost.idle(0.1)  # Maya delivers SelectionChanged from its idle queue, which a step holds
    stage.settle(0.6)
    slots = MayaHost._mm.sb.get_slots_instance(ui)
    if not ui.tbl_sources.rowCount() > 1 and hasattr(slots, "_follow_selection"):
        slots._follow_selection()  # the panel's own follow, its event not delivered while a step runs
        run.log("follow", how="called: SelectionChanged not delivered while the step held Maya's loop")
    stage.settle(0.6)
    stage.glide(ui.tbl_sources, (ui.tbl_sources.width() // 2, 40), 0.5)
    stage.wait(1.6)
    run.log("sources", rows=ui.tbl_sources.rowCount() if hasattr(ui.tbl_sources, "rowCount") else None,
            footer=ui.footer.text() if hasattr(ui.footer, "text") else "")
    stage.say("Combine: one atlas and one material; the meshes keep their geometry and their look")
    # Connected after the panel's own: it runs once the combine returns, before the release's frame, while Maya
    # reloads the viewport's maps for the new material (a gray label otherwise).
    ui.b000.clicked.connect(_textures_loaded)
    try:
        stage.click(ui.b000, None, seconds=0.5, hold=0.15)  # blocks while it bakes the maps: the clip cuts to its end
    finally:
        ui.b000.clicked.disconnect(_textures_loaded)
    cmds.select(clear=True)
    stage.settle(0.5)
    stage.wait(1.4)
    materials = sorted({m for p in parts for s in (cmds.listRelatives(p, shapes=True, fullPath=True) or [])
                        for sg in (cmds.listConnections(s, type="shadingEngine") or [])
                        for m in (cmds.listConnections(sg + ".surfaceShader") or [])})
    run.log("combined", materials=materials, footer=ui.footer.text() if hasattr(ui.footer, "text") else "")
    atlas = _atlas_window(run)
    if atlas is not None:
        stage.add(atlas)
        stage.say("The atlas it wrote: every source's islands in one 0-1 layout")
        stage.glide(atlas, (ATLAS[2] // 2, ATLAS[3] // 2), 0.5)
        stage.wait(2.0)
        stage.windows.remove(atlas)
        atlas.close()
    stage.say("Restore puts every mesh back, its UVs and its materials; the atlas stays on disk")
    restore = next(b for b in ui.findChildren(QtWidgets.QAbstractButton)
                   if b.toolTip().startswith("Restore the original UVs"))
    run.hold_dialog("OK", 1.6)  # its report: what came back, and that Ctrl+Z undoes it
    stage.click(restore, None, seconds=0.5, hold=0.1)
    _textures_loaded(seconds=1.5)  # the original maps load again before the next frame
    stage.settle(0.4)
    stage.wait(1.4)
    restored = sorted({m for p in parts for s in (cmds.listRelatives(p, shapes=True, fullPath=True) or [])
                       for sg in (cmds.listConnections(s, type="shadingEngine") or [])
                       for m in (cmds.listConnections(sg + ".surfaceShader") or [])})
    run.log("restored", materials=restored)


def start(work):
    run = Scenario(work, [s_setup, s_texture_combine])
    start.keep = run
    run.start()
