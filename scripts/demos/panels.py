# coding=utf-8
"""The picture of every tentacle panel, for its guide (``tentacle/docs/tools/images/<tool>.png``: :mod:`demos.stills`):
each panel tentacle declares, opened in turn over the example's room and kept as it stands, alone.

Nothing is clicked: what a panel shows is what the scene holds (:func:`s_setup` gives it lights, shots, textures and a
stored clip), so one run brings every picture up to date::

    python m3trik/scripts/record_demos.py panels                      # every panel, into the guides that show one
    python m3trik/scripts/record_demos.py panels --steps bevel,snap   # these, into <run>/stills, to look at
"""
import os
import shutil

from demos import stills
from demos.maya_host import MayaHost
from demos.stage import Scenario

HOST = "maya"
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
    """*tool*'s panel opened and kept."""
    import maya.cmds as cmds

    chosen = cmds.ls(SELECT[tool], type="transform") if tool in SELECT else []
    cmds.select(chosen) if chosen else cmds.select(clear=True)
    ui = MayaHost.panel(tool)
    if tool in ROWS:
        widget, text = ROWS[tool]
        combo = getattr(ui, widget)
        run.log("row", tool=tool, rows=[combo.itemText(i) for i in range(combo.count())])
        combo.setCurrentIndex(max(0, combo.findText(text)))
    stills.take(run, tool, ui, SIZES.get(tool))


def start(work):
    global _run  # the run outlives this call: its timers belong to it
    steps = [stills.step(tool, lambda run, tool=tool: capture(run, tool), __name__) for tool in tools()]
    _run = Scenario(work, [s_setup] + steps)
    _run.start()
