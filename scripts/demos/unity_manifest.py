# coding=utf-8
"""The Unity Manifest's demo: the example's sheet and its Maya delivery become a built, playable task.

Runs in Unity (``HOST``): ``record_demos.py unity_manifest`` first has Maya build and export the example's delivery
(``demos/example_delivery.py``) and holds the sheet to the strict check against it; ``demos/unity_host.py`` then
stages both into a project of the run's own and runs ``DRIVER`` in a windowed editor nobody sees. The segments
(``UnityManifestDemo.cs``) follow ``unitytk/docs/tools/manifest.md`` and ``reference/tasks.md``: Assess, Build, a person's
adjustments, a changed sheet, the task played.
"""
import json
import os
import shutil
import subprocess
import sys

HOST = "unity"
#: Seconds a run may take: the delivery is made first (``example_delivery.TIMEOUT``).
TIMEOUT = 10800
#: The C# the editor runs, beside this file (with ``UnityStage.cs``).
DRIVER = "UnityManifestDemo.cs"


def prepare(work, maya, timeout):
    """The delivery made in Maya under ``<work>/delivery`` (*maya* is the launcher's Maya recorder), and the sheet
    checked against it; returns what the sheet is read with (``example.inputs``), which ``sheet.sync`` stages from."""
    from demos import example

    delivery = os.path.join(work, "delivery")
    kept = os.environ.get("M3TRIK_DEMO_DELIVERY")
    if kept:  # an inspection walk on a delivery Maya already made (a copy of a run's <work>/delivery)
        shutil.copytree(kept, delivery)
    elif not maya("example_delivery", delivery, timeout):
        raise RuntimeError("Maya made no delivery: see %s" % os.path.join(delivery, "log.jsonl"))
    sheets = os.path.join(delivery, "sheets")
    sheet = os.path.join(sheets, example.NAME + ".csv")
    fbx = os.path.join(delivery, "export", example.NAME + ".fbx")
    command = [sys.executable, "-m", "pythontk", "ops", "run", "sheet.check", "sheet=" + sheet, "delivery=" + fbx]
    done = subprocess.run(command, capture_output=True, text=True, env=_environment())
    result = (json.loads(done.stdout) if done.stdout.strip().startswith("{") else {}).get("result") or {}
    print("sheet.check:", result.get("report") or done.stdout[-400:] or done.stderr[-400:], flush=True)
    if not result.get("passed"):
        raise RuntimeError("the sheet fails its check against the delivery")
    return example.inputs(sheet)


def _environment():
    import demos

    return dict(os.environ, PYTHONPATH=os.pathsep.join(demos.package_paths("pythontk", "unitytk")))
