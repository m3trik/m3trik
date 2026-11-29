"""Recorded tool demos: the stage a scenario drives, each host's helpers, the scenarios, the encoder.

A run's packages load from one workspace (:func:`packages_root`): this one, or the one ``record_demos.py
--packages`` names (``M3TRIK_DEMO_PACKAGES``), so a worktree beside this one records its change before it
merges. Everything else a run uses stays this workspace's: its Python, and the docs the clips land in.
"""
import os

#: This workspace (``demos/`` is ``<workspace>/m3trik/scripts/demos``): the docs the clips land in, and the Python a
#: run's tools run on.
WORKSPACE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
#: The environment variable naming the workspace a run's packages load from.
PACKAGES_ENV = "M3TRIK_DEMO_PACKAGES"
#: The environment variable naming the steps a run takes (``record_demos.py --steps``): step names, comma-separated
#: (``s_setup,s_tracks``). Read by the demo the launcher records (:data:`DEMO_ENV`) alone, here and in the Unity demo's
#: C# alike; a scenario that demo runs first (a Unity demo's Maya delivery) runs whole. Unset: every step.
ONLY_ENV = "M3TRIK_DEMO_ONLY"
#: The environment variable naming the demo the launcher records.
DEMO_ENV = "M3TRIK_DEMO"
#: The environment variable naming the launcher's own Python, which a host's tools run what the host's Python cannot
#: on (a web page in Edge: :mod:`demos.page_view`).
PYTHON_ENV = "M3TRIK_DEMO_PYTHON"


def chosen_steps(steps):
    """*steps* (a scenario's step functions) as :data:`ONLY_ENV` narrows them, where they are the recorded demo's."""
    wanted = {name.strip() for name in os.environ.get(ONLY_ENV, "").split(",") if name.strip()}
    scenario = steps[0].__module__.rsplit(".", 1)[-1] if steps else ""
    if not wanted or scenario != os.environ.get(DEMO_ENV):
        return list(steps)
    return [step for step in steps if step.__name__ in wanted]


def packages_root():
    """The workspace a run's packages load from: :data:`PACKAGES_ENV`'s, else this one."""
    return os.environ.get(PACKAGES_ENV) or WORKSPACE


def package_paths(*names):
    """The folders of the packages *names* in :func:`packages_root`, in order."""
    return [os.path.join(packages_root(), name) for name in names]
