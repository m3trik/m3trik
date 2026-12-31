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
    python m3trik/scripts/record_demos.py unity_manifest --on desktop   # recorded on another machine, encoded here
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

#: Run in the Maya instance: the packages ahead of any copy it holds, then the scenario, its records printed as they
#: come, until it is done. Where each package loaded from is logged first, so a recording says which code made it. A
#: dialog is the scenario's to answer, at the film's pace, so the runner's own watch over them stands down.
BOOTSTRAP = """
import sys
for p in reversed({paths!r}):
    if p in sys.path:
        sys.path.remove(p)
    sys.path.insert(0, p)
import json, os
import demos
import demos.{demo} as D
import pythontk, mayatk, extapps
mayatk.MayaWindowSceneFiles.ASKED_FOR = float("inf")
with open(os.path.join({work!r}, "log.jsonl"), "a", encoding="utf-8") as _log:
    _log.write(json.dumps({{"event": "packages", "pythontk": pythontk.__file__, "mayatk": mayatk.__file__,
                            "extapps": extapps.__file__}}) + "\\n")
D.start({work!r})
demos.hold({work!r}, lambda record: print(json.dumps(record), flush=True))
"""
#: Seconds a host may take to come up, beside the seconds its scenario may.
STARTUP = 300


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
        if process is not None and process.poll() is not None and not any(
                record.get("event") == "done" for record in demos.logged(log_path)):
            print("!! the host ended (exit %s) before the scenario finished" % process.poll(), flush=True)
            _print_tail(host_log)
            return False
        for record in demos.logged(log_path, seen):
            seen += 1
            failed = _print_record(record) or failed
            if record.get("event") == "done":
                return not failed
    print("!! the scenario did not finish in %ss" % timeout, flush=True)
    return False


def _print_record(record):
    """Print one record of a run's log; whether it is a failed step's."""
    if record.get("event") == "step_error":
        print("  step_error %s\n%s" % (record.get("step"), record.get("error")), flush=True)
        return True
    print("  " + json.dumps(record)[:400], flush=True)
    return False


def _print_tail(host_log):
    """Print the last lines a host said, where it kept a log."""
    if host_log and os.path.exists(host_log):
        with open(host_log, encoding="utf-8", errors="replace") as handle:
            print("".join(handle.readlines()[-20:]), flush=True)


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
    """Run *demo* in a fresh hidden whole Maya of its own, through mayatk's runner, which ends it by force: a clean
    exit would save the window and layout preferences this run changed."""
    import mayatk as mtk
    import pythontk as ptk

    prepare_example(work)
    # The run's own FBX presets: a picture lists no person's, and the default preset an export writes when
    # absent lands in the run's folder, never in theirs.
    presets = os.path.join(work, "fbx_presets")
    os.makedirs(presets, exist_ok=True)
    env = dict(os.environ, MAYA_SKIP_USERSETUP_PY="1", **{mtk.FbxUtils.PRESET_ROOT_ENV: presets})
    host_log, events = os.path.join(work, "host.log"), set()

    def heard(text):
        """What Maya prints goes to the run's log; a record of the scenario's is shown too."""
        with open(host_log, "a", encoding="utf-8") as handle:
            handle.write(text)
        try:
            record = json.loads(text) if text.startswith("{") else None
        except ValueError:
            record = None
        if isinstance(record, dict) and "event" in record:
            events.add(record["event"])
            _print_record(record)

    paths = [HERE] + demos.package_paths(*PACKAGES)
    print("starting a fresh hidden Maya ...", flush=True)
    host = mtk.MayaWindowSceneFiles.operation_host(timeout=timeout + STARTUP, env=env, on_output=heard)
    outcome = ptk.PythonConsole.run_in(host, BOOTSTRAP.format(paths=paths, demo=demo, work=work), host="maya")
    if "done" in events:
        return "step_error" not in events
    print("!! the scenario did not finish: %s" % (outcome.error or outcome.status), flush=True)
    _print_tail(host_log)
    return False


def record_in_unity(demo, work, timeout):
    """Run *demo* in a windowed Unity editor this run launches hidden, on a project made for the run and removed
    after it (``demos/unity_host.py``); its delivery is made first by a Maya run of its own."""
    import importlib

    use_packages(names=PACKAGES + ("unitytk",))  # the project's package is the one beside the unitytk imported
    from demos.unity_host import UnityDemoHost

    return UnityDemoHost.record(importlib.import_module("demos." + demo), work, timeout, WORKSPACE, record_in_maya)


def record_on(machine, demo, work, timeout, steps=""):
    """Record *demo* on *machine* (one the person named in ``ptk.RemoteWorkspace.hosts``), as this launcher does there,
    in the session of whoever is signed in: a hidden window is drawn only where there is a screen. This checkout goes
    there, the delivery ``M3TRIK_DEMO_DELIVERY`` names too, and the run's files come back into *work*."""
    from remote_tree import RemoteTree

    # A Maya demo may hold a beat in Blender (``demos/blender_host.py``), so its library goes too.
    with RemoteTree(machine, dict.fromkeys(PACKAGES + ("blendertk", "unitytk", "m3trik"))) as tree:
        print("%s: %s changed file(s) sent" % (machine, tree.send()), flush=True)
        env = {name: os.environ[name] for name in ("UNITYTK_PRESERVE",) if name in os.environ}
        kept = os.environ.get("M3TRIK_DEMO_DELIVERY")
        if kept:
            # One of its own: a delivery sent for another recording leaves this one's as it is.
            env["M3TRIK_DEMO_DELIVERY"] = tree.remote.send_version(kept, "demos/deliveries").path
        argv = [sys.executable, "-u", os.path.abspath(__file__), demo, "--work", "{root}/demos/work", "--no-compose",
                "--timeout", str(timeout)] + (["--steps", steps] if steps else [])
        code = tree.run(argv, env, screen=True)
        if tree.remote.exists("demos/work/" + demo):
            tree.remote.fetch("demos/work/" + demo, work, exclude=("delivery",))
    return code == 0


#: Run in a host-free Qt process: the packages ahead of any copy, an application, the scenario, its events kept
#: going until it logs ``done``. Where the packages loaded from is logged first, as a Maya run's is.
QT_BOOTSTRAP = """
import json, os, sys
for p in reversed({paths!r}):
    if p in sys.path:
        sys.path.remove(p)
    sys.path.insert(0, p)
from qtpy import QtWidgets
app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)
import pythontk, uitk
with open(os.path.join({work!r}, "log.jsonl"), "a", encoding="utf-8") as _log:
    _log.write(json.dumps({{"event": "packages", "pythontk": pythontk.__file__, "uitk": uitk.__file__}}) + "\\n")
import demos
import demos.{demo} as D
D.start({work!r})
demos.hold({work!r})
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


def _declared(demo, pattern, default):
    """What a scenario declares, read from its source: it imports its host, so it is not imported here."""
    with open(os.path.join(HERE, "demos", demo + ".py"), encoding="utf-8") as handle:
        found = re.search(pattern, handle.read(), re.M)
    return found.group(1) if found else default


def host_of(demo):
    """The ``HOST`` a scenario declares."""
    return _declared(demo, r'^HOST\s*=\s*"(\w+)"', "maya")


def timeout_of(demo):
    """The seconds a scenario may take: the ``TIMEOUT`` it declares, else 900."""
    return int(_declared(demo, r"^TIMEOUT\s*=\s*(\d+)", 900))


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("demos", nargs="+", help="scenario modules under demos/ (shot_sequencer ...)")
    parser.add_argument("--work", default="", help="where a run's files are kept (default: a folder whose path names no person)")
    parser.add_argument("--timeout", type=int, default=0, help="seconds a run may take (default: what the scenario "
                        "declares as TIMEOUT, else 900)")
    parser.add_argument("--compose-only", action="store_true", help="encode the frames a run already made")
    parser.add_argument("--no-compose", action="store_true", help="record only")
    parser.add_argument("--packages", default="", help="the workspace the packages load from (default: this one): a "
                        "worktree beside it records its change before it merges; the clips still land in this one")
    parser.add_argument("--steps", default="", help="record only these steps (comma-separated step names, the s_ "
                        "optional; s_setup always runs): frames to look at, never encoded over the clips")
    parser.add_argument("--on", default="", metavar="MACHINE", help="record there (ptk.RemoteWorkspace.hosts); the "
                        "clips are encoded and written here")
    args = parser.parse_args()
    if args.on and args.packages:
        parser.error("--on sends this checkout: run the worktree's own record_demos.py there")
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
        if args.on:  # its one folder there too, until the run's files are here
            atexit.register(claim(os.path.join(work_root(ptk), "on_" + args.on)))
    for demo in args.demos:
        os.environ[demos.DEMO_ENV] = demo  # the demo --steps narrows (a scenario it runs first runs whole)
        work = os.path.join(RUNS_ROOT, demo)
        if not args.compose_only:
            shutil.rmtree(work, ignore_errors=True)
            os.makedirs(work)
            timeout = args.timeout or timeout_of(demo)
            if args.on:
                done = record_on(args.on, demo, work, timeout, args.steps)
            else:
                done = HOSTS[host_of(demo)](demo, work, timeout)
            if not done:
                status = 1
                continue
        frames = os.path.join(work, "frames")
        if not args.compose_only and not os.path.isdir(frames):  # it films nothing (the example's delivery)
            print("made:", work, flush=True)
            continue
        print("frames:", frames, flush=True)
        if args.no_compose:
            continue
        from demos import compose, stills

        if demo in stills.GUIDES:  # panels' pictures, not a clip
            for path in stills.publish(demo, work, WORKSPACE):
                print("wrote", path, flush=True)
            continue
        for path in compose.encode(frames, demo, WORKSPACE):
            print("wrote", path, flush=True)
    return status


if __name__ == "__main__":
    sys.exit(main())
