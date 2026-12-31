# coding=utf-8
"""The encode half of a recorded tool demo: draw what the frames do not carry, write the clips.

A recording is bare frames and ``frames.jsonl`` (``stage.py``). Here each frame gets the pointer, a ring
while a button is down, and a strip under the stage holding the modifier keys held and the caption.
Each segment becomes ``<demo>_<segment>.gif`` for its doc section, at its own frames' size (a segment's
stage is its own: a scene beside its panel, or the panel alone); all of them, each led by its title,
become ``<demo>.mp4`` at the largest. Nothing here needs the host: reword a caption in the log and
encode again.
"""
import filecmp
import json
import os
import subprocess

from PIL import Image, ImageChops, ImageDraw, ImageFont

#: Where each demo's clips live: the docs of the repo whose page embeds them.
TARGETS = {
    "shot_sequencer": "mayatk/docs/images",
    "shot_manifest": "mayatk/docs/images",
    "scene_exporter": "mayatk/docs/images",
    "unity_manifest": "unitytk/docs/images",
    "light_rig": "tentacle/docs/tools/images",
    "texture_combine": "tentacle/docs/tools/images",
    "emissive_groups": "tentacle/docs/tools/images",
    "shadow_rig": "tentacle/docs/tools/images",
    "articulated_rig": "tentacle/docs/tools/images",
    "lightmap_baker": "tentacle/docs/tools/images",
    "color_swap": "extapps/docs/images",
    "map_compositor": "extapps/docs/images",
    "webxr_preview": "extapps/docs/images",
    "front_page": "tentacle/docs",
    "workflow": "tentacle/docs",
}
#: A clip named for something other than its demo: the front page's keeps the name its README has always linked.
CLIP_NAMES = {"front_page": "demo"}
#: The most beats in a row a demo's clip shows of a picture that does not change, beyond the beats a step holds one
#: (``Stage.wait``: one record with its own count). The stage settles in real time while a menu opens or a tool works,
#: a frame each beat, and in a story of many menus those repeats are dead time. A demo with no row is shown whole.
STILL_BEATS = {"front_page": 1, "workflow": 1}
#: What of a frame's record, beside its picture, makes it a change from the one before.
STILL_KEYS = ("cursor", "pressed", "mods", "caption")
TITLES = {
    "shot_sequencer": "Shot Sequencer",
    "shot_manifest": "Shot Manifest",
    "scene_exporter": "Scene Exporter",
    "unity_manifest": "Unity Manifest",
    "light_rig": "Light Rigs",
    "texture_combine": "Texture Combine",
    "emissive_groups": "Emissive Groups",
    "shadow_rig": "Shadow Rig",
    "articulated_rig": "Articulated Rig",
    "lightmap_baker": "Lightmap Baker",
    "color_swap": "Color Swap",
    "map_compositor": "Map Compositor",
    "webxr_preview": "WebXR Preview",
    "front_page": "Tentacle",
    "workflow": "Tentacle",
}

FPS = 20
STRIP = 48  # the caption strip under the stage, in pixels
#: A caption's size, and the smallest a line too long for its strip is set at (a panel alone is a narrow frame).
CAPTION, CAPTION_FLOOR = 20, 13
GIF_WIDTH = 1280
#: How a segment's GIF is drawn: at :data:`GIF_WIDTH`, half the beat rate, on one palette of up to 256 colors counted
#: over whole frames (:func:`clip_colors`). Counted over what changes between frames it starved what holds still, the
#: scene in a viewport: an orange door went red-brown in bands.
#: ``hold``: a pixel within that many levels of the value shown keeps it (:func:`held`). A viewport redraws a still scene a
#: level or two off, and over half the pixels that change between two frames change by 3 levels or less; each breaks the
#: GIF's run of unchanged pixels. Held at 2, the front page's clip at 1280 went from 1,420,908 to 1,162,264 bytes and
#: the workflow's grid beat from 43 to 32 KB a second, text and shading as before (measured 12-13: the dither off cut
#: 15 per cent but banded a cabinet's shading; 128 colors blotched the canisters; 64 posterized them; ``diff_mode``
#: weighed nothing; a held clip held at 3 or 6 gained under 2 per cent more).
GIF = {"width": GIF_WIDTH, "fps": FPS // 2, "colors": 256, "dither": "bayer:bayer_scale=5", "hold": 2}
#: A clip whose frames are a camera's render (shaded, lit, the whole view moving as the eyes turn) packs into a GIF
#: many times worse than a window's: the walked task is drawn from 800 wide at 10 frames a second, ordered-dithered on
#: the full 256 colors (832 wide at 8 with error diffusion, the look before the room wore photographed surfaces, came
#: to 6.4 MB). Textured walls hide the banding an ordered dither drew across the old flat walls (USER 11-28),
#: and 10 frames a second keeps a tool's ease into the hand smooth. The width is where it starts: 38 s of the task
#: weighed 3.3 MB at 704, and :data:`GIF_LIMIT` narrows a heavier run.
GIF_CLIPS = {
    ("unity_manifest", "play"): {"width": 800, "fps": 10, "colors": 256, "dither": "bayer:bayer_scale=3"},
}
#: The most a clip weighs, in bytes: a page that embeds another repository's image is served it through a proxy that
#: stops at about 5 MB (a played task's length differs a little run to run: 704 wide came to 4.9 MB one run and 5.25
#: the next). A clip over it is drawn again at its width by each :data:`GIF_SQUEEZE` in turn, and only then
#: :data:`GIF_STEP` pixels narrower on the last, until it fits or would be narrower than :data:`GIF_FLOOR`; a clip
#: squeezed or narrowed is said to be. USER 12-13: "We should be able to compress using ffmpeg without screwing up the
#: resolution": a panel's text read at its own pixels is what the clip shows, so the width gives way last.
GIF_LIMIT = 4800000
#: The squeezes, mildest first: a lower frame rate (a pointer's glide a little less smooth: 6 per cent off the front
#: page's clip), then fewer colors as well (a scene's shading a little blotchy; 128 colors alone took 12 per cent off).
GIF_SQUEEZE = ({"fps": 8}, {"fps": 8, "colors": 128})
GIF_STEP = 32
GIF_FLOOR = 480
#: How :func:`clip_colors` counts a clip: over ``frames`` of it, a color by its area to the power ``area``, and then
#: ``kept`` of the entries for the colors those draw worst, hue counted ``hue`` times lightness, of what covers ``least``
#: pixels in all. Counted by area alone (ffmpeg's ``palettegen``), the walked task's red lamp, some 40 pixels, was drawn in
#: the orange of the door beside it, (209, 97, 56) for (247, 90, 74), and the green one a dull yellow, where red turning
#: green is what the clip tells. Measured 12-26 on its frames: the red (247, 92, 76), and the mean error of a whole
#: frame from 1.17 levels to 1.28.
PALETTE = {"frames": 24, "area": 0.75, "kept": 3 / 16, "hue": 2.0, "least": 8}
INK, PAPER, ACCENT, MUTED = (236, 238, 240), (24, 26, 29), (255, 196, 46), (140, 146, 152)
#: The pointer: an arrow, tip at the origin.
ARROW = ((0, 0), (0, 17), (4, 13), (7, 20), (10, 19), (7, 12), (12, 12))


def _font(size, bold=False):
    """A font at *size* pixels: the first of the named faces this machine has, else Pillow's own scalable face, so a
    caption is measured and set at the size asked for on any machine (a runner with none of the named faces too)."""
    for name in (("seguisb.ttf", "segoeuib.ttf") if bold else ("segoeui.ttf",)) + ("arial.ttf",):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default(size)


def caption_font(text, room):
    """The caption's font: :data:`CAPTION`, or the largest size down to :data:`CAPTION_FLOOR` at which *text* fits
    *room* pixels."""
    for size in range(CAPTION, CAPTION_FLOOR, -1):
        font = _font(size, True)
        if font.getlength(text) <= room:
            return font
    return _font(CAPTION_FLOOR, True)


def fit(image, size):
    """*image* centered on a canvas of *size*: a narrower segment's frame in the joined clip."""
    if image.size == tuple(size):
        return image
    canvas = Image.new("RGB", tuple(size), PAPER)
    canvas.paste(image, ((size[0] - image.width) // 2, (size[1] - image.height) // 2))
    return canvas


def read(frames_dir):
    """A recording's segments: ``[{"name", "title", "frames": [record, ...]}, ...]``. A segment's leading beats,
    recorded as it begins and before its first line is said, take that first line: no clip opens on an empty strip."""
    found = []
    with open(os.path.join(frames_dir, "frames.jsonl"), encoding="utf-8") as handle:
        for line in handle:
            record = json.loads(line)
            if record["event"] == "segment":
                found.append({"name": record["segment"], "title": record.get("title", ""), "frames": []})
            elif record["event"] == "frame" and found:
                found[-1]["frames"].append(record)
    for segment in found:
        first = next((f.get("caption") for f in segment["frames"] if f.get("caption")), "")
        for record in segment["frames"]:
            if record.get("caption"):
                break
            record["caption"] = first
    return [segment for segment in found if segment["frames"]]


def cut_stills(frames_dir, frames, most):
    """*frames* without their dead time: of a run of single-beat frames that repeat the frame before them (the same
    picture, pointer, button, keys and caption), the first *most* are kept. A frame held longer is kept whole."""
    def repeats(record, before):
        return (record["hold"] == 1 and all(record.get(key) == before.get(key) for key in STILL_KEYS)
                and filecmp.cmp(os.path.join(frames_dir, record["file"]), os.path.join(frames_dir, before["file"]),
                                shallow=False))

    kept, run, before = [], 0, None
    for record in frames:
        run = run + 1 if before is not None and repeats(record, before) else 0
        if run <= most:
            kept.append(record)
        before = record
    return kept


def stills(frames_dir):
    """The frames a recording keeps as its pages' stills (the stage's ``still``): ``[(name, file), ...]``."""
    with open(os.path.join(frames_dir, "frames.jsonl"), encoding="utf-8") as handle:
        records = [json.loads(line) for line in handle if line.strip()]
    return [(record.get("name", ""), record["file"]) for record in records if record["event"] == "still"]


def draw(frames_dir, record, fonts, keys=True):
    """One frame as it is shown: the stage, the pointer on it, the strip under it. *keys*: the strip leads with the
    modifier keys' chips, lit while held (a segment that holds none shows none: a legend of keys nobody presses is
    noise beside a played task)."""
    stage = Image.open(os.path.join(frames_dir, record["file"])).convert("RGB")
    width, height = stage.size
    canvas = Image.new("RGB", (width + width % 2, height + STRIP + (height + STRIP) % 2), PAPER)
    canvas.paste(stage, (0, 0))
    pen = ImageDraw.Draw(canvas, "RGBA")
    if record.get("cursor"):
        x, y = record["cursor"]
        if record.get("pressed"):
            pen.ellipse((x - 15, y - 15, x + 15, y + 15), outline=ACCENT + (255,), width=3, fill=ACCENT + (50,))
        shape = [(x + px * 1.2, y + py * 1.2) for px, py in ARROW]
        pen.polygon([(px + 1.5, py + 2) for px, py in shape], fill=(0, 0, 0, 90))
        pen.polygon(shape, fill=(255, 255, 255, 255), outline=(0, 0, 0, 255))
        pen.line(shape + [shape[0]], fill=(0, 0, 0, 255), width=1)
    top = height
    pen.line((0, top, width, top), fill=(60, 64, 70, 255))
    left = 14
    for name in ("Ctrl", "Shift", "Alt") if keys else ():
        held = name in (record.get("mods") or ())
        box = (left, top + 10, left + 58, top + STRIP - 10)
        pen.rounded_rectangle(box, radius=6, fill=(ACCENT if held else (44, 47, 52)) + (255,),
                              outline=(ACCENT if held else (70, 74, 80)) + (255,))
        span = pen.textlength(name, font=fonts["key"])
        pen.text((left + (58 - span) / 2, top + 13), name, font=fonts["key"],
                 fill=(PAPER if held else MUTED) + (255,))
        left += 66
    caption = record.get("caption") or ""
    if caption:
        at = left + (14 if keys else 4)
        font = caption_font(caption, width - at - 10)
        pen.text((at, top + 10 + (CAPTION - font.size) // 2), caption, font=font, fill=INK + (255,))
    return canvas


def card(size, demo, title, fonts):
    """A segment's title card for the joined clip."""
    canvas = Image.new("RGB", size, PAPER)
    pen = ImageDraw.Draw(canvas)
    width, height = size
    head = TITLES.get(demo, demo)
    pen.text(((width - pen.textlength(head, font=fonts["caption"])) / 2, height / 2 - 62), head,
             font=fonts["caption"], fill=MUTED)
    pen.text(((width - pen.textlength(title, font=fonts["title"])) / 2, height / 2 - 28), title,
             font=fonts["title"], fill=INK)
    pen.line((width / 2 - 40, height / 2 + 34, width / 2 + 40, height / 2 + 34), fill=ACCENT, width=3)
    return canvas


def _ffmpeg():
    import pythontk as ptk

    return ptk.VidUtils.resolve_ffmpeg()


def _write(path, size, images, arguments, colors=()):
    """Pipe *images* ``(image, beats)`` to ffmpeg as raw video at ``FPS``; *colors*, a GIF's palette, is its second
    input."""
    command = [_ffmpeg(), "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
               "-s", "%dx%d" % size, "-r", str(FPS), "-i", "-"]
    temporary = None
    if colors:
        import pythontk as ptk

        # A pixel a color, 16 by 16, as ffmpeg reads one; the last clear: a pixel that does not change is written so.
        palette = Image.new("RGBA", (16, 16), tuple(colors[0]) + (255,))
        palette.putdata([tuple(each) + (255,) for each in colors])
        palette.putpixel((15, 15), (0, 0, 0, 0))
        temporary = ptk.TempArtifacts("demo_palette")
        chart = temporary.path(extension=".png")
        palette.save(chart)
        command += ["-i", chart]
    command += arguments + [path]
    process = subprocess.Popen(command, stdin=subprocess.PIPE)
    try:
        for image, beats in images:
            data = image.tobytes()
            for _ in range(beats):
                process.stdin.write(data)
    finally:
        process.stdin.close()
        process.wait()
        if temporary:
            temporary.cleanup()
    if process.returncode:
        raise RuntimeError("ffmpeg failed writing %s" % path)
    return path


def held(shown, image, levels):
    """*image* as shown after *shown*: each pixel within *levels* of the value shown, on every channel, keeps it (no
    *shown*, or no *levels*: *image* as drawn). See :data:`GIF`'s ``hold``."""
    if shown is None or not levels:
        return image
    red, green, blue = ImageChops.difference(shown, image).split()
    still = ImageChops.lighter(ImageChops.lighter(red, green), blue).point(lambda value: 255 if value <= levels else 0)
    return Image.composite(shown, image, still)


def gif_look(demo, segment, width=GIF_WIDTH):
    """How *demo*'s *segment* GIF is drawn: :data:`GIF`, or the clip's own :data:`GIF_CLIPS` row (*width*: the plain
    clips' width)."""
    look = dict(GIF, width=width)
    look.update(GIF_CLIPS.get((demo, segment), {}))
    return look


def gif_filter(demo, segment, width=GIF_WIDTH, narrower=0, squeeze=None):
    """ffmpeg's filter for *demo*'s *segment* GIF, by its :func:`gif_look` and a :data:`GIF_SQUEEZE` row *squeeze*,
    *narrower* pixels narrower."""
    look = gif_look(demo, segment, width)
    look.update(squeeze or {})
    look["width"] -= narrower
    return ("fps=%(fps)d,scale=%(width)d:-1:flags=lanczos[shown];"
            "[shown][1:v]paletteuse=dither=%(dither)s:diff_mode=rectangle" % look)


def clip_colors(images, colors):
    """The colors a GIF of *images* is drawn in, up to *colors* less the one GIF keeps for a pixel that does not change:
    most shared out by area, the rest given to what those draw worst (:data:`PALETTE`)."""
    import numpy as np
    import pythontk as ptk

    pixels = np.concatenate([np.asarray(image.convert("RGB")).reshape(-1, 3) for image in images]).astype(np.int64)

    def census(bits):
        """The mean color and the pixels of each cell of a *bits*-a-channel grid the clip has any in."""
        cell = (pixels >> 8 - bits) @ (1 << 2 * bits, 1 << bits, 1)
        count = np.bincount(cell)
        held = np.nonzero(count)[0]
        return np.stack([np.bincount(cell, pixels[:, c])[held] / count[held] for c in range(3)], axis=1), count[held]

    def seen(each):
        lab = ptk.ImgUtils.linear_to_oklab(ptk.ImgUtils.srgb_to_linear(np.asarray(each, np.float32) / 255))
        return lab * (1.0, PALETTE["hue"], PALETTE["hue"])

    kept = int(colors * PALETTE["kept"])
    each, count = census(6)
    share = count ** PALETTE["area"]
    share = np.maximum(1, share / share.sum() * 400000).astype(int)
    chart = np.resize(np.repeat(each.round().astype(np.uint8), share, axis=0), (-(-share.sum() // 512), 512, 3))
    drawn = Image.fromarray(chart).quantize(colors - 1 - kept, method=Image.Quantize.MEDIANCUT)
    drawn = np.array(drawn.getpalette()[:3 * (drawn.getextrema()[1] + 1)]).reshape(-1, 3)
    each, count = census(5)
    each = each[count >= PALETTE["least"]]
    if len(each):
        at, had = seen(each), seen(drawn)
        off = np.min([((at - one) ** 2).sum(axis=1) for one in had], axis=0)
        worst = []
        while len(worst) < kept and off.max() > 1e-6:
            worst.append(off.argmax())
            off = np.minimum(off, ((at - at[worst[-1]]) ** 2).sum(axis=1))
        drawn = np.concatenate([drawn, each[worst]])
    return [tuple(int(v) for v in one) for one in drawn.round()]


def encode(frames_dir, demo, workspace, gif_width=GIF_WIDTH):
    """Write *demo*'s clips from the recording in *frames_dir*; returns the paths written."""
    fonts = {"key": _font(15, True), "caption": _font(20, True), "title": _font(40, True)}
    segments = read(frames_dir)
    if not segments:
        return []
    target = os.path.join(workspace, *TARGETS.get(demo, "m3trik/docs/demos").split("/"))
    os.makedirs(target, exist_ok=True)
    # A segment's size is its own stage's; the joined clip's is the largest, a narrower segment centered in it.
    sizes = {segment["name"]: draw(frames_dir, segment["frames"][0], fonts).size for segment in segments}
    size = (max(width for width, _ in sizes.values()), max(height for _, height in sizes.values()))
    for segment in segments:  # one size a segment: a stage is reframed as a segment begins, never inside one
        first = Image.open(os.path.join(frames_dir, segment["frames"][0]["file"])).size
        for record in segment["frames"]:
            own = Image.open(os.path.join(frames_dir, record["file"])).size
            if own != first:
                raise ValueError("segment %r changes size at %s (%dx%d after %dx%d): reframe the stage right after the "
                                 "next segment begins" % ((segment["name"], record["file"]) + own + first))

    if demo in STILL_BEATS:
        for segment in segments:
            segment["frames"] = cut_stills(frames_dir, segment["frames"], STILL_BEATS[demo])

    def shown(segment, tail=FPS, within=None):
        frames = segment["frames"]
        keys = any(record.get("mods") for record in frames)  # the keys' chips, where the segment holds one
        for index, record in enumerate(frames):
            drawn = draw(frames_dir, record, fonts, keys)
            yield (fit(drawn, within) if within else drawn), record["hold"] + (tail if index == len(frames) - 1 else 0)

    written = []
    for name, file in stills(frames_dir):
        path = os.path.join(target, demo + ("_" + name if name else "") + ".png")
        Image.open(os.path.join(frames_dir, file)).convert("RGB").save(path, optimize=True)
        written.append(path)
    def gif_shown(segment, levels):
        before = None
        for image, beats in shown(segment):
            before = held(before, image, levels)
            yield before, beats

    alone = len(segments) == 1  # a tool's one GIF (its guide leads with it): named for the tool, and no joined MP4
    for segment in segments:
        clip = CLIP_NAMES.get(demo, demo)
        path = os.path.join(target, "%s.gif" % clip if alone else "%s_%s.gif" % (clip, segment["name"]))
        own = sizes[segment["name"]]
        look = gif_look(demo, segment["name"], gif_width)
        first = max(0, look["width"] - own[0])  # never drawn wider than its frames: a panel alone keeps its pixels
        records = segment["frames"]
        keys = any(record.get("mods") for record in records)
        chosen = {round(k * (len(records) - 1) / max(1, PALETTE["frames"] - 1)) for k in range(PALETTE["frames"])}
        sample = [draw(frames_dir, records[k], fonts, keys) for k in sorted(chosen) if k < len(records)]
        wide = look["width"] - first
        sample = [image.resize((wide, round(image.height * wide / image.width)), Image.LANCZOS) for image in sample]
        palettes = {}
        # At its width as it is drawn, then squeezed, then narrower on the last squeeze (GIF_LIMIT).
        tries = [(first, None)] + [(first, squeeze) for squeeze in GIF_SQUEEZE]
        tries += [(narrower, GIF_SQUEEZE[-1]) for narrower in range(first + GIF_STEP, look["width"] - GIF_FLOOR + 1, GIF_STEP)]
        for narrower, squeeze in tries:
            arguments = ["-lavfi", gif_filter(demo, segment["name"], gif_width, narrower, squeeze), "-loop", "0"]
            count = dict(look, **(squeeze or {}))["colors"]
            palettes[count] = palettes.get(count) or clip_colors(sample, count)
            _write(path, own, gif_shown(segment, look.get("hold", 0)), arguments, palettes[count])
            if os.path.getsize(path) <= GIF_LIMIT:
                break
        final = dict(look, **(squeeze or {}))
        drawn = "%d wide at %d fps on %d colors" % (final["width"] - narrower, final["fps"], final["colors"])
        if os.path.getsize(path) > GIF_LIMIT:  # still over at its floor: said, never passed off as fitting
            print("over the limit (%d bytes) at its narrowest, %s: %s" % (GIF_LIMIT, drawn, path), flush=True)
        elif narrower > first:
            print("narrowed to fit (%d bytes), %s: %s" % (GIF_LIMIT, drawn, path), flush=True)
        elif squeeze:
            print("compressed to fit (%d bytes), %s: %s" % (GIF_LIMIT, drawn, path), flush=True)
        written.append(path)

    def joined():
        for segment in segments:
            if segment["title"]:
                yield card(size, demo, segment["title"], fonts), round(FPS * 1.4)
            for item in shown(segment, tail=round(FPS * 0.6), within=size):
                yield item

    if alone:
        return written
    path = os.path.join(target, demo + ".mp4")
    written.append(_write(path, size, joined(), ["-c:v", "libx264", "-preset", "slow", "-crf", "23",
                                                 "-pix_fmt", "yuv420p", "-movflags", "+faststart"]))
    return written
