# coding=utf-8
"""What a recorded demo asks of Blender: a beat recorded in a Blender the run launches, into the same clip.

A Maya scenario hands a beat over when a tool it runs launches Blender (the Blender Bridge's Send): Blender then
stands on the private desktop the run's Maya does, and is the run's own, never one a person opened. Its
configuration is the run's as well (:meth:`BlenderHost.environment`: its preferences, scripts, data files,
extensions and temp folder under the run's folder), so no frame shows a person's preferences, recent files or
add-ons, and nothing of theirs is written. Only Qt is borrowed, read-only: the PySide6 tentacle provisioned for
that Blender (``TENTACLE_QT_DEPS``).

The startup script the run gives it (:meth:`BlenderHost.launching`) waits for the tool's work to land (an object
by name) and for the Maya stage to hand over (:meth:`BlenderHost.wait`), then plays the beat's *actions* on a
:class:`~demos.stage.Stage` of its own (:class:`BlenderBeat`): Blender's window read by ``PrintWindow``
(:class:`NativeWindow`) under tentacle's Qt windows, the frames numbered on from the Maya stage's, in its segment
and its size. Blender draws only between its own events, and a step holds them: each frame first forces a redraw
(``wm.redraw_timer``). Then it logs ``done`` and quits, and the Maya stage goes on after its frames.
"""
import contextlib
import ctypes
import json
import os
import sys
import time
import traceback
from ctypes import wintypes

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # the folder ``demos`` is imported from
#: The packages a beat in Blender loads (tentacle's menu over blendertk).
PACKAGES = ("pythontk", "uitk", "blendertk", "tentacle", "extapps")


class BlenderHost:
    """The Maya side of a hand-over: the environment a tool launches Blender in, and the wait for its beat."""

    #: The folder of a run's work the Blender's own files live under: its configuration, temp folder and log.
    FOLDER = "blender"
    #: Seconds a beat in Blender may take, from the launch to its ``done``.
    TIMEOUT = 300

    @classmethod
    def folder(cls, work):
        return os.path.join(work, cls.FOLDER)

    @classmethod
    def environment(cls, work):
        """The variables a Blender the run launches starts with: its user folders and temp folder the run's, so it
        reads and writes nothing of a person's (a GUI Blender leaves ``quit.blend`` in ``TEMP``)."""
        root = cls.folder(work)
        folders = {"BLENDER_USER_CONFIG": "config", "BLENDER_USER_SCRIPTS": "scripts",
                   "BLENDER_USER_DATAFILES": "datafiles", "BLENDER_USER_EXTENSIONS": "extensions", "TEMP": "temp",
                   "TMP": "temp"}
        env = {name: os.path.join(root, sub) for name, sub in folders.items()}
        for path in env.values():
            os.makedirs(path, exist_ok=True)
        return env

    @classmethod
    @contextlib.contextmanager
    def launching(cls, run, ready, actions):
        """The environment a tool launches Blender in, within the ``with``: :meth:`environment`, with a startup script
        that records the beat once *ready* (an object's name) is in its scene, playing *actions* (:class:`BlenderBeat`).
        The run's own environment is put back after."""
        import demos

        root = cls.folder(run.work)
        env = cls.environment(run.work)
        plan = {"work": root, "frames": run.stage.out_dir, "ready": ready, "actions": list(actions),
                "size": [run.stage.rect.width(), run.stage.rect.height()], "travel": run.stage.travel,
                "segment": run.stage.segment, "timeout": cls.TIMEOUT,
                "paths": [HERE] + demos.package_paths(*PACKAGES)}
        path = os.path.join(root, "plan.json")
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(plan, handle, indent=1)
        startup = os.path.join(env["BLENDER_USER_SCRIPTS"], "startup")
        os.makedirs(startup, exist_ok=True)
        with open(os.path.join(startup, "demo_stage.py"), "w", encoding="utf-8") as handle:
            handle.write(STARTUP.format(plan=path))
        kept = {name: os.environ.get(name) for name in env}
        os.environ.update(env)
        try:
            yield plan
        finally:
            for name, value in kept.items():
                if value is None:
                    os.environ.pop(name, None)
                else:
                    os.environ[name] = value

    @classmethod
    def wait(cls, run, idle, timeout=None):
        """Hand the stage to the Blender a tool launched and wait for its beat: the frames written so far are kept,
        the next number handed over; *idle(seconds)* keeps the host's own loop turning meanwhile. The Maya stage goes
        on after the frames Blender wrote. A Blender that does not quit is ended (:meth:`_end`): it is the run's own,
        by the process it logged."""
        root = cls.folder(run.work)
        run.stage._log.flush()
        with open(os.path.join(root, "handed.json"), "w", encoding="utf-8") as handle:
            json.dump({"index": run.stage.index, "caption": run.stage.caption}, handle)
        log = os.path.join(root, "log.jsonl")
        deadline = time.time() + (timeout or cls.TIMEOUT)
        while time.time() < deadline:
            records = cls.records(log)
            done = [record for record in records if record["event"] in ("done", "beat_failed")]
            if done:
                back = [record for record in records if record["event"] == "handed_back"]
                if back:
                    run.stage.index = back[-1]["index"]
                run.log("blender_beat", events=[record["event"] for record in records],
                        errors=[record.get("error", "")[-1500:] for record in records if "error" in record],
                        process=cls._end(records, idle))
                if done[-1]["event"] == "beat_failed" or not back:
                    raise RuntimeError("the beat in Blender failed: see %s" % log)
                return back[-1]
            idle(1.0)
        cls._end(cls.records(log), idle, grace=0)
        raise RuntimeError("the beat in Blender did not finish in %ss" % (timeout or cls.TIMEOUT))

    @staticmethod
    def _end(records, idle, grace=30):
        """The run's own Blender (the process it logged as ``started``) given *grace* seconds to quit on its own, then
        ended; *idle(seconds)* keeps the host's loop turning meanwhile. Says which: quit, ended, gone or unlogged. A
        process its ID names whose program or creation time is not the one logged (:meth:`identity`) is another
        that took the ID once Blender quit: gone, and left alone."""
        started = [record for record in records if record["event"] == "started"]
        if not started:
            return "unlogged"
        kernel = ctypes.windll.kernel32
        kernel.OpenProcess.restype = ctypes.c_void_p
        kernel.WaitForSingleObject.argtypes = [ctypes.c_void_p, wintypes.DWORD]
        kernel.TerminateProcess.argtypes = [ctypes.c_void_p, wintypes.UINT]
        kernel.CloseHandle.argtypes = [ctypes.c_void_p]
        # SYNCHRONIZE | TERMINATE | QUERY_LIMITED_INFORMATION: the handle holds the process, so it is read and ended alike
        handle = kernel.OpenProcess(0x00100000 | 0x0001 | 0x1000, False, started[-1]["pid"])
        if not handle:
            return "gone"
        try:
            logged = {key: started[-1].get(key) for key in ("image", "created")}
            if None in logged.values() or BlenderHost.identity(handle) != logged:
                return "gone"
            for _ in range(int(grace * 2)):
                if kernel.WaitForSingleObject(handle, 0) == 0:  # WAIT_OBJECT_0: it has quit
                    return "quit"
                idle(0.5)
            if kernel.WaitForSingleObject(handle, 0) == 0:
                return "quit"
            kernel.TerminateProcess(handle, 1)
            return "ended"
        finally:
            kernel.CloseHandle(handle)

    @staticmethod
    def identity(handle=None):
        """The program and the creation time of the process *handle* opens (None: this one), as Windows tells them:
        ``{"image": its path, "created": a FILETIME}``, a key left out where Windows tells none. A process ID names
        the process that logged it only while both still match: Windows hands an ID on once its process ends."""
        kernel = ctypes.windll.kernel32
        kernel.GetCurrentProcess.restype = ctypes.c_void_p
        kernel.GetProcessTimes.argtypes = [ctypes.c_void_p] + [ctypes.POINTER(wintypes.FILETIME)] * 4
        kernel.QueryFullProcessImageNameW.argtypes = [ctypes.c_void_p, wintypes.DWORD, wintypes.LPWSTR,
                                                      ctypes.POINTER(wintypes.DWORD)]
        handle = handle or kernel.GetCurrentProcess()
        found = {}
        name, size = ctypes.create_unicode_buffer(32768), wintypes.DWORD(32768)
        if kernel.QueryFullProcessImageNameW(handle, 0, name, ctypes.byref(size)):
            found["image"] = name.value
        times = [wintypes.FILETIME() for _ in range(4)]  # created, exited, kernel, user
        if kernel.GetProcessTimes(handle, *(ctypes.byref(time_) for time_ in times)):
            found["created"] = times[0].dwHighDateTime << 32 | times[0].dwLowDateTime
        return found

    @staticmethod
    def records(log):
        if not os.path.isfile(log):
            return []
        with open(log, encoding="utf-8") as handle:
            return [json.loads(line) for line in handle if line.strip()]


#: The startup script a Blender the run launches runs as it starts (its ``scripts/startup``): the packages ahead of
#: any copy, then the beat armed. A startup module's ``register`` is called by Blender; it needs none.
STARTUP = '''import json, sys
with open(r"{plan}", encoding="utf-8") as _handle:
    _paths = json.load(_handle)["paths"]
for _path in reversed(_paths):
    if _path in sys.path:
        sys.path.remove(_path)
    sys.path.insert(0, _path)
from demos.blender_host import BlenderBeat
BlenderBeat.arm(r"{plan}")


def register():
    pass


def unregister():
    pass
'''


class NativeWindow:
    """A window of the host's own (Blender's GHOST window) as the stage reads a GPU window: by its handle, its client
    area on the screen (:class:`~demos.stage.WindowGrab`)."""

    def __init__(self, hwnd):
        self.hwnd = hwnd
        user = ctypes.windll.user32
        user.GetClientRect.argtypes = [ctypes.c_void_p, ctypes.POINTER(wintypes.RECT)]
        user.ClientToScreen.argtypes = [ctypes.c_void_p, ctypes.POINTER(wintypes.POINT)]
        user.GetWindowRect.argtypes = [ctypes.c_void_p, ctypes.POINTER(wintypes.RECT)]
        user.IsWindowVisible.argtypes = [ctypes.c_void_p]
        user.ShowWindow.argtypes = [ctypes.c_void_p, ctypes.c_int]
        user.SetWindowPos.argtypes = [ctypes.c_void_p, ctypes.c_void_p] + [ctypes.c_int] * 4 + [wintypes.UINT]
        self._user = user

    @staticmethod
    def find(class_name="GHOST_WindowClass"):
        """This process's window of *class_name*: a window on a private desktop is listed through that desktop."""
        user = ctypes.windll.user32
        found, pid = [], os.getpid()

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def each(hwnd, _):
            owner = wintypes.DWORD()
            user.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
            name = ctypes.create_unicode_buffer(256)
            user.GetClassNameW(hwnd, name, 256)
            if owner.value == pid and name.value == class_name:
                found.append(hwnd)
            return True

        desktop = user.GetThreadDesktop(ctypes.windll.kernel32.GetCurrentThreadId())
        if desktop:
            user.EnumDesktopWindows(desktop, each, 0)
        if not found:
            user.EnumWindows(each, 0)
        return NativeWindow(found[0]) if found else None

    def winId(self):  # noqa: N802 - the Qt name the stage reads
        return self.hwnd

    def isVisible(self):  # noqa: N802
        return bool(self._user.IsWindowVisible(self.hwnd))

    def _client(self):
        inner, origin = wintypes.RECT(), wintypes.POINT(0, 0)
        self._user.GetClientRect(self.hwnd, ctypes.byref(inner))
        self._user.ClientToScreen(self.hwnd, ctypes.byref(origin))
        return origin.x, origin.y, inner.right - inner.left, inner.bottom - inner.top

    def width(self):
        return self._client()[2]

    def height(self):
        return self._client()[3]

    def rect(self):
        """The client area on the screen: ``(x, y, width, height)``."""
        return self._client()

    def mapToGlobal(self, point):  # noqa: N802
        from qtpy import QtCore

        x, y, _width, _height = self._client()
        return QtCore.QPoint(x + point.x(), y + point.y())

    def fit(self, width, height):
        """Its client area made *width* x *height*, the window restored from maximized and put at the screen's
        corner: the size of the Maya stage's frames, so a frame of either is one size."""
        self._user.ShowWindow(self.hwnd, 9)  # SW_RESTORE
        outer = wintypes.RECT()
        self._user.GetWindowRect(self.hwnd, ctypes.byref(outer))
        x, y, inner_width, inner_height = self._client()
        extra_width = (outer.right - outer.left) - inner_width
        extra_height = (outer.bottom - outer.top) - inner_height
        self._user.SetWindowPos(self.hwnd, None, 0, 0, width + extra_width, height + extra_height, 0x0004)  # NOZORDER


class _Tee:
    """A stream written to its own and to a file alike."""

    def __init__(self, stream, file):
        self.stream, self.file = stream, file

    def write(self, text):
        self.file.write(text)
        return self.stream.write(text) if self.stream else len(text)

    def flush(self):
        self.file.flush()
        if self.stream:
            self.stream.flush()

    def __getattr__(self, name):
        return getattr(self.stream, name)


class BlenderBeat:
    """The Blender side of a hand-over: the beat a Maya scenario handed it, played on a stage of its own once the
    tool's work has landed. Every name here runs inside Blender (``bpy``)."""

    plan = None
    started = 0.0
    path = ""

    @classmethod
    def arm(cls, path):
        """Called by the startup script: the plan read, Qt found, the poll that starts the beat armed."""
        import bpy

        with open(path, encoding="utf-8") as handle:
            cls.plan = json.load(handle)
        cls.path, cls.started = path, time.time()
        # its console kept beside the log: what the tool printed as it landed its work (a launched Blender's own
        # console is a window nobody sees, gone when it quits)
        console = open(os.path.join(cls.plan["work"], "console.log"), "a", encoding="utf-8", buffering=1)
        sys.stdout, sys.stderr = _Tee(sys.stdout, console), _Tee(sys.stderr, console)
        cls._keep_handed()
        # its program and creation time beside its ID: the run ends this process alone (``BlenderHost._end``)
        cls.log("started", pid=os.getpid(), version=bpy.app.version_string, **BlenderHost.identity())
        view = bpy.context.preferences.view  # the run's own preferences, never saved over a person's
        view.show_splash = False  # read as it starts: a fresh configuration's Quick Setup too
        view.use_save_prompt = False  # it quits on its own once the beat is played: an imported scene asks nothing
        # tentacle's PySide6 for this Blender, read where its installer put it (the user folders are the run's own)
        version = "%d.%d" % tuple(bpy.app.version[:2])
        deps = os.path.join(os.environ.get("APPDATA", ""), "Blender Foundation", "Blender", version, "scripts",
                            "addons", "modules")
        for folder in (deps, os.path.join(os.path.dirname(os.path.dirname(deps)), "modules")):
            if os.path.isdir(os.path.join(folder, "PySide6")):
                os.environ.setdefault("TENTACLE_QT_DEPS", folder)
                break
        bpy.app.timers.register(cls._poll, first_interval=1.0, persistent=True)

    @classmethod
    def _keep_handed(cls):
        """What the tool launched Blender to run, copied into the run's folder before it runs: the script
        (``PYTHONTK_ARGV``, read here before the launcher's shim takes it) and the files beside it of its name (the
        payload a bridge hands over, which its import removes once landed). Logged as ``handed_files``."""
        import glob
        import shutil

        try:
            script = json.loads(os.environ.get("PYTHONTK_ARGV", "[]"))[0]
        except (ValueError, IndexError):
            return
        if not os.path.isfile(script):
            return
        kept = os.path.join(cls.plan["work"], "handed")
        os.makedirs(kept, exist_ok=True)
        files = sorted(glob.glob(glob.escape(os.path.splitext(script)[0]) + ".*"))
        for path in files:
            shutil.copy2(path, kept)
        cls.log("handed_files", files=[os.path.basename(path) for path in files])

    @classmethod
    def log(cls, event, **data):
        data["event"] = event
        with open(os.path.join(cls.plan["work"], "log.jsonl"), "a", encoding="utf-8") as handle:
            handle.write(json.dumps(data, default=str) + "\n")

    @classmethod
    def _poll(cls):
        import bpy

        plan = cls.plan
        handed = os.path.join(plan["work"], "handed.json")
        ready = plan["ready"] in bpy.data.objects and os.path.isfile(handed)
        if not ready or not bpy.context.window_manager.windows:
            if time.time() - cls.started > plan["timeout"]:
                cls.log("beat_failed", error="%s never landed in the scene" % plan["ready"])
                cls._quit()
                return None
            return 0.5
        try:
            with open(handed, encoding="utf-8") as handle:
                cls._play(json.load(handle))
        except Exception:  # noqa: BLE001 - said in the log the Maya side reads, and the Blender ended
            cls.log("beat_failed", error=traceback.format_exc()[-2500:])
            cls._quit()
        return None

    @classmethod
    def _play(cls, handed):
        """The stage built over Blender's window and tentacle's menu, the beat's actions run as a scenario's step."""
        import bpy
        from tentacle import tcl_blender  # first: it puts Qt on the path (``TENTACLE_QT_DEPS``)

        from qtpy import QtWidgets
        from uitk.testing import TestSandbox

        TestSandbox.activate()  # the menu's settings, presets and recent lists: a throwaway set, none of a person's
        tcl_blender.register()
        import blendertk as btk

        from demos.stage import Gesture, Scenario, Stage

        plan = cls.plan
        bpy.context.preferences.view.smooth_view = 0  # a view framed is framed at once
        window = bpy.context.window_manager.windows[0]
        native = NativeWindow.find()
        if native is None:
            raise RuntimeError("Blender's window was not found")
        native.fit(*plan["size"])
        for _ in range(10):
            cls._redraw(window)
            QtWidgets.QApplication.processEvents()
        cls.log("landed", objects=sorted({obj.type for obj in bpy.data.objects}),
                armatures=[obj.name for obj in bpy.data.objects if obj.type == "ARMATURE"],
                bounds=cls._bounds(plan["ready"]))
        run = Scenario(plan["work"], [cls.play])  # the beat whole: ``--steps`` narrows the recorded demo's alone
        stage = Stage(plan["frames"], native.rect(), gpu_windows=[native])
        stage.index, stage.segment, stage.caption = handed["index"], plan["segment"], handed.get("caption", "")
        stage.travel = plan["travel"]
        stage.before_frame = lambda: cls._redraw(window)
        run.stage = stage
        run.state.update(plan=plan, window=window, native=native, menu=btk.KeymapBridge.menu)
        run.state["gesture"] = Gesture(run, run.state["menu"])
        cls.log("stage", rect=list(native.rect()), index=stage.index, desktop=cls._desktop())
        cls.run = run
        run.start()
        bpy.app.timers.register(cls._quit_when_done, first_interval=1.0, persistent=True)

    @staticmethod
    def _bounds(name):
        """*name*'s world bounds as drawn (its modifiers applied: an armature's pose), ``[[min xyz], [max xyz]]``."""
        import bpy

        obj = bpy.data.objects[name].evaluated_get(bpy.context.evaluated_depsgraph_get())
        mesh = obj.to_mesh()
        points = [obj.matrix_world @ vertex.co for vertex in mesh.vertices]
        obj.to_mesh_clear()
        return [[round(min(point[axis] for point in points), 4) for axis in range(3)],
                [round(max(point[axis] for point in points), 4) for axis in range(3)]]

    @staticmethod
    def _desktop():
        """The name of the desktop this Blender stands on (a private one when the run launched it hidden)."""
        user = ctypes.windll.user32
        desktop = user.GetThreadDesktop(ctypes.windll.kernel32.GetCurrentThreadId())
        name = ctypes.create_unicode_buffer(256)
        user.GetUserObjectInformationW(desktop, 2, name, 512, None)  # UOI_NAME
        return name.value

    @staticmethod
    def _redraw(window):
        """Blender's window drawn now: a step holds its loop, which draws only between its own events."""
        import bpy

        with bpy.context.temp_override(window=window):
            bpy.ops.wm.redraw_timer(type="DRAW_WIN_SWAP", iterations=1)

    @classmethod
    def play(cls, run):
        """The step: each of the plan's actions, ``[name, *arguments]``, by its method ``_<name>``."""
        for action in run.state["plan"]["actions"]:
            getattr(cls, "_" + action[0])(run, *action[1:])
        run.log("handed_back", index=run.stage.index)

    @staticmethod
    def _say(run, text):
        run.stage.say(text)

    @staticmethod
    def _wait(run, seconds):
        run.stage.wait(seconds)

    @staticmethod
    def _settle(run, seconds):
        run.stage.settle(seconds)

    @staticmethod
    def _view(run, shading=None, in_front=True, bones=None, frame="ALL"):
        """The 3D view shaded *shading* (None: as the tool left it), each armature drawn in front of its mesh
        (*in_front*) and as *bones* (its display: ``STICK``, ``WIRE``; None keeps it; False hides it, a rig shown by
        its controls), framed on *frame*: ``ALL``, the
        scene; an object type (``MESH``), the objects of that type. Nothing is left selected, and the view is drawn
        until its shaders are made, before the first frame shows it."""
        import bpy

        window = run.state["window"]
        objects = bpy.context.view_layer.objects
        for obj in objects:
            obj.select_set(obj.type == frame)
            if obj.type == "ARMATURE":
                obj.show_in_front = in_front
                if bones is False:
                    obj.hide_set(True)
                elif bones:
                    obj.data.display_type = bones
        for area in window.screen.areas:
            if area.type != "VIEW_3D":
                continue
            space = area.spaces.active
            if shading:
                space.shading.type = shading
            if space.shading.type == "SOLID":
                space.shading.color_type = "TEXTURE"
            region = next(region for region in area.regions if region.type == "WINDOW")
            with bpy.context.temp_override(window=window, area=area, region=region):
                if frame == "ALL":
                    bpy.ops.view3d.view_all(center=False)
                else:
                    bpy.ops.view3d.view_selected()
        for obj in objects:
            obj.select_set(False)
        for _ in range(30):  # a material preview's shaders are made over its first draws: 3 s, off camera
            BlenderBeat._redraw(window)
            time.sleep(0.1)
        run.stage.settle(0.3)

    @staticmethod
    def _glide(run, where, seconds=0.5):
        """The pointer to *where*, a fraction ``[x, y]`` of Blender's window."""
        from qtpy import QtCore

        native = run.state["native"]
        x, y = where
        run.stage.glide(native, QtCore.QPoint(int(native.width() * x), int(native.height() * y)), seconds)

    @staticmethod
    def _pose(run, name, to, seconds=1.0):
        """The object *name* (a name, or a pattern over names: ``*_mid_CTRL``) dragged to *to*, a world offset in
        meters from where it landed, over *seconds*, a frame per beat: the pointer on it and pressed, as a drag in the
        view is, and what its rig drives following it frame by frame. Logs where the beat's ready object then stands."""
        import fnmatch

        import bpy
        from bpy_extras.view3d_utils import location_3d_to_region_2d
        from mathutils import Vector
        from qtpy import QtCore
        from qtpy.QtCore import Qt

        stage, native, window = run.stage, run.state["native"], run.state["window"]
        obj = next((o for o in bpy.data.objects if fnmatch.fnmatchcase(o.name, name)), None)
        if obj is None:
            near = sorted(o.name for o in bpy.data.objects if o.type == "EMPTY")
            raise LookupError("no object matches %r among %d: its Empties are %s" % (
                name, len(bpy.data.objects), ", ".join(near[:40]) or "none"))
        landed = run.state.setdefault("landed", {}).setdefault(obj.name, obj.matrix_world.copy())
        area = next(area for area in window.screen.areas if area.type == "VIEW_3D")
        region = next(region for region in area.regions if region.type == "WINDOW")

        def pointer():
            """Where the object stands on Blender's window, in its client's pixels (Blender counts from below)."""
            at = location_3d_to_region_2d(region, region.data, obj.matrix_world.translation)
            if at is None:  # behind the view: the pointer stays
                return None
            x, y = (region.x + at.x) / window.width, 1.0 - (region.y + at.y) / window.height
            return QtCore.QPoint(int(native.width() * x), int(native.height() * y))

        stage.glide(native, pointer(), 0.4)
        start, end = obj.matrix_world.translation - landed.translation, Vector(to)
        obj.select_set(True)
        stage.buttons = Qt.LeftButton
        try:
            beats = max(1, round(seconds * stage.fps))
            for beat in range(1, beats + 1):
                t = beat / float(beats)
                matrix = landed.copy()
                matrix.translation = landed.translation + start.lerp(end, t * t * (3.0 - 2.0 * t))
                obj.matrix_world = matrix
                bpy.context.view_layer.update()
                at = pointer()
                if at is not None:
                    stage.cursor = native.mapToGlobal(at)
                stage.frame()
        finally:
            stage.buttons = Qt.NoButton
            obj.select_set(False)
        run.log("posed", object=obj.name, to=list(to), bounds=BlenderBeat._bounds(run.state["plan"]["ready"]))

    @staticmethod
    def _menu(run, buttons, hold=0.8, seconds=0.4):
        """tentacle's menu opened where the pointer is, the pointer glided onto each of *buttons* (the pages' button
        names, each opening the next page) and held *hold* seconds; let go back where it opened, on no button, so
        nothing runs."""
        stage, gesture = run.stage, run.state["gesture"]
        start = stage.cursor
        gesture.open()
        for name in buttons:
            gesture.glide(getattr(gesture.page, name), seconds=seconds)
        stage.wait(hold)
        page = gesture.page
        gesture.glide(page, page.mapFromGlobal(start), seconds=seconds, settle=0.2)
        gesture.let_go()
        stage.settle(0.3)

    @staticmethod
    def _quit():
        import bpy

        window = bpy.context.window_manager.windows[0] if bpy.context.window_manager.windows else None
        with bpy.context.temp_override(window=window):
            bpy.ops.wm.quit_blender()

    @classmethod
    def _quit_when_done(cls):
        """Blender quit once the scenario logs ``done`` (its frames closed)."""
        if not any(record["event"] == "done" for record in BlenderHost.records(os.path.join(cls.plan["work"],
                                                                                              "log.jsonl"))):
            return 0.5
        cls._quit()
        return None


if __name__ == "__main__":  # pragma: no cover
    sys.exit("demos.blender_host is imported by a run, not run")
