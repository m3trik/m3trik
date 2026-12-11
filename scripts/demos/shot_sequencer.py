# coding=utf-8
"""The Shot Sequencer's demo: the example's three shots edited on one timeline.

Segments follow ``tentacle/docs/tools/shot_sequencer.md``: the overview, shot edges and their ripple, clips,
a track's attribute rows and audio, the Graph view, the shot lane's menus. Each segment starts from the
clean three-shot layout: the one before it is undone through the timeline's own Ctrl+Z.
"""
import os

from qtpy import QtCore, QtGui, QtTest, QtWidgets

from demos.maya_host import MayaHost
from demos.stage import Scenario, Stage

HOST = "maya"
Qt = QtCore.Qt

ORIGIN = (40, 40)
VIEW = (ORIGIN[0], ORIGIN[1], 1280, 280)
PANEL = (ORIGIN[0], ORIGIN[1] + 280, 1280, 440)

#: One later curve in each later shot: their key times prove what a ripple carried.
WITNESSES = ("FILTER.translateZ", "NEW_FILTER.translateX")


class Scene:
    """What the scene holds: the shots, key times, and a fingerprint of every key."""

    @staticmethod
    def shots():
        import mayatk as mtk

        return [(s.name, round(s.start, 2), round(s.end, 2)) for s in mtk.ShotStore.active().sorted_shots()]

    @staticmethod
    def keys(plug):
        import maya.cmds as cmds

        node, attribute = plug.split(".")
        return [round(t, 2) for t in cmds.keyframe(node, attribute=attribute, query=True, timeChange=True) or []]

    @classmethod
    def fingerprint(cls):
        """Every anim curve's keys (times and values) and the shots: equal means nothing moved."""
        import maya.cmds as cmds

        found = []
        for curve in sorted(cmds.ls(type="animCurve") or []):
            times = cmds.keyframe(curve, query=True, timeChange=True) or []
            values = cmds.keyframe(curve, query=True, valueChange=True) or []
            found.append((curve, tuple(round(t, 3) for t in times), tuple(round(v, 3) for v in values)))
        return tuple(found), tuple(cls.shots())

    @staticmethod
    def differs(now, then):
        curves = dict((c, (t, v)) for c, t, v in now[0])
        before = dict((c, (t, v)) for c, t, v in then[0])
        changed = sorted(c for c in set(curves) | set(before) if curves.get(c) != before.get(c))
        return {"curves": changed[:12], "shots": [list(now[1]), list(then[1])] if now[1] != then[1] else None}


class Timeline:
    """Where things are in the sequencer's timeline, in its viewport's pixels."""

    LANE_Y = 30  # the shot lane: the band under the ruler
    RULER_Y = 12

    def __init__(self, ui):
        self.ui = ui
        self.controller = ui.slots.controller
        self.widget = ui.sequencer_widget
        self.view = self.widget.timeline
        self.port = self.view.viewport()

    def x(self, time):
        return self.view.mapFromScene(QtCore.QPointF(self.view.time_to_x(time), 0.0)).x()

    def frames(self, count):
        """*count* frames as pixels at the current zoom."""
        return self.view.time_to_x(count) - self.view.time_to_x(0)

    def lane(self, time, nudge=0):
        return (self.x(time) + nudge, self.LANE_Y)

    def ruler(self, time):
        return (self.x(time), self.RULER_Y)

    def row_y(self, track, sub=""):
        top, height = self.widget._row_position(track, sub)
        return self.view.mapFromScene(QtCore.QPointF(0.0, top + height / 2.0)).y()

    def shots(self):
        import mayatk as mtk

        return list(mtk.ShotStore.active().sorted_shots())

    def shot(self, name):
        return next(s for s in self.shots() if s.name == name)

    def frame_all(self, pad=12):
        shots = self.shots()
        self.widget.frame_time_range(shots[0].start - pad, shots[-1].end + pad)

    def span(self, first, lead, last=None, tail=0.0):
        """The frames from *lead* off shot *first*'s start to *tail* off shot *last*'s end (no *last*: *tail* frames
        on from there). A view is framed on its shots, wherever the narration's length has put them: framed on frame
        numbers, a shorter first line moved B01 out from under the track view, and its key drags landed on the header
        (scripts-6a's review, 11-29)."""
        start = self.shot(first).start + lead
        return (start, self.shot(last).end + tail if last else start + tail)

    # ---- items ------------------------------------------------------------------------------------------
    def clips(self, obj=None, sub="", audio=None, shot=None, editable=None):
        """The clip items matching, as ``(item, data)``: *obj* by short name, *sub* the sub-row."""
        found = []
        for cid, item in list(self.widget._clip_items.items()):
            data = self.widget.get_clip(cid)
            if data is None:
                continue
            bag = data.data
            if obj is not None and str(bag.get("obj") or "").split("|")[-1] != obj:
                continue
            if sub is not None and (data.sub_row or "") != sub:
                continue
            if audio is not None and bool(bag.get("is_audio")) != audio:
                continue
            if shot is not None and bag.get("shot_id") != shot:
                continue
            if editable is not None and bool(bag.get("read_only") or data.locked) == editable:
                continue
            found.append((item, data))
        return sorted(found, key=lambda pair: pair[1].start)

    def rect(self, item):
        """*item*'s own rect in the viewport's pixels (a gap overlay's is ``_rect``)."""
        own = item._rect() if hasattr(item, "_rect") else item.rect()
        return self.view.mapFromScene(item.mapRectToScene(own)).boundingRect()

    def at(self, item):
        """*item*'s center in the viewport's pixels."""
        return self.view.mapFromScene(item.sceneBoundingRect().center())

    def label(self, name):
        """The track header's label for the track named *name*."""
        header = self.widget._header
        for label, full in zip(header._labels, header._names):
            if str(full).split("|")[-1].strip() == name:
                return label
        return None

    def overlay(self, mode):
        """The header menu's Shortcut Overlay box, set to *mode* (off / on / modifier)."""
        box = self.ui.cmb_shortcut_overlay
        box.setCurrentIndex(box.findData(mode))

    def layer(self):
        return self.controller._shot_layer()

    def gap(self, start, end):
        """The gap overlay spanning *start*..*end* (frames)."""
        for item in self.layer()._gap_overlays:
            if abs(item._start - start) < 0.6 and abs(item._end - end) < 0.6:
                return item
        return None

    def audio_starts(self):
        return [(str(d.data.get("audio_track_id")), round(d.start, 2)) for _i, d in self.clips(sub=None, audio=True)]


# ---- the run's own steps ------------------------------------------------------------------------------------
def proof(run, label):
    """Log the shots, the witness curves' key times and the audio clips' starts."""
    timeline = run.state["timeline"]
    run.log("proof", at=label, shots=Scene.shots(), keys={plug: Scene.keys(plug) for plug in WITNESSES},
            audio=timeline.audio_starts())


def restore(run, segment):
    """Put the scene back as the build left it: Ctrl+Z on the timeline, one edit at a time."""
    timeline = run.state["timeline"]
    clean = run.state["clean"]
    timeline.view.setFocus()
    undone = 0
    while Scene.fingerprint() != clean and undone < 12:
        QtTest.QTest.keyClick(timeline.view, Qt.Key_Z, Qt.ControlModifier)
        QtWidgets.QApplication.processEvents()
        undone += 1
        if not Scene.shots():
            break
    now = Scene.fingerprint()
    run.log("restored", segment=segment, undone=undone, clean=now == clean,
            residue=None if now == clean else Scene.differs(now, clean))


def prepare(run, segment, view, scope, shot, span=None, expand=()):
    """A segment's starting state: the clean layout, *shot* active, the view and scope set, the tracks *expand* names
    open into their attribute rows (every other one closed), the timeline framed on *span* (:meth:`Timeline.span`'s
    arguments: the shots a view is framed on, never frame numbers)."""
    import maya.cmds as cmds

    timeline = run.state["timeline"]
    restore(run, segment)
    widget, controller = timeline.widget, timeline.controller
    for track in list(getattr(widget._rows, "expanded", ()) or ()):
        widget.collapse_track(track)
    timeline.overlay("off")
    widget.timeline._scene.clearSelection()
    cmds.select(clear=True)
    # The shot as a click on its block picks it: the dropdown follows, so a rebuild keeps it.
    controller.on_shot_block_clicked(shot)
    controller._set_view_mode(scope)
    options = timeline.ui.cmb_shot._shot_nav_options
    options["view"].current_state = {"current": 0, "adjacent": 1, "all": 2}[scope]
    controller._set_view(view)
    options["views"].current_state = [name for name, _label, _icon in controller.VIEWS].index(view)
    QtTest.QTest.qWait(200)
    if expand:
        open_tracks(timeline, *expand)
    if span:
        widget.frame_time_range(*timeline.span(*span))
    QtTest.QTest.qWait(200)
    timeline.view.setFocus()
    run.log("prepared", segment=segment, shots=Scene.shots(), view=view, scope=scope,
            active=controller.sequencer.store.active_shot_id, rows=row_names(timeline))
    proof(run, segment + ":start")


def row_names(timeline):
    return [(getattr(track, "name", str(track)), sub, round(timeline.view.mapFromScene(QtCore.QPointF(0, y)).y()),
             round(h)) for track, sub, y, h in timeline.widget._iter_rows()]


def open_tracks(timeline, *names):
    """The tracks *names* (short names) open into their attribute rows, as a double-click on each header leaves them;
    the sequencer keeps them open, by name, through every rebuild an edit makes."""
    widget = timeline.widget
    for track in list(widget._rows.tracks):
        if str(track.name).split("|")[-1].strip() in names and not widget.is_track_expanded(track.track_id):
            widget.expand_track(track.track_id)
    QtWidgets.QApplication.processEvents()


#: How many frames earlier the track view's key drag takes SCREW_1's backed-out key (:func:`s_tracks`).
KEY_EARLIER = 7


def attribute_rows(timeline, obj):
    """*obj*'s attribute rows as shown, ``{attribute: item}`` (an open track's)."""
    return {data.sub_row: item for item, data in timeline.clips(obj=obj, sub=None) if data.sub_row}


def keys_of(item):
    """A row's key dots by time, ``[(time, dot), ...]``."""
    return sorted(((float(dot.time), dot) for dot in item._keyframe_items), key=lambda pair: pair[0])


def point(timeline, item):
    """*item*'s center in the viewport's pixels, as ``(x, y)``."""
    at = timeline.at(item)
    return at.x(), at.y()


def drag(stage, widget, start, end, seconds=0.68, approach=0.34, linger=0.11):
    stage.drag(widget, start, end, seconds=seconds, approach=approach, linger=linger)


def undo_key(stage, timeline, hold=0.52):
    """Ctrl+Z on the timeline, the keys shown held."""
    stage.hold_mods(Qt.ControlModifier, timeline.port)
    QtTest.QTest.keyClick(timeline.view, Qt.Key_Z, Qt.ControlModifier)
    stage.wait(0.19)
    stage.hold_mods(Qt.NoModifier, timeline.port)
    stage.wait(hold)


# ---- the steps ----------------------------------------------------------------------------------------------
def s_setup(run):
    import maya.cmds as cmds
    from uitk.testing import TestSandbox

    from demos import example

    TestSandbox.activate()
    made = MayaHost.build_example(run.work, look="flat")
    made["ui"].hide()
    run.log("built", takes=made["takes"], keyed=made["keyed"], shots=made["shots"],
            statuses=[(r.step_id, r.status, [o.name + ":" + o.status for o in r.objects if o.status != "valid"])
                      for r in (made["controller"]._last_results or [])])
    example.show_baked()
    camera = example.camera()
    view = MayaHost.viewport(VIEW, camera=camera)
    # Made with menuBarVisible=False, the panel still shows its menu bar: hidden once it is up.
    cmds.modelPanel(view.property("demo_panel"), edit=True, menuBarVisible=False)
    panel = MayaHost.panel("shot_sequencer", PANEL)
    timeline = Timeline(panel)
    run.state.update(view=view, panel=panel, timeline=timeline)
    run.stage = Stage(os.path.join(run.work, "frames"), ORIGIN + (1280, 720), gpu_windows=[view], windows=[panel])
    run.stage.before_frame = MayaHost.refresh
    timeline.controller._set_view_mode("all")
    timeline.controller._set_view("compact")
    options = panel.cmb_shot._shot_nav_options
    options["view"].current_state, options["views"].current_state = 2, 1  # All, Compact: the buttons agree
    cmds.select(clear=True)
    run.stage.settle(0.38)
    timeline.frame_all()
    timeline.view.setFocus()
    run.state["clean"] = Scene.fingerprint()
    run.log("tracks", rows=row_names(timeline), geometry=[panel.x(), panel.y(), panel.width(), panel.height()],
            port=[timeline.port.width(), timeline.port.height()], undo=cmds.undoInfo(query=True, state=True))
    proof(run, "setup")


def framed(run, scene):
    """The stage of the segment just begun: the panel under its viewport where the scene plays or a part moves in it
    (*scene*), else the panel alone (USER 11-30: "When nothing is happening in the scene, show only the tool panel")."""
    stage, view, panel = run.stage, run.state["view"], run.state["panel"]
    if scene:
        stage.reframe(ORIGIN + (1280, 720), windows=[panel], gpu_windows=[view])
        stage.before_frame = MayaHost.refresh
    else:
        stage.reframe(PANEL, windows=[panel], gpu_windows=[])
        stage.before_frame = None  # no viewport on the stage to redraw


def s_overview(run):
    import maya.cmds as cmds

    stage, timeline = run.stage, run.state["timeline"]
    # A01 current and every shot in view: the first shot (the intro's, keyless) would frame alone, putting the
    # scrub's start on the splitter's handle at the ruler's left edge.
    prepare(run, "overview", "compact", "all", "A01", span=None)
    timeline.frame_all()
    QtTest.QTest.qWait(200)
    shots = timeline.shots()
    stage.begin("overview", "Five shots, one timeline")
    framed(run, scene=True)  # the ruler scrubbed, the scene playing above
    stage.say("Five shots built from the sheet, on one timeline")
    stage.cursor_visible = False
    stage.wait(0.75)
    stage.still()  # the page's still: every shot on one timeline, each object's keys a clip
    stage.cursor_visible = True
    stage.say("Scrub the ruler: the scene plays under the playhead")
    first, last = shots[0].start, shots[-1].end
    stage.glide(timeline.port, timeline.ruler(first + 4), 0.45)
    stage.press(timeline.port, timeline.ruler(first + 4))
    stage.glide(timeline.port, timeline.ruler(last), 3.75)
    stage.release()
    stage.wait(0.38)
    run.log("time", now=cmds.currentTime(query=True))

    # The scope button and the arrows beside the dropdown.
    nav = timeline.ui.cmb_shot._shot_nav_options
    stage.say("Scope shows the current shot, its neighbors, or every shot")
    stage.click(nav["view"].widget, None, seconds=0.45, hold=0.6)
    stage.say("The arrows step from shot to shot")
    stage.click(nav["next"].widget, None, seconds=0.3, hold=0.6)
    stage.say("Scope again: its neighbors, then every shot")
    stage.click(nav["view"].widget, None, seconds=0.3, hold=0.6)
    stage.click(nav["view"].widget, None, seconds=0.22, hold=0.6)
    run.log("overview:scope", mode=timeline.controller._shot_display_mode, shots=Scene.shots())


def s_ripple(run):
    """The headline: a shot's edge, then Ctrl, Shift, the band and a gap, each proved in the log."""
    stage, timeline = run.stage, run.state["timeline"]
    # Framed wide, every shot in view. The shortcut card off: it shows beside the pointer while a modifier is held, so on
    # each Ctrl or Shift drag it stood over B02 and B03, the very shots the segment moves (scripts-6a's review); the
    # captions name each modifier. A01's tracks open: a Shift retime shows their keys drawn in.
    prepare(run, "ripple", "compact", "all", "A01", span=("IN_01", -6, "B03", 10), expand=("DOOR", "LATCH"))
    port = timeline.port
    timeline.overlay("off")
    stage.begin("ripple", "A shot's edge carries the shots after it")
    framed(run, scene=False)
    stage.glide(port, timeline.lane(60), 0.01)
    stage.say("Each shot carries its keys and its narration")
    stage.wait(0.52)

    end = timeline.shot("A01").end
    stage.say("Drag a shot's edge: the later shots move with their keys and audio")
    drag(stage, port, timeline.lane(end), timeline.lane(end + 20))
    stage.wait(0.75)
    proof(run, "ripple:edge")

    end = timeline.shot("A01").end
    stage.say("Ctrl+drag moves the bound alone: nothing else moves")
    stage.hold_mods(Qt.ControlModifier, port)
    drag(stage, port, timeline.lane(end), timeline.lane(end - 12))
    stage.hold_mods(Qt.NoModifier, port)
    stage.wait(0.68)
    proof(run, "ripple:ctrl")

    end = timeline.shot("A01").end
    stage.say("Shift+drag retimes: the shot's keys scale into the new span")
    stage.hold_mods(Qt.ShiftModifier, port)
    drag(stage, port, timeline.lane(end), timeline.lane(end - 20))
    stage.hold_mods(Qt.NoModifier, port)
    stage.wait(0.68)
    proof(run, "ripple:shift")

    shot = timeline.shot("A01")
    middle = (shot.start + shot.end) / 2.0
    stage.say("Drag the ruler band to move the shot, its keys with it")
    drag(stage, port, timeline.lane(middle), timeline.lane(middle + 12))
    stage.wait(0.68)
    proof(run, "ripple:band")

    # No gap-edge beat: on the example's 9-10 frame gaps a plain gap drag (a slide clamped by both neighbors) has no
    # room, and B02 snapped back with nothing said (review 11-28; logged).


def s_clips(run):
    """A01's clips, its door and latch open into their rows, so each drag shows its curve going with it: the key, the
    latch and the door carry their own motion alone. B01's screws each end in a fade the Shot Manifest keys into its
    take: a scale gives the take's keys their new span and the build puts its fade back where the take ends, so a scaled
    screw read as two clips (review 11-28; the ownership rule is logged as a decision)."""
    stage, timeline = run.stage, run.state["timeline"]
    prepare(run, "clips", "standard", "adjacent", "A01", span=("A01", -102, "A01", 46), expand=("DOOR", "LATCH"))
    port = timeline.port
    b01 = timeline.shot("A01").shot_id  # the shot whose clips the segment works (named as before)
    run.log("clips", found=[(str(d.data.get("obj")), d.sub_row, round(d.start, 1), round(d.duration, 1),
                             d.data.get("shot_id"), bool(d.data.get("read_only")), bool(d.data.get("is_audio")))
                            for _i, d in timeline.clips(sub=None)][:40])
    stage.begin("clips", "Clips and keys")
    framed(run, scene=False)
    stage.glide(port, (port.width() // 2, port.height() - 40), 0.01)
    stage.say("Each object's keys in a shot are one clip")
    stage.wait(0.47)

    item, data = timeline.clips(obj="DOOR", shot=b01)[0]
    rect = timeline.rect(item)
    y = rect.center().y()
    stage.say("Drag a clip: its keys move, and past the shot's end the later shots ripple")
    drag(stage, port, (rect.center().x(), y), (rect.center().x() + timeline.frames(18), y))
    stage.wait(0.61)
    proof(run, "clips:move")

    stage.say("Ctrl+Z puts it back")
    undo_key(stage, timeline)
    proof(run, "clips:undo")
    # The undo's rebuild lands a beat later: let it, so the next drag is on the clips it draws (one landing mid-drag
    # retired the dragged clip, and the release scaled nothing: the review's snap-back; logged).
    stage.settle(0.8)

    item, data = timeline.clips(obj="LATCH", shot=b01)[0]
    rect = timeline.rect(item)
    # Its end pulled in: the latch turns faster (out, the door's take follows 6 frames on).
    stage.say("Drag a clip's edge to scale its keys")
    drag(stage, port, (rect.right() - 2, rect.center().y()), (rect.right() - 2 - timeline.frames(10), rect.center().y()))
    stage.wait(0.54)
    run.log("clips:edge_result", footer=footer_text(timeline), latch=Scene.keys("LATCH.rotateZ"))
    proof(run, "clips:edge")

    # Several clips: a click makes one the selection, Shift+click adds another (as in any editor), then an edge drag
    # scales them as one. On closed tracks: an open track's clip is its keys' summary, never selected (a click there is
    # for the keys it shows), and a box over open rows takes their keys (scripts-6a's review).
    names = [name for name in ("KEY", "LATCH", "DOOR") if timeline.clips(obj=name, shot=b01)]
    stage.say("Double-click a track to close it again")
    for name in names:
        track = timeline.clips(obj=name, shot=b01)[0][1].track_id
        label = timeline.label(name)  # asked again: closing one moves the next one up
        if label is not None and timeline.widget.is_track_expanded(track):
            stage.double_click(label, label.rect().center(), seconds=0.28)
            stage.settle(0.2)
    stage.say("Shift+click to select several clips: an edge drag scales them as one")
    picks = sorted((timeline.rect(timeline.clips(obj=name, shot=b01)[0][0]) for name in names), key=lambda r: r.left())
    stage.click(port, (picks[0].center().x(), picks[0].center().y()), seconds=0.3, hold=0.08)
    run.log("clips:pick", ids=timeline.widget.selected_clips(), footer=footer_text(timeline))
    stage.hold_mods(Qt.ShiftModifier, port)
    for pick in picks[1:]:
        stage.click(port, (pick.center().x(), pick.center().y()), seconds=0.3, hold=0.08)
        run.log("clips:pick", ids=timeline.widget.selected_clips(), footer=footer_text(timeline))
    stage.hold_mods(Qt.NoModifier, port)
    run.log("clips:selected", ids=timeline.widget.selected_clips())
    rect = max(picks, key=lambda r: r.right())
    drag(stage, port, (rect.right() - 2, rect.center().y()), (rect.right() - 2 - timeline.frames(12), rect.center().y()))
    stage.wait(0.61)
    proof(run, "clips:group")
    run.log("clips:a01", keys={name: Scene.keys(name + ".rotateY") or Scene.keys(name + ".rotateZ")
                                or Scene.keys(name + ".translateZ") for name in names})


def footer_text(timeline):
    """What the panel's footer says now (its status line), for the log."""
    footer = getattr(timeline.ui, "footer", None)
    return footer.text() if footer is not None and hasattr(footer, "text") else None


def scale_selected(run, grip_side, frames, caption):
    """Shift held over the selected keys: the scale box, its *grip_side* end (``left`` / ``right``) dragged *frames*."""
    stage, timeline = run.stage, run.state["timeline"]
    port = timeline.port
    stage.say(caption)
    stage.hold_mods(Qt.ShiftModifier, port)
    QtTest.QTest.keyPress(timeline.view, Qt.Key_Shift)
    stage.wait(0.34)
    box = getattr(timeline.widget, "_key_scale_box", None)
    shown = box is not None and box.isVisible() and box.scene() is not None
    run.log("scale_box", shown=shown, keys=timeline.widget.selected_keys())
    if shown:
        grip = timeline.rect(box)
        x, y = (grip.left(), grip.center().y()) if grip_side == "left" else (grip.right(), grip.center().y())
        drag(stage, port, (x, y), (x + timeline.frames(frames), y), seconds=0.64, linger=0.2)
    QtTest.QTest.keyRelease(timeline.view, Qt.Key_Shift)
    stage.hold_mods(Qt.NoModifier, port)
    stage.wait(0.6)


#: The screws the track view's segment opens, and the curves it logs after each edit.
SCREWS = ("SCREW_1", "SCREW_2")
SCREW_PLUGS = tuple("%s.%s" % (screw, attr) for screw in SCREWS for attr in ("rotateZ", "translateZ"))


def s_tracks(run):
    """Keys edited in the track view, on B01 (the four screws backed out in turn): two screws opened into their
    attribute rows, each row a curve of its keys; a key dragged in time, a box of keys retimed with the Shift scale box,
    a key's handle reshaping its curve, a tangent type from a key's menu; then a track closed again, the narration's
    clip dragged with its waveform, and the same rows in Compact."""
    stage, timeline = run.stage, run.state["timeline"]
    # Framed on the first two screws' takes (B01 runs 257 frames): their curves at twice the width.
    prepare(run, "tracks", "standard", "current", "B01", span=("B01", -8, None, 118))
    port = timeline.port

    def screws(label):
        run.log("tracks:keys", at=label, keys={plug: Scene.keys(plug) for plug in SCREW_PLUGS})

    stage.begin("tracks", "Keys in the track view")
    framed(run, scene=False)
    stage.glide(port, (port.width() // 2, port.height() - 40), 0.01)
    stage.say("Double-click a track: a row per attribute, its keys a curve")
    for name in SCREWS:
        label = timeline.label(name)  # asked again: the first one open pushed the next one down
        if label is not None:
            stage.double_click(label, label.rect().center(), seconds=0.3)
            stage.settle(0.2)
    stage.wait(0.7)
    rows = {name: attribute_rows(timeline, name) for name in SCREWS}
    run.log("tracks:rows", rows=row_names(timeline),
            keys={name: {attr: [round(t, 1) for t, _dot in keys_of(item)] for attr, item in found.items()}
                  for name, found in rows.items()})
    screws("open")

    # A key in time: SCREW_1's backed-out key, earlier; its curve shortens to it. Earlier, not later: its next key is
    # six frames on (dragged ten later it passed it, and the curve rose and dipped; dragged four later it stood a frame
    # and a half from it, and the handle pulled next shaped a span too short to see: scripts-6a's reviews).
    item = attribute_rows(timeline, "SCREW_1").get("translateZ")
    if item is not None and len(keys_of(item)) >= 2:
        x, y = point(timeline, keys_of(item)[1][1])
        stage.say("Drag a key: it moves in time, and its curve follows")
        drag(stage, port, (x, y), (x - timeline.frames(KEY_EARLIER), y), seconds=0.64, linger=0.2)
        stage.wait(0.55)
        screws("key")

    # A box over SCREW_2's turn and its back-out (never its fade, the Shot Manifest's), then the Shift scale box.
    found = attribute_rows(timeline, "SCREW_2")
    order = [sub for track, sub, _y, _h in timeline.widget._iter_rows()
             if sub and str(track.name).split("|")[-1] == "SCREW_2"]
    picked = [attr for attr in ("rotateZ", "translateZ") if attr in found]
    if len(picked) == 2 and abs(order.index("rotateZ") - order.index("translateZ")) != 1:
        picked = ["translateZ"]
    if picked:
        box = timeline.rect(found[picked[0]])
        for attr in picked[1:]:
            box = box.united(timeline.rect(found[attr]))
        stage.say("Sweep a box over keys to select them")
        stage.drag(port, (box.left() - 8, box.top() - 3), (box.right() + 8, box.bottom() + 3), seconds=0.42,
                   approach=0.24, linger=0.1)
        stage.wait(0.3)
        run.log("tracks:selected", rows=picked, keys=timeline.widget.selected_keys())
        scale_selected(run, "right", 16, "Hold Shift: a scale box; drag its end and they retime as one")
        screws("scale")

    # A handle: the key just moved, the handle on its long side (back to the take's first key), pulled across its row:
    # the whole span bends. Inside the row: the handle stops at its edge, and a pointer gone past it read as the handle
    # lagging.
    item = attribute_rows(timeline, "SCREW_1").get("translateZ")
    if item is not None and len(keys_of(item)) >= 2:
        key = keys_of(item)[1][1]
        stage.say("Click a key, then drag its handle: the curve's shape follows")
        stage.click(port, timeline.at(key), seconds=0.3, hold=0.15)
        handles = [h for h in item._tangent_handle_items if h.isVisible()]
        own = [h for h in handles if getattr(h, "_key", None) is key] or handles
        run.log("tracks:handles", count=len(handles), own=len(own))
        if own:
            handle = sorted(own, key=lambda h: timeline.at(h).x())[0]
            x, y = point(timeline, handle)
            row = timeline.rect(item)
            edge = row.bottom() - 3 if y - row.top() < row.bottom() - y else row.top() + 3  # the farther edge
            drag(stage, port, (x, y), (x - 14, edge), seconds=0.7, linger=0.2)
            stage.wait(0.55)
            run.log("tracks:handle_drag", start=[x, y], end=[x - 14, edge], row=[row.top(), row.bottom()])
        screws("handle")

    # A tangent type from a key's menu: SCREW_1's turn, held to its next key.
    item = attribute_rows(timeline, "SCREW_1").get("rotateZ")
    if item is not None and item._keyframe_items:
        x, y = point(timeline, keys_of(item)[0][1])
        stage.click(port, (x, y), seconds=0.3, hold=0.12)
        qmenu_pick(run, lambda: context_menu(timeline, (x, y)), ["Tangents", "Step"],
                   "Right-click a key for its tangents: Step holds it to the next key")
        stage.wait(0.75)
        screws("step")

    # One track closed again, so the narration's row is in view; its clip dragged.
    label = timeline.label("SCREW_1")
    if label is not None:
        stage.say("Double-click it again to close it")
        stage.double_click(label, label.rect().center(), seconds=0.3)
        stage.settle(0.3)
    audio = timeline.clips(sub=None, audio=True)
    run.log("tracks:audio", clips=[(str(d.data.get("audio_track_id")), round(d.start, 1), round(d.duration, 1),
                                    bool(d.data.get("read_only"))) for _i, d in audio])
    mine = [(i, d) for i, d in audio if not d.data.get("read_only")]
    if mine:
        item, data = mine[-1]
        rect = timeline.rect(item)
        y = rect.center().y()
        start = rect.left() + min(60, rect.width() // 3)
        stage.say("Drag the narration's clip, its waveform with it, to a new start")
        drag(stage, port, (start, y), (start + timeline.frames(12), y), seconds=0.68)
        stage.wait(0.6)
    proof(run, "tracks:audio")

    nav = timeline.ui.cmb_shot._shot_nav_options
    stage.say("Compact view: the same rows, narrower")
    stage.click(nav["views"].widget, None, seconds=0.3, hold=0.9)
    run.log("tracks:compact", rows=row_names(timeline))


def toggle_option(run, label, caption, on=True):
    """The Options box opened and its *label* box clicked to *on*, as a person does; True once it is so."""
    stage, timeline = run.stage, run.state["timeline"]
    band = timeline.widget._options_band
    stage.say(caption)
    stage.click(band.combo, None, seconds=0.26, hold=0.09)
    row = next((r for r in band.rows() if isinstance(r, QtWidgets.QCheckBox) and label in r.text()), None)
    if row is not None and row.isVisible() and row.isChecked() != on:
        stage.click(row, (12, row.height() // 2), seconds=0.26, hold=0.16)
    if row is not None and row.isChecked() != on:
        row.setChecked(on)
        run.log("option", label=label, note="set by call", on=on)
    if hasattr(band.combo, "hidePopup"):
        band.combo.hidePopup()
    stage.wait(0.19)
    return row is not None and row.isChecked() == on


def s_graph(run):
    """The Graph view: B01's screws as curves, each turn and back-out in its turn, Normalize drawing every one in -1..1;
    then A01's door swing edited with Live Update, the door following each drag in the scene."""
    stage, timeline = run.stage, run.state["timeline"]
    prepare(run, "graph", "graph", "current", "B01", span=None)
    widget, port = timeline.widget, timeline.port
    nav = timeline.ui.cmb_shot._shot_nav_options
    editor = widget.editor("graph")
    stage.begin("graph", "The Graph view")
    framed(run, scene=True)  # Live Update moves the door above as its curve is edited
    stage.glide(port, (port.width() // 2, port.height() // 2), 0.01)
    stage.say("The Graph view: a shot's keys as curves, here the four screws in turn")
    stage.key(timeline.view, Qt.Key_A, hold=0.7)
    run.log("graph:b01", curves=list(editor.displayed_curve_ids()))
    toggle_option(run, "Normalize", "Normalize draws each curve in -1 to 1: every shape side by side")
    stage.glide(port, (port.width() // 2, port.height() // 2), 0.2)
    stage.key(timeline.view, Qt.Key_A, hold=1.0)
    run.log("graph:normalized", on=editor.normalized)

    door = timeline.shot("A01")
    stage.say("Back one shot, to A01, the playhead where the door swings")
    stage.click(nav["prev"].widget, None, seconds=0.29, hold=0.13)
    stage.settle(0.19)
    stage.click(port, timeline.ruler(door.end - 22), seconds=0.19, hold=0.09)
    run.log("graph:shown", curves=list(editor.displayed_curve_ids()))
    # Normalize off: the door's swing in its own degrees, so a drag in value reads as one (on, a key drawn at -1 stayed
    # at -1 whatever it was dragged to: scripts-6a's review).
    toggle_option(run, "Normalize", "Normalize off: the door's curve in its own values", on=False)
    run.log("graph:normalized", on=editor.normalized)

    page = editor._page
    stage.say("Filter the outliner, pick a curve, press A to frame it")
    stage.click(page.filter_field, None, seconds=0.26, hold=0.05)
    stage.type_text(page.filter_field, "door", per_key=0.04)
    row = None
    for _top, rows in page._rows():
        for each in rows:
            if not each.isHidden() and "rotate" in each.text(0).lower():
                row = each
    if row is not None:
        spot = page.tree.visualItemRect(row).center()
        stage.click(page.tree.viewport(), spot, seconds=0.26, hold=0.09)
    stage.glide(port, (port.width() // 2, port.height() // 2), 0.22)
    stage.key(timeline.view, Qt.Key_A, hold=0.32)
    stage.still("graph")  # the Graph view's still: the door's swing framed, the door opening above
    shown = list(editor.displayed_curve_ids())
    run.log("graph:door", curves=shown)

    toggle_option(run, "Live Update", "Turn on Live Update: a drag plays in the scene as it happens")
    run.log("graph:live", on=editor.live)

    if not shown:
        return
    cid = shown[0]
    curve = editor.curve(cid)
    keys = list(curve.keys)
    run.log("graph:keys", cid=cid, keys=[(k.time, round(k.value, 2)) for k in keys])

    def port_point(scene_point):
        return timeline.view.mapFromScene(scene_point)

    last = port_point(editor._key_point(cid, keys[-1]))
    stage.say("Box-select a key, drag it in time and value: the door follows")
    drag(stage, port, (last.x() - 14, last.y() - 14), (last.x() + 14, last.y() + 14), seconds=0.26)
    # A short drag, so the key stays in view (45 px took it under the view's edge for the rest of the segment).
    drag(stage, port, (last.x(), last.y()), (last.x() - timeline.frames(6), last.y() + 20), seconds=0.77,
         linger=0.26)
    stage.wait(0.38)
    run.log("graph:moved", keys=[(k.time, round(k.value, 2)) for k in editor.curve(cid).keys])
    stage.glide(port, (port.width() // 2, port.height() // 2), 0.2)
    stage.key(timeline.view, Qt.Key_A, hold=0.2)  # framed again, the moved key with the rest

    stage.say("Select both keys and drag the frame's edge to scale them")
    QtTest.QTest.keyClick(timeline.view, Qt.Key_A, Qt.ControlModifier)
    stage.wait(0.19)
    frame = editor.selection_frame()
    if frame is not None:
        right = port_point(QtCore.QPointF(frame.right(), frame.center().y()))
        drag(stage, port, (right.x(), right.y()), (right.x() - timeline.frames(14), right.y()), seconds=0.58)
        stage.wait(0.38)
    run.log("graph:scaled", keys=[(k.time, round(k.value, 2)) for k in editor.curve(cid).keys])

    keys = list(editor.curve(cid).keys)
    middle = (keys[0].time + keys[-1].time) / 2.0
    spot = port_point(editor._point(cid, middle, editor.curve(cid).evaluate(middle)))
    stage.say("Double-click the curve to insert a key")
    stage.double_click(port, (spot.x(), spot.y()), seconds=0.32)
    stage.wait(0.38)
    keys = list(editor.curve(cid).keys)
    run.log("graph:inserted", keys=[(k.time, round(k.value, 2)) for k in keys])

    inner = [k for k in keys if abs(k.time - middle) < 1.5]
    if inner:
        key = inner[0]
        here = port_point(editor._key_point(cid, key))
        stage.click(port, (here.x(), here.y()), seconds=0.26, hold=0.09)
        handle = port_point(editor._handle_point(cid, editor.curve(cid), key, "out"))
        stage.say("Alt+drag a handle to break the tangent")
        stage.hold_mods(Qt.AltModifier, port)
        drag(stage, port, (handle.x(), handle.y()), (handle.x() + 4, handle.y() - 36), seconds=0.51)
        stage.hold_mods(Qt.NoModifier, port)
        stage.wait(0.58)
        run.log("graph:broken", keys=[(k.time, round(k.value, 2), getattr(k, "broken", None))
                                      for k in editor.curve(cid).keys])


def s_shots(run):
    stage, timeline = run.stage, run.state["timeline"]
    prepare(run, "shots", "compact", "all", "B02", span=("IN_01", -9, "B03", 8))
    stage.begin("shots", "Shots and markers")
    framed(run, scene=False)
    port = timeline.port
    b01 = timeline.shot("B01")
    cut = round((b01.start + b01.end) / 2.0)
    spot = timeline.lane(cut)
    stage.glide(port, timeline.lane(cut - 40), 0.01)
    stage.say("Right-click a shot on the lane for its menu")
    stage.glide(port, spot, 0.26)
    menu_pick(run, lambda: context_menu(timeline, spot), ["Split Here"],
              "Split Here cuts the shot in two at the pointer", at=port.mapToGlobal(QtCore.QPoint(*spot)))
    stage.wait(0.51)
    proof(run, "shots:split")

    # The split's second half: the shot that starts at the cut (by place in the list, B01's first half was taken, and
    # merged back into A01).
    second = min(timeline.shots(), key=lambda s: abs(s.start - cut))
    run.log("shots:second", name=second.name, start=second.start, end=second.end)
    spot = timeline.lane((second.start + second.end) / 2.0)
    stage.glide(port, spot, 0.22)
    menu_pick(run, lambda: context_menu(timeline, spot), ["Merge", "Merge with Previous"],
              "Merge joins it back to its neighbour", at=port.mapToGlobal(QtCore.QPoint(*spot)))
    stage.wait(0.51)
    proof(run, "shots:merge")

    # A clip of the active shot (the others' are read-only), sent to its neighbor: B01 made the active shot first, as a
    # click on its block makes it, so the clip is the old filter's slide-out.
    store = timeline.controller.sequencer.store
    b01 = timeline.shot("B01")
    if b01 is not None:
        stage.click(port, timeline.lane((b01.start + b01.end) / 2.0), seconds=0.26, hold=0.09)
        stage.settle(0.2)
    active = store.active_shot_id
    mine = [(i, d) for i, d in timeline.clips(editable=True) if d.data.get("shot_id") == active
            and not d.data.get("is_audio") and d.duration > 4]
    run.log("shots:clips", active=active, found=[(str(d.data.get("obj")), round(d.start, 1)) for _i, d in mine])
    pick = [(i, d) for i, d in mine if str(d.data.get("obj")).endswith("|FILTER")] or mine
    if pick:
        item, data = pick[0]
        point = timeline.at(item)
        spot = (point.x(), point.y())
        last = timeline.shots()[-1].shot_id == active
        stage.glide(port, spot, 0.26)
        qmenu_pick(run, lambda: context_menu(timeline, spot),
                   ["Move to Shot", "Previous Shot" if last else "Next Shot"],
                   "Right-click a clip: Move to Shot sends its keys to another shot")
        stage.wait(0.58)
        run.log("shots:clip_moved", obj=str(data.data.get("obj")), shots=Scene.shots(),
                keys=Scene.keys("FILTER.translateZ"))

    b02 = timeline.shot("B02")
    spot = timeline.lane((b02.start + b02.end) / 2.0)
    stage.glide(port, spot, 0.22)
    menu_pick(run, lambda: context_menu(timeline, spot), ["Move To", "1."],
              "Move To re-slots a shot: B02 goes first, the rest follow", at=port.mapToGlobal(QtCore.QPoint(*spot)))
    stage.wait(0.58)
    proof(run, "shots:move")

    # A marker: the playhead put down, M, then its note written in its own menu.
    here = timeline.shots()[0].start + 40
    stage.say("Press M for a marker at the playhead; double-click it to note it")
    stage.click(port, timeline.ruler(here), seconds=0.26, hold=0.09)
    stage.key(timeline.view, Qt.Key_M, hold=0.22)
    # The playhead stepped well on, so its badge covers neither the marker's head nor its note (25 frames on, the badge
    # hid all of the note but its first word: scripts-6a's review).
    stage.click(port, timeline.ruler(here + 70), seconds=0.22, hold=0.07)
    items = list(timeline.widget._marker_set.items.values())
    run.log("shots:markers", count=len(items))
    if items:
        marker = items[-1]
        spot = (timeline.x(marker.marker_data.time), Timeline.RULER_Y)
        qmenu_pick(run, lambda: stage.double_click(port, spot, seconds=0.19), [],
                   "Press M for a marker at the playhead; double-click it to note it", note="Check the seal")
        stage.wait(0.77)
        run.log("shots:noted", notes=[m.note for m in timeline.widget._marker_set.markers.values()])


def qmenu_pick(run, open_menu, path, caption, note=None):
    """A Qt menu (blocking): hover each row with a submenu, click the last; or type *note* in its field."""
    stage = run.stage

    def walk():
        try:
            stage.say(caption)
            menu = QtWidgets.QApplication.activePopupWidget()
            run.log("qmenu", found=menu is not None, rows=[a.text() for a in menu.actions()][:20] if menu else None)
            if menu is None:
                return
            stage.wait(0.19)
            if note is not None:
                field = menu.findChild(QtWidgets.QLineEdit)
                stage.click(field, None, seconds=0.22, hold=0.05)
                stage.type_text(field, note, per_key=0.04)
                stage.wait(0.26)
                QtTest.QTest.keyClick(field, Qt.Key_Return)
                return
            for index, label in enumerate(path):
                action = next((a for a in menu.actions() if a.text().replace("&", "").startswith(label)), None)
                run.log("qmenu_row", label=label, found=action is not None)
                if action is None:
                    break
                spot = menu.actionGeometry(action).center()
                if index < len(path) - 1:
                    stage.glide(menu, spot, 0.22)
                    stage.settle(0.26)
                    # Along the row to its end, as a hand goes into a submenu: straight from its middle the pointer
                    # cut across the row, and the submenu closed and opened again (scripts-6a's review).
                    row = menu.actionGeometry(action)
                    stage.glide(menu, QtCore.QPoint(row.right() - 6, row.center().y()), 0.16)
                    sub = action.menu()
                    if sub is not None and not sub.isVisible():
                        sub.popup(menu.mapToGlobal(menu.actionGeometry(action).topRight()))
                        run.log("qmenu_sub", note="opened by popup()")
                        stage.settle(0.09)
                    menu = sub
                else:
                    stage.click(menu, spot, seconds=0.22, hold=0)
        except Exception:  # noqa: BLE001 - logged, and the menu closed so the step goes on
            import traceback

            run.log("menu_error", error=traceback.format_exc()[-1500:])
        finally:
            popup = QtWidgets.QApplication.activePopupWidget()
            while popup is not None:
                popup.close()
                popup = QtWidgets.QApplication.activePopupWidget() if popup.isVisible() is False else None

    when_open(lambda: isinstance(QtWidgets.QApplication.activePopupWidget(), QtWidgets.QMenu), walk)
    open_menu()
    QtWidgets.QApplication.processEvents()


def when_open(ready, act, tries=60):
    """Run *act* once *ready()* holds: polled, so it runs inside a blocking menu's own loop."""

    def poll(left=tries):
        if ready():
            act()
        elif left > 0:
            QtCore.QTimer.singleShot(50, lambda: poll(left - 1))
        else:
            stray = QtWidgets.QApplication.activeModalWidget() or QtWidgets.QApplication.activePopupWidget()
            if stray is not None:
                stray.close()

    QtCore.QTimer.singleShot(50, poll)


def context_menu(timeline, pos):
    """A right-click at *pos* of the timeline's viewport."""
    local = QtCore.QPoint(int(pos[0]), int(pos[1]))
    event = QtGui.QContextMenuEvent(QtGui.QContextMenuEvent.Mouse, local, timeline.port.mapToGlobal(local))
    QtWidgets.QApplication.sendEvent(timeline.port, event)


def menu_pick(run, open_menu, path, caption, at=None):
    """Open a menu (a blocking one too) and walk *path*: hover each row that fans out, click the last.

    *at* is where the right-click was (global): the menu is put there if it opened elsewhere.
    """
    stage = run.stage

    def rows(prefix):
        from uitk.widgets.context_menu import MenuRow

        found = []
        for top in QtWidgets.QApplication.topLevelWidgets():
            if not top.isVisible():
                continue
            for row in top.findChildren(MenuRow):
                if row.isVisible() and row.text().replace("&", "").startswith(prefix):
                    found.append(row)
        return found

    def walk():
        try:
            stage.say(caption)
            first = rows(path[0])
            if at is not None and first:
                menu = first[0].window()
                run.log("menu_at", asked=[at.x(), at.y()], opened=[menu.x(), menu.y()])
                if (menu.pos() - at).manhattanLength() > 4:
                    menu.move(at)
            stage.wait(0.3)
            for index, prefix in enumerate(path):
                found = rows(prefix)
                run.log("menu_row", prefix=prefix, found=[r.text() for r in found])
                if not found:
                    break
                row = found[0]
                if index < len(path) - 1:
                    stage.glide(row, QtCore.QPoint(row.width() // 3, row.height() // 2), 0.35)
                    # The hover that opens a flyout: its hover-intent timer checks the real
                    # pointer, which never moves here, so the list's own enter handler is called.
                    owner = row.parentWidget()
                    while owner is not None and not hasattr(owner, "_handle_widget_enter_event"):
                        owner = owner.parentWidget()
                    if owner is not None:
                        owner._handle_widget_enter_event(row)
                    stage.settle(0.3)
                else:
                    stage.click(row, QtCore.QPoint(row.width() // 3, row.height() // 2), seconds=0.35, hold=0)
        except Exception:  # noqa: BLE001 - logged, and the menu closed so the step goes on
            import traceback

            run.log("menu_error", error=traceback.format_exc()[-1500:])
        for top in QtWidgets.QApplication.topLevelWidgets():
            if top.isVisible() and top.windowType() == Qt.Popup:
                top.hide()

    when_open(lambda: bool(rows(path[0])), walk)
    open_menu()
    QtWidgets.QApplication.processEvents()


def start(work):
    run = Scenario(work, [s_setup, s_overview, s_ripple, s_clips, s_tracks, s_graph, s_shots])
    start.keep = run
    run.start()
