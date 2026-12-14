#!/usr/bin/env python
# coding=utf-8
"""Record the tool demos: each one a scripted run of the real tool, encoded for its docs.

A demo is a scenario module under ``demos/`` (``HOST`` names the application it runs in: ``maya``, ``unity``, or
``qt`` for a host-free app; ``start(work)`` runs it there). This launcher starts that application as an instance of
its own, hidden (never one a person opened), runs the scenario, ends the instance, and hands the frames to
``demos.compose``, which writes the clips the scenario's segments name: one segment is ``<demo>.gif`` beside the
tool's guide, several are a GIF each and the joined MP4. A demo that shows a web page (``demos.page_view``) renders
it in a headless Edge through Playwright, from this launcher's Python. Run it again after a release to bring the
demos up to date::

    python m3trik/scripts/record_demos.py shot_sequencer
    python m3trik/scripts/record_demos.py shot_sequencer --compose-only   # encode again, no recording
    python m3trik/scripts/record_demos.py unity_manifest --packages ../_wt_where   # a worktree's change, unmerged
    python m3trik/scripts/record_demos.py shot_sequencer --steps tracks,graph      # those segments' frames, to look at
    python m3trik/scripts/record_demos.py panels app_panels     # each panel's picture, for a guide with no clip
    MAYATK_TEST_ASSETS=<the tests' assets> python m3trik/scripts/record_demos.py front_page   # tentacle's ``docs/demo.gif``
"""
import argparse
import json
import os
import re
import shutil
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
WORKSPACE = os.path.dirname(os.path.dirname(HERE))
#: The packages a Maya run loads; a Unity run adds ``unitytk``.
PACKAGES = ("pythontk", "uitk", "mayatk", "tentacle", "extapps")  # tentacle opens extapps' apps by name
#: What a host-free app's run loads: no host library, so an app that imported one fails here as it would ship.
APP_PACKAGES = ("pythontk", "uitk", "extapps")
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import demos  # noqa: E402  (the one home of where a run's packages load from)

#: Run first in the Maya instance: the packages ahead of any copy it holds, then the scenario. Where each package
#: loaded from is logged first, so a recording says which code made it.
BOOTSTRAP = """
import sys
for p in reversed({paths!r}):
    if p in sys.path:
        sys.path.remove(p)
    sys.path.insert(0, p)
import importlib, json, os
import demos.{demo} as D
importlib.reload(D)
import pythontk, mayatk, extapps
with open(os.path.join({work!r}, "log.jsonl"), "a", encoding="utf-8") as _log:
    _log.write(json.dumps({{"event": "packages", "pythontk": pythontk.__file__, "mayatk": mayatk.__file__,
                            "extapps": extapps.__file__}}) + "\\n")
D.start({work!r})
"""


def use_packages(root="", names=PACKAGES):
    """Load *names* from *root* (default: :func:`demos.packages_root`), ahead of any other copy, in this process and
    every process it starts (``PYTHONPATH``): the editable installs point at this workspace, so a worktree's packages
    go in front. Returns their folders."""
    if root:
        os.environ[demos.PACKAGES_ENV] = os.path.abspath(root)
    paths = demos.package_paths(*names)
    for path in reversed(paths):
        if path in sys.path:
            sys.path.remove(path)
        sys.path.insert(0, path)
    os.environ["PYTHONPATH"] = os.pathsep.join(paths)
    return paths


def wait_for(log_path, timeout, process=None, host_log=None):
    """Print a run's log as it grows; True once it says ``done`` with no failed step. With the host's *process*, a
    host that ends first ends the wait (its *host_log*'s tail printed: an import that failed is said there)."""
    seen, failed, deadline = 0, False, time.time() + timeout
    while time.time() < deadline:
        time.sleep(2.0)
        if process is not None and process.poll() is not None and not _logged(log_path, "done"):
            print("!! the host ended (exit %s) before the scenario finished" % process.poll(), flush=True)
            if host_log and os.path.exists(host_log):
                with open(host_log, encoding="utf-8", errors="replace") as handle:
                    print("".join(handle.readlines()[-20:]), flush=True)
            return False
        if not os.path.exists(log_path):
            continue
        with open(log_path, encoding="utf-8") as handle:
            lines = [line for line in handle.read().splitlines() if line.strip()]
        for line in lines[seen:]:
            record = json.loads(line)
            if record.get("event") == "step_error":
                print("  step_error %s\n%s" % (record.get("step"), record.get("error")), flush=True)
                failed = True
            else:
                print("  " + json.dumps(record)[:400], flush=True)
            if record.get("event") == "done":
                return not failed
        seen = len(lines)
    print("!! the scenario did not finish in %ss" % timeout, flush=True)
    return False


def _logged(log_path, event):
    """Whether *log_path* records *event*."""
    if not os.path.exists(log_path):
        return False
    with open(log_path, encoding="utf-8") as handle:
        return any(json.loads(line).get("event") == event for line in handle if line.strip())


#: The narration's options, as a manifest's Options name them (the template's ``audio``).
NARRATION_OPTIONS = '{"audio": "narrate"}'
#: Where the runs keep their files (``main`` sets it): the narration is kept there once, for every demo's run, a
#: demo's own delivery run too (its folder is a level deeper).
RUNS_ROOT = ""


def prepare_example(work):
    """The example's sheet under ``<work>/sheets``, its narration beside it (offline voice): rendered once for the sheet's
    text and kept beside the run folders (``<RUNS_ROOT>/_narration``), then copied into each run. An offline voice renders a line a
    few hundredths of a second differently each time and a shot holds its clip to the nearest frame, so a render of its
    own per demo built IN_01 to 172 in one demo and 173 in the others (scripts-79's measure, 11-28)."""
    import hashlib
    import subprocess

    from demos import decals, example

    decals.write(os.path.join(work, "sourceimages"))  # the unit's printed labels, which the scene's build places
    example.prepare_tools(os.path.join(work, "sourceimages"))  # the tools' maps, the base map in the demo's colors
    sheet = example.write_sheet(os.path.join(work, "sheets"))
    narration = os.path.join(os.path.dirname(sheet), "narration")
    key = hashlib.sha1((example.SHEET + NARRATION_OPTIONS).encode("utf-8")).hexdigest()[:12]
    kept = os.path.join(RUNS_ROOT or os.path.dirname(os.path.normpath(work)), "_narration", key)
    if os.path.isfile(os.path.join(kept, "narration.lock.json")):
        shutil.copytree(kept, narration, dirs_exist_ok=True)
        print("narration: kept (%s)" % key, flush=True)
        return sheet
    environment = dict(os.environ, PYTHONPATH=os.pathsep.join(demos.package_paths(*PACKAGES)))
    command = [sys.executable, "-m", "pythontk", "ops", "apply", "narration.render", "sheet=" + sheet,
               "mapping=interactive", "base=" + os.path.dirname(sheet), "options=" + NARRATION_OPTIONS, "prompt=false"]
    done = subprocess.run(command, env=environment, capture_output=True, text=True)
    status = json.loads(done.stdout).get("status") if done.stdout.strip().startswith("{") else "failed"
    print("narration:", status, flush=True)
    if status == "done" and os.path.isfile(os.path.join(narration, "narration.lock.json")):
        shutil.copytree(narration, kept, dirs_exist_ok=True)
    return sheet


def record_in_maya(demo, work, timeout):
    """Run *demo* in a fresh hidden GUI Maya this run launches and ends."""
    from mayatk.env_utils.fbx_utils import FbxUtils
    from mayatk.env_utils.maya_connection import MayaConnection

    prepare_example(work)
    os.environ["MAYA_SKIP_USERSETUP_PY"] = "1"
    # The run's own FBX presets: a picture lists no person's, and the default preset an export writes when
    # absent lands in the run's folder, never in theirs.
    os.environ[FbxUtils.PRESET_ROOT_ENV] = os.path.join(work, "fbx_presets")
    os.makedirs(os.environ[FbxUtils.PRESET_ROOT_ENV], exist_ok=True)
    paths = [HERE] + demos.package_paths(*PACKAGES)
    connection = MayaConnection()
    print("launching a fresh hidden Maya ...", flush=True)
    if not connection.connect(mode="port", launch=True, force_new_instance=True, hidden=True):
        print("ERROR: could not launch Maya")
        return False
    try:
        connection.execute(BOOTSTRAP.format(paths=paths, demo=demo, work=work), timeout=180, wait_for_response=True)
        return wait_for(os.path.join(work, "log.jsonl"), timeout)
    finally:
        # Ended by force: a clean exit would save the window and layout preferences this run changed.
        try:
            connection.shutdown(force=True)
        except Exception:  # noqa: BLE001
            pass


def record_in_unity(demo, work, timeout):
    """Run *demo* in a windowed Unity editor this run launches hidden, on a project made for the run and removed
    after it (``demos/unity_host.py``); its delivery is made first by a Maya run of its own."""
    import importlib

    use_packages(names=PACKAGES + ("unitytk",))  # the project's package is the one beside the unitytk imported
    from demos.unity_host import UnityDemoHost

    return UnityDemoHost.record(importlib.import_module("demos." + demo), work, timeout, WORKSPACE, record_in_maya)


#: Run in a host-free Qt process: the packages ahead of any copy, an application, the scenario, then its event loop
#: until the scenario logs ``done``. Where the packages loaded from is logged first, as a Maya run's is.
QT_BOOTSTRAP = """
import json, os, sys
for p in reversed({paths!r}):
    if p in sys.path:
        sys.path.remove(p)
    sys.path.insert(0, p)
from qtpy import QtCore, QtWidgets
app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)
import pythontk, uitk
log = os.path.join({work!r}, "log.jsonl")
with open(log, "a", encoding="utf-8") as _log:
    _log.write(json.dumps({{"event": "packages", "pythontk": pythontk.__file__, "uitk": uitk.__file__}}) + "\\n")
import demos.{demo} as D
D.start({work!r})


def _finished():
    with open(log, encoding="utf-8") as handle:
        if any(json.loads(line).get("event") == "done" for line in handle if line.strip()):
            app.quit()


watch = QtCore.QTimer()
watch.timeout.connect(_finished)
watch.start(1000)
sys.exit(app.exec())
"""


def record_in_qt(demo, work, timeout):
    """Run *demo* in a host-free Qt process this run launches hidden and ends: an app of extapps, on pythontk and uitk
    alone, recorded as a host's panel is."""
    import pythontk as ptk

    from demos import example

    example.prepare_tools(os.path.join(work, "sourceimages"))  # an app's maps: no scene, sheet or narration
    paths = [HERE] + demos.package_paths(*APP_PACKAGES)
    script = os.path.join(work, "_bootstrap.py")
    with open(script, "w", encoding="utf-8") as handle:
        handle.write(QT_BOOTSTRAP.format(paths=paths, demo=demo, work=work))
    env = dict(os.environ, PYTHONPATH=os.pathsep.join(paths))
    if not ptk.AppLauncher.can_hide():  # hidden=True is Windows' alone: elsewhere no window reaches the display
        env["QT_QPA_PLATFORM"] = "offscreen"
    print("launching a hidden Qt process ...", flush=True)
    process = ptk.AppLauncher.launch(sys.executable, args=[script], detached=False, env=env, hidden=True,
                                     log=os.path.join(work, "host.log"))
    if process is None:
        print("ERROR: could not launch the Qt process")
        return False
    try:
        return wait_for(os.path.join(work, "log.jsonl"), timeout, process=process, host_log=os.path.join(work, "host.log"))
    finally:
        if process.poll() is None:
            process.kill()  # this run's own process, past its timeout


HOSTS = {"maya": record_in_maya, "unity": record_in_unity, "qt": record_in_qt}


def work_root(ptk):
    """Where runs keep their files: a folder whose path names no person.

    A tool shows its paths (an output folder, a log line), so a run under a user's temp folder would
    put that user's name in the frames. Windows' shared ``Public`` folder has none; elsewhere the temp
    root stands.
    """
    return os.path.join(os.environ.get("PUBLIC") or ptk.TempArtifacts.root(), "record_demos")


def claim(root):
    """Hold the runs' *root* for this run and return what lets it go: one run records at a time.

    A run empties its demo's folder as it starts; a second one started while the first was live emptied it under the
    first, which hung on frames it could no longer write. The claim is a file naming the process that holds it: a
    live holder's refuses this run (it exits, nothing touched), a dead one's is taken over.
    """
    import pythontk as ptk

    os.makedirs(root, exist_ok=True)
    path = os.path.join(root, ".recording")
    try:
        with open(path, encoding="utf-8") as handle:
            holder = int(handle.read().strip())
    except (OSError, ValueError):
        holder = None
    if holder and holder != os.getpid() and ptk.RpcInstances.pid_alive(holder):
        sys.exit("another run is recording under %s (process %d): wait for it to end" % (root, holder))
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(str(os.getpid()))

    def release():
        if os.path.exists(path):
            os.remove(path)

    return release


def host_of(demo):
    """The ``HOST`` a scenario declares, read from its source: it imports its host, so it is not imported here."""
    with open(os.path.join(HERE, "demos", demo + ".py"), encoding="utf-8") as handle:
        found = re.search(r'^HOST\s*=\s*"(\w+)"', handle.read(), re.M)
    return found.group(1) if found else "maya"


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("demos", nargs="+", help="scenario modules under demos/ (shot_sequencer ...)")
    parser.add_argument("--work", default="", help="where a run's files are kept (default: a folder whose path names no person)")
    parser.add_argument("--timeout", type=int, default=900)
    parser.add_argument("--compose-only", action="store_true", help="encode the frames a run already made")
    parser.add_argument("--no-compose", action="store_true", help="record only")
    parser.add_argument("--packages", default="", help="the workspace the packages load from (default: this one): a "
                        "worktree beside it records its change before it merges; the clips still land in this one")
    parser.add_argument("--steps", default="", help="record only these steps (comma-separated step names, the s_ "
                        "optional; s_setup always runs): frames to look at, never encoded over the clips")
    args = parser.parse_args()
    use_packages(args.packages)
    os.environ[demos.PYTHON_ENV] = sys.executable  # each host instance inherits it: what its own Python cannot run
    if args.steps:
        names = [name.strip() for name in args.steps.split(",") if name.strip()]
        steps = ["s_setup"] + ["s_" + name[2:] if name.startswith("s_") else "s_" + name for name in names]
        os.environ[demos.ONLY_ENV] = ",".join(dict.fromkeys(steps))  # each host instance inherits it
        args.no_compose = True  # a part of a demo: its clips and its whole film stay as the last full run wrote them
    import pythontk as ptk

    global RUNS_ROOT
    RUNS_ROOT = args.work or work_root(ptk)
    status = 0
    if not args.compose_only:
        import atexit

        atexit.register(claim(RUNS_ROOT))
    for demo in args.demos:
        os.environ[demos.DEMO_ENV] = demo  # the demo --steps narrows (a scenario it runs first runs whole)
        work = os.path.join(RUNS_ROOT, demo)
        if not args.compose_only:
            shutil.rmtree(work, ignore_errors=True)
            os.makedirs(work)
            if not HOSTS[host_of(demo)](demo, work, args.timeout):
                status = 1
                continue
        print("frames:", os.path.join(work, "frames"), flush=True)
        if args.no_compose:
            continue
        from demos import compose, stills

        if demo in stills.GUIDES:  # panels' pictures, not a clip
            for path in stills.publish(demo, work, WORKSPACE):
                print("wrote", path, flush=True)
            continue
        for path in compose.encode(os.path.join(work, "frames"), demo, WORKSPACE):
            print("wrote", path, flush=True)
    return status


if __name__ == "__main__":
    sys.exit(main())
