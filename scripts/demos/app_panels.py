# coding=utf-8
"""The picture of every standalone app, for its guide (``extapps/docs/images/<guide>.png``: :mod:`demos.stills`): each
app extapps declares, opened in turn in a hidden Qt process and kept as it stands, named for the guide its
``DOCS_URL`` links.

The saved settings are a sandbox's, and the home folder the run's own, so a picture shows no person's paths, projects
or recent files::

    python m3trik/scripts/record_demos.py app_panels
    python m3trik/scripts/record_demos.py app_panels --steps look_match   # into <run>/stills, to look at
"""
import importlib
import os

from demos import stills
from demos.stage import Scenario

HOST = "qt"
#: A panel's size where its own (``sizeHint``) reads badly.
SIZES = {"look_match": (1180, 620)}
#: What each workflow looks for when it opens, its log's first line: given to it, so a picture shows no error on a
#: machine that lacks the application.
ENGINES = {"METASHAPE_EXE": "metashape.exe", "REALITYSCAN_EXE": "RealityScan.exe", "BRUSH_EXE": "brush.exe"}


def apps():
    """``{app: (module, launcher class)}``, every app extapps declares (``pyproject.toml``)."""
    import tomllib

    import demos

    with open(os.path.join(demos.package_paths("extapps")[0], "pyproject.toml"), "rb") as handle:
        rows = tomllib.load(handle)["project"]["entry-points"]["uitk.external_apps.in_process"]
    return {app: tuple(target.split(" ")[0].split(":")) for app, target in rows.items()}


def s_setup(run):
    from qtpy import QtWidgets
    from uitk.testing import TestSandbox

    QtWidgets.QApplication.instance().setQuitOnLastWindowClosed(False)  # each app's window closes before the next opens
    os.environ["PYTHONTK_TEMP_ROOT"] = os.path.join(run.work, "tmp")
    home = os.path.join(run.work, "home")
    for folder, names in {home: ("USERPROFILE", "HOME"), os.path.join(home, "data"): ("APPDATA", "LOCALAPPDATA")}.items():
        os.makedirs(folder, exist_ok=True)
        os.environ.update(dict.fromkeys(names, folder))
    for variable, name in ENGINES.items():
        os.environ[variable] = os.path.join(run.work, name)
        open(os.environ[variable], "wb").close()
    TestSandbox.activate()  # no person's saved values in a picture, and none of this run's saved for a person
    run.log("apps", names=list(apps()))


def capture(run, app):
    """*app* opened and kept, named for its guide."""
    module, name = apps()[app]
    launcher = getattr(importlib.import_module(module), name)
    ui = launcher()
    url = launcher._slots_class(launcher._tool()[0]).DOCS_URL
    ui.show()
    stills.take(run, os.path.splitext(os.path.basename(url))[0], ui, SIZES.get(app))


def start(work):
    global _run  # the run outlives this call: its timers belong to it
    steps = [stills.step(app, lambda run, app=app: capture(run, app), __name__) for app in apps()]
    _run = Scenario(work, [s_setup] + steps)
    _run.start()
