# coding=utf-8
"""The example's delivery: the scene built from the sheet in Maya and exported as Unity takes it.

Not a demo of its own: the Unity Manifest's recording runs it first (``record_demos.py unity_manifest``), so its
task is built from the same sheet and a real delivery. The Scene Exporter writes it by code, with its panel's
defaults (every check on) and what a hand-off to Unity sets (Maya's Send to Unity: no workspace change), to
``<work>/export/filter_service.fbx``, where the sheet's settings file names it. Its log is ``<work>/export.log``.
"""
import logging
import os

from demos.maya_host import MayaHost
from demos.stage import Scenario

HOST = "maya"


def s_build(run):
    import maya.cmds as cmds
    from uitk.testing import TestSandbox

    TestSandbox.activate()
    made = MayaHost.build_example(run.work)
    made["ui"].hide()
    cmds.file(save=True, type="mayaAscii", force=True)
    run.log("built", takes=made["takes"], keyed=made["keyed"], shots=made["shots"])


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
    run = Scenario(work, [s_build, s_export])
    start.keep = run
    run.start()
