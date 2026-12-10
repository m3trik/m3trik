# coding=utf-8
"""The example's delivery: the scene built from the sheet in Maya, its room's light baked, and exported as Unity
takes it.

Not a demo of its own: the Unity Manifest's recording runs it first (``record_demos.py unity_manifest``), so its
task is built from the same sheet and a real delivery. The room's light is baked into lightmaps by the Lightmap
Baker's engine (USER 11-30: the Unity demo's room is "Lit by the delivery"), so the delivery arrives lit and no demo
lights it in Unity. The Scene Exporter then writes it by code, with its panel's defaults (every check on) and what a
hand-off to Unity sets (Maya's Send to Unity: no workspace change), to ``<work>/export/filter_service.fbx``, where
the sheet's inputs name it (``example.inputs``); the bake's maps ride inside it. Its log is ``<work>/export.log``.
"""
import logging
import os
import time

from demos.maya_host import MayaHost
from demos.stage import Scenario

HOST = "maya"
#: The Lightmap Baker preset the delivery's room is baked at.
BAKE = "mobile"


def s_build(run):
    import maya.cmds as cmds
    from uitk.testing import TestSandbox

    TestSandbox.activate()
    made = MayaHost.build_example(run.work)
    made["ui"].hide()
    cmds.file(save=True, type="mayaAscii", force=True)
    run.log("built", takes=made["takes"], keyed=made["keyed"], shots=made["shots"])


def s_bake(run):
    """The room's light, baked: what stands still gets its map, what a step moves is left out of the render."""
    import maya.cmds as cmds

    from demos import example

    started = time.time()
    baked = example.bake_lightmaps(BAKE)
    lit = sorted(name.rsplit("|", 1)[-1] for name in baked.maps)
    run.log("baked", preset=BAKE, maps=lit, files=sorted({os.path.basename(p) for p in baked.maps.values()}),
            moving=baked.moving, hidden=baked.hidden, unbaked=baked.unbaked, excluded=baked.excluded,
            probe=baked.probe, refused=baked.refused, verdict=baked.verdict, seconds=round(time.time() - started, 1))
    if baked.refused:
        raise RuntimeError("the room's light did not bake: %s" % baked.refused)
    # Every still part has its map: one left out (taken to move, hidden, a failed render) would stand unlit in Unity,
    # with nothing said there.
    missing = sorted(set(example.STILL) - set(lit))
    if missing:
        raise RuntimeError("no map was baked for %s (moving %s, hidden %s, unbaked %s)"
                           % (", ".join(missing), baked.moving, baked.hidden, baked.unbaked))
    cmds.file(save=True, type="mayaAscii", force=True)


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
                                           overrides={"set_workspace": False})
    finally:
        said.close()
    with open(os.path.join(run.work, "export.log"), encoding="utf-8", errors="replace") as handle:
        warned = [line.strip() for line in handle if line.startswith(("ERROR", "WARNING"))]
    run.log("exported", path=path, files=sorted(os.listdir(out)), warned=warned[:12])
    if not path:
        raise RuntimeError("the Scene Exporter wrote no delivery: see its log")


def start(work):
    run = Scenario(work, [s_build, s_bake, s_export])
    start.keep = run
    run.start()
