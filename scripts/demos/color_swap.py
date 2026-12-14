# coding=utf-8
"""The Color Swap demo, one GIF for its guide (``extapps/docs/tools/color_swap.md``): the tools' base color map (the key
tag bright green, the screwdriver's handle orange: ``example.prepare_tools``) opened, a swap added and its From picked
on the tag, which turns the app's orange with every scratch and shade kept.

A host-free app: recorded in its own hidden Qt process (``record_demos.record_in_qt``).
"""
import os

from qtpy import QtCore

from demos.stage import Scenario, Stage

HOST = "qt"
Qt = QtCore.Qt

ORIGIN = (40, 40)
WINDOW = ORIGIN + (1280, 720)


def _color_spot(path, match, name="the color"):
    """A point on the map where *match* ``(r, g, b) -> bool`` holds, in its pixels: of the spots it holds on, the solid
    one (it holds all round) nearest their middle."""
    from PIL import Image

    image = Image.open(path).convert("RGB")
    small = image.resize((image.width // 8, image.height // 8))

    def held(x, y):
        return 0 <= x < small.width and 0 <= y < small.height and match(*small.getpixel((x, y)))

    spots = [(x, y) for y in range(small.height) for x in range(small.width) if held(x, y)]
    if not spots:
        raise LookupError("no %s in %s" % (name, path))
    cx, cy = sum(x for x, _ in spots) / len(spots), sum(y for _, y in spots) / len(spots)
    solid = [(x, y) for x, y in spots if all(held(x + dx, y + dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1))]
    x, y = min(solid or spots, key=lambda p: (p[0] - cx) ** 2 + (p[1] - cy) ** 2)
    return (8 * x + 4, 8 * y + 4)


def _green_spot(path):
    """A point on the map's bright green (the key tag's ring), in its pixels: the solid green nearest the ring's middle
    (the middle itself is the tag's white label, a gray the app refuses)."""
    return _color_spot(path, lambda r, g, b: g > 140 and g > r + 60 and g > b + 60, "bright green")


def s_setup(run):
    from uitk.testing import TestSandbox

    os.environ["PYTHONTK_TEMP_ROOT"] = os.path.join(run.work, "tmp")
    TestSandbox.activate()  # the app's saved swaps and recent maps are the sandbox's
    from extapps.texture_maps.color_swap import ColorSwapUI

    ui = ColorSwapUI()
    ui.show()
    ui.setGeometry(*WINDOW)
    header = getattr(ui, "header", None)
    if header is not None and not header.isVisible() and hasattr(header, "_apply_auto_hide_with_os_frame"):
        header._apply_auto_hide_with_os_frame()
    run.state.update(ui=ui, map=os.path.join(run.work, "sourceimages", "TOOLS_BaseColor.png"))
    run.stage = Stage(os.path.join(run.work, "frames"), WINDOW, windows=[ui])


def s_color_swap(run):
    from qtpy import QtTest

    stage, ui = run.stage, run.state["ui"]
    view = ui.image_view
    stage.begin("color_swap", "Color Swap")
    stage.say("Color Swap: recolor a base color map by color pairs, its texture kept")
    stage.cursor_visible = False
    stage.wait(1.0)
    stage.cursor_visible = True
    stage.say("Open a map: its path, then Enter")
    stage.click(ui.txt000, None, seconds=0.5, hold=0.1)
    ui.txt000.setText(run.state["map"])
    stage.key(ui.txt000, Qt.Key_Return, hold=0.2)
    QtTest.QTest.qWait(400)
    stage.settle(0.6)
    stage.wait(0.8)
    stage.say("Add Swap, then click the color to move on the map: the key tag's green")
    stage.click(ui.b001, None, seconds=0.5, hold=0.2)
    from PIL import Image

    x, y = _green_spot(run.state["map"])
    # The view shows the preview (the header's size, 1024 by default), not the map: its scene is the preview's pixels.
    scale = view.image_size()[0] / Image.open(run.state["map"]).width
    at = view.mapFromScene(QtCore.QPointF(x * scale, y * scale))
    stage.click(view.viewport(), (at.x(), at.y()), seconds=0.6, hold=0.1)
    QtTest.QTest.qWait(400)  # the preview redraws once the edit settles
    stage.settle(0.6)
    run.log("picked", at=[x, y],
            footer=ui.footer.text() if hasattr(ui.footer, "text") else "")
    stage.say("Drag the line to compare: right of it, the green is the To color, each pixel's light and dark kept")
    width, height = view.image_size()
    line = view.mapFromScene(QtCore.QPointF(width * (view.wipe_position() or 0.5), height * 0.5))
    edge = view.mapFromScene(QtCore.QPointF(4.0, height * 0.5))
    port = view.viewport()
    stage.drag(port, (line.x(), line.y()), (edge.x() + 2, line.y()), seconds=1.2)
    stage.settle(0.3)
    stage.wait(1.4)
    run.log("wiped", position=view.wipe_position())
    stage.say("Zoom in: the scratches and the shading are the tag's own")
    stage.wheel(view.viewport(), (at.x(), at.y()), steps=4)
    stage.settle(0.4)
    stage.wait(1.6)


def start(work):
    run = Scenario(work, [s_setup, s_color_swap])
    start.keep = run
    run.start()
