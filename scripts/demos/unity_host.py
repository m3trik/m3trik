# coding=utf-8
"""What a recorded demo asks of Unity: a project of its own, a windowed editor nobody sees, the driver inside it.

The tooling's own editor runs windowless (``-batchmode``), where no editor window is ever laid out, so a demo of a
window needs a windowed editor: launched hidden (``ptk.AppLauncher.launch(hidden=True)``: a private desktop, the
process bound to this one's job), on a project keyed for the recording (``ProjectBuilder.build(key=...)``), never
one a person may hold open. The C# driver (``UnityStage.cs`` and the scenario's own file) is copied into that
project's ``Assets/Editor``; it records the frames and logs to ``<work>/log.jsonl`` as the Maya scenarios do. When
the run ends the editor is ended by its own process, the editor preferences it wrote (machine-wide: every editor
here reads them) are put back (:class:`EditorPrefs`), and the project leaves the disk and then the Hub's list
(``UNITYTK_PRESERVE=1`` keeps it, for working on a scenario). The driver changes nothing outside its project.
"""
import json
import os
import re
import shutil
import time

HERE = os.path.dirname(os.path.abspath(__file__))
#: The project the recordings build their scenes in: ``ProjectBuilder``'s ``Unitytk-<KEY>``.
KEY = "demo"
#: Where the driver lands in the project, and the assemblies it compiles against (the package's own, by name).
DRIVER_DIR = ("Assets", "Editor", "M3trikDemo")
REFERENCES = (
    "M3trik.Unitytk.Core", "M3trik.Unitytk.Kernel", "M3trik.Unitytk.Kernel.Runtime", "M3trik.Unitytk.Manifests.Editor",
    "M3trik.Unitytk.Tools.Manifests", "M3trik.Unitytk.Kits.Tasks.Editor", "M3trik.Unitytk.Steps",
    "M3trik.Unitytk.Interaction", "M3trik.Unitytk.Interaction.UGUI", "UnityEngine.UI", "M3trik.Unitytk.Panels",
    "M3trik.Unitytk.Indicators", "M3trik.Unitytk.RenderEffects", "M3trik.Unitytk.Viewpoints",
    "M3trik.Unitytk.Lightmaps", "M3trik.Unitytk.Lightmaps.Editor",
    "Unity.RenderPipelines.Core.Runtime", "Unity.RenderPipelines.Universal.Runtime",
)


class EditorPrefs:
    """The editor preferences every Unity editor on the machine reads (``HKCU\\...\\Unity Editor 5.x``), and those a
    recording editor writes as it runs, put back once it ends.

    Unity keeps no preferences per instance: an editor saves a floating window's place there (a moved window, at a
    domain reload), the project it opened last, the global mute. A run reads them before its editor starts and,
    once the editor is gone, puts back each of :attr:`WRITTEN` that changed (or takes away one it added), byte for
    byte: Unity stores a float as an eight-byte ``REG_DWORD``, which ``winreg`` would cut to four.
    """

    KEY = "Software\\Unity Technologies\\Unity Editor 5.x"
    #: What a recording editor writes: the places of the windows it shows (``<type>x/y/w/h/z``: a Scene view, a
    #: tooltip, the package's own windows), the last and recent projects and scene, the mute. A value another editor
    #: writes meanwhile under one of these names is put back too: the last writer wins in one store either way. Left
    #: alone: what every editor's start rewrites (its session count and id, the services' address cache).
    WRITTEN = re.compile(r"^((UnityEditor\.(SceneView|TooltipView)|M3trik\.Unitytk\.[\w.]+Window)[xywhz]"
                         r"|LastUsedProjectPath|kProjectBasePath|LastOpenedScene|RecentlyUsedProjectPaths-\d+"
                         r"|AudioMasterMute)_h\d+$")

    @staticmethod
    def _api():
        import ctypes
        from ctypes import wintypes

        api = ctypes.WinDLL("advapi32")
        api.RegOpenKeyExW.argtypes = [wintypes.HKEY, wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                                      ctypes.POINTER(wintypes.HKEY)]
        api.RegEnumValueW.argtypes = [wintypes.HKEY, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD),
                                      ctypes.c_void_p, ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p,
                                      ctypes.POINTER(wintypes.DWORD)]
        api.RegSetValueExW.argtypes = [wintypes.HKEY, wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                                       ctypes.c_char_p, wintypes.DWORD]
        api.RegDeleteValueW.argtypes = [wintypes.HKEY, wintypes.LPCWSTR]
        api.RegCloseKey.argtypes = [wintypes.HKEY]
        return ctypes, wintypes, api

    @classmethod
    def read(cls):
        """``{name: (type, bytes)}`` of every value; ``{}`` off Windows or where Unity has none."""
        if os.name != "nt":
            return {}
        ctypes, wintypes, api = cls._api()
        key = wintypes.HKEY()
        if api.RegOpenKeyExW(wintypes.HKEY(0x80000001), cls.KEY, 0, 0x20019, ctypes.byref(key)):  # HKCU, KEY_READ
            return {}
        found, index = {}, 0
        try:
            while True:
                name, name_size = ctypes.create_unicode_buffer(16384), wintypes.DWORD(16384)
                data, data_size, kind = ctypes.create_string_buffer(65536), wintypes.DWORD(65536), wintypes.DWORD()
                if api.RegEnumValueW(key, index, name, ctypes.byref(name_size), None, ctypes.byref(kind), data,
                                     ctypes.byref(data_size)):
                    break
                found[name.value] = (kind.value, data.raw[:data_size.value])
                index += 1
        finally:
            api.RegCloseKey(key)
        return found

    @classmethod
    def restore(cls, before):
        """Put back each of :attr:`WRITTEN` that differs from *before* (a :meth:`read`); the names put back."""
        if os.name != "nt":
            return []
        after = cls.read()
        changed = sorted(n for n in set(before) | set(after) if cls.WRITTEN.match(n) and before.get(n) != after.get(n))
        if not changed:
            return []
        ctypes, wintypes, api = cls._api()
        key = wintypes.HKEY()
        if api.RegOpenKeyExW(wintypes.HKEY(0x80000001), cls.KEY, 0, 0x20006, ctypes.byref(key)):  # KEY_WRITE
            return []
        try:
            for name in changed:
                if name in before:
                    kind, data = before[name]
                    api.RegSetValueExW(key, name, 0, kind, data, len(data))
                else:
                    api.RegDeleteValueW(key, name)
        finally:
            api.RegCloseKey(key)
        return changed


class UnityDemoHost:
    """Unity's side of a demo: the project, the driver, the hidden editor and what is left after it."""

    @classmethod
    def record(cls, scenario, work, timeout, workspace, maya):
        """Record *scenario* (a ``demos`` module, ``HOST = "unity"``): its ``prepare(work, maya, timeout)`` gives what
        the sheet is read with, staged into the run's project; its ``DRIVER`` runs in the hidden editor until the log
        says ``done``. The editor and the project go whatever happens. Whether every step passed."""
        name = scenario.__name__.rsplit(".", 1)[-1]
        inputs = scenario.prepare(work, maya, timeout)
        print("making the run's project (Unitytk-%s) ..." % KEY, flush=True)
        project = cls.project()
        process, prefs = None, None
        try:
            print("staged:", json.dumps(cls.stage(inputs, project), default=str)[:600], flush=True)
            cls.install_driver(project, scenario.DRIVER)
            prefs = EditorPrefs.read()
            process = cls.launch(project, work, name, workspace)
            print("launched a windowed editor, hidden (PID %s) on %s" % (process.pid, project), flush=True)
            return cls.wait(work, process, timeout)
        finally:
            cls.close(process)
            print("ended the editor this run launched", flush=True)
            if prefs is not None:
                print("editor preferences put back:", EditorPrefs.restore(prefs) or "none changed", flush=True)
            cls.remove(project)

    @staticmethod
    def wait(work, process, timeout):
        """Print the run's log as it grows; True once it says ``done`` with no failed step. Gives up early where the
        editor ended or its log shows a compile error (a windowed editor then waits on its Safe Mode question)."""
        log, editor_log = os.path.join(work, "log.jsonl"), os.path.join(work, "editor.log")
        seen, failed, deadline = 0, False, time.time() + timeout
        while time.time() < deadline:
            time.sleep(2.0)
            if process.poll() is not None:
                print("!! the editor ended (exit %s): see %s" % (process.returncode, editor_log), flush=True)
                return False
            try:
                with open(editor_log, encoding="utf-8", errors="replace") as handle:
                    errors = [line for line in handle.read().splitlines() if "error CS" in line]
            except OSError:
                errors = []
            if errors:
                print("!! the driver did not compile:\n  " + "\n  ".join(sorted(set(errors))[:8]), flush=True)
                return False
            if not os.path.exists(log):
                continue
            with open(log, encoding="utf-8") as handle:
                lines = [line for line in handle.read().splitlines() if line.strip()]
            for line in lines[seen:]:
                record = json.loads(line)
                if record.get("event") == "step_error":
                    print("  step_error %s\n%s" % (record.get("step"), record.get("error")), flush=True)
                    failed = True
                else:
                    print("  " + line[:400], flush=True)
                if record.get("event") == "done":
                    return not failed
            seen = len(lines)
        print("!! the scenario did not finish in %ss" % timeout, flush=True)
        return False

    @staticmethod
    def project():
        """The recording's own project (made by Unity's CLI on first use, about three minutes; refreshed after)."""
        from unitytk.project_builder import ProjectBuilder

        return ProjectBuilder.build(key=KEY, muted=True, tuned=True)

    @staticmethod
    def stage(inputs, project):
        """The sheet, its delivery and its sounds staged into *project* (``sheet.sync``, with *inputs*: what the sheet
        is read with); its outcome."""
        import pythontk as ptk

        from unitytk.sheets import SheetSync

        ctx = ptk.OpContext()
        staged = SheetSync.sync(project=project, ctx=ctx, **inputs)
        return {"staged": staged, "issues": [str(issue) for issue in getattr(ctx, "issues", [])]}

    @staticmethod
    def install_driver(project, scenario):
        """Copy the stage and *scenario*'s C# into *project*, with an assembly that references the package's."""
        folder = os.path.join(project, *DRIVER_DIR)
        shutil.rmtree(folder, ignore_errors=True)
        os.makedirs(folder)
        for name in ("UnityStage.cs", scenario):
            shutil.copy2(os.path.join(HERE, name), os.path.join(folder, name))
        assembly = {"name": "M3trik.Demos", "references": list(REFERENCES), "includePlatforms": ["Editor"],
                    "autoReferenced": False}
        with open(os.path.join(folder, "M3trik.Demos.asmdef"), "w", encoding="utf-8") as handle:
            json.dump(assembly, handle, indent=4)
        return folder

    @staticmethod
    def environment(workspace):
        """The editor's environment: this workspace's Python first on PATH, the run's packages importable
        (``demos.packages_root``: Read the Sheet Again runs ``python -m pythontk ops apply sheet.sync`` from the
        editor)."""
        import demos

        env = dict(os.environ)
        scripts = os.path.join(workspace, ".venv", "Scripts")
        env["PATH"] = scripts + os.pathsep + env.get("PATH", "")
        env["PYTHONPATH"] = os.pathsep.join(demos.package_paths("pythontk", "unitytk"))
        return env

    @staticmethod
    def launch(project, work, scenario_name, workspace):
        """A windowed editor on *project*, hidden, running the driver; the process (ended with this one, whatever happens)."""
        import pythontk as ptk

        from unitytk.unity_project import UnityProject

        UnityProject.refuse_open(project)  # never an editor on a project another holds
        # Nobody holds it open, so its Temp is a past session's: an editor this host ended by its process left its scene
        # backups there, and the next would ask whether to recover them, on a desktop nobody sees (a kept project's).
        shutil.rmtree(os.path.join(project, "Temp"), ignore_errors=True)
        exe = UnityProject.editor(project)
        args = ["-projectPath", project, "-logFile", os.path.join(work, "editor.log"),
                "-m3trikDemo", work, "-m3trikScenario", scenario_name]
        process = ptk.AppLauncher.launch(exe, args=args, env=UnityDemoHost.environment(workspace), hidden=True,
                                         detached=False)
        if process is None:
            raise RuntimeError("the editor %s did not start" % exe)
        return process

    @staticmethod
    def run_code(work, code, timeout=120.0):
        """Run C# in the recording editor through its console (``<work>/exec``); its answer."""
        folder = os.path.join(work, "exec")
        os.makedirs(folder, exist_ok=True)
        name = "%013d" % int(time.time() * 1000)
        path = os.path.join(folder, name + ".cs")
        with open(path + ".part", "w", encoding="utf-8") as handle:
            handle.write(code)
        os.replace(path + ".part", path)
        answer = os.path.join(folder, name + ".json")
        deadline = time.time() + timeout
        while time.time() < deadline:
            if os.path.exists(answer):
                with open(answer, encoding="utf-8") as handle:
                    return json.load(handle)
            time.sleep(0.25)
        raise TimeoutError("the editor did not answer %s in %ss" % (name, timeout))

    @staticmethod
    def close(process):
        """End the editor this run launched, by its own process (and every process it started: its job)."""
        if process is not None and process.poll() is None:
            process.kill()
            try:
                process.wait(30)
            except Exception:  # noqa: BLE001 - its job is ended either way
                pass

    @staticmethod
    def remove(project, tries=30):
        """Take the run's project off the disk, then out of the Hub's list; ``UNITYTK_PRESERVE=1`` keeps it."""
        from unitytk.unity_cli import UnityCli

        if os.environ.get("UNITYTK_PRESERVE") == "1":
            print("kept the project (UNITYTK_PRESERVE=1):", project, flush=True)
            return False
        for _ in range(tries):  # what the editor's job held lets go a moment after it ends
            shutil.rmtree(project, ignore_errors=True)
            if not os.path.exists(project):
                break
            time.sleep(1.0)
        if os.path.exists(project):
            print("!! could not remove", project, flush=True)
            return False
        try:  # the builder's lock beside it goes with it
            os.remove(project + ".lock")
        except OSError:
            pass
        try:
            UnityCli.unregister(project)
        except (FileNotFoundError, RuntimeError) as error:
            print("!! the Hub still lists", project, error, flush=True)
        return True
