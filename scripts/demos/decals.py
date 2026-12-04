# coding=utf-8
"""The example unit's printed decals: each label's image, drawn here and placed by ``example._Decals``.

The models carry a white plate where each label goes, its print stood in for by bars (``example_models``): a decal lies
just in front of it, with print a person reads. Drawn with Pillow by the launcher (``record_demos.prepare_example``),
before the host starts, into the run's ``sourceimages``, at a print's resolution for its size. Generic text, no brand,
no conformity mark: the unit is no real product.
"""
import os

from PIL import Image, ImageDraw, ImageFont

#: The decals: ``name: (width, height)`` in centimeters; :func:`write` draws each with its ``_draw_<name>``.
SIZES = {
    "door_label": (24.0, 10.0),
    "hazard": (9.0, 9.0),
    "service_card": (30.0, 40.0),
    "controller_label": (7.0, 3.6),
    "legend_fault": (2.4, 0.5),
    "legend_ok": (2.4, 0.5),
    "rating_plate": (18.0, 12.0),
    "cartridge_label": (5.6, 1.9),
}
#: Pixels a centimeter: a label read from a step away (40), a legend under a light read from close up (240).
DENSITY = {"legend_fault": 240, "legend_ok": 240, "controller_label": 120, "cartridge_label": 160}
INK, PAPER, YELLOW, PLATE = (24, 24, 26), (242, 240, 234), (247, 196, 0), (214, 217, 220)


def _font(size, bold=False):
    for name in (("arialbd.ttf", "seguisb.ttf") if bold else ("arial.ttf", "segoeui.ttf")):
        try:
            return ImageFont.truetype(name, max(6, int(size)))
        except OSError:
            continue
    return ImageFont.load_default()


class _Sheet:
    """One decal's canvas in centimeters: text, lines and boxes placed by their size on the label."""

    def __init__(self, size, density, paper):
        self.cm = density
        self.image = Image.new("RGB", (int(size[0] * density), int(size[1] * density)), paper)
        self.pen = ImageDraw.Draw(self.image)

    def px(self, cm):
        return int(round(cm * self.cm))

    def text(self, x, y, words, height, bold=False, fill=INK, anchor="la", width=None):
        """*words* at (*x*, *y*), *height* cm tall, made smaller where they would run wider than *width* cm."""
        font = _font(self.px(height), bold)
        while width and font.size > 6 and self.pen.textlength(words, font=font) > self.px(width):
            font = _font(font.size - 1, bold)
        self.pen.text((self.px(x), self.px(y)), words, font=font, fill=fill, anchor=anchor)

    def box(self, x0, y0, x1, y1, fill=None, outline=None, width=0.0):
        self.pen.rectangle((self.px(x0), self.px(y0), self.px(x1), self.px(y1)), fill=fill, outline=outline,
                           width=max(1, self.px(width)) if outline else 0)

    def triangle(self, cx, cy, side, fill, outline=None, width=0.0):
        h = side * 3 ** 0.5 / 2.0
        points = [(self.px(cx), self.px(cy - h * 2 / 3)), (self.px(cx - side / 2), self.px(cy + h / 3)),
                  (self.px(cx + side / 2), self.px(cy + h / 3))]
        self.pen.polygon(points, fill=fill, outline=outline, width=max(1, self.px(width)) if outline else 0)


def _hazard_symbol(sheet, cx, cy, side):
    """The general warning sign: a yellow triangle, its black rim, its exclamation mark."""
    sheet.triangle(cx, cy, side, INK)
    sheet.triangle(cx, cy + side * 0.035, side * 0.78, YELLOW)
    sheet.box(cx - side * 0.045, cy - side * 0.26, cx + side * 0.045, cy + side * 0.06, fill=INK)
    sheet.box(cx - side * 0.05, cy + side * 0.12, cx + side * 0.05, cy + side * 0.21, fill=INK)


def _draw_door_label(sheet, w, h):
    sheet.box(0.25, 0.25, w - 0.25, h - 0.25, outline=INK, width=0.08)
    sheet.box(0.25, 0.25, w - 0.25, 2.4, fill=INK)
    sheet.text(w / 2, 1.33, "FILTER ACCESS PANEL", 1.25, bold=True, fill=PAPER, anchor="mm")
    for row, line in enumerate(("Isolate the supply before opening.",
                                "Replace the filter cartridge every 6 months.",
                                "Fit cartridge FC-400 with its gasket, flange out.")):
        sheet.text(0.9, 3.4 + row * 1.6, line, 0.95)
    sheet.text(0.9, h - 1.3, "SV-1  Rev C", 0.6, fill=(90, 90, 92))
    sheet.text(w - 0.9, h - 1.3, "See service card inside", 0.6, fill=(90, 90, 92), anchor="ra")


def _draw_hazard(sheet, w, h):
    sheet.box(0.15, 0.15, w - 0.15, h - 0.15, outline=INK, width=0.12)
    _hazard_symbol(sheet, w / 2, h * 0.45, w * 0.66)  # its tip clear of the rim
    sheet.text(w / 2, h - 1.2, "CAUTION", 1.15, bold=True, anchor="mm")


def _draw_service_card(sheet, w, h):
    sheet.box(0.4, 0.4, w - 0.4, h - 0.4, outline=INK, width=0.1)
    sheet.text(w / 2, 2.4, "FILTER REPLACEMENT", 1.9, bold=True, anchor="mm")
    sheet.box(1.2, 3.8, w - 1.2, 3.9, fill=INK)
    # The diagram: the unit's front, the filter in it, the way it comes out.
    sheet.box(4.0, 5.2, 17.0, 18.5, outline=INK, width=0.12)
    sheet.pen.ellipse((sheet.px(7.2), sheet.px(8.4), sheet.px(13.8), sheet.px(15.0)), outline=INK, width=sheet.px(0.12))
    for x, y in ((7.6, 8.8), (13.4, 8.8), (7.6, 14.6), (13.4, 14.6)):
        sheet.pen.ellipse((sheet.px(x - 0.25), sheet.px(y - 0.25), sheet.px(x + 0.25), sheet.px(y + 0.25)), fill=INK)
    sheet.box(18.2, 11.55, 24.0, 11.95, fill=INK)
    sheet.pen.polygon([(sheet.px(24.0), sheet.px(10.7)), (sheet.px(26.0), sheet.px(11.75)), (sheet.px(24.0), sheet.px(12.8))],
                      fill=INK)
    sheet.text(21.2, 10.0, "OUT", 0.9, bold=True, anchor="mm")
    steps = ("Isolate the supply.",
             "Back out the four screws; keep them.",
             "Slide the old filter out of its slot.",
             "Fit the new filter, gasket behind its flange.",
             "Check the status lights: green, the fault cleared.")
    for row, line in enumerate(steps):
        y = 20.6 + row * 2.6
        sheet.pen.ellipse((sheet.px(1.4), sheet.px(y - 0.85), sheet.px(3.1), sheet.px(y + 0.85)), fill=INK)
        sheet.text(2.25, y, str(row + 1), 1.05, bold=True, fill=PAPER, anchor="mm")
        sheet.text(3.8, y, line, 1.1, anchor="lm")
    sheet.box(1.2, h - 4.4, w - 1.2, h - 4.3, fill=INK)
    sheet.text(1.6, h - 3.2, "Interval: 6 months     Screws: M5, 2.5 N·m", 0.9)
    sheet.text(1.6, h - 1.7, "Cartridge FC-400 with gasket G-40", 0.9, fill=(90, 90, 92))


def _draw_controller_label(sheet, w, h):
    sheet.box(0.1, 0.1, w - 0.1, h - 0.1, outline=INK, width=0.05)
    sheet.text(0.45, 0.45, "CONTROLLER  FC-2", 0.62, bold=True)
    sheet.text(0.45, 1.35, "24 V DC   0.2 A", 0.5)
    sheet.text(0.45, 2.15, "STATUS: see lights below", 0.45, fill=(90, 90, 92))
    sheet.box(0.45, h - 0.75, w - 0.45, h - 0.68, fill=INK)


def _draw_legend_fault(sheet, w, h):
    sheet.text(w / 2, h / 2, "FAULT", 0.38, bold=True, anchor="mm")


def _draw_legend_ok(sheet, w, h):
    sheet.text(w / 2, h / 2, "OK", 0.38, bold=True, anchor="mm")


def _draw_rating_plate(sheet, w, h):
    sheet.box(0.2, 0.2, w - 0.2, h - 0.2, outline=(120, 122, 126), width=0.1)
    # No rivets drawn: the plate's own stand out in front of the print, 1 cm in from its ends and 0.8 from its edges.
    sheet.text(w / 2, 1.7, "FILTRATION UNIT", 1.25, bold=True, anchor="mm")
    rows = (("Model", "FU-40"), ("Serial", "2026-0417"), ("Supply", "230 V ~ 50 Hz   0.4 A"),
            ("Enclosure", "IP54"), ("Ambient", "0 to 40 °C"), ("Filter", "FC-400  every 6 months"))
    for row, (key, value) in enumerate(rows):
        y = 3.0 + row * 1.1
        sheet.text(1.6, y, key, 0.75, fill=(70, 70, 72))
        sheet.text(6.2, y, value, 0.75, bold=True)
    # A serial barcode across its foot, under the last row.
    x = 1.6
    for k in range(46):
        bar = 0.06 + 0.06 * ((k * 7 + 3) % 3)
        sheet.box(x, h - 2.3, x + bar, h - 1.3, fill=INK)
        x += bar + 0.08 + 0.04 * ((k * 5) % 2)


def _draw_cartridge_label(sheet, w, h):
    """The filter cartridge's part label, on its flange above the pull ring (both cartridges wear it)."""
    sheet.box(0.08, 0.08, w - 0.08, h - 0.08, outline=INK, width=0.04)
    sheet.box(0.08, 0.08, 1.5, h - 0.08, fill=INK)
    sheet.text(0.79, h / 2, "FC", 0.5, bold=True, fill=PAPER, anchor="mm")
    room = w - 1.75 - 0.25
    sheet.text(1.75, 0.22, "FC-400", 0.55, bold=True, width=room)
    sheet.text(1.75, 0.88, "Filter cartridge", 0.34, width=room)
    sheet.text(1.75, 1.36, "Gasket G-40  6 months", 0.27, fill=(90, 90, 92), width=room)


#: What each decal is printed on, where it is not paper.
PAPERS = {"hazard": YELLOW, "rating_plate": PLATE}


def write(folder):
    """Every decal's image as ``<name>.png`` in *folder* (made if missing); returns their paths by name."""
    os.makedirs(folder, exist_ok=True)
    written = {}
    for name, (w, h) in SIZES.items():
        sheet = _Sheet((w, h), DENSITY.get(name, 40), PAPERS.get(name, PAPER))
        globals()["_draw_" + name](sheet, w, h)
        path = os.path.join(folder, name + ".png")
        sheet.image.save(path, optimize=True)
        written[name] = path
    return written
