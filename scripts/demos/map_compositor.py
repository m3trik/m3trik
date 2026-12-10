# coding=utf-8
"""The Map Compositor demo, one GIF for its guide (``extapps/docs/tools/map_compositor.md``): two texture sets that share
one UV layout, each painted on its own islands, merged into one set, map type by map type.

The two sets are the tools' maps (``example.prepare_tools``) split into halves of the layout, each half's set
transparent where the other's islands are, as a painting tool exports texture sets. A host-free app: recorded in its
own hidden Qt process (``record_demos.record_in_qt``).
"""
import os

from qtpy import QtCore, QtGui, QtWidgets

from demos.stage import Scenario, Stage

HOST = "qt"
Qt = QtCore.Qt

ORIGIN = (40, 40)
PANEL = (ORIGIN[0], ORIGIN[1], 560, 720)
STRIP = (ORIGIN[0] + 580, ORIGIN[1] + 150, 700, 280)  # the sets and the result, beside the panel
MAPS = ("BaseColor", "Normal", "Roughness", "Metallic")
NAME = "TOOLS"


#: The layout's islands: a GRID x GRID of cells, each inset by GUTTER of its size (transparent between, as an export
#: with transparent padding leaves it), the cells alternating between the two sets. A set painted edge to edge has no
#: background to mark its islands' edges, and the compositor refuses it (the tools' own map is so painted).
GRID, GUTTER = 4, 0.07


def _sets(work):
    """The two texture sets, written under ``<work>/sets``: each map of the tools' set cut into the grid's islands,
    SET_A painted on one checker of them and SET_B on the other, transparent elsewhere. Returns the folder."""
    from PIL import Image

    source, folder = os.path.join(work, "sourceimages"), os.path.join(work, "sets")
    os.makedirs(folder, exist_ok=True)
    for kind in MAPS:
        image = Image.open(os.path.join(source, "TOOLS_%s.png" % kind)).convert("RGBA")
        cell_w, cell_h = image.width / GRID, image.height / GRID
        masks = {"SET_A": Image.new("L", image.size, 0), "SET_B": Image.new("L", image.size, 0)}
        for row in range(GRID):
            for col in range(GRID):
                inset_w, inset_h = cell_w * GUTTER, cell_h * GUTTER
                box = (int(col * cell_w + inset_w), int(row * cell_h + inset_h),
                       int((col + 1) * cell_w - inset_w), int((row + 1) * cell_h - inset_h))
                masks["SET_A" if (row + col) % 2 == 0 else "SET_B"].paste(255, box)
        for name, alpha in masks.items():
            out = image.copy()
            out.putalpha(alpha)
            out.save(os.path.join(folder, "%s_%s.png" % (name, kind)))
    return folder


def _thumb(path, size):
    pixmap = QtGui.QPixmap(path).scaled(size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    checker = QtGui.QPixmap(size, size)
    checker.fill(QtGui.QColor(60, 60, 60))
    painter = QtGui.QPainter(checker)
    for y in range(0, size, 16):
        for x in range(0, size, 16):
            if (x // 16 + y // 16) % 2:
                painter.fillRect(x, y, 16, 16, QtGui.QColor(80, 80, 80))
    painter.drawPixmap((size - pixmap.width()) // 2, (size - pixmap.height()) // 2, pixmap)
    painter.end()
    return checker


def _strip(paths_and_labels):
    """A window holding each image (on a checker, so a set's transparency shows) over its label."""
    window = QtWidgets.QWidget()
    window.setWindowFlags(Qt.Window | Qt.FramelessWindowHint)
    window.setStyleSheet("background:#262626; color:#d8d8d8; font-size:13px;")
    row = QtWidgets.QHBoxLayout(window)
    size = (STRIP[2] - 80) // 3
    for i, (path, label) in enumerate(paths_and_labels):
        column = QtWidgets.QVBoxLayout()
        image = QtWidgets.QLabel()
        image.setPixmap(_thumb(path, size))
        column.addWidget(image)
        text = QtWidgets.QLabel(label)
        text.setAlignment(Qt.AlignCenter)
        column.addWidget(text)
        row.addLayout(column)
        if i == 1:
            arrow = QtWidgets.QLabel("→")
            arrow.setStyleSheet("font-size:26px;")
            row.addWidget(arrow)
    window.setGeometry(*STRIP)
    return window


def s_setup(run):
    from uitk.testing import TestSandbox

    os.environ["PYTHONTK_TEMP_ROOT"] = os.path.join(run.work, "tmp")
    TestSandbox.activate()
    from extapps.texture_maps.compositor import CompositorUI

    sets = _sets(run.work)
    out = os.path.join(run.work, "combined")
    os.makedirs(out, exist_ok=True)
    ui = CompositorUI()
    ui.show()
    ui.setGeometry(*PANEL)
    header = getattr(ui, "header", None)
    if header is not None and not header.isVisible() and hasattr(header, "_apply_auto_hide_with_os_frame"):
        header._apply_auto_hide_with_os_frame()
    run.state.update(ui=ui, sets=sets, out=out)
    run.stage = Stage(os.path.join(run.work, "frames"), ORIGIN + (1280, 720), windows=[ui])


def _type_into(stage, field, text):
    stage.click(field, None, seconds=0.45, hold=0.05)
    field.setText(text)
    field.editingFinished.emit()
    stage.wait(0.4)


def s_map_compositor(run):
    from qtpy import QtTest

    stage, ui = run.stage, run.state["ui"]
    sets, out = run.state["sets"], run.state["out"]
    shown = stage.add(_strip([(os.path.join(sets, "SET_A_BaseColor.png"), "SET_A"),
                              (os.path.join(sets, "SET_B_BaseColor.png"), "SET_B")]))
    shown.show()
    stage.begin("map_compositor", "Map Compositor")
    stage.say("Map Compositor: texture sets that share one UV layout, each painted on its own islands")
    stage.cursor_visible = False
    stage.wait(1.6)
    stage.cursor_visible = True
    stage.say("Set the source (their maps), the destination and a name")
    _type_into(stage, ui.txt000, sets)
    _type_into(stage, ui.txt001, out)
    _type_into(stage, ui.txt002, NAME)
    stage.say("Combine Maps: one set, map type by map type")
    button = next(b for b in ui.findChildren(QtWidgets.QPushButton) if b.text() == "Combine Maps")
    stage.click(button, None, seconds=0.5, hold=0.1)
    QtTest.QTest.qWait(300)
    stage.settle(0.6)
    stage.wait(1.0)
    written = sorted(f for f in os.listdir(out) if f.lower().endswith((".png", ".tga", ".jpg")))
    run.log("combined", written=written)
    result = next((os.path.join(out, f) for f in written if "basecolor" in f.lower().replace("_", "")), None)
    if result is not None:
        shown.hide()
        merged = stage.add(_strip([(os.path.join(sets, "SET_A_BaseColor.png"), "SET_A"),
                                   (os.path.join(sets, "SET_B_BaseColor.png"), "SET_B")]))
        merged.layout().addLayout(QtWidgets.QVBoxLayout())
        column = merged.layout().itemAt(merged.layout().count() - 1).layout()
        image = QtWidgets.QLabel()
        image.setPixmap(_thumb(result, (STRIP[2] - 80) // 3))
        column.addWidget(image)
        label = QtWidgets.QLabel(os.path.basename(result))
        label.setAlignment(Qt.AlignCenter)
        column.addWidget(label)
        merged.show()
        stage.say("Its Base Color: both sets' islands in one map, as every other map type")
        stage.wait(2.2)


def start(work):
    run = Scenario(work, [s_setup, s_map_compositor])
    start.keep = run
    run.start()
