# coding=utf-8
"""The picture of every tool's panel, for its guide (``tentacle/docs/tools/images/<tool>.png``): each panel tentacle
declares, opened in turn over the example's room and kept as it stands, alone.

A guide leads with its tool at work (a GIF its own scenario records) or, where it has none, with this picture of its
panel. Nothing is clicked: what a panel shows is what the scene holds (:func:`s_setup` gives it lights, shots,
textures and a stored clip), so one run brings every picture up to date::

    python m3trik/scripts/record_demos.py panels              # every panel, into <run>/stills
    python m3trik/scripts/record_demos.py panels --steps bevel,snap

A picture is copied into the docs only where the guide's own image names it (:func:`publish`), so a tool that has a
GIF keeps it.
"""
import os
import shutil

from qtpy import QtCore, QtGui, QtTest

from demos import WORKSPACE
from demos.maya_host import MayaHost
from demos.stage import Scenario

HOST = "maya"
#: Where a panel stands while its picture is taken.
ORIGIN = (60, 60)
#: Picture pixels per panel pixel: drawn at that scale, not enlarged, so its text stays sharp on any screen.
SCALE = 2
#: The most rows of pixels a picture takes, so that a long panel stays on one screen of its page.
TALLEST = 1100
#: A panel's size where its own (``sizeHint``) reads badly: a table needs room for its columns.
SIZES = {
    "channels": (460, 420),
    "reference_manager": (720, 420),
    "texture_path_editor": (860, 420),
    "workspaces": (720, 420),
    "hierarchy_sync": (760, 520),
    "audio_clips": (560, 360),
    "shots": (420, 520),
}
#: What is selected as a panel opens: the objects of the example its table or fields read.
SELECT = {"channels": "DOOR"}
#: The row a panel's own combo stands on, where the one it opens on shows little: ``{tool: (widget, row's text)}``.
ROWS = {"channels": ("cmb000", "Keyable"), "dcc_bridge": ("cmb000", "import (send_to)")}
#: Real time a panel is given to lay itself out and fill before its picture.
SETTLE = 900


def tools():
    """Every tool tentacle declares, in its list's order."""
    from tentacle.slots.tools import CATEGORIES

    return [row if isinstance(row, str) else row[0] for rows in CATEGORIES.values() for row in rows]


def s_setup(run):
    """The example as its Shot Manifest builds it (shots, narration, keys, textures), saved in the run's own workspace
    with one clip parked, the saved settings a sandbox's."""
    import maya.cmds as cmds
    import mayatk as mtk
    from uitk.testing import TestSandbox

    os.environ["PYTHONTK_TEMP_ROOT"] = os.path.join(run.work, "tmp")
    TestSandbox.activate()  # no person's saved values in a picture, and none of this run's saved for a person
    made = MayaHost.build_example(run.work)
    made["ui"].close()
    shots = made["shots"]
    mtk.KeyStash.active().stash(objects=["FILTER"], time_range=(shots[0][1], shots[-1][2]), label="Filter out")
    scene = cmds.file(save=True, type="mayaAscii")
    for name in ("filter", "service_unit", "tool_cart"):  # the scenes a file list shows
        shutil.copy(scene, os.path.join(os.path.dirname(scene), name + ".ma"))
    run.log("tools", names=tools(), scene=scene)


def capture(run, tool):
    """*tool*'s panel opened, settled and kept as ``<run>/stills/<tool>.png``, then closed."""
    import maya.cmds as cmds

    chosen = cmds.ls(SELECT[tool], type="transform") if tool in SELECT else []
    cmds.select(chosen) if chosen else cmds.select(clear=True)
    ui = MayaHost.panel(tool)
    header = getattr(ui, "header", None)
    if header is not None and not header.isVisible() and hasattr(header, "_apply_auto_hide_with_os_frame"):
        header._apply_auto_hide_with_os_frame()
    if tool in ROWS:
        widget, text = ROWS[tool]
        combo = getattr(ui, widget)
        run.log("row", tool=tool, rows=[combo.itemText(i) for i in range(combo.count())])
        combo.setCurrentIndex(max(0, combo.findText(text)))
    ui.adjustSize()
    size = SIZES.get(tool) or (max(ui.width(), ui.sizeHint().width()), ui.sizeHint().height())
    ui.setGeometry(*(ORIGIN + tuple(size)))
    QtTest.QTest.qWait(SETTLE)
    picture = QtGui.QPixmap(ui.size() * SCALE)
    picture.setDevicePixelRatio(SCALE)
    picture.fill(QtGui.QColor(38, 38, 38))
    ui.render(picture)
    folder = os.path.join(run.work, "stills")
    os.makedirs(folder, exist_ok=True)
    if picture.height() > TALLEST:
        picture = picture.scaledToHeight(TALLEST, QtCore.Qt.SmoothTransformation)
    picture.save(os.path.join(folder, tool + ".png"), "PNG")
    run.log("still", tool=tool, size=[picture.width(), picture.height()])
    ui.close()
    QtTest.QTest.qWait(100)


def publish(work, workspace=WORKSPACE):
    """Copy each picture a guide's own image line names into the docs; the files written."""
    written = []
    docs = os.path.join(workspace, "tentacle", "docs", "tools")
    folder = os.path.join(work, "stills")
    for name in sorted(os.listdir(folder)):
        guide = os.path.join(docs, name[:-4] + ".md")
        if not os.path.isfile(guide):
            continue
        with open(guide, encoding="utf-8") as handle:
            if "](images/%s)" % name not in handle.read():
                continue
        written.append(shutil.copy(os.path.join(folder, name), os.path.join(docs, "images", name)))
    return written


def step(tool):
    """The step that captures *tool*, named for it (``--steps bevel``)."""

    def run_step(run):
        capture(run, tool)

    run_step.__name__ = "s_" + tool
    run_step.__module__ = __name__
    return run_step


def start(work):
    global _run  # the run outlives this call: its timers belong to it
    _run = Scenario(work, [s_setup] + [step(tool) for tool in tools()])
    _run.start()
