# coding=utf-8
"""The picture of a tool's panel, for its guide: a guide leads with its tool at work (a GIF its own scenario records)
or, where it has none, with this. A scenario opens each panel and calls :func:`take`; ``record_demos.py`` ends the run
with :func:`publish`.
"""
import os
import re
import shutil

from qtpy import QtCore, QtGui, QtTest

#: Where a panel stands while its picture is taken.
ORIGIN = (60, 60)
#: Picture pixels per panel pixel: drawn at that scale, not enlarged, so its text stays sharp on any screen.
SCALE = 2
#: The most rows of pixels a picture takes, so that a long panel stays on one screen of its page.
TALLEST = 1100
#: Real time a panel is given to lay itself out and fill before its picture.
SETTLE = 900
#: The guides each scenario's pictures are for: ``{scenario: the folder of guides}``.
GUIDES = {"panels": "tentacle/docs/tools", "app_panels": "extapps/docs/tools"}


def take(run, name, ui, size=None):
    """*ui* as it stands, settled and kept as ``<run>/stills/<name>.png``, then closed: at *size*, else its own."""
    header = getattr(ui, "header", None)
    if header is not None and not header.isVisible() and hasattr(header, "_apply_auto_hide_with_os_frame"):
        header._apply_auto_hide_with_os_frame()
    ui.adjustSize()
    size = size or (max(ui.width(), ui.sizeHint().width()), ui.sizeHint().height())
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
    picture.save(os.path.join(folder, name + ".png"), "PNG")
    run.log("still", name=name, size=[picture.width(), picture.height()])
    ui.close()
    QtTest.QTest.qWait(100)


def step(name, call, module):
    """The step of the scenario *module* that runs ``call(run)``, named for what it takes (``--steps bevel``)."""

    def run_step(run):
        call(run)

    run_step.__name__ = "s_" + name
    run_step.__module__ = module
    return run_step


def publish(demo, work, workspace):
    """Copy each of *demo*'s pictures that a guide's image names to where it names it (so a tool that has a GIF keeps
    it); the files written."""
    folder = os.path.join(workspace, *GUIDES[demo].split("/"))
    written = []
    for guide in sorted(name for name in os.listdir(folder) if name.endswith(".md")):
        with open(os.path.join(folder, guide), encoding="utf-8") as handle:
            named = re.findall(r"!\[[^\]]*\]\(([^)]+\.png)\)", handle.read())
        for target in named:
            still = os.path.join(work, "stills", os.path.basename(target))
            if os.path.isfile(still):
                at = os.path.normpath(os.path.join(folder, target))
                os.makedirs(os.path.dirname(at), exist_ok=True)
                written.append(shutil.copy(still, at))
    return written
