# coding=utf-8
"""The example's delivery: the scene built from the sheet in Maya, made ready for an engine (its materials
combined, its room's light baked, its lower levels made, its loose parts shadowed), and exported as Unity takes it.

Not a demo of its own: the Unity Manifest's recording runs it first (``record_demos.py unity_manifest``), so its
task is built from the same sheet and a real delivery. The room's light is baked into lightmaps by the Lightmap
Baker's engine (USER 11-30: the Unity demo's room is "Lit by the delivery"), so the delivery arrives lit and no demo
lights it in Unity. The Scene Exporter then writes it by code, with its panel's defaults (every check on) and what a
hand-off to Unity sets (Maya's Send to Unity: no workspace change), to ``<work>/export/filter_service.fbx``, where
the sheet's inputs name it (``example.inputs``); the bake's maps ride inside it. Its log is ``<work>/export.log``.
"""
import json
import logging
import os
import subprocess
import time

from demos.maya_host import MayaHost
from demos.stage import Scenario

HOST = "maya"
#: Seconds it may take: the light bakes for most of an hour.
TIMEOUT = 10800
#: How the delivery's room is baked (``example.light_delivery``): twice the preset's resolution, for the shadows on the
#: floor and the walls. More samples made no surface cleaner and took minutes a part.
BAKE = {"preset": "mobile", "resolution": 2048}
#: The machine that bakes, as this user named it (``ptk.RemoteWorkspace.hosts``); none: this one. The bake is the
#: delivery's heaviest step.
MACHINE = os.environ.get("M3TRIK_DEMO_MACHINE", "")
#: The look the played task is delivered in (``example.LOOKS``): the finished set.
LOOK = "real"
#: The exporter's texture limit here, in MB: the room's one atlas and the sets the walk reads in close-up keep 4096
#: pixels, the largest 27 MB as PNG. Unity compresses each one as it imports it.
TEXTURE_MB = 30


def s_build(run):
    import maya.cmds as cmds
    from uitk.testing import TestSandbox

    TestSandbox.activate()
    made = MayaHost.build_example(run.work, look=LOOK)
    made["ui"].hide()
    cmds.file(save=True, type="mayaAscii", force=True)
    run.log("built", takes=made["takes"], keyed=made["keyed"], shots=made["shots"])


def _finish(run, call, **arguments):
    """``example.<call>`` of the open scene, which it saves: here, or on :data:`MACHINE`, whose scene is then opened."""
    import maya.cmds as cmds
    import pythontk as ptk

    import demos
    from demos import example

    started = time.time()
    if MACHINE:
        scene, out, told = cmds.file(query=True, sceneName=True), os.path.join(run.work, call + ".json"), os.path.join(run.work, call + ".log")
        # The launcher's Python on this run's packages, with nothing of Maya's own Python, and out of the run's sandbox:
        # the machines a person named are in their own settings.
        env = ptk.TestSandbox.host_environ() or dict(os.environ)
        env = {k: v for k, v in env.items() if k.upper() not in ("PYTHONHOME", "PYTHONSTARTUP")}
        folders = [os.path.dirname(os.path.dirname(demos.__file__))] + demos.package_paths("pythontk", "mayatk", "uitk")
        env.update(PYTHONPATH=os.pathsep.join(folders), PYTHONUTF8="1", PYTHONUNBUFFERED="1")
        with open(told, "w", encoding="utf-8") as said:
            code = subprocess.call([os.environ[demos.PYTHON_ENV], "-m", "demos.example_remote", MACHINE, scene, call,
                                    json.dumps(arguments), out],
                                   env=env, stdout=said, stderr=subprocess.STDOUT, creationflags=subprocess.CREATE_NO_WINDOW)
        if code:
            raise RuntimeError("%s on %s failed: see %s" % (call, MACHINE, told))
        with open(out, encoding="utf-8") as handle:
            made = json.load(handle)
        cmds.file(scene, open=True, force=True)
    else:
        made = getattr(example, call)(**arguments)
    run.log(call, machine=MACHINE, seconds=round(time.time() - started, 1), arguments=arguments, **made)
    return made


def s_light(run):
    """Lit for an engine (``example.light_delivery``): the materials combined into a few sets, the room's light baked
    (what stands still gets its map, what a step moves is left out of the render)."""
    from demos import example

    baked = _finish(run, "light_delivery", **BAKE)
    # Every still part has its map: one left out (taken to move, hidden, a failed render) would stand unlit in Unity,
    # with nothing said there.
    missing = sorted(set(example.still()) - set(baked["lit"]))
    if missing:
        raise RuntimeError("no map was baked for %s (moving %s, hidden %s, unbaked %s)"
                           % (", ".join(missing), baked["moving"], baked["hidden"], baked["unbaked"]))


def s_levels(run):
    """The lower levels made (``example.level_delivery``), a step of its own: the bake before it is saved by then."""
    _finish(run, "level_delivery")


def s_shadows(run):
    """What lies loose on the cart shadowed there (``example.shadow_delivery``); of the levels' own meshes, so after them."""
    from demos import example

    run.log("shadow_delivery", **example.shadow_delivery())


def s_export(run):
    import maya.cmds as cmds
    from mayatk.env_utils.scene_exporter._scene_exporter import SceneExporter

    from demos import example

    out = os.path.join(run.work, "export")
    os.makedirs(out, exist_ok=True)
    exporter = SceneExporter(log_level="INFO")
    said = logging.FileHandler(os.path.join(run.work, "export.log"), mode="w", encoding="utf-8")
    said.setFormatter(logging.Formatter("%(levelname)s %(message)s"))
    for logger in (exporter.logger, exporter.task_manager.logger):
        logger.addHandler(said)
    objects = cmds.ls(example.ROOT, dag=True, long=True)
    try:
        path = exporter.export_with_values(out, objects, exporter.panel_defaults(), output_name=example.NAME,
                                           overrides={"set_workspace": False, "check_texture_file_size": TEXTURE_MB})
    finally:
        said.close()
    with open(os.path.join(run.work, "export.log"), encoding="utf-8", errors="replace") as handle:
        warned = [line.strip() for line in handle if line.startswith(("ERROR", "WARNING"))]
    run.log("exported", path=path, files=sorted(os.listdir(out)), warned=warned[:12])
    if not path:
        raise RuntimeError("the Scene Exporter wrote no delivery: see its log")


def start(work):
    run = Scenario(work, [s_build, s_light, s_levels, s_shadows, s_export], chained=True)
    start.keep = run
    run.start()
