# coding=utf-8
"""The in-host half of a recorded tool demo: drive a Qt tool with synthetic input, keep a frame per beat.

Runs inside the application a demo records (one this tooling launched, on a desktop nobody sees). A
scenario calls a :class:`Stage`: it moves a pointer the recording draws, presses and drags through Qt's
own event path (so a widget reads buttons and modifiers as it would from a person), and after each beat
writes the stage as a PNG beside one line of ``frames.jsonl`` (segment, pointer, buttons, modifiers,
caption, hold). The frames carry no overlay: ``compose.py`` draws the pointer and the captions and
encodes, so a caption is reworded without recording again.

The stage is a rectangle of the desktop. Each tool window put on it is painted where it stands, by
Qt's own render, with the menus, dialogs and tips it raises; a window holding GPU content (a viewport)
is read with ``PrintWindow`` instead, which is the one call that returns such pixels from a hidden
desktop. The host's other windows are left out, wherever they stand.
"""
import ctypes
import json
import os
import re
import time
from ctypes import wintypes

from qtpy import QtCore, QtGui, QtTest, QtWidgets

Qt = QtCore.Qt


class WindowGrab:
    """A window's pixels by ``PrintWindow`` (``PW_RENDERFULLCONTENT``): a GPU viewport included."""

    PW_RENDERFULLCONTENT = 2

    class _Header(ctypes.Structure):
        _fields_ = [("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG), ("biHeight", wintypes.LONG),
                    ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                    ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG),
                    ("biYPelsPerMeter", wintypes.LONG), ("biClrUsed", wintypes.DWORD),
                    ("biClrImportant", wintypes.DWORD)]

    @classmethod
    def _api(cls):
        user, gdi = ctypes.windll.user32, ctypes.windll.gdi32
        handle = ctypes.c_void_p
        user.GetWindowDC.restype, user.GetWindowDC.argtypes = handle, [handle]
        user.ReleaseDC.argtypes = [handle, handle]
        user.GetWindowRect.argtypes = [handle, ctypes.POINTER(wintypes.RECT)]
        user.GetClientRect.argtypes = [handle, ctypes.POINTER(wintypes.RECT)]
        user.ClientToScreen.argtypes = [handle, ctypes.POINTER(wintypes.POINT)]
        user.PrintWindow.argtypes = [handle, handle, wintypes.UINT]
        gdi.CreateCompatibleDC.restype, gdi.CreateCompatibleDC.argtypes = handle, [handle]
        gdi.CreateCompatibleBitmap.restype = handle
        gdi.CreateCompatibleBitmap.argtypes = [handle, ctypes.c_int, ctypes.c_int]
        gdi.SelectObject.restype, gdi.SelectObject.argtypes = handle, [handle, handle]
        gdi.DeleteObject.argtypes = [handle]
        gdi.DeleteDC.argtypes = [handle]
        gdi.GetDIBits.argtypes = [handle, handle, wintypes.UINT, wintypes.UINT, ctypes.c_void_p,
                                  ctypes.c_void_p, wintypes.UINT]
        return user, gdi

    @classmethod
    def client(cls, hwnd):
        """The client area of *hwnd* as a ``QImage``, in the window's own (physical) pixels."""
        user, gdi = cls._api()
        frame, inner, origin = wintypes.RECT(), wintypes.RECT(), wintypes.POINT(0, 0)
        user.GetWindowRect(hwnd, ctypes.byref(frame))
        user.GetClientRect(hwnd, ctypes.byref(inner))
        user.ClientToScreen(hwnd, ctypes.byref(origin))
        width, height = frame.right - frame.left, frame.bottom - frame.top
        window_dc = user.GetWindowDC(hwnd)
        memory_dc = gdi.CreateCompatibleDC(window_dc)
        bitmap = gdi.CreateCompatibleBitmap(window_dc, width, height)
        previous = gdi.SelectObject(memory_dc, bitmap)
        try:
            user.PrintWindow(hwnd, memory_dc, cls.PW_RENDERFULLCONTENT)
            header = cls._Header(ctypes.sizeof(cls._Header), width, -height, 1, 32, 0, 0, 0, 0, 0, 0)
            pixels = ctypes.create_string_buffer(width * height * 4)
            gdi.SelectObject(memory_dc, previous)
            gdi.GetDIBits(memory_dc, bitmap, 0, height, pixels, ctypes.byref(header), 0)
        finally:
            gdi.DeleteObject(bitmap)
            gdi.DeleteDC(memory_dc)
            user.ReleaseDC(hwnd, window_dc)
        image = QtGui.QImage(pixels, width, height, width * 4, QtGui.QImage.Format_RGB32).copy()
        return image.copy(origin.x - frame.left, origin.y - frame.top, inner.right, inner.bottom)


class Stage:
    """A rectangle of the desktop, recorded a frame per beat while a scenario drives what stands in it.

    Parameters:
        out_dir: Where the frames and ``frames.jsonl`` go.
        rect: The stage, ``(x, y, width, height)`` in the desktop's (logical) coordinates.
        gpu_windows: Top-level widgets read with ``PrintWindow`` (a viewport).
        windows: The tools' own top-level windows, bottom first, rendered by Qt (``add`` puts one on
            later); what they pop up is painted with them.
        fps: Beats per second of the finished recording; a pointer glide takes ``seconds * fps * travel`` frames.
    """

    BACKGROUND = QtGui.QColor(38, 38, 38)
    #: How long the pointer takes to travel, against the seconds a step asks: below 1, every glide (and the clicks,
    #: drags and menu moves made of one) is that much brisker. Holds (:meth:`wait`) and real time (:meth:`settle`)
    #: stay as asked: a scenario sets it once for its whole clip.
    travel = 1.0

    def __init__(self, out_dir, rect, gpu_windows=(), windows=(), fps=20):
        os.makedirs(out_dir, exist_ok=True)
        self.out_dir = out_dir
        self.rect = QtCore.QRect(*rect)
        self.gpu_windows = list(gpu_windows)
        self.windows = list(windows)
        self.fps = fps
        self.cursor = QtCore.QPoint(self.rect.center())
        self.cursor_visible = True
        self.buttons = Qt.NoButton
        self.mods = Qt.NoModifier
        self.caption = ""
        self.segment = ""
        self.index = 0
        self.before_frame = None  # a scenario's hook, run before each frame is read (refresh a viewport)
        self._grabbed = None  # the widget a press went to: it gets the moves and the release
        self._scale = None
        self._log = open(os.path.join(out_dir, "frames.jsonl"), "a", encoding="utf-8")

    # ---- recording ----------------------------------------------------------------------------------------
    def begin(self, segment, title=""):
        """Start a segment: the frames from here are its own clip, led by *title*."""
        self.segment = segment
        self.caption = ""
        self._write({"event": "segment", "segment": segment, "title": title})

    def reframe(self, rect, windows=None, gpu_windows=None):
        """The stage from here: *rect* ``(x, y, width, height)`` and, where given, the *windows* and *gpu_windows* on
        it. A segment shows the scene only while something happens in it (USER 11-30): one where nothing does is
        reframed on the tool's panel alone, and its clip is that rectangle's size (``compose.encode``). Called right
        after ``begin``, before the segment's first frame (a segment is one size, and the encoder refuses one that is
        not); a pointer left outside the new frame starts at its middle."""
        self.rect = QtCore.QRect(*rect)
        if windows is not None:
            self.windows = list(windows)
        if gpu_windows is not None:
            self.gpu_windows = list(gpu_windows)
        if not self.rect.contains(self.cursor):
            self.cursor = QtCore.QPoint(self.rect.center())

    def say(self, text):
        """The caption under the frames from here."""
        self.caption = text

    def frame(self, hold=1):
        """Read the stage as it stands now; *hold* is how many beats the frame stays up."""
        app = QtWidgets.QApplication.instance()
        app.processEvents()
        if self.before_frame:
            self.before_frame()
        image = self._compose()
        name = "f%05d.png" % self.index
        image.save(os.path.join(self.out_dir, name), "PNG", 60)
        scale = self._scale or 1.0
        local = self.cursor - self.rect.topLeft()
        self._write({"event": "frame", "file": name, "hold": int(max(1, hold)), "segment": self.segment,
                     "cursor": [local.x() * scale, local.y() * scale] if self.cursor_visible else None,
                     "pressed": self.buttons != Qt.NoButton, "mods": self._mod_names(), "caption": self.caption})
        self.index += 1

    def still(self, name=""):
        """Keep the stage as it stood at the last frame as a page's still: the encoder writes the bare frame (no
        pointer, no caption strip) beside the clips as ``<demo>.png``, or ``<demo>_<name>.png``."""
        if not self.index:
            self.frame()
        self._write({"event": "still", "name": name, "file": "f%05d.png" % (self.index - 1)})

    def beats(self, seconds):
        """The frames a glide of *seconds* takes at the stage's :attr:`travel`."""
        return max(1, round(seconds * self.travel * self.fps))

    def wait(self, seconds):
        """Hold the stage as it stands for *seconds*."""
        self.frame(hold=max(1, round(seconds * self.fps)))

    def settle(self, seconds=0.3):
        """Let timers and animations run for *seconds* of real time, a frame per beat."""
        beats = max(1, round(seconds * self.fps))
        for _ in range(beats):
            QtTest.QTest.qWait(int(1000 / self.fps))
            self.frame()

    def close(self):
        self._write({"event": "end"})
        self._log.close()

    def _write(self, record):
        self._log.write(json.dumps(record) + "\n")
        self._log.flush()

    def _mod_names(self):
        names = (("Ctrl", Qt.ControlModifier), ("Shift", Qt.ShiftModifier), ("Alt", Qt.AltModifier))
        return [name for name, flag in names if self.mods & flag]

    def _compose(self):
        gpu = [(w, WindowGrab.client(int(w.winId()))) for w in self.gpu_windows if w.isVisible()]
        if self._scale is None:
            ratios = [img.width() / float(max(1, w.width())) for w, img in gpu]
            screen = QtWidgets.QApplication.primaryScreen()
            self._scale = ratios[0] if ratios else float(screen.devicePixelRatio())
        scale = self._scale
        canvas = QtGui.QImage(round(self.rect.width() * scale), round(self.rect.height() * scale),
                              QtGui.QImage.Format_RGB32)
        canvas.fill(self.BACKGROUND)
        painter = QtGui.QPainter(canvas)
        painter.setRenderHint(QtGui.QPainter.SmoothPixmapTransform, True)
        origin = self.rect.topLeft()

        def place(widget):
            spot = widget.mapToGlobal(QtCore.QPoint(0, 0)) - origin
            return QtCore.QRectF(spot.x() * scale, spot.y() * scale, widget.width() * scale, widget.height() * scale)

        for widget, image in gpu:
            painter.drawImage(place(widget), image)
        for widget in self._qt_windows():
            target = place(widget).toRect()
            # A window marked ``demo_clear`` is a clear overlay over the whole screen (the marking menu's): what
            # stands behind it shows sharp, as on a desktop.
            if widget.testAttribute(Qt.WA_TranslucentBackground) and not widget.property("demo_clear"):
                self._frost(painter, canvas, target)
            painter.drawPixmap(target, widget.grab())
        painter.end()
        return canvas

    #: How far the canvas under a translucent window is shrunk to blur it (a scale down and back up, smoothed).
    FROST = 14

    @classmethod
    def _frost(cls, painter, canvas, rect):
        """Blur the canvas under *rect*, as the desktop compositor blurs what stands behind a translucent window (a
        uitk menu or message box): its own grab carries only its tinted see-through fill, and over the sharp canvas the
        text beneath read through it."""
        rect = rect.intersected(canvas.rect())
        if rect.width() < 2 or rect.height() < 2:
            return
        under = canvas.copy(rect)
        small = under.scaled(max(1, rect.width() // cls.FROST), max(1, rect.height() // cls.FROST),
                             Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
        painter.drawImage(rect.topLeft(), small.scaled(rect.width(), rect.height(), Qt.IgnoreAspectRatio,
                                                       Qt.SmoothTransformation))

    @staticmethod
    def _id(widget):
        """A widget's identity: its C++ address (a host hands out a new wrapper for each lookup); a window that is no
        Qt object (a host's own, read by its handle: ``blender_host.NativeWindow``), the object itself."""
        try:
            import shiboken6 as shiboken
        except ImportError:  # pragma: no cover - older hosts
            import shiboken2 as shiboken
        try:
            return shiboken.getCppPointer(widget)[0]
        except TypeError:
            return id(widget)

    def add(self, widget):
        """Put a tool's window on the stage: it is painted where it stands, with what it pops up."""
        self.windows.append(widget)
        return widget

    def _qt_windows(self):
        """The stage's Qt windows, bottom first: the tools' own, then what they pop up, then tips.

        The host's other windows are never painted, wherever they stand: only a window put on the
        stage, a window one of those owns (a dialog, an editor), a popup and a tip.
        """
        own = [self._id(widget) for widget in self.windows]
        skip = [self._id(widget) for widget in self.gpu_windows]
        found = []
        for widget in QtWidgets.QApplication.topLevelWidgets():
            key = self._id(widget)
            if not widget.isVisible() or key in skip or widget.width() < 2:
                continue
            if not self.rect.intersects(widget.frameGeometry()):
                continue
            kind = widget.windowType()
            if key in own:
                rank = (0, own.index(key))
            elif kind == Qt.ToolTip:
                rank = (3, 0)
            elif kind == Qt.Popup:
                rank = (2, self._depth(widget))  # a list opened from a menu paints over that menu
            elif self._owned(widget, own):
                rank = (1, 0)
            else:
                continue
            found.append((rank, len(found), widget))
        return [widget for _rank, _order, widget in sorted(found, key=lambda item: item[:2])]

    @staticmethod
    def _depth(widget):
        """How many windows deep *widget* was opened: its owners, counted."""
        depth, parent = 0, widget.parentWidget()
        while parent is not None and depth < 16:
            depth, parent = depth + 1, parent.window().parentWidget()
        return depth

    def _owned(self, widget, own):
        parent = widget.parentWidget()
        while parent is not None:
            if self._id(parent.window()) in own:
                return True
            parent = parent.window().parentWidget()
        return False

    # ---- the pointer --------------------------------------------------------------------------------------
    @staticmethod
    def _point(widget, pos):
        if pos is None:
            return widget.rect().center()
        return pos if isinstance(pos, QtCore.QPoint) else QtCore.QPoint(int(pos[0]), int(pos[1]))

    def _send(self, kind, widget, local, button=Qt.NoButton):
        local_f = QtCore.QPointF(local)
        event = QtGui.QMouseEvent(kind, local_f, QtCore.QPointF(widget.mapToGlobal(local)), button, self.buttons,
                                  self.mods)
        QtWidgets.QApplication.sendEvent(widget, event)

    def _hover(self, widget, global_pos):
        """A move with no button held goes to *widget*, the one glided over; a held one to what was pressed."""
        target = self._grabbed or widget
        if not isinstance(target, QtWidgets.QWidget):
            return  # a host's own window (``blender_host.NativeWindow``): the pointer is drawn over it, no event sent
        self._send(QtCore.QEvent.MouseMove, target, target.mapFromGlobal(global_pos))

    def _path(self, widget, pos=None, seconds=0.5, beats=None):
        """The pointer moved to *pos* of *widget* over *seconds* (or a fixed count of *beats*), eased: each beat
        moves :attr:`cursor` and yields it, for the caller to send its move to whoever takes it, then draw the frame."""
        end = widget.mapToGlobal(self._point(widget, pos))
        start = QtCore.QPoint(self.cursor)
        beats = beats or self.beats(seconds)
        for beat in range(1, beats + 1):
            t = beat / float(beats)
            eased = t * t * (3.0 - 2.0 * t)
            self.cursor = QtCore.QPoint(round(start.x() + (end.x() - start.x()) * eased),
                                        round(start.y() + (end.y() - start.y()) * eased))
            yield self.cursor

    def glide(self, widget, pos=None, seconds=0.5):
        """Move the pointer to *pos* of *widget* over *seconds*, eased, a frame per beat."""
        for cursor in self._path(widget, pos, seconds):
            self._hover(widget, cursor)
            self.frame()

    def press(self, widget, pos=None, button=Qt.LeftButton):
        local = self._point(widget, pos)
        if not widget.rect().contains(local):
            # What the press was meant for is not in view: a person cannot press there, and sent anyway the event
            # lands on whatever the widget makes of a point outside itself (a header's divider, dragged).
            raise ValueError("a press at (%d, %d) is outside its widget (%d x %d): what it was meant for is not in view"
                             % (local.x(), local.y(), widget.width(), widget.height()))
        window = widget.window()
        if not window.isActiveWindow() and not window.testAttribute(Qt.WA_ShowWithoutActivating):
            window.activateWindow()  # as a real press first does: a list an inactive window opens closes as it activates
            QtTest.QTest.qWaitForWindowActive(window, 500)
        self.cursor = widget.mapToGlobal(local)
        self.buttons = button
        self._grabbed = widget
        self._send(QtCore.QEvent.MouseButtonPress, widget, local, button)
        self.frame()

    def release(self, button=Qt.LeftButton):
        widget = self._grabbed
        self.buttons = Qt.NoButton
        if widget is not None:
            self._send(QtCore.QEvent.MouseButtonRelease, widget, widget.mapFromGlobal(self.cursor), button)
        self._grabbed = None
        self.frame()

    def click(self, widget, pos=None, button=Qt.LeftButton, seconds=0.5, hold=0.25):
        """Glide to *pos* of *widget*, then press and release there."""
        self.glide(widget, pos, seconds)
        self.press(widget, pos, button)
        self.wait(0.1)
        self.release(button)
        if hold:
            self.wait(hold)

    def click_away(self, popup, pos, seconds=0.4):
        """Glide to *pos* of *popup*, a point beside it, and click there: a popup holds the mouse, so the press is its,
        and it closes as it does on a person's click beside it."""
        local = self._point(popup, pos)
        self.glide(popup, local, seconds)
        self.buttons = Qt.LeftButton
        self._send(QtCore.QEvent.MouseButtonPress, popup, local, Qt.LeftButton)
        self.frame()
        self.buttons = Qt.NoButton
        if popup.isVisible():
            self._send(QtCore.QEvent.MouseButtonRelease, popup, local, Qt.LeftButton)
        self.frame()

    def pick(self, combo, text):
        """Open *combo* by a click and click its row *text*. Returns how it went: ``"clicked"``, or ``"set"`` where its
        list did not open on the click (the row is then set, and the clip shows the combo change without its list)."""
        self.click(combo, None, seconds=0.5, hold=0.1)
        self.settle(0.3)
        index = combo.findText(text) if hasattr(combo, "findText") else -1
        if index < 0:
            raise ValueError("%r has no row %r" % (combo.objectName(), text))
        view = combo.view() if hasattr(combo, "view") else None
        if view is not None and view.isVisible():
            rect = view.visualRect(view.model().index(index, 0))
            port = view.viewport()
            # On the row where it shows: a row can measure wider than the list's popup (an Emissive Groups State list,
            # 62 px across, its rows 128), and a press past the popup's edge reaches nothing.
            spot = QtCore.QPoint(min(rect.center().x(), port.width() // 2), rect.center().y())
            self.click(port, spot, seconds=0.4, hold=0.1)
            how = "clicked"
        else:
            combo.setCurrentIndex(index)
            how = "set"
        self.settle(0.3)
        return how

    def tab(self, bar, text):
        """Click the tab *text* of the tab row *bar* (a ``QTabBar``)."""
        for index in range(bar.count()):
            if bar.tabText(index) == text:
                self.click(bar, bar.tabRect(index).center(), seconds=0.5, hold=0.1)
                self.settle(0.3)
                return
        raise ValueError("%r has no tab %r" % (bar.objectName(), text))

    def double_click(self, widget, pos=None, seconds=0.5):
        self.click(widget, pos, seconds=seconds, hold=0)
        local = self._point(widget, pos)
        self.buttons = Qt.LeftButton
        self._send(QtCore.QEvent.MouseButtonDblClick, widget, local, Qt.LeftButton)
        self.buttons = Qt.NoButton
        self._send(QtCore.QEvent.MouseButtonRelease, widget, local, Qt.LeftButton)
        self.frame()

    def drag(self, widget, start, end, seconds=1.2, button=Qt.LeftButton, approach=0.5, linger=0.3):
        """Glide to *start*, press, glide to *end* with the button held, release."""
        self.glide(widget, start, approach)
        self.press(widget, start, button)
        self.wait(0.15)
        self.glide(widget, end, seconds)
        if linger:
            self.wait(linger)
        self.release(button)

    def wheel(self, widget, pos=None, steps=1, per_beat=1):
        """Turn the wheel over *pos* of *widget*: *steps* notches (negative: toward the user)."""
        local = self._point(widget, pos)
        self.cursor = widget.mapToGlobal(local)
        notch = 120 if steps > 0 else -120
        for _ in range(abs(steps)):
            event = QtGui.QWheelEvent(QtCore.QPointF(local), QtCore.QPointF(self.cursor), QtCore.QPoint(0, 0),
                                      QtCore.QPoint(0, notch * per_beat), self.buttons, self.mods,
                                      Qt.NoScrollPhase, False)
            QtWidgets.QApplication.sendEvent(widget, event)
            self.frame()

    # ---- the keyboard -------------------------------------------------------------------------------------
    _MOD_KEYS = ((Qt.ShiftModifier, Qt.Key_Shift), (Qt.ControlModifier, Qt.Key_Control), (Qt.AltModifier, Qt.Key_Alt))

    def hold_mods(self, mods, widget=None):
        """Hold *mods* down (``Qt.NoModifier`` lets go): the application's modifier state follows.

        The key events go in through the window system's path, so ``QApplication.keyboardModifiers()``
        reads as it would with the keys held, and a tool that lights its legend on a modifier sees them.
        """
        window = (widget or QtWidgets.QApplication.activeWindow() or self._any_window()).window().windowHandle()
        for flag, key in self._MOD_KEYS:
            was, now = bool(self.mods & flag), bool(mods & flag)
            if now and not was:
                self.mods = self.mods | flag
                QtTest.QTest.keyPress(window, key, self.mods)
            elif was and not now:
                self.mods = self.mods & ~flag
                QtTest.QTest.keyRelease(window, key, self.mods)
        self.frame()

    def key(self, widget, key, mods=Qt.NoModifier, hold=0.3):
        QtTest.QTest.keyClick(widget, key, mods)
        self.wait(hold)

    def type_text(self, widget, text, per_key=0.05):
        for char in text:
            QtTest.QTest.keyClicks(widget, char)
            self.wait(per_key)

    @staticmethod
    def when_open(find, act, alive=None, within=None, missed=None):
        """Call *act(window)* once *find()* returns a window, polling until then: a window a step's next click opens,
        which runs a modal loop of its own. Polling stops, calling *missed()*, once *alive()* is False (the step that
        armed it has ended) or *within* seconds pass: a poller left alive would act on a later, unrelated window."""
        deadline = None if within is None else time.monotonic() + within

        def poll():
            # Its step first: a poller whose step has ended never acts, whatever has opened since.
            if (alive is not None and not alive()) or (deadline is not None and time.monotonic() > deadline):
                if missed:
                    missed()
                return
            window = find()
            if window is not None:
                act(window)
                return
            QtCore.QTimer.singleShot(80, poll)

        QtCore.QTimer.singleShot(120, poll)

    def hold_dialog(self, answer, hold, log=None, done=None, within=None, alive=None):
        """Hold the next message box up for *hold* seconds, on camera, then click its *answer* button (else its
        default: a box left open holds the run until it times out). A passive report (no buttons) is read, then
        accepted, as its own timer would. *log* ``(event, **data)`` is told what it said and any error, *done*
        ``(answered)`` is called once it is answered or missed (:meth:`when_open`). A scenario's own
        :meth:`Scenario.hold_dialog` pauses its auto-answer for it."""
        import traceback

        def find():
            return next((w for w in QtWidgets.QApplication.topLevelWidgets()
                         if isinstance(w, QtWidgets.QMessageBox) and w.isVisible()), None)

        def act(box):
            self._grabbed = None  # the press that opened it is spent
            if log:
                log("dialog_held", text=box.text()[:400], buttons=[b.text() for b in box.buttons()],
                    geometry=[box.x(), box.y(), box.width(), box.height()])
            self.add(box)
            try:
                self.settle(0.2)
                self.wait(hold)
                if not box.buttons():
                    box.accept()  # what its auto-close does: close() alone is ignored with no escape button
                    return
                button = next((b for b in box.buttons() if b.text().replace("&", "") == answer), None)
                if button is None:
                    if log:
                        log("dialog_unanswered", answer=answer)
                    button = box.defaultButton() or box.buttons()[0]
                self.click(button, seconds=0.5, hold=0)
            except Exception:  # noqa: BLE001 - logged, and the box closed: an open one would hold the run
                if log:
                    log("dialog_error", error=traceback.format_exc()[-1500:])
                box.reject()
            finally:
                if box in self.windows:
                    self.windows.remove(box)
                if done:
                    done(True)

        self.when_open(find, act, alive=alive, within=within, missed=(lambda: done(False)) if done else None)

    def keep_inside(self, window):
        """Slide a top-level *window* into the stage, as the screen holds it: the stage is the frame a clip shows. One
        larger than the stage keeps its left and top edges (a form's title and fields) in it."""
        frame = window.frameGeometry()
        right, bottom = self.rect.x() + self.rect.width(), self.rect.y() + self.rect.height()
        x = max(min(frame.x(), right - frame.width()), self.rect.left())
        y = max(min(frame.y(), bottom - frame.height()), self.rect.top())
        if (x, y) != (frame.x(), frame.y()):
            window.move(x, y)

    def fill_form(self, values, hold=0.6, log=None, alive=None, within=None):
        """Answer the next uitk ``FormPanel`` to open, on camera: each field of *values* (``{name: text}``) cleared and
        typed, then its accept button pressed. Called before the click that opens the form (``exec_panel`` runs a
        modal loop of its own). A field the form lacks, or an accept button left disabled (its validation failed), is
        logged and the form closed: an open form holds the run. *log*, *alive*, *within*: as :meth:`hold_dialog`."""
        import traceback

        from uitk.widgets.formPanel import FormPanel

        def find():
            return next((w for w in QtWidgets.QApplication.topLevelWidgets()
                         if isinstance(w, FormPanel) and w.isVisible()), None)

        def act(form):
            self._grabbed = None  # the press that opened it is spent
            self.add(form)
            try:
                self.settle(0.3)  # its first show's fit
                self.keep_inside(form)
                for name, text in values.items():
                    field = form.editor(name)
                    if field is None:
                        raise KeyError("the form has no field %r" % name)
                    self.click(field, seconds=0.4, hold=0.05)
                    field.selectAll()
                    self.type_text(field, text)
                self.wait(hold)
                if log:
                    log("form", values=form.values())
                accept = form.button_box.button(QtWidgets.QDialogButtonBox.Ok)
                if not accept.isEnabled():
                    raise ValueError("its accept button is disabled: the values did not validate")
                self.click(accept, seconds=0.5, hold=0)
            except Exception:  # noqa: BLE001 - logged, and the form closed: an open one would hold the run
                if log:
                    log("form_error", error=traceback.format_exc()[-1500:])
                form.close()
            finally:
                if form in self.windows:
                    self.windows.remove(form)

        self.when_open(find, act, alive=alive, within=within,
                       missed=(lambda: log("form_missed", fields=sorted(values))) if log else None)

    def _any_window(self):
        for widget in self._qt_windows():
            return widget
        return (self.gpu_windows or [None])[0]


class Gesture:
    """The marking menu, driven as a hand drives it: the key held, a button pressed, the pointer glided over the
    pages that open under it, the button let go on a row.

    The menu reads the pointer and the widget under it from the desktop (``QCursor.pos``, ``QApplication.widgetAt``),
    which on the recording's desktop is nobody's hand: both answer for the stage's pointer while the demo runs, the
    second by the menu's own geometry. A move goes to whichever widget holds the mouse, as the window system sends it:
    the menu passes the hold to the button under the pointer, and takes it back as the pointer leaves.
    """

    def __init__(self, run, menu):
        self.run, self.stage, self.menu = run, run.stage, menu
        self.button = Qt.NoButton
        QtGui.QCursor.pos = staticmethod(lambda *_args: QtCore.QPoint(self.stage.cursor))
        QtWidgets.QApplication.widgetAt = staticmethod(self.widget_at)
        menu.mouse_tracking._buttons_provider = lambda: self.stage.buttons
        menu.setProperty("demo_clear", True)  # a clear overlay: the scene shows through it sharp (``Stage._compose``)
        self.stage.add(menu)
        # The pages are built from the host's own loop, which a step holds: built here, before the first key press.
        menu.host.preload_only_from_host_loop = False
        app = QtWidgets.QApplication.instance()
        deadline = QtCore.QDeadlineTimer(60000)
        while menu._preload_queue is not None and not deadline.hasExpired():
            app.processEvents(QtCore.QEventLoop.AllEvents, 50)

    def widget_at(self, *where):
        """The widget at a desktop point, by geometry: the menu's item there while it is up (its page and the clear
        overlay around it answer None, as a click passes through them), else the stage's topmost window's."""
        point = where[0] if len(where) == 1 else QtCore.QPoint(int(where[0]), int(where[1]))
        menu = self.menu
        if menu.isVisible():
            child = menu.childAt(menu.mapFromGlobal(point))
            page = menu.sb.active_ui
            bare = (None, page, page.centralWidget() if page is not None and hasattr(page, "centralWidget") else None)
            return None if any(child is one for one in bare) else child
        for window in reversed(self.stage._qt_windows()):
            if window.frameGeometry().contains(point):
                return window.childAt(window.mapFromGlobal(point)) or window
        return None

    @property
    def page(self):
        """The menu page that is up."""
        return self.menu.sb.active_ui

    def _holder(self):
        return QtWidgets.QWidget.mouseGrabber() or self.menu

    def open(self, button=Qt.RightButton, read=0.0):
        """The key goes down (the heads-up page, held *read* seconds to be read), then *button* (its menu), where the
        pointer is."""
        self.menu.activate(Qt.NoButton)
        self.stage.settle(0.15)
        if read:
            self.stage.wait(read)
        self.button = self.stage.buttons = button
        self.stage._send(QtCore.QEvent.MouseButtonPress, self.menu, self.menu.mapFromGlobal(self.stage.cursor), button)
        self.stage.settle(0.35)

    def glide(self, widget, pos=None, seconds=0.5, settle=0.3):
        """Move the pointer to *pos* of *widget* with the button held; the page it opens is up after *settle*."""
        stage = self.stage
        for cursor in stage._path(widget, pos, seconds):
            holder = self._holder()
            stage._send(QtCore.QEvent.MouseMove, holder, holder.mapFromGlobal(cursor))
            stage.frame()
        if settle:
            stage.settle(settle)

    def reach(self, trigger, row, seconds=0.5, settle=0.3):
        """From *trigger* (a row whose flyout is open) onto *row* of that flyout: across at the trigger's height, then
        along the flyout. A straight line would cross the rows under the trigger, each opening a flyout of its own."""
        level = trigger.mapToGlobal(trigger.rect().center()).y()
        across = QtCore.QPoint(row.mapToGlobal(row.rect().center()).x(), level)
        self.glide(row, row.mapFromGlobal(across), seconds * 0.5, settle=0.1)
        self.glide(row, None, seconds * 0.5, settle=settle)

    def let_go(self, on=None):
        """The button comes up where the pointer is (a row there runs), then the key. *on*: the row meant; a pointer
        that is on another is an error raised before the button comes up, so no other tool runs."""
        under = self.widget_at(self.stage.cursor)
        if on is not None and not (under is on or (under is not None and on.isAncestorOf(under))):
            raise RuntimeError("the pointer is on %r (%s), not on the row meant" % (
                under.text() if hasattr(under, "text") else under, type(under).__name__))
        stage, holder = self.stage, self._holder()
        button, self.button = self.button, Qt.NoButton
        stage.buttons = Qt.NoButton
        stage._send(QtCore.QEvent.MouseButtonRelease, holder, holder.mapFromGlobal(stage.cursor), button)
        QtWidgets.QApplication.processEvents()
        self.menu.release()
        stage.frame()

    @staticmethod
    def item(listing, text):
        """The row *text* of an expandable *listing* (a list, or a row's ``sublist``)."""
        for row in listing.get_items():
            if listing.get_item_text(row) == text:
                return row
        raise KeyError("no row %r in %s" % (text, [listing.get_item_text(row) for row in listing.get_items()]))


class Scenario:
    """A demo's steps, run one after another on the host's own event loop, each logged as it ends.

    A step is a function taking the scenario; what it leaves in ``state`` the next step reads. The log
    (``log.jsonl`` beside the frames) is what the launcher waits on: ``step_ok`` / ``step_error`` per
    step, then ``done``. A message box a step raises is answered by its affirmative button and logged.
    """

    AFFIRM = ("Insert", "Yes", "OK", "Build", "Override All")
    #: Seconds a box that may follow a held one is waited for (:meth:`hold_dialog`'s *then*).
    FOLLOW_UP = 4.0
    #: A box that offers to install software is declined, never answered: a run that let tentacle's app handler
    #: pip-install extapps put a copy into the Python user site a person's own Maya reads.
    INSTALL = re.compile(r"\binstall", re.IGNORECASE)

    def __init__(self, work, steps):
        import demos

        self.work = work
        self.steps = demos.chosen_steps(steps)  # all, or the setup and the steps a run names (``--steps``)
        self.state = {}
        self.stage = None
        self._step = 0  # bumped as each step ends (:meth:`_armed`)
        os.makedirs(work, exist_ok=True)
        self._log_path = os.path.join(work, "log.jsonl")
        self._watcher = QtCore.QTimer()
        self._watcher.timeout.connect(self._answer)

    def log(self, event, **data):
        data["event"] = event
        with open(self._log_path, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(data, default=str) + "\n")

    def _answer(self):
        for widget in QtWidgets.QApplication.topLevelWidgets():
            if isinstance(widget, QtWidgets.QMessageBox) and widget.isVisible():
                buttons = widget.buttons()
                if not buttons:
                    continue  # a passive report: it closes itself
                self.log("dialog", text=widget.text()[:400], buttons=[b.text() for b in buttons])
                if self.INSTALL.search(widget.text()):
                    no = (QtWidgets.QMessageBox.RejectRole, QtWidgets.QMessageBox.NoRole)
                    declined = [b for b in buttons if widget.buttonRole(b) in no]
                    self.log("declined", text=widget.text()[:200])
                    if declined:
                        declined[0].click()
                    else:
                        widget.reject()
                    continue
                chosen = [b for b in buttons if b.text().strip("&") in self.AFFIRM]
                (chosen[0] if chosen else (widget.defaultButton() or buttons[0])).click()

    def _armed(self):
        """A predicate true while the step running now runs: what a poller a step arms checks before it acts."""
        step = self._step
        return lambda: step == self._step

    def hold_dialog(self, answer, hold, then=()):
        """The next message box held on camera and answered *answer* (:meth:`Stage.hold_dialog`), the auto-answer
        paused until then: called before the click that opens it. *then*: ``(answer, hold)`` for each box that may
        follow it, each held when it opens within :attr:`FOLLOW_UP` seconds of the last. A box that never opens is
        let go when its step ends, the auto-answer back (:meth:`_run`)."""
        self._watcher.stop()
        follow, alive = list(then), self._armed()

        expected = [answer]

        def done(answered):
            if not answered and expected:
                self.log("dialog_missed", answer=expected[0])
            if answered and follow and alive():
                expected[:] = [follow[0][0]]
                self.stage.hold_dialog(*follow.pop(0), log=self.log, done=done, within=self.FOLLOW_UP, alive=alive)
            else:
                expected[:] = []
                self._watcher.start(250)

        self.stage.hold_dialog(answer, hold, log=self.log, done=done, alive=alive)

    def fill_form(self, values, hold=0.6):
        """The next uitk form filled on camera and accepted (:meth:`Stage.fill_form`), let go when its step ends."""
        self.stage.fill_form(values, hold=hold, log=self.log, alive=self._armed())

    def start(self):
        self._watcher.start(250)
        QtCore.QTimer.singleShot(500, lambda: self._run(0))

    def _run(self, index):
        import traceback

        if index >= len(self.steps):
            if self.stage is not None:
                self.stage.close()
            self.log("done")
            return
        step = self.steps[index]
        try:
            step(self)
            self.log("step_ok", step=step.__name__)
        except Exception:  # noqa: BLE001 - a failed step is the recording's finding, said in its log
            self.log("step_error", step=step.__name__, error=traceback.format_exc()[-2500:])
        self._step += 1  # what the step armed and never saw open is let go, the auto-answer back
        if not self._watcher.isActive():
            self._watcher.start(250)
        QtCore.QTimer.singleShot(400, lambda: self._run(index + 1))
