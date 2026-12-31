#!/usr/bin/python
# coding=utf-8
"""Which tests does a change reach? Select them -- and run them, headless.

The everyday verification step (root ``CLAUDE.md`` Testing, CODE_STANDARD
section 9): after a change, run the tests that exercise what changed. A
package's FULL suite is for a full code review and the release preflight
(``push.ps1``'s ``tests`` receipt): a sweep of the workspace runs for hours
(mayatk ~1 h, uitk ~45 min, pythontk ~13 min), while the tests one edit reaches
usually run in seconds to minutes.

What a changed file selects, in its own package:

- a test file: itself;
- a source module: every test that imports it or a name from it, or names one of
  its distinctive top-level classes / functions (``mtk.EditUtils``,
  ``ptk.StatusBadge``), plus the ``test_<stem>.py`` convention, plus the tests
  that still name a name the change removed (vs ``HEAD``). A module no test
  reaches directly (a private helper) is followed up through the modules that
  import it, one level at a time, until some test does; one that only a few
  modules import (``IMPORTER_FANOUT``) also selects their tests -- a base class
  is exercised through its subclass;
- an asset (``.ui``, ``.json``, ``.glsl`` ...): the tests of its same-stem module,
  else the tests whose name carries the stem;
- repo-root packaging metadata (``pyproject.toml``, ``MANIFEST.in``): the
  packaging suites (``PACKAGING_TESTS``), never a stem match; a license text
  (``LICENSE``, ``COPYING*``): nothing;
- anything under a ``GATES`` pattern (tentacle ``ui/`` / ``slots/``, a blendertk
  panel ``.ui``, any pythontk module: the surface snapshot that pins every
  public name): also that package's structural suites, which read the files
  themselves so no import reaches them -- plus a note naming the host-only manual
  checks (tentacle ``tests/blender``) that import the change's stem family;
- a module that defines a declared operation's function (the class or function
  a committed ``operations.json`` target names), or a package's ``operations.py``:
  also the suite that rebuilds every catalog (``CATALOG_SUITE``), since an
  entry is its function's signature and docstring, which no import reaches;
- the test harness (``conftest.py``, ``base_test.py``, ``run_tests.py``,
  ``_suite_driver.py``, ``_host.py``): the runner's own tests;
- a file a whole suite checks and no import reaches (a :class:`Runner` with
  ``selects``): that suite, run whole -- the Unity package's C#, assets and
  samples select its Edit Mode tests in the owned project (``ProjectBuilder.test``,
  through unitytk's runner), a sample's recipe or its exporter the samples check
  (``sync_unity_samples.py --check``, an owned headless mayapy), a file of the
  end-to-end suite (``m3trik/tests/unity_e2e/``) that suite, and a file of the
  material corpus (``m3trik/tests/material_corpus/``) or of either bridge between
  Maya and Blender, whose script texts run in the other app, the corpus; a file
  of the rig transfer matrix (``m3trik/tests/rig_transfer/``), of either bridge,
  of a rig builder, carrier or the arrival ladder, the matrix; a file an MSBuild
  project compiles or copies (``Runner.project``), or the Python reference its
  golden cases come from (``ptk.Conformance.PROVIDERS``, by the case names its
  C# asks for), its ``dotnet test`` run: the C# ports' conformance suites
  (unitytk ``tests/core_dotnet``, ``tests/models_dotnet``);
- a source module such a suite's readers import or name (``Runner.reads``: the
  samples' recipes and the twins name the producer API they export through, the
  corpus's drivers the readers they run), or
  one its few importers do: that suite, run whole, too;
- a scene tool it adds, changes or removes against ``HEAD``, or one of the list that
  uses a helper it changes, in its class's own files or a class they name
  (:func:`scene_tools`), in a package with a standing list of trials
  (``tests/trials.py``): that tool's trial over awkward scenes, through the
  package's runner with the rest, its result said in a line. The
  whole list runs only where the list, its suite or the package's ``testing/``
  changed. An undoable function given the scene's ``objects`` that the list does not
  hold is said, with the call that tries it, and fails nothing;
- a file of one panel (its ``.ui``, its Slots class, a helper in its folder), in a package
  whose ``test_every_panel.py`` opens them all (:data:`PANEL_FILES`): that suite, kept to
  the panel; a helper several share, those that import it; the layout the panels with no
  ``.ui`` share (``check_saved_names.SHARED_LAYOUT``), those panels, and the suites that load
  it (:data:`LAYOUT_SUITES`);
- docs, changelogs and generated sidecars: nothing (``check_docs.py`` is their gate).

A relative path resolves as the shell would (the current directory, then the
workspace); one on disk at neither maps as a deletion only when its repo knew it
at ``HEAD`` -- otherwise it is reported, never guessed at.

Downstream packages (a ``mayatk`` test that names a ``pythontk`` class) are
counted, and selected only with ``--downstream``: a core edit reaches hundreds of
DCC modules, which is the full suite's job at review time.

Each package runs through its own ``tests/run_tests.py``: the runner stays the
execution contract (sandboxing, fresh DCC processes, mayatk's GUI pass); this
script only picks the modules. ``--run`` runs them one package at a time (never
two suites at once), headless (``QT_QPA_PLATFORM=offscreen``) -- a GUI session
starts only where the runner requires one (mayatk's ``GUI_REQUIRED`` modules,
tentacle's Maya-hosted suites: those reading ``_host.MAYA_AVAILABLE`` or importing
the Maya host, ``Runner.host_modules``) -- never stamps a badge, and keeps each
runner's full output in ``<repo>/tests/temp_tests/affected_<time>.log``. A run
whose tally shows no test executed (every one skipped) reads RAN NOTHING, not PASS.
On Windows each runner runs on pythontk's private desktop, so no window a test
opens (a tkinter probe, a console, a GUI Maya) takes the user's focus or input;
to watch one, run its runner directly (``--show`` for its GUI Maya).

Usage:
    python affected_tests.py <changed files...>          # print the plan
    python affected_tests.py <files> --run                # ...and run it
    python affected_tests.py                              # dirty files touched in the last 3 h
    python affected_tests.py --since 45m --run
    python affected_tests.py <files> -k mirror --run      # narrow (runners with -k)
    python affected_tests.py <files> --explain            # why each module was picked
    python affected_tests.py <files> --run --on desktop   # picked here, run on a machine you have named

Exit: 0 every selected run passed (or plan only), 1 a selected run failed or ran
nothing, 2 usage.
"""

import argparse
import ast
import datetime
import fnmatch
import json
import os
import re
import subprocess
import sys
import time
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Set, Tuple

SCRIPTS = Path(__file__).resolve().parent
WORKSPACE = SCRIPTS.parents[1]

if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))
import affected_gates  # noqa: E402  (sibling script: a run that ends with all it started)
import check_layers  # noqa: E402  (sibling script: the AST import resolver)
import check_saved_names  # noqa: E402  (sibling script: the panels a Slots class brings)
import sync_workspace  # noqa: E402  (sibling script: the declared unit set)

#: Directories never scanned: caches, build copies, scratch.
SKIP_DIRS = {"__pycache__", "build", "dist", "temp_tests", ".git", "node_modules", "logs"}
#: Test-harness files: a change selects the runner's own tests.
HARNESS = {"conftest.py", "base_test.py", "run_tests.py", "_suite_driver.py", "_host.py"}
HARNESS_TESTS = ("test_run_tests", "test_base_test", "test_suite_driver")
#: Test subdirectories a package's runner resolves module names in.
TEST_SUBDIRS = {"mayatk": ("mock_tests", "extended"), "tentacle": ("slots",)}
#: Text the gates own, not the tests.
DOC_SUFFIXES = {".md", ".rst", ".txt"}
#: Packaging metadata at a repo root: the packaging suites read it directly, so no
#: import reaches them -- and its stem names no feature (``MANIFEST.in`` is not a
#: shot manifest).
PACKAGING = {"pyproject.toml", "MANIFEST.in", "setup.cfg"}
PACKAGING_TESTS = ("test_packaging_metadata", "test_package")
#: License texts at a repo root (``LICENSE``, ``COPYING.LESSER``): no test reads them.
LICENSE_TEXT = re.compile(r"(LICEN[CS]E|COPYING|NOTICE)(\.[A-Z]+)?$")
#: A name defined in this many source modules says nothing about one of them.
GENERIC_SPREAD = 3
#: How many importer levels a module no test reaches directly (a private
#: helper) is followed up before giving up.
MAX_DEPTH = 3
#: A module with at most this many importers also selects the importers' tests.
IMPORTER_FANOUT = 5
#: A host library's undo wrapper (``@CoreUtils.undoable``): what changes a scene
#: for a person wears it.
UNDO_WRAPPER = "undoable"
#: The first argument of a tool that works on the scene's objects, which is what a
#: trial gives it.
TOOL_ARGUMENT = "objects"
#: A package's trials: the list and the suite that runs it (both in ``tests/``), the
#: environment variables that limit it to some and name the file it reports to.
TRIAL_LIST = "trials"
TRIAL_SUITE = "test_trial"
TRIAL_TOOLS = "TRIAL_TOOLS"
TRIAL_REPORT = "TRIAL_REPORT"
#: The most lines given to tools with no trial, and to one trial's faults.
TRIAL_LINES = 5
#: What is said of a trial that ran and wrote no report.
NO_REPORT = "no report: its run's log says why"
#: Whose ``testing/`` holds the trial itself, which every package's list runs on.
TRIAL_ENGINE = "pythontk"
#: The suite that opens each panel of its package unseen, the environment variable that keeps
#: it to some (``uitk.testing.PanelSweep.ONLY``), and what declares a panel, by package: its
#: ``.ui``, whose name its other files or their folder carry, or a Slots class that brings its
#: window (``check_saved_names.brought_panels``).
PANEL_SUITE = "test_every_panel"
PANELS = "PANELS"
PANEL_FILES = {"tentacle": "ui/tools/*.ui", "extapps": "**/*.ui"}
#: The suites that load the one layout of the panels with no ``.ui``
#: (``check_saved_names.SHARED_LAYOUT``), in the package that ships it.
LAYOUT_SUITES = ("test_bridge_slots", "test_log_pane")
#: Generated parity docs and changelogs: never a test input, never "dirty work".
GENERATED = re.compile(r"(^|/)(PARITY_[A-Z_]+\.md|CHANGELOG\.md)$")


# ---------------------------------------------------------------- packages
@dataclass
class Package:
    """One unit with a ``tests/`` directory."""

    name: str
    repo: Path
    import_root: Path  # the directory on sys.path (repo, or m3trik/scripts)
    source: Optional[Path]  # the importable package dir, if any
    deps: Set[str] = field(default_factory=set)

    @property
    def test_dir(self) -> Path:
        return self.repo / "tests"


@dataclass
class Runner:
    """How a package's runner takes a subset: ``argv`` + module names."""

    argv: Tuple[str, ...]
    modules_flag: Optional[str] = None  # None = positional
    k_flag: Optional[str] = "-k"  # None = the runner has no name filter
    extra: Tuple[str, ...] = ("--no-badge",)
    maya_flag: Optional[str] = None  # tentacle: run Maya-hosted modules in a fresh Maya
    #: With *maya_flag*: a test module is Maya-hosted when it reads one of these
    #: host probes, or imports one of these modules (or a module below one).
    host_probes: Tuple[str, ...] = ()
    host_modules: Tuple[str, ...] = ()
    #: A suite run whole, never by module: the files that select it (``fnmatch``
    #: on the workspace-relative path; ``*`` crosses ``/``), what it is, and the
    #: unit whose ``tests/temp_tests`` keeps its log. Empty: a package's runner.
    selects: Tuple[str, ...] = ()
    label: str = ""
    unit: str = ""
    #: With *selects*: the files (``glob`` patterns, workspace-relative) whose
    #: names reach the suite as a test's reach its package: a source module one
    #: of them imports or names, or that its few importers do, selects the suite
    #: whole -- a sample's recipe names the producer API it exports through.
    reads: Tuple[str, ...] = ()
    #: The program *argv* runs under (found on the PATH); empty: this Python.
    executable: str = ""
    #: An MSBuild project (workspace-relative) the suite builds: what it
    #: compiles or copies, and its own folder, select it whole, and so do the
    #: Python references of the golden cases its C# asks for, which also read
    #: as *reads* (:func:`project_inputs`).
    project: str = ""
    #: An environment variable naming the Python the suite runs (its golden
    #: cases' generator): this interpreter, unless the caller set it.
    python_env: str = ""
    #: An environment variable the suite runs only under (it downloads or starts what
    #: a run should not by default): unset, every test skipping is that choice, said
    #: OFF, never RAN NOTHING.
    opt_in: str = ""
    #: What code calls the package by where it has a ``Trial`` (``mtk.Trial``): a scene
    #: tool a change touches is then tried, or said to have no trial (:func:`scene_tools`).
    trial: str = ""
    #: It opens windows: on another machine it runs where someone is signed in, as a
    #: connection has no screen.
    screen: bool = False

    @property
    def whole(self) -> bool:
        """Whether the suite runs whole, never by module."""
        return bool(self.selects or self.project)


#: Each runner's subset contract. A package missing here runs its test files
#: through pytest (m3trik, www, comfyui, server, androidtk).
RUNNERS: Dict[str, Runner] = {
    "pythontk": Runner(("pythontk/tests/run_tests.py",)),
    "uitk": Runner(("uitk/tests/run_tests.py",), modules_flag="--modules"),
    "mayatk": Runner(("mayatk/tests/run_tests.py",), trial="mtk"),
    "blendertk": Runner(("blendertk/tests/run_tests.py",), k_flag=None, trial="btk"),
    # ``_host.MAYA_AVAILABLE`` is the suite's shared probe. No module is the Maya
    # host any more (one launcher, ``Tcl.build("maya")``), so a Maya-only test
    # reads the probe.
    "tentacle": Runner(("tentacle/tests/run_tests.py",), maya_flag="--in-maya",
                       host_probes=("MAYA_AVAILABLE",)),
    "unitytk": Runner(("unitytk/tests/run_tests.py",)),
    "extapps": Runner(("extapps/tests/run_tests.py",)),
    # No Python test reads the package's C#, assets or samples: its Edit Mode
    # tests do, in a batch editor on the owned project (refused while an editor
    # has it open). ``-k`` is Unity's ``-testFilter``.
    "unity_edit_mode": Runner(
        ("unitytk/tests/run_tests.py", "--edit-mode"), extra=(), unit="unitytk",
        selects=("unitytk/com.m3trik.unitytk/*",),
        label="the package's Edit Mode tests, in the owned project", screen=True,
    ),
    # What a sample export holds is its recipe's, exported by this script.
    "unity_samples": Runner(
        ("m3trik/scripts/sync_unity_samples.py", "--check"), k_flag=None, extra=(),
        unit="m3trik",
        selects=("m3trik/scripts/unity_samples/*", "m3trik/scripts/sync_unity_samples.py"),
        label="the samples against their recipes, in an owned headless mayapy",
        reads=("m3trik/scripts/unity_samples/*.py",),
    ),
    # The C# ports held to their Python references on plain .NET: what each
    # project compiles (its csproj), and the pythontk modules its golden cases
    # come from, select it. ``-k`` is ``dotnet test --filter`` (a bare value
    # matches inside the test's full name).
    "unity_core_dotnet": Runner(
        ("test", "unitytk/tests/core_dotnet"), k_flag="--filter", extra=("--nologo",),
        unit="unitytk", executable="dotnet", python_env="UNITYTK_PYTHON",
        project="unitytk/tests/core_dotnet/Unitytk.Core.Tests.csproj",
        label="the engine-free core under dotnet test, held to its Python references",
    ),
    "unity_models_dotnet": Runner(
        ("test", "unitytk/tests/models_dotnet"), k_flag="--filter", extra=("--nologo",),
        unit="unitytk", executable="dotnet", python_env="UNITYTK_PYTHON",
        project="unitytk/tests/models_dotnet/Unitytk.Models.Tests.csproj",
        label="the features' engine-free models under dotnet test, held to their Python references",
    ),
    # The DCC-to-Unity suite: each twin a sample delivered again by another
    # producer, checked by the sample's own Edit Mode tests in the e2e project.
    # m3trik's module runner and the CI gate suite leave it out (it launches
    # Maya, Blender and Unity where they are installed): only this row runs it.
    "unity_e2e": Runner(
        ("-m", "pytest", "-q", "m3trik/tests/unity_e2e"), extra=(), unit="m3trik",
        selects=("m3trik/tests/unity_e2e/*",),
        label="the samples' twins, delivered by Maya and Blender, in the e2e Unity project",
        reads=("m3trik/scripts/unity_samples/*.py", "m3trik/tests/unity_e2e/twins/*.py"),
    ),
    # Every reader and builder of a material, in each app's own nodes, and a
    # hand-off there and back across each bridge, in a headless Blender and
    # Maya the run starts (a test skips where one is missing). Its drivers
    # import the readers; a bridge's folder holds the script texts that run in
    # the other app, which no import reaches. Only this row runs it.
    "material_corpus": Runner(
        ("-m", "pytest", "-q", "m3trik/tests/material_corpus"), extra=(), unit="m3trik",
        selects=(
            "m3trik/tests/material_corpus/*",
            "mayatk/mayatk/env_utils/blender_bridge/*",
            "blendertk/blendertk/env_utils/maya_bridge/*",
        ),
        label="every reader of a material, and a hand-off there and back, in owned headless Blender and Maya",
        reads=("m3trik/tests/material_corpus/*.py",),
    ),
    # Every skeleton shape and rig family sent from Maya to Blender and back,
    # measured against Maya and held to its table, in headless mayapy and
    # Blender the run starts (a test skips where one is missing). The rig
    # builders, the carriers and the ladder run in the child apps, which no
    # import reaches. Only this row runs it.
    "rig_transfer": Runner(
        ("-m", "pytest", "-q", "m3trik/tests/rig_transfer"), extra=(), unit="m3trik",
        selects=(
            "m3trik/tests/rig_transfer/*",
            "mayatk/mayatk/env_utils/blender_bridge/*",
            "blendertk/blendertk/env_utils/maya_bridge/*",
            "mayatk/mayatk/rig_utils/*",
            "blendertk/blendertk/rig_utils/*",
            "pythontk/pythontk/core_utils/engines/rig_graph/*",
            "pythontk/pythontk/core_utils/handoff/arrival_ladder.py",
            "mayatk/mayatk/env_utils/fbx_utils.py",
            "blendertk/blendertk/env_utils/fbx_utils.py",
            "blendertk/blendertk/env_utils/upstream_patches.py",
        ),
        label="every skeleton and rig family sent to Blender and back, in owned headless Maya and Blender",
        reads=("m3trik/tests/rig_transfer/*.py",),
    ),
    # A reader written from the format guide alone, on every sample FBX and
    # the GLB the converter makes of it (which its test imports). A sample is
    # a file no import reaches. Only this row runs it.
    "outside_reader": Runner(
        ("-m", "pytest", "-q", "m3trik/tests/outside_reader"), extra=(), unit="m3trik",
        selects=(
            "m3trik/tests/outside_reader/*",
            "unitytk/com.m3trik.unitytk/Samples~/*.fbx",
        ),
        label="a reader written from the format guide alone, on every sample FBX and its GLB",
        reads=("m3trik/tests/outside_reader/*.py",),
    ),
    # The package's records read under glTFast and Unity's USD importer, in a
    # Unity project of the suite's own; opt-in (UNITYTK_REAL_IMPORTERS=1: it
    # downloads them), so it skips unless set. Its C# checks are files no
    # import reaches. Only this row runs it.
    "unity_importers": Runner(
        ("-m", "pytest", "-q", "m3trik/tests/unity_importers"), extra=(), unit="m3trik",
        selects=("m3trik/tests/unity_importers/*",),
        label="the package's records under the real glTF and USD importers, in the suite's own Unity project",
        reads=("m3trik/tests/unity_importers/*.py",),
        opt_in="UNITYTK_REAL_IMPORTERS",
    ),
}
#: The packages with a ``Trial`` of their own.
TRIAL_HOSTS = [name for name, runner in RUNNERS.items() if runner.trial]


@dataclass(frozen=True)
class Gate:
    """Suites a change under one of *patterns* always selects: structural checks
    that read the files themselves (each ``.ui``'s widgets against its slot class),
    so no import reaches them. *host_checks* globs a package's manual checks only a
    real *host* runs: the ones importing the change's stem family get a note."""

    package: str
    patterns: Tuple[str, ...]  # fnmatch on the repo-relative path (``*`` crosses ``/``)
    suites: Tuple[str, ...]
    host_checks: Optional[str] = None
    host: str = ""
    #: A host check whose source says this runs headless, through
    #: *host_command* (``{stem}`` is the check's name, ``_check`` dropped);
    #: any other drives a real window and is run by hand.
    host_headless: str = ""
    host_command: str = ""


GATES: Tuple[Gate, ...] = (
    Gate("tentacle", ("tentacle/ui/*", "tentacle/slots/*"),
         ("test_slot_method_coverage", "test_ui_integrity", "test_slot_integrity",
          "test_dcc_invariants", "test_ui_footers"),
         host_checks="tests/blender/*_check.py", host="Blender",
         host_headless="blender --background",
         host_command="python tentacle/tests/run_tests.py {stem} --in-blender"),
    # Loads every co-located tool panel's .ui through BlenderUiHandler and wires its slots.
    Gate("blendertk", ("blendertk/*.ui",), ("test_blender_ui_handler",)),
    # Reads every form: its log panes, its Tab order, its sizes.
    Gate("extapps", ("extapps/*.ui",), ("test_ui_files",)),
    # Pins every public name, root and flat, to its defining module: any module
    # can add, remove or move one (a public method on a *_utils class is a flat
    # name), and no import reaches the snapshot, so every source change selects
    # it outright (a few seconds).
    Gate("pythontk", ("pythontk/*.py",), ("test_surface_snapshot",)),
    # The m3trik distribution restates the manifest's package set: the suite
    # that holds it to workspace.json reads the file, and nothing imports it.
    Gate("m3trik", ("pyproject.toml",), ("test_sync_workspace",)),
)


#: The suite that rebuilds every committed operation catalog from its
#: declarations and holds it to the rules (``OperationProvider.check``).
CATALOG_SUITE = ("m3trik", "test_sync_workspace")

#: pythontk's registry of golden-case providers (``ptk.Conformance.PROVIDERS``):
#: the Python reference a port's suite is held to, by case name.
CONFORMANCE_REGISTRY = "pythontk/pythontk/core_utils/conformance.py"
#: What an MSBuild project builds or copies: each item's ``Include``.
_PROJECT_ITEM = re.compile(
    r"<(?:Compile|None|Content|EmbeddedResource)\b[^>]*?\bInclude=\"([^\"]+)\""
)
#: A port's test asking for its golden cases: ``Conformance.Cases("shadow_horizon", ...)``.
_CASES_CALL = re.compile(r"\bConformance\.Cases\(\s*\"([^\"]+)\"")


@lru_cache(maxsize=None)
def conformance_providers(workspace: Path = WORKSPACE) -> Dict[str, str]:
    """``{case name: provider module}`` (workspace-relative paths) of the
    registry (:data:`CONFORMANCE_REGISTRY`), read statically: ``{}`` without it."""
    try:
        tree = ast.parse((workspace / CONFORMANCE_REGISTRY).read_text(encoding="utf-8"))
    except (OSError, SyntaxError):
        return {}
    found: Dict[str, str] = {}
    for node in ast.walk(tree):
        targets = getattr(node, "targets", None) or [getattr(node, "target", None)]
        value = getattr(node, "value", None)
        if not (any(getattr(t, "id", None) == "PROVIDERS" for t in targets) and isinstance(value, ast.Dict)):
            continue
        for key, row in zip(value.keys, value.values):
            module = row.elts[0] if isinstance(row, (ast.Tuple, ast.List)) and row.elts else None
            if not (isinstance(key, ast.Constant) and isinstance(module, ast.Constant)):
                continue
            parts = str(module.value).split(".")
            for path in (Path(*parts).with_suffix(".py"), Path(*parts) / "__init__.py"):
                if (workspace / parts[0] / path).is_file():
                    found[str(key.value)] = (Path(parts[0]) / path).as_posix()
                    break
    return found


@lru_cache(maxsize=None)
def project_inputs(project: str, workspace: Path = WORKSPACE) -> Tuple[Tuple[str, ...], Tuple[str, ...]]:
    """``(patterns, references)`` of the MSBuild *project* (workspace-relative):
    ``fnmatch`` patterns of what it builds (its own folder, and each item it
    compiles or copies, as its ``Include`` names it), and the Python
    references its golden cases come from -- the provider of each
    ``Conformance.Cases("<name>"`` in a file it compiles, and the registry.
    ``((), ())`` without the project."""
    path = workspace / project
    try:
        text = path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return (), ()
    base = path.parent.relative_to(workspace).as_posix()
    patterns = [f"{base}/*"]
    for item in _PROJECT_ITEM.findall(text):
        for include in filter(None, (i.strip() for i in item.split(";"))):
            rel = os.path.normpath(os.path.join(base, include.replace("\\", "/"))).replace(os.sep, "/")
            if not rel.startswith(".."):
                patterns.append(rel)
    names: Set[str] = set()
    for pattern in patterns:
        for source in workspace.glob(pattern):
            if source.suffix == ".cs" and source.is_file():
                names.update(_CASES_CALL.findall(source.read_text(encoding="utf-8", errors="ignore")))
    providers = conformance_providers(workspace)
    references = sorted({providers[n] for n in names if n in providers})
    if references:
        references.append(CONFORMANCE_REGISTRY)
    return tuple(dict.fromkeys(patterns)), tuple(references)


def runner_inputs(runner: Runner, workspace: Path = WORKSPACE) -> Tuple[Tuple[str, ...], Tuple[str, ...]]:
    """``(patterns, references)`` that select *runner* whole: its
    :attr:`Runner.selects` and its project's (:func:`project_inputs`)."""
    if not runner.project:
        return runner.selects, ()
    patterns, references = project_inputs(runner.project, workspace)
    return runner.selects + patterns, references


@lru_cache(maxsize=None)
def packages(workspace: Path = WORKSPACE) -> Dict[str, Package]:
    """Every declared unit that has a ``tests/`` dir, keyed by name."""
    found: Dict[str, Package] = {}
    names = set()
    for unit in sync_workspace.load()["units"]:
        names.add(unit["path"].split("/")[0])
    for name in sorted(names):
        repo = workspace / name
        if not (repo / "tests").is_dir():
            continue
        source = repo / name if (repo / name / "__init__.py").is_file() else None
        import_root = repo
        if source is None and (repo / "scripts").is_dir():
            import_root = repo / "scripts"  # m3trik: tests import scripts flat
        deps: Set[str] = set()
        if (repo / "pyproject.toml").is_file():
            try:
                deps = check_layers.declared_dependencies(check_layers.pyproject(repo))
            except Exception:
                deps = set()
        found[name] = Package(name, repo, import_root, source, deps & names)
    return found


def package_of(path: Path, workspace: Path = WORKSPACE) -> Optional[Package]:
    try:
        rel = path.resolve().relative_to(workspace.resolve())
    except ValueError:
        return None
    return packages(workspace).get(rel.parts[0]) if rel.parts else None


# ---------------------------------------------------------------- AST index
class _Collector(check_layers._Imports):
    """check_layers' import resolver (relative imports, ``TYPE_CHECKING``), plus
    the names a file uses -- one pass per file.

    Built with an ``exists`` that answers no, so ``targets`` holds every
    ``import x.y`` name and every ``from`` module as written: whether
    ``from pkg.sub import mod`` named a module is settled at query time from
    ``pairs`` (:func:`_reaches`), so the index costs no filesystem probe. ``pairs``
    holds ``(module, name)`` per ``from module import name``; ``refs`` every
    identifier and attribute name; ``tests`` the ``def test*`` count.
    """

    def __init__(self, package_parts) -> None:
        super().__init__(package_parts, lambda _parts: False)
        self.pairs: Set[Tuple[str, str]] = set()
        self.refs: Set[str] = set()
        self.tests = 0
        #: Names this file binds to a literal anywhere (``HARNESS = "..."`` in a
        #: class body): its own constants, never a reference to another module's.
        self.literals: Set[str] = set()

    _LITERALS = (ast.Constant, ast.JoinedStr, ast.List, ast.Tuple, ast.Dict, ast.Set)

    def visit_Assign(self, node: ast.Assign) -> None:
        if isinstance(node.value, self._LITERALS):
            self.literals.update(t.id for t in node.targets if isinstance(t, ast.Name))
        self.generic_visit(node)

    def visit_AnnAssign(self, node: ast.AnnAssign) -> None:
        if isinstance(node.value, self._LITERALS) and isinstance(node.target, ast.Name):
            self.literals.add(node.target.id)
        self.generic_visit(node)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        before = len(self.targets)
        super().visit_ImportFrom(node)
        module = self.targets[before] if len(self.targets) > before else ""
        for alias in node.names:
            self.pairs.add((module, alias.name))
            self.refs.add(alias.name)

    def visit_Name(self, node: ast.Name) -> None:
        self.refs.add(node.id)

    def visit_Attribute(self, node: ast.Attribute) -> None:
        self.refs.add(node.attr)
        self.generic_visit(node)

    def visit_FunctionDef(self, node) -> None:
        if node.name.startswith("test"):
            self.tests += 1
        self.generic_visit(node)

    visit_AsyncFunctionDef = visit_FunctionDef


@dataclass
class FileInfo:
    path: Path
    module: str  # dotted, relative to the import root
    targets: Set[str]
    pairs: Set[Tuple[str, str]]
    refs: Set[str]
    defines: Set[str]  # top-level classes, functions, UPPER_CASE constants
    tests: int  # ``def test*`` count (test files)
    members: Set[str] = field(default_factory=set)  # ``Class.method`` per top-level class
    literals: Set[str] = field(default_factory=set)  # names bound to a literal anywhere
    bases: Set[str] = field(default_factory=set)  # what its top-level classes derive from, by name


def _reaches(info: FileInfo, module: str, names: Set[str]) -> Optional[str]:
    """Why *info* imports *module* (dotted) or one of its *names*, else None."""
    if module in info.targets:
        return f"imports {module}"
    for m, n in info.pairs:
        if f"{m}.{n}" == module:  # ``from pkg.sub import mod``
            return f"imports {module}"
        if n in names and module.startswith(m + "."):  # re-exported by a parent
            return f"imports {n} from {m}"
    return None


def _imported(info: FileInfo) -> Set[str]:
    """Every module *info* imports, ``from pkg import mod`` spelled ``pkg.mod``."""
    return set(info.targets) | {f"{m}.{n}" for m, n in info.pairs}


#: Bump when :class:`FileInfo` or the collector changes: the on-disk index is
#: then rebuilt instead of read.
INDEX_VERSION = 4
_INDEX: Dict[str, Tuple[int, int, FileInfo]] = {}
_INDEX_DIRTY = False


def _workspace_pythontk() -> None:
    """Put this workspace's pythontk first on ``sys.path``."""
    if str(WORKSPACE / "pythontk") not in sys.path:
        sys.path.insert(0, str(WORKSPACE / "pythontk"))


def _index_path() -> Optional[Path]:
    """The persistent index (``ptk.UserConfig.cache_dir``), or None without pythontk."""
    try:
        _workspace_pythontk()
        from pythontk.core_utils.user_config import UserConfig

        return UserConfig.cache_dir("affected_tests", create=True) / f"index_v{INDEX_VERSION}.pickle"
    except Exception:
        return None


def _load_index() -> None:
    import pickle

    path = _index_path()
    if path is None or not path.is_file():
        return
    try:
        with open(path, "rb") as handle:
            _INDEX.update(pickle.load(handle))
    except Exception:
        _INDEX.clear()  # a corrupt or foreign index is rebuilt, never fatal


def save_index() -> None:
    """Persist what this run parsed (only when something new was parsed)."""
    import pickle

    path = _index_path()
    if path is None or not _INDEX_DIRTY:
        return
    tmp = path.with_suffix(".tmp")
    try:
        with open(tmp, "wb") as handle:
            pickle.dump(_INDEX, handle, protocol=pickle.HIGHEST_PROTOCOL)
        os.replace(tmp, path)
        for stale in path.parent.glob("index_v*.pickle"):  # an older format's index
            if stale != path:
                stale.unlink()
    except OSError:
        pass


@lru_cache(maxsize=None)
def _parse(path: Path, import_root: Path) -> Optional[FileInfo]:
    global _INDEX_DIRTY
    try:
        stat = path.stat()
    except OSError:
        return None
    key = str(path)
    cached = _INDEX.get(key)
    if cached and cached[0] == stat.st_mtime_ns and cached[1] == stat.st_size:
        return cached[2]
    try:
        rel = path.relative_to(import_root)
    except ValueError:
        rel = Path(path.name)
    parts = list(rel.with_suffix("").parts)
    module_parts = parts[:-1] if parts and parts[-1] == "__init__" else parts
    try:
        tree = ast.parse(path.read_text(encoding="utf-8", errors="ignore"))
    except (SyntaxError, ValueError, OSError):
        return None
    collector = _Collector(parts[:-1])
    collector.visit(tree)
    defines: Set[str] = set()
    members: Set[str] = set()
    bases: Set[str] = set()
    for node in tree.body:
        if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            defines.add(node.name)
        if isinstance(node, ast.ClassDef):
            bases.update(base.id for base in node.bases if isinstance(base, ast.Name))
            members.update(
                f"{node.name}.{child.name}"
                for child in node.body
                if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef))
            )
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for target in targets:
                if isinstance(target, ast.Name) and target.id.isupper():
                    defines.add(target.id)
    info = FileInfo(
        path,
        ".".join(module_parts),
        set(collector.targets),
        collector.pairs,
        collector.refs,
        defines,
        collector.tests,
        members,
        collector.literals,
        bases,
    )
    _INDEX[key] = (stat.st_mtime_ns, stat.st_size, info)
    _INDEX_DIRTY = True
    return info


def _walk(root: Path, pattern: str) -> Iterable[Path]:
    if not root.is_dir():
        return
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS and not d.startswith("."))
        for name in sorted(filenames):
            if Path(name).match(pattern):
                yield Path(dirpath) / name


@lru_cache(maxsize=None)
def test_files(name: str, workspace: Path = WORKSPACE) -> Tuple[FileInfo, ...]:
    """A package's runnable test modules: ``tests/test_*.py`` plus the subdirs
    its runner reaches by name (mayatk ``mock_tests``/``extended``, tentacle
    ``slots``)."""
    pkg = packages(workspace)[name]
    roots = [pkg.test_dir] + [pkg.test_dir / sub for sub in TEST_SUBDIRS.get(name, ())]
    infos = []
    for root in roots:
        if not root.is_dir():
            continue
        for path in sorted(root.glob("test_*.py")):
            info = _parse(path, pkg.import_root)
            if info is not None:
                infos.append(info)
    return tuple(infos)


@lru_cache(maxsize=None)
def source_files(name: str, workspace: Path = WORKSPACE) -> Tuple[FileInfo, ...]:
    pkg = packages(workspace)[name]
    root = pkg.source or (pkg.import_root if pkg.import_root != pkg.repo else None)
    if root is None:
        return ()
    infos = []
    for path in _walk(root, "*.py"):
        info = _parse(path, pkg.import_root)
        if info is not None:
            infos.append(info)
    return tuple(infos)


@lru_cache(maxsize=None)
def name_spread(workspace: Path = WORKSPACE) -> Dict[str, int]:
    """Top-level name -> how many source modules (workspace-wide) define it."""
    spread: Dict[str, int] = {}
    for name in packages(workspace):
        for info in source_files(name, workspace):
            for defined in info.defines:
                spread[defined] = spread.get(defined, 0) + 1
    return spread


def distinctive(names: Iterable[str], workspace: Path = WORKSPACE) -> Set[str]:
    """The names that identify their module when a test merely mentions them.

    Dropped: short names, names many modules define (``main``, ``setUp``), and
    plain lowercase words (``update``, ``items``) -- an attribute access on a
    dict reads the same. Those still count when a test imports them by name.
    """
    spread = name_spread(workspace)
    keep = set()
    for name in names:
        if len(name) < 4 or spread.get(name, 0) >= GENERIC_SPREAD:
            continue
        if name.islower() and "_" not in name.strip("_"):
            continue
        keep.add(name)
    return keep


# ---------------------------------------------------------------- selection
@dataclass(frozen=True)
class SceneTool:
    """A scene tool a change touches: its name (``EditUtils.mirror``), and the names of its
    trials in the package's standing list or, for one not in it, the code that tries it."""

    name: str
    call: str
    trials: Tuple[str, ...] = ()


@dataclass
class Selection:
    """Selected modules per package, with the reasons (for ``--explain``)."""

    picks: Dict[str, Dict[str, Set[str]]] = field(default_factory=dict)  # pkg -> module -> reasons
    downstream: Dict[str, Set[str]] = field(default_factory=dict)  # pkg -> modules
    notes: List[str] = field(default_factory=list)
    docs: List[str] = field(default_factory=list)  # changed files no test covers by design
    harness: Dict[str, List[str]] = field(default_factory=dict)  # pkg -> changed harness files
    #: (host, check path) -> the changed files it reaches: manual checks no runner runs.
    host_only: Dict[Tuple[str, str], Set[str]] = field(default_factory=dict)
    #: Changed files a whole suite took (``Runner.selects``): no asset note for them.
    whole: Set[str] = field(default_factory=set)
    #: pkg -> the scene tools the change touches.
    tools: Dict[str, List[SceneTool]] = field(default_factory=dict)
    #: pkg -> the trials its ``TRIAL_SUITE`` is limited to; absent, it runs whole or not at all.
    trials: Dict[str, List[str]] = field(default_factory=dict)
    #: pkg -> the panels its ``PANEL_SUITE`` is limited to; absent, it runs whole or not at all.
    panels: Dict[str, List[str]] = field(default_factory=dict)

    def add(self, pkg: str, module: str, reason: str) -> None:
        self.picks.setdefault(pkg, {}).setdefault(module, set()).add(reason)

    def trials_of(self, pkg: str) -> List[str]:
        """The trials of the tools the change touches in *pkg*."""
        return sorted({trial for tool in self.tools.get(pkg, ()) for trial in tool.trials})


def _reason(reader: FileInfo, module: str, names: Set[str], marks: Set[str]) -> Optional[str]:
    """Why *reader* reaches *module* (dotted): an import, or one of its
    distinctive *marks* named; else None."""
    why = _reaches(reader, module, names)
    if why is None:
        # A name the reader defines itself (its own ``HARNESS``) is not ours.
        named = sorted((marks & reader.refs) - reader.defines - reader.literals)
        why = "names " + ", ".join(named[:3]) if named else None
    return why


def _hits(pkg: str, module: str, names: Set[str], workspace: Path) -> Dict[str, str]:
    """Test modules of *pkg* that reach *module* (dotted) or its *names*."""
    marks = distinctive(names, workspace)
    found: Dict[str, str] = {}
    for test in test_files(pkg, workspace):
        why = _reason(test, module, names, marks)
        if why:
            found[test.path.stem] = why
    return found


def readers(runner: Runner, workspace: Path = WORKSPACE) -> Tuple[FileInfo, ...]:
    """The files *runner* reads names from (:attr:`Runner.reads`), parsed as
    their unit parses them."""
    infos = []
    references = [r for r in runner_inputs(runner, workspace)[1] if r != CONFORMANCE_REGISTRY]
    for pattern in (*runner.reads, *references):
        for path in sorted(workspace.glob(pattern)):
            pkg = package_of(path, workspace)
            info = _parse(path.resolve(), pkg.import_root if pkg else path.parent)
            if info is not None:
                infos.append(info)
    return tuple(infos)


def _select_readers(sel: Selection, info: FileInfo, importers: Sequence[FileInfo],
                    workspace: Path, prefix: str = "") -> None:
    """The suites run whole whose readers (:attr:`Runner.reads`) reach *info*'s
    module, or one of its few importers' (as for tests, at most
    :data:`IMPORTER_FANOUT`). A name one of a suite's readers defines is the
    suite's own (its fixtures' ``fx.WORK``), whichever of them names it."""
    reached = [info] + (list(importers) if len(importers) <= IMPORTER_FANOUT else [])
    for name, runner in RUNNERS.items():
        files = readers(runner, workspace)
        own = {name for reader in files for name in reader.defines}
        for reader in files:
            if reader.path == info.path:
                continue
            for module in reached:
                why = _reason(reader, module.module, module.defines,
                              distinctive(module.defines, workspace) - own)
                if why:
                    via = "" if module is info else f"via {module.module}: "
                    sel.add(name, runner.label, f"{prefix}{via}{reader.path.name} {why}")
                    break


def _convention(pkg: str, path: Path, workspace: Path, folder: bool = False) -> List[str]:
    """``test_<stem>`` (and ``test_<stem minus _utils>``) when it exists; with
    *folder*, also the parent folder's -- a feature package's tests are often named
    after the package, but a grab-bag folder (``core_utils``) says little, so the
    caller asks for it only when nothing more specific matched."""
    stems = {t.path.stem for t in test_files(pkg, workspace)}
    base = path.stem.lstrip("_")
    candidates = [base, base.replace("_utils", "")]
    if folder:
        candidates.append(path.parent.name.lstrip("_"))
    return [f"test_{c}" for c in dict.fromkeys(candidates) if c and f"test_{c}" in stems]


def _importers(pkg: str, module: str, names: Set[str], workspace: Path) -> List[FileInfo]:
    return [
        info
        for info in source_files(pkg, workspace)
        if info.module != module and _reaches(info, module, names)
    ]


def known_at_head(pkg: Package, path: Path) -> bool:
    """Whether *path* exists at ``HEAD`` of its package's repo (a deletion, not a typo)."""
    try:
        rel = path.resolve().relative_to(pkg.repo.resolve()).as_posix()
        return subprocess.run(
            ["git", "-C", str(pkg.repo), "cat-file", "-e", f"HEAD:{rel}"],
            capture_output=True, timeout=30,
        ).returncode == 0
    except (ValueError, OSError, subprocess.SubprocessError):
        return False


def locate(raw: Path, workspace: Path = WORKSPACE) -> Optional[Path]:
    """Where a changed path is, as a shell reads it: against the current directory,
    then the workspace. A path on disk at neither is a deletion only when its repo
    knew it at ``HEAD``; otherwise None (a typo maps nothing)."""
    raw = Path(raw)
    bases = [Path()] if raw.is_absolute() else [Path.cwd(), workspace]
    candidates = list(dict.fromkeys((base / raw).resolve() for base in bases))
    for candidate in candidates:
        if candidate.exists():
            return candidate
    for candidate in candidates:
        pkg = package_of(candidate, workspace)
        if pkg is not None and known_at_head(pkg, candidate):
            return candidate
    return None


def select(paths: Sequence[Path], workspace: Path = WORKSPACE, downstream: bool = False) -> Selection:
    """Map changed *paths* to the test modules that reach them."""
    if not _INDEX:
        _load_index()
    sel = Selection()
    engines: Set[str] = set()  # the packages whose trials' own code changed
    panels: Dict[str, Set[str]] = {}  # pkg -> the panels a changed file is of
    for raw in paths:
        path = locate(Path(raw), workspace)
        if path is None:
            sel.notes.append(f"no such file: {raw}")
            continue
        pkg = package_of(path, workspace)
        if pkg is None:
            sel.notes.append(f"outside every tested unit: {raw}")
            continue
        _select_whole(sel, path, workspace)
        _select_gates(sel, pkg, path, workspace)
        panels.setdefault(pkg.name, set()).update(panels_of(pkg, path))
        if _is_shared_layout(path, workspace):
            for name, own in _layout_panels(workspace).items():
                panels.setdefault(name, set()).update(own)
        _select_operations(sel, pkg, path, workspace)
        if path.parent.name == "testing" or pkg.name in TRIAL_HOSTS and path.stem in (TRIAL_LIST, TRIAL_SUITE):
            engines.add(pkg.name)
        try:
            touched = scene_tools(pkg, path, workspace)
        except SyntaxError as exc:
            touched, note = [], f"{pkg.name}: {TRIAL_LIST}.py does not parse, so no tool was tried ({exc})"
            sel.notes += [note] * (note not in sel.notes)
        if touched:
            sel.tools[pkg.name] = list(dict.fromkeys(sel.tools.get(pkg.name, []) + touched))
        if not path.exists():  # deleted: its repo knew it at HEAD
            if path.suffix == ".py" and pkg.test_dir.resolve() not in path.parents:
                _select_source(sel, pkg, path, workspace, downstream, info=_vanished(pkg, path))
            elif path.relative_to(workspace.resolve()).as_posix() not in sel.whole:
                sel.notes.append(f"deleted, nothing to map: {raw}")
            continue
        _select_one(sel, pkg, path, workspace, downstream)
    _select_trials(sel, engines, workspace)
    for name, own in panels.items():
        if own and PANEL_SUITE not in sel.picks.get(name, {}):  # else another change runs it whole
            sel.panels[name] = sorted(own)
            sel.add(name, PANEL_SUITE, f"the panel of {', '.join(sorted(own))}")
    save_index()
    return sel


def _family(path: Path) -> str:
    """The stem a ``.ui``, its compiled ``_ui.py`` and its slot modules share:
    ``materials#submenu.ui`` / ``materials_ui.py`` / ``slots/_materials.py`` ->
    ``materials``."""
    stem = path.name.split("#")[0].split(".")[0].lstrip("_")
    return stem[: -len("_ui")] if stem.endswith("_ui") else stem


def panels_of(pkg: Package, path: Path) -> Set[str]:
    """The panels *path* is a file of (:data:`PANEL_FILES`), by its name or a folder's;
    of one in a ``_folder`` that is no one panel's, those whose files import it."""
    source = pkg.source.resolve() if pkg.source else None
    if not _opens_panels(pkg) or source not in path.parents:
        return set()
    panels = {ui.stem for ui in source.glob(PANEL_FILES[pkg.name])} | _brought(source)

    def of(file: Path) -> Set[str]:
        folders = file.relative_to(source).parts[:-1]
        return panels & {_family(file), *(part.lstrip("_") for part in folders)}

    if of(path) or not path.parent.name.startswith("_"):
        return of(path)
    module, shared = ".".join(path.relative_to(source.parent).with_suffix("").parts), set()
    for file in source.rglob("*.py"):
        if of(file) and not SKIP_DIRS & set(file.parts):
            info = _parse(file, source.parent)
            if info and any(f"{name}.".startswith(f"{module}.") for name in _imported(info)):
                shared |= of(file)
    return shared


def _opens_panels(pkg: Package) -> bool:
    """Whether *pkg* has panels, and the suite that opens them."""
    return pkg.name in PANEL_FILES and (pkg.test_dir / f"{PANEL_SUITE}.py").is_file()


def _is_shared_layout(path: Path, workspace: Path) -> bool:
    return path.relative_to(workspace.resolve()).as_posix() == check_saved_names.SHARED_LAYOUT


def _layout_panels(workspace: Path) -> Dict[str, Set[str]]:
    """Package -> its panels the shared layout is the window of: a Slots class brings
    each, and no ``.ui`` of its name wins."""
    found = {}
    for name, pkg in packages(workspace).items():
        if _opens_panels(pkg):
            source = pkg.source.resolve()
            found[name] = _brought(source) - {ui.stem for ui in source.glob(PANEL_FILES[name])}
    return found


@lru_cache(maxsize=None)
def _brought(source: Path) -> Set[str]:
    """The panels under *source* that a Slots class brings the window of."""
    modules = (path for path in source.rglob("*.py") if not SKIP_DIRS & set(path.parts))
    return {name for path in modules for name in check_saved_names.brought_panels(path)}


def _select_whole(sel: Selection, path: Path, workspace: Path) -> None:
    """The suites run whole (:attr:`Runner.selects`) a change under one of their
    patterns selects; a doc selects none."""
    rel = path.relative_to(workspace.resolve()).as_posix()
    if path.suffix in DOC_SUFFIXES or GENERATED.search(rel):
        return
    for name, runner in RUNNERS.items():
        patterns, references = runner_inputs(runner, workspace)
        if any(fnmatch.fnmatchcase(rel, p) for p in patterns):
            sel.add(name, runner.label, f"changed {rel}")
            sel.whole.add(rel)
        elif rel in references:
            sel.add(name, runner.label, f"changed {rel}, a Python reference of its golden cases")
            sel.whole.add(rel)


def _select_gates(sel: Selection, pkg: Package, path: Path, workspace: Path) -> None:
    """The structural suites a change under a :data:`GATES` pattern always selects,
    and the host-only checks of its stem family (named, never run)."""
    rel = path.relative_to(pkg.repo.resolve()).as_posix()
    if path.suffix in DOC_SUFFIXES or GENERATED.search(rel):
        return
    stems = {t.path.stem for t in test_files(pkg.name, workspace)}
    family = _family(path)
    for gate in GATES:
        hit = next((p for p in gate.patterns if fnmatch.fnmatchcase(rel, p)), None)
        if gate.package != pkg.name or hit is None:
            continue
        for stem in gate.suites:
            if stem in stems:
                sel.add(pkg.name, stem, f"structural gate for {hit}")
        if not gate.host_checks:
            continue
        for check in sorted(pkg.repo.glob(gate.host_checks)):
            info = _parse(check, pkg.import_root)
            if info and any(
                m.startswith(pkg.name + ".") and m.rsplit(".", 1)[-1].lstrip("_") == family
                for m in _imported(info)
            ):
                key = (gate.host, check.relative_to(workspace.resolve()).as_posix())
                sel.host_only.setdefault(key, set()).add(path.name)


@lru_cache(maxsize=None)
def operation_targets(workspace: Path = WORKSPACE) -> Tuple[Tuple[str, str, str], ...]:
    """``(package, module, top-level name)`` for each function a committed
    operation catalog declares, read from ``<package>/operations.json``."""
    found = []
    for pkg in packages(workspace).values():
        catalog = pkg.source / "operations.json" if pkg.source else None
        if catalog is None or not catalog.is_file():
            continue
        try:
            entries = json.loads(catalog.read_text(encoding="utf-8")).get("operations", [])
        except ValueError:
            continue
        for entry in entries:
            module, _, qualname = str(entry.get("target") or "").partition(":")
            if qualname:
                found.append((pkg.name, module, qualname.split(".")[0]))
    return tuple(found)


def _select_operations(sel: Selection, pkg: Package, path: Path, workspace: Path) -> None:
    """The catalog suite, for a change to a package's declarations or to a
    module that defines a function they declare: by its module (``pkg.mod:f``),
    or by the class or function a root-name target names (``pkg:Class.f``)."""
    if path.suffix != ".py" or pkg.source is None or not path.exists():
        return
    if path.resolve() == (pkg.source / "operations.py").resolve():
        sel.add(*CATALOG_SUITE, "the package's operation declarations")
        return
    info = _parse(path, pkg.import_root)
    if info is None:
        return
    for package, module, head in operation_targets(workspace):
        if package == pkg.name and (info.module == module or (module == package and head in info.defines)):
            sel.add(*CATALOG_SUITE, f"defines {head}, a declared operation's function")
            return


def _select_one(sel: Selection, pkg: Package, path: Path, workspace: Path, downstream: bool) -> None:
    name = pkg.name
    rel = path.relative_to(workspace.resolve()).as_posix()
    in_tests = pkg.test_dir.resolve() in path.parents

    if path.suffix in DOC_SUFFIXES or GENERATED.search(rel):
        sel.docs.append(rel)
        return
    if path.parent == pkg.repo.resolve() and LICENSE_TEXT.match(path.name):
        sel.notes.append(f"license text, no tests: {rel}")
        return
    if path.parent == pkg.repo.resolve() and path.name in PACKAGING:
        stems = {t.path.stem for t in test_files(name, workspace)}
        picked = [s for s in PACKAGING_TESTS if s in stems]
        for stem in picked:
            sel.add(name, stem, f"packaging metadata: {path.name}")
        if not picked:
            sel.notes.append(f"packaging metadata, no packaging suite: {rel}")
        return
    if in_tests and rel in sel.whole:
        return  # a test-dir file a suite run whole took (``Runner.selects``): no stem to map
    if in_tests and path.name in HARNESS:
        stems = {t.path.stem for t in test_files(name, workspace)}
        for stem in (s for s in HARNESS_TESTS if s in stems):
            sel.add(name, stem, f"harness changed: {path.name}")
        sel.harness.setdefault(name, []).append(path.name)
        return
    if in_tests:
        if path.name.startswith("test_") and path.suffix == ".py":
            # Only a suite the runner collects runs by its stem; one parked in a
            # folder outside the roots (``tests/unity_e2e/``) would resolve to a
            # file that is not there.
            if any(t.path.resolve() == path for t in test_files(name, workspace)):
                sel.add(name, path.stem, "changed test")
            else:
                sel.notes.append(f"test no runner collects: {rel}")
            return
        # A helper beside the tests (``slots/_helpers.py``): the tests that import
        # it, flat, as their siblings do.
        users = [
            t.path.stem for t in test_files(name, workspace)
            if path.stem in t.targets or any(m == path.stem for m, _ in t.pairs)
        ]
        for stem in users:
            sel.add(name, stem, f"imports test helper {path.name}")
        if not users:
            sel.notes.append(f"test-dir file no test imports: {rel}")
        return
    if path.suffix != ".py":
        sibling = path.with_suffix(".py")
        if sibling.is_file():
            _select_source(sel, pkg, sibling, workspace, downstream, via=path.name)
            return
        tests = [t.path.stem for t in test_files(name, workspace)]
        stems = [stem for stem in tests if path.stem.lower() in stem.lower()]
        for stem in stems:
            sel.add(name, stem, f"named after asset {path.name}")
        if _is_shared_layout(path, workspace):
            stems = [stem for stem in LAYOUT_SUITES if stem in tests]
            for stem in stems:
                sel.add(name, stem, f"loads {path.name}")
        if not stems and rel not in sel.whole:
            sel.notes.append(f"asset no test names: {rel}")
        return
    _select_source(sel, pkg, path, workspace, downstream)


@lru_cache(maxsize=None)
def at_head(repo: Path, path: Path) -> Optional[str]:
    """The text of *path* at *repo*'s ``HEAD``; None when it is new, untracked or unreadable there."""
    try:
        rel = path.resolve().relative_to(repo.resolve()).as_posix()
        old = subprocess.run(
            ["git", "-C", str(repo), "show", f"HEAD:{rel}"],
            capture_output=True, text=True, encoding="utf-8", errors="ignore", timeout=30,
        )
    except (ValueError, OSError, subprocess.SubprocessError):
        return None
    return None if old.returncode else old.stdout


def removed_names(pkg: Package, path: Path, current: Set[str]) -> Set[str]:
    """Top-level names *path* defined at ``HEAD`` and no longer defines.

    The likeliest breakage of a change is the caller of a name it removed --
    moving ``foo`` onto ``Class.foo`` leaves every test that still calls
    ``foo`` failing at runtime (collection passes), and the module's CURRENT
    names cannot find those tests. Empty when the file is new, untracked or
    unreadable at ``HEAD``.
    """
    try:
        tree = ast.parse(at_head(pkg.repo, path) or "")
    except (ValueError, SyntaxError):
        return set()
    before = {
        node.name
        for node in tree.body
        if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
    }
    return before - current


def _vanished(pkg: Package, path: Path) -> FileInfo:
    """A deleted / renamed module as the index last saw it: what still imports
    it is exactly what the change breaks. Its names come from the persistent
    index when it was ever parsed; the import path alone still finds importers."""
    cached = _INDEX.get(str(path))
    try:
        parts = list(path.relative_to(pkg.import_root).with_suffix("").parts)
    except ValueError:
        parts = [path.stem]
    if parts and parts[-1] == "__init__":
        parts = parts[:-1]
    defines = set(cached[2].defines) if cached else set()
    return FileInfo(path, ".".join(parts), set(), set(), set(), defines, 0)


def _select_source(sel: Selection, pkg: Package, path: Path, workspace: Path,
                   downstream: bool, via: Optional[str] = None,
                   info: Optional[FileInfo] = None) -> None:
    name = pkg.name
    deleted = info is not None
    info = info or _parse(path.resolve(), pkg.import_root)
    if info is None:
        sel.notes.append(f"unparsable, nothing selected: {path}")
        return
    prefix = "deleted: " if deleted else (f"{via}: " if via else "")
    found = _hits(name, info.module, info.defines, workspace)
    spread = name_spread(workspace)
    gone = {
        n for n in removed_names(pkg, path, info.defines)
        if len(n) >= 4 and spread.get(n, 0) < GENERIC_SPREAD
    }
    if gone:
        # A plain word counts here too (unlike distinctive()): a test still
        # naming a removed function is exactly the one that now breaks.
        for test in test_files(name, workspace):
            named = sorted((gone & test.refs) - test.defines - test.literals)
            if named and test.path.stem not in found:
                found[test.path.stem] = "names removed " + ", ".join(named[:3])
    for stem in _convention(name, path, workspace):
        found.setdefault(stem, "naming convention")
    # A module few others import is often exercised THROUGH them -- a dialog
    # class through its subclass (``AttributeColorDialog``), whose tests never
    # name the base. Cheap at a small fan-out; a core module's hundred
    # importers are the full suite's job.
    importers = _importers(name, info.module, info.defines, workspace)
    _select_readers(sel, info, importers, workspace, prefix)
    if found and len(importers) <= IMPORTER_FANOUT:
        for importer in importers:
            for stem, why in _hits(name, importer.module, importer.defines, workspace).items():
                found.setdefault(stem, f"via {importer.module} ({why})")
    frontier, seen, depth = [info], {info.module}, 0
    while not found and frontier and depth < MAX_DEPTH:
        depth += 1
        nxt = []
        for current in frontier:
            for importer in _importers(name, current.module, current.defines, workspace):
                if importer.module in seen:
                    continue
                seen.add(importer.module)
                nxt.append(importer)
                for stem, why in _hits(name, importer.module, importer.defines, workspace).items():
                    found.setdefault(stem, f"via {importer.module} ({why})")
        frontier = nxt
    if not found:
        for stem in _convention(name, path, workspace, folder=True):
            found[stem] = "naming convention (folder)"
    for stem, why in found.items():
        sel.add(name, stem, prefix + why)
    if not found and path.relative_to(workspace.resolve()).as_posix() not in sel.whole:
        sel.notes.append(f"{name}: no test reaches {info.module} (untested?)")
    for other in packages(workspace).values():
        if name not in other.deps:
            continue
        hits = _hits(other.name, info.module, info.defines | gone, workspace)
        if not hits:
            continue
        if downstream:
            for stem, why in hits.items():
                sel.add(other.name, stem, f"downstream of {info.module}: {why}")
        else:
            sel.downstream.setdefault(other.name, set()).update(hits)


# ---------------------------------------------------------------- scene tools
def _dotted(node: ast.AST) -> List[str]:
    """``["mtk", "EditUtils", "mirror"]`` for that expression; ``[]`` for any other kind."""
    parts: List[str] = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    return [node.id, *reversed(parts)] if isinstance(node, ast.Name) else []


@lru_cache(maxsize=None)
def standing_list(package: str, workspace: Path = WORKSPACE) -> Optional[Dict[str, Tuple[str, ...]]]:
    """``{function: the names of its trials}`` of *package*'s :data:`TRIAL_LIST`, read
    statically; None without one, and a ``SyntaxError`` for one that does not parse.

    A function is named by its class (``"EditUtils.mirror"``), or alone where the list
    calls it off the package's root (``mtk.mirror``). Each function of the package that a
    trial's tool names counts, so one tried through a lambda or a function of the list's
    own is found too."""
    try:
        tree = ast.parse((packages(workspace)[package].test_dir / f"{TRIAL_LIST}.py").read_text(encoding="utf-8"))
    except OSError:
        return None
    roots: Set[str] = set()  # what the list calls the package
    bound: Dict[str, ast.AST] = {}  # the list's own names: an alias's value, a function
    members: Set[str] = set()  # names imported from the package
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            roots.update(a.asname or a.name for a in node.names if a.name == package)
        elif isinstance(node, ast.ImportFrom) and (node.module or "").split(".")[0] == package:
            members.update(a.asname or a.name for a in node.names)
    for node in tree.body:
        if isinstance(node, ast.FunctionDef):
            bound[node.name] = node
        elif isinstance(node, ast.Assign) and len(node.targets) == 1:
            pairs = [(node.targets[0], node.value)]
            if all(isinstance(side, ast.Tuple) for side in pairs[0]):
                pairs = list(zip(node.targets[0].elts, node.value.elts))
            bound.update((target.id, value) for target, value in pairs if isinstance(target, ast.Name))

    def functions(node: ast.AST, seen: Tuple[str, ...] = ()) -> Set[str]:
        parts = _dotted(node)
        if not parts:
            return {name for child in ast.iter_child_nodes(node) for name in functions(child, seen)}
        while parts[0] in bound and parts[0] not in seen:
            head, seen = parts[0], (*seen, parts[0])
            base = _dotted(bound[head])
            if not base:
                return functions(bound[head], seen)
            parts = base + parts[1:]
        if parts[0] in roots:
            return {".".join(parts[1:][-2:])}
        return {".".join(parts[-2:])} if parts[0] in members else set()

    found: Dict[str, Tuple[str, ...]] = {}
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and _dotted(node.func)[-1:] == ["Trial"]):
            continue
        given = {keyword.arg: keyword.value for keyword in node.keywords}
        tool = node.args[0] if node.args else given.get("tool")
        spelled = _dotted(tool)
        own = _dotted(bound.get(".".join(spelled))) or spelled or [None]  # ``welder = E.weld`` calls itself weld
        named = getattr(given.get("name"), "value", None) or own[-1]
        for name in functions(tool) if tool is not None and named else ():
            found[name] = (*found.get(name, ()), named)
    return found


def _functions(text: str) -> Dict[str, ast.AST]:
    """``{"Class.method" or "function": its node}`` of the top level of *text* and of its
    classes, no docstring in any."""
    tree = ast.parse(text)
    for node in ast.walk(tree):
        if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and ast.get_docstring(node, False):
            del node.body[0]
    found: Dict[str, ast.AST] = {}
    for node in tree.body:
        owner = f"{node.name}." if isinstance(node, ast.ClassDef) else ""
        for fn in node.body if owner else [node]:
            if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                found[owner + fn.name] = fn
    return found


@lru_cache(maxsize=None)
def _names_said(path: Path) -> Dict[str, Set[str]]:
    """``{function: the names in it}`` of the module at *path*: a method as ``.mirror``, with its
    class too where the code says it (``EditUtils.mirror``); ``{}`` for one that cannot be read."""
    try:
        functions = _functions(path.read_text(encoding="utf-8", errors="ignore"))
    except (OSError, SyntaxError, ValueError):
        return {}
    said: Dict[str, Set[str]] = {}
    for name, fn in functions.items():
        nodes = list(ast.walk(fn))
        said[name] = {node.id for node in nodes if isinstance(node, ast.Name)}
        for node in nodes:
            if isinstance(node, ast.Attribute):
                said[name] |= {f".{node.attr}", ".".join(_dotted(node)[-2:])}
    return said


def _methods(names: Iterable[str]) -> Set[str]:
    """``{"mirror"}`` of ``{"EditUtils.mirror"}``."""
    return {name.rpartition(".")[2] for name in names}


def _with_users(said: Dict[str, Set[str]], changed: Set[str]) -> Set[str]:
    """The functions *changed*, and each of *said* that names one of them, or one that does."""
    found = latest = set(changed)
    while latest:
        names = {"".join(name.rpartition(".")[1:]) for name in latest}
        latest = {name for name, own in said.items() if name not in found and own & names}
        found = found | latest
    return found


def _listed_users(pkg: Package, module: str, changed: Set[str], listed: Iterable[str], workspace: Path) -> Set[str]:
    """The tools of *listed* that a change of the functions *changed* of *module* reaches.

    A tool's family is the module of its class and those of the class's bases in the package:
    in it a function reaches each that names it, and so on. One in another class's family
    reaches a tool's where that names it by the class (``XformUtils._center(obj)``), one such
    step from it."""
    infos = {info.module: info for info in source_files(pkg.name, workspace)}
    exports = check_layers.root_exports(pkg.repo, pkg.name)

    def imports(part: str) -> List[Tuple[str, str]]:
        """``(module, name)`` of what *part* imports, one off the package's root by its own module."""
        pairs = infos[part].pairs if part in infos else ()
        return [(exports.get(name, home) if home == pkg.name else home, name) for home, name in pairs]

    @lru_cache(maxsize=None)
    def family(top: str) -> Set[str]:
        found, latest = set(), {top}
        while latest:
            found |= latest
            latest = {home for part in latest for home, name in imports(part) if name in infos[part].bases} - found
        return found

    @lru_cache(maxsize=None)
    def said(top: str) -> Dict[str, Set[str]]:
        together: Dict[str, Set[str]] = {}
        for part in family(top) & set(infos):
            for name, names in _names_said(infos[part].path).items():
                together[name] = together.get(name, set()) | names
        return together

    @lru_cache(maxsize=None)
    def inside(top: str) -> Set[str]:
        """The methods of *top*'s family that the change reaches from within it."""
        return _methods(_with_users(said(top), changed)) if module in family(top) else set()

    @lru_cache(maxsize=None)
    def reached(top: str) -> Set[str]:
        """...and from another's too."""
        calls = {
            f"{name}.{method}"
            for part in family(top) & set(infos) for home, name in imports(part)
            for method in inside(home) & infos[part].refs
        }
        users = {name for name, names in said(top).items() if names & calls} if calls else set()
        return inside(top) | (_methods(_with_users(said(top), users)) if users else set())

    found = {tool for tool in listed for name in changed if f".{name}".endswith(f".{tool}")}
    for tool in set(listed) - found:
        top = exports.get(tool.split(".")[0]) or next((m for m, i in infos.items() if tool in i.members), "")
        if _methods({tool}) & reached(top):
            found.add(tool)
    return found


def _takes_objects(fn, method: bool) -> bool:
    """Whether *fn* wears the :data:`UNDO_WRAPPER` and a trial can call it: with no instance,
    its first argument the scene's objects."""
    worn = {(_dotted(d.func if isinstance(d, ast.Call) else d) or [""])[-1] for d in fn.decorator_list}
    names = [a.arg for a in (*fn.args.posonlyargs, *fn.args.args)]
    if "classmethod" in worn:
        names = names[1:]
    elif method and "staticmethod" not in worn:
        return False
    return UNDO_WRAPPER in worn and names[:1] == [TOOL_ARGUMENT]


def _needed(fn) -> str:
    """The options of a trial of *fn* that a caller fills in: each argument past the objects
    that has no default, as ``, {"angle": ...}``; ``""`` for none."""
    plain = [a.arg for a in (*fn.args.posonlyargs, *fn.args.args)]
    plain = plain[: len(plain) - len(fn.args.defaults)]
    plain = plain[plain.index(TOOL_ARGUMENT) + 1:] if TOOL_ARGUMENT in plain else []
    named = [a.arg for a, default in zip(fn.args.kwonlyargs, fn.args.kw_defaults) if default is None]
    options = ", ".join(f'"{name}": ...' for name in (*plain, *named))
    return f", {{{options}}}" if options else ""


def scene_tools(pkg: Package, path: Path, workspace: Path = WORKSPACE) -> List[SceneTool]:
    """The scene tools *path* touches: those of the package's standing list that one of its
    functions is, was (its trial now breaks) or is used by (:func:`_listed_users`), and its
    public functions that :func:`_takes_objects` and are not in the list. A function counts
    where it runs something else than at ``HEAD``: not one that only moved, or whose words
    changed. Empty where the package has no list.

    Not seen: a tool changed through a constant, or through a function outside its class's
    family that is not called by its class; an instance's method, or one whose first argument
    is not the objects, that the list does not hold."""
    runner = RUNNERS.get(pkg.name)
    if not (runner and runner.trial and path.suffix == ".py" and pkg.source and pkg.source.resolve() in path.parents):
        return []
    listed = standing_list(pkg.name, workspace)
    text = path.read_text(encoding="utf-8", errors="ignore") if path.is_file() else ""
    before = at_head(pkg.repo, path) or ""
    if listed is None or text == before:
        return []
    try:
        now, old = _functions(text), _functions(before)
    except (SyntaxError, ValueError):
        return []  # mid-edit: what cannot be read is noted by the selection
    edited = [name for name, fn in now.items() if name not in old or ast.dump(fn) != ast.dump(old[name])]
    module = ".".join((pkg.name, *path.relative_to(pkg.source.resolve()).with_suffix("").parts))
    touched = _listed_users(pkg, module, {*edited, *(set(old) - set(now))}, listed, workspace)
    tools = [SceneTool(name, "", trials) for name, trials in listed.items() if name in touched]
    exports = check_layers.root_exports(pkg.repo, pkg.name)
    for name in edited:
        owner, _, method = name.rpartition(".")
        if name.startswith("_") or method.startswith("_") or method in _methods(touched):
            continue
        if not _takes_objects(now[name], method=bool(owner)):
            continue
        root = exports.get(owner or name) == module
        bring = "" if root else f"from {module} import {owner or name}; "
        tool = f"{runner.trial}.{name}" if root else name
        options = _needed(now[name])
        call = f"import {pkg.name} as {runner.trial}; {bring}print({runner.trial}.Trial({tool}{options}).run())"
        tools.append(SceneTool(name, call))
    return tools


def _select_trials(sel: Selection, engines: Set[str], workspace: Path) -> None:
    """The trials of the touched tools, and those alone. A package of *engines* (its list, its
    suite or its ``testing/`` changed) runs the suite whole; that the suite names a class of
    the edited module is no reason to. The trial's own code changed: how to run every list."""
    unrun = []
    for name in TRIAL_HOSTS:
        picked = sel.picks.get(name, {})
        if name in engines and TRIAL_SUITE in picked:
            continue
        unrun += [suite for suite in [f"{name}/tests/{TRIAL_SUITE}.py"] if (workspace / suite).is_file()]
        picked.pop(TRIAL_SUITE, None)
        wanted = sel.trials_of(name)
        if wanted:
            sel.trials[name] = wanted
        elif not picked:
            sel.picks.pop(name, None)  # a runner given no module runs them all
        for trial in wanted:
            sel.add(name, TRIAL_SUITE, f"the trial of {trial}")
    if TRIAL_ENGINE in engines and unrun:
        command = f"python m3trik/scripts/affected_tests.py {' '.join(unrun)} --run"
        sel.notes.append(f"{TRIAL_ENGINE}'s testing/ changed; the hosts' whole lists run on it, not here: {command}")


def _trial_env(sel: Optional[Selection], name: str) -> Dict[str, str]:
    """What limits package *name*'s run to the trials and panels selected; ``{}`` where nothing does."""
    limits = {TRIAL_TOOLS: sel.trials, PANELS: sel.panels} if sel else {}
    return {key: ",".join(some[name]) for key, some in limits.items() if name in some}


#: A trial's report as it prints itself (``pythontk.testing.TrialReport``): the tool's
#: line, then one for each issue, ``error`` a fault and ``info`` a known one.
_TRIAL_LINE = re.compile(r"^(\S.*?): (\d+) scenes, \d+ runs in [\d.]+ s, (?:ok|faults)$")
_TRIAL_FAULT = re.compile(r"^  error +(\w+) +(.+?): ")
#: A condition's value that says itself (``hidden``); any other keeps its name (``unit=m``).
_PLAIN_VALUE = re.compile(r"\w+=([a-z][a-z ]{3,})$")


def trial_results(text: str) -> Dict[str, Tuple[int, List[str]]]:
    """``{trial: (scenes, [each fault, "raised: hidden + two shapes"])}`` of the reports in *text*,
    those of one name together."""
    found: Dict[str, Tuple[int, List[str]]] = {}
    faults: List[str] = []
    for line in text.splitlines():
        head, fault = _TRIAL_LINE.match(line), _TRIAL_FAULT.match(line)
        if head:
            scenes, faults = found.get(head.group(1), (0, []))
            found[head.group(1)] = (max(scenes, int(head.group(2))), faults)
        elif fault:
            where = re.split(r", (?=\w+=)", fault.group(2))
            faults.append(f"{fault.group(1)}: " + " + ".join(_PLAIN_VALUE.sub(r"\1", part) for part in where))
    return found


def trial_lines(sel: Selection, results: Optional[Dict[str, Dict[str, object]]] = None) -> List[str]:
    """The touched scene tools, a line each: a trial's result, its faults under it; then those
    with no trial, with the call that tries each. *results*, by package and trial: what
    :func:`trial_results` read, or why there is nothing to read; None before a run."""
    rows: Dict[str, List[str]] = {}
    untried: Dict[str, List[str]] = {}
    for package, tools in sel.tools.items():
        prefix = f"{RUNNERS[package].trial}." if len(sel.tools) > 1 else ""
        for trial in sel.trials_of(package):
            got = "runs with --run" if results is None else results.get(package, {}).get(trial, NO_REPORT)
            if isinstance(got, str):
                rows[prefix + trial] = [got]
                continue
            scenes, faults = got
            count = len(faults)
            verdict = f"{count} issue{'' if count == 1 else 's'}" if faults else "ok"
            rows[prefix + trial] = [f"{scenes:2} scenes   {verdict}", *faults[:TRIAL_LINES]]
            if count > TRIAL_LINES:
                rows[prefix + trial].append(f"and {count - TRIAL_LINES} more, in its run's log")
        for tool in tools:
            if not tool.trials:
                untried[prefix + tool.name] = ["not in the list; try", tool.call]
    shown = {**rows, **dict(list(untried.items())[:TRIAL_LINES])}
    width = max(map(len, shown), default=0)
    lines = []
    for name, (said, *under) in shown.items():
        lines.append(f"{name:{width}}  {said}")
        lines += [f"  {line}" for line in under]
    if len(untried) > TRIAL_LINES:
        lines.append(f"and {len(untried) - TRIAL_LINES} more not in the list")
    return [("trial:  " if i == 0 else " " * 8) + line for i, line in enumerate(lines)]


# ---------------------------------------------------------------- facts
def _mayatk_runner_constant(name: str, workspace: Path = WORKSPACE) -> Optional[ast.expr]:
    """The value of mayatk's runner's module-level constant *name*, read
    statically (no import); None where it has none."""
    path = workspace / "mayatk" / "tests" / "run_tests.py"
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except (OSError, SyntaxError):
        return None
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == name for t in node.targets):
            return node.value
    return None


@lru_cache(maxsize=None)
def gui_required(workspace: Path = WORKSPACE) -> Set[str]:
    """mayatk's ``GUI_REQUIRED`` keys, read statically (no import)."""
    value = _mayatk_runner_constant("GUI_REQUIRED", workspace)
    if isinstance(value, ast.Dict):
        return {k.value for k in value.keys if isinstance(k, ast.Constant)}
    return set()


_RESULT_LINE = re.compile(r"^(test_\w+): [A-Z][A-Z ]+?\[(\d+(?:\.\d+)?)s\]", re.M)


@lru_cache(maxsize=None)
def last_seconds(workspace: Path = WORKSPACE, files: int = 40) -> Dict[str, float]:
    """mayatk module -> seconds, the newest observation in its runs' results
    files: each run's own folder in the ecosystem temp root (the runner's
    ``RUN_PREFIX`` store)."""
    seen: Dict[str, float] = {}
    prefix = _mayatk_runner_constant("RUN_PREFIX", workspace)
    if not isinstance(prefix, ast.Constant):
        return seen
    _workspace_pythontk()
    from pythontk import TempArtifacts

    runs = Path(TempArtifacts.root()) / prefix.value
    try:
        results = sorted(runs.glob("*/test_results_*.txt"), key=lambda p: p.stat().st_mtime, reverse=True)
    except OSError:
        return seen
    for path in results[:files]:
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for module, seconds in _RESULT_LINE.findall(text):
            seen.setdefault(module, float(seconds))
    return seen


def maya_gated(pkg: str, stem: str, workspace: Path = WORKSPACE) -> bool:
    """A test module whose tests skip without a Maya host: it reads the runner's
    host probe or imports the Maya host (:attr:`Runner.host_modules`). Whatever
    this misses, :func:`run` still reports a run that executed nothing."""
    runner = RUNNERS.get(pkg)
    if runner is None or not runner.maya_flag:
        return False
    info = next((t for t in test_files(pkg, workspace) if t.path.stem == stem), None)
    if info is None:
        return False
    if set(runner.host_probes) & info.refs:
        return True
    return any(m == h or m.startswith(h + ".") for m in _imported(info) for h in runner.host_modules)


# ---------------------------------------------------------------- commands
def commands(sel: Selection, k: Optional[str] = None, gui: bool = True,
             workspace: Path = WORKSPACE) -> List[Tuple[str, List[str], List[str]]]:
    """``(package, argv, modules)`` per package, in cascade-ish order."""
    order = list(sync_workspace.load()["cascade"])
    names = sorted(sel.picks, key=lambda n: (order.index(n) if n in order else len(order), n))
    out = []
    for name in names:
        modules = sorted(sel.picks[name])
        runner = RUNNERS.get(name)
        if runner is not None and runner.whole:
            argv = [runner.executable or sys.executable, *runner.argv]
            if k and runner.k_flag:
                argv += [runner.k_flag, k]
            out.append((name, argv + list(runner.extra), modules))
            continue
        if runner is None:
            pkg = packages(workspace)[name]
            argv = [sys.executable, "-m", "pytest", "-q"]
            argv += [str((pkg.test_dir / f"{m}.py").relative_to(workspace)) for m in modules]
            if k:
                argv += ["-k", k]
            out.append((name, argv, modules))
            continue
        groups = [modules]
        if runner.maya_flag and gui:
            gated = [m for m in modules if maya_gated(name, m, workspace)]
            plain = [m for m in modules if m not in gated]
            groups = [g for g in (plain, gated) if g]
        for group in groups:
            argv = [sys.executable, *runner.argv]
            argv += [runner.modules_flag, *group] if runner.modules_flag else list(group)
            if runner.maya_flag and gui and maya_gated(name, group[0], workspace):
                argv.append(runner.maya_flag)
            if name == "mayatk":
                if any((workspace / "mayatk" / "tests" / "mock_tests" / f"{m}.py").is_file() for m in group):
                    argv.append("--mocks")
                if any((workspace / "mayatk" / "tests" / "extended" / f"{m}.py").is_file() for m in group):
                    argv.append("--extended")
                if not gui:  # its GUI_REQUIRED modules then report NOT RUN (exit 2), honestly
                    argv.append("--no-gui-pass")
            if k and runner.k_flag:
                argv += [runner.k_flag, k]
            argv += list(runner.extra)
            out.append((name, argv, group))
    return out


def _display(argv: Sequence[str], env: Optional[Dict[str, str]] = None) -> str:
    def quoted(text: str) -> str:
        return f'"{text}"' if " " in text else text

    shown = [f"{key}={quoted(value)}" for key, value in (env or {}).items()]
    return " ".join([*shown, *("python" if a == sys.executable else quoted(a) for a in argv)])


# ---------------------------------------------------------------- changed files
def _duration(text: str) -> float:
    match = re.fullmatch(r"(\d+(?:\.\d+)?)([smhd]?)", text.strip())
    if not match:
        raise argparse.ArgumentTypeError(f"not a duration: {text!r} (e.g. 30m, 3h)")
    scale = {"": 60, "s": 1, "m": 60, "h": 3600, "d": 86400}[match.group(2)]
    return float(match.group(1)) * scale


def recent_dirty(seconds: float, workspace: Path = WORKSPACE) -> List[Path]:
    """Dirty (modified / untracked) files in every unit repo touched within *seconds*."""
    cutoff = time.time() - seconds
    found = []
    for pkg in packages(workspace).values():
        try:
            out = subprocess.run(
                ["git", "-C", str(pkg.repo), "status", "--porcelain", "-uall"],
                capture_output=True, text=True, encoding="utf-8", errors="ignore", timeout=60,
            ).stdout
        except (OSError, subprocess.SubprocessError):
            continue
        for line in out.splitlines():
            rel = line[3:].strip().strip('"')
            if " -> " in rel:
                rel = rel.split(" -> ", 1)[1]
            path = pkg.repo / rel
            try:
                if path.is_file() and path.stat().st_mtime >= cutoff and not GENERATED.search(rel):
                    found.append(path)
            except OSError:
                continue
    return sorted(set(found))


# ---------------------------------------------------------------- report / run
def _host_command(host: str, check: str, workspace: Path) -> Optional[str]:
    """The command that runs host check *check* headless, from its gate, or
    ``None`` when the check drives a real window (its source never says
    :attr:`Gate.host_headless`)."""
    path = workspace / check
    for gate in GATES:
        if gate.host != host or not gate.host_command or not gate.host_headless:
            continue
        try:
            source = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            return None
        if gate.host_headless in source:
            stem = path.stem[: -len("_check")] if path.stem.endswith("_check") else path.stem
            return gate.host_command.format(stem=stem)
    return None


def report(sel: Selection, cmds, explain: bool, workspace: Path = WORKSPACE,
           k: Optional[str] = None, running: bool = False) -> str:
    """The plan; *running*: :func:`run` follows, and says the trials' lines with their results."""
    lines = []
    total_modules = sum(len(m) for m in sel.picks.values())
    if not total_modules:
        lines.append("No test module reaches these changes.")
    secs = last_seconds(workspace)
    gui = gui_required(workspace)
    for name, argv, modules in cmds:
        runner = RUNNERS.get(name)
        if runner and runner.whole:
            lines.append(f"{name}: {runner.label}, run whole")
            if explain:
                lines += [f"    {why}" for why in sorted(sel.picks[name][runner.label])]
            lines.append("    $ " + _display(argv))
            continue
        tests = {t.path.stem: t.tests for t in test_files(name, workspace)}
        count = sum(tests.get(m, 0) for m in modules)
        flags = []
        if name == "mayatk":
            known = [secs[m] for m in modules if m in secs]
            if known:
                flags.append(f"~{sum(known):.0f}s last run")
            heavy = [m for m in modules if m in gui]
            if heavy:
                flags.append("GUI pass: " + ", ".join(heavy))
        if runner and runner.maya_flag and runner.maya_flag in argv:
            flags.append("Maya-hosted: runs in a fresh GUI Maya")
        if k and runner and not runner.k_flag:
            flags.append("no -k in this runner: whole modules run")
        extra = f" ({'; '.join(flags)})" if flags else ""
        lines.append(f"{name}: {len(modules)} module(s), ~{count} test(s){extra}")
        if explain:
            for module in modules:
                lines.append(f"    {module}: " + "; ".join(sorted(sel.picks[name][module])))
        else:
            lines.append("    " + ", ".join(modules))
        lines.append("    $ " + _display(argv, _trial_env(sel, name)))
    if sel.downstream:
        parts = [f"{n} {len(m)}" for n, m in sorted(sel.downstream.items())]
        lines.append("downstream (not selected; --downstream adds them): " + ", ".join(parts))
    for name, files in sorted(sel.harness.items()):
        lines.append(
            f"note: {name} test harness changed ({', '.join(files)}) -- its own tests are "
            "selected; a harness change can reach every module, so sample more widely before review"
        )
    for (host, check), changed in sorted(sel.host_only.items()):
        command = _host_command(host, check, workspace)
        how = f"run it: {command}" if command else f"a fresh {host} runs it by hand"
        lines.append(f"note: host-only, not run ({how}): {check} "
                     f"(reaches {', '.join(sorted(changed))})")
    if sel.docs:
        lines.append("note: docs/generated, no tests (check_docs.py is their gate): " + ", ".join(sel.docs))
    for note in sel.notes:
        lines.append(f"note: {note}")
    if not running:
        lines += trial_lines(sel)
    return "\n".join(lines)


#: A runner's own tally lines, whatever its format (unittest, pytest, mayatk's
#: SUMMARY, blendertk's checks, the badge refusals), and the runners' own word
#: for a module that produced only skips (pythontk, uitk).
_TALLY = re.compile(
    r"^\s*(Ran \d+ tests?|Total:|PASSED|FAILED|OK\b|NOT RUN|\[INCOMPLETE\]|=+ .*(passed|failed)|"
    r"\d+ (passed|failed)|Passed[:!]|Failed[:!]|Errors:|Test summary:|No test matches)"
    r"|contributed only skips",
)


def digest(text: str, failed: bool) -> List[str]:
    """What a run's console needs from its log: the tally on a pass, the tail
    (tracebacks, failing ids) on a failure -- the log keeps the rest."""
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if failed:
        return lines[-40:]
    tally = [ln for ln in lines if _TALLY.search(ln)]
    return tally[-4:] or lines[-6:]


_RAN = re.compile(r"^Ran (\d+) tests? in ", re.M)
_UNITTEST_END = re.compile(r"^(?:OK|FAILED)\b(?: \((.*)\))?\s*$", re.M)
#: ``Total: 7031 tests, ... 66 skipped`` (mayatk), ``PASSED: 12 tests, ...`` (the
#: unittest runners), ``Total: 6899 checks, ...`` (blendertk), ``PASSED: 48 passed,
#: ...`` (extapps).
_SUMMARY = re.compile(r"^\s*(?:Total|PASSED|FAILED):\s+(.+)$", re.M)
#: pytest's closing line: ``3 passed, 1 skipped in 0.4s`` (``=`` rules optional).
_PYTEST = re.compile(
    r"^[=\s]*(\d+ (?:passed|failed|skipped|errors?|xfailed|xpassed|deselected)\b[^\n]*?) in [\d.]+s\b",
    re.M,
)
_COUNT = re.compile(r"(\d+) (passed|failed|errors?|xfailed|xpassed)\b")
#: ``dotnet test``'s per-project line, ``Passed!  - Failed: 0, Passed: 31,
#: Skipped: 0, Total: 31, ...``; its newer ``Test summary: total: 12, failed:
#: 1, succeeded: 10, skipped: 1``; and a ``--filter`` that matched nothing.
_DOTNET = re.compile(r"^\s*(?:Passed|Failed)!\s+-\s+Failed:\s+(\d+),\s+Passed:\s+(\d+)\b", re.M)
_DOTNET_SUMMARY = re.compile(
    r"^\s*Test summary:.*?\bfailed:\s*(\d+)[,;]\s*succeeded:\s*(\d+)", re.M | re.I
)
_DOTNET_NONE = re.compile(r"^\s*No test matches the given testcase filter", re.M)


def executed(text: str) -> Optional[int]:
    """How many tests a runner's log says EXECUTED (skips excluded) -- the most
    any one of its tallies reports -- or None when it prints no tally this knows."""
    counts = []
    for match in _RAN.finditer(text):
        end = _UNITTEST_END.search(text, match.end())
        skipped = re.search(r"skipped=(\d+)", (end.group(1) or "") if end else "")
        counts.append(int(match.group(1)) - (int(skipped.group(1)) if skipped else 0))
    for match in _SUMMARY.finditer(text):
        body = match.group(1)
        total = re.match(r"(\d+) (?:tests?|checks?)\b", body)
        if total:
            skipped = re.search(r"(\d+) skipped", body)
            counts.append(int(total.group(1)) - (int(skipped.group(1)) if skipped else 0))
        elif _COUNT.search(body):
            counts.append(sum(int(n) for n, _ in _COUNT.findall(body)))
    for match in _PYTEST.finditer(text):
        counts.append(sum(int(n) for n, _ in _COUNT.findall(match.group(1))))
    for match in (*_DOTNET.finditer(text), *_DOTNET_SUMMARY.finditer(text)):
        counts.append(int(match.group(1)) + int(match.group(2)))
    if not counts and _DOTNET_NONE.search(text):
        counts.append(0)
    return max(counts) if counts else None


def run(cmds, workspace: Path = WORKSPACE, sel: Optional[Selection] = None, tree=None) -> int:
    """Run *cmds* one at a time; print a digest each, then the lines of the
    trials *sel* selected; 1 if any failed or ran nothing (every test skipped:
    no host, or a ``-k`` that matched none). With *tree* (a ``RemoteTree``,
    its repos sent) they run on its machine, their logs written here; one
    whose program that machine lacks (``dotnet``) runs here."""
    always = {"QT_QPA_PLATFORM": "offscreen", "PYTHONIOENCODING": "utf-8"}  # unless this shell says otherwise
    always = {key: os.environ.get(key, value) for key, value in always.items()}
    _workspace_pythontk()
    from pythontk import TestSandbox

    stamp = f"{datetime.datetime.now():%Y%m%d_%H%M%S}_{os.getpid()}"  # two runs can start in one second
    failed, idle = [], []
    trials: Dict[str, Dict[str, object]] = {}
    for index, (name, argv, modules) in enumerate(cmds):
        pkg = packages(workspace)[RUNNERS[name].unit if name in RUNNERS and RUNNERS[name].unit else name]
        log_dir = pkg.test_dir / TestSandbox.SCRATCH
        log_dir.mkdir(exist_ok=True)
        TestSandbox.sweep_scratch(str(pkg.test_dir))  # the folder it writes into ages out as its runner's does, once a run
        # One log per command: tentacle's plain and --in-maya groups share a package.
        log = log_dir / f"affected_{stamp}_{index}_{name}.log"
        wanted = sel.trials_of(name) if sel else []
        reports = log.with_name(f"{log.stem}_trials.txt")
        reports.unlink(missing_ok=True)  # each trial adds to it
        limits = _trial_env(sel, name)
        away = tree is not None and tree.takes(argv)
        where = "" if tree is None or away else f" (here: {tree.name} names no {argv[0]})"
        print(f"\n=== {name}: {len(modules)} module(s){where} ===\n$ {_display(argv, limits)}", flush=True)
        start = time.monotonic()
        sets = {**always, **limits, **({TRIAL_REPORT: str(reports)} if wanted else {})}
        own = {**os.environ, **sets}
        runner = RUNNERS.get(name)
        if runner is not None and runner.python_env:
            own.setdefault(runner.python_env, sys.executable)
            sets[runner.python_env] = sys.executable  # on another machine: its own
        try:
            if not away:
                code = _run_one(argv, workspace, own, log)
            else:  # what this run sets, never this machine's own environment
                there = tree.there(str(reports))
                if wanted:  # its folder is scratch, which never travels: each trial adds to a file that is there
                    tree.remote.write(there, "")
                code = tree.run(argv, sets, log, screen=runner is not None and runner.screen)
                if wanted:
                    tree.remote.fetch(there, reports.parent)
        except OSError as exc:  # its program is not installed (FileNotFoundError), or its machine was lost (ConnectionError)
            with open(log, "a", encoding="utf-8") as handle:  # after what it said until then
                handle.write(f"\n{'did not finish' if away else 'cannot start'}: {argv[0]}: {exc}\n")
            code = 127
        elapsed = time.monotonic() - start
        text = log.read_text(encoding="utf-8", errors="replace")
        tail = digest(text, failed=bool(code))
        if code:
            verdict = f"FAIL (exit {code})"
            failed.append(name)
        elif executed(text) == 0 and runner is not None and runner.opt_in and not own.get(runner.opt_in):
            verdict = f"OFF (opt-in: {runner.opt_in}=1 runs it)"
        elif executed(text) == 0:
            # Green and verified nothing: a host-gated module run without its host.
            verdict = "RAN NOTHING (every selected test skipped)"
            idle.append(name)
        else:
            verdict = "PASS"
        print(f"--- {name}: {verdict} in {elapsed:.0f}s; full log: {log}")
        print("\n".join("    " + ln for ln in tail))
        if wanted:
            read = trial_results(reports.read_text(encoding="utf-8", errors="replace") if reports.is_file() else "")
            faulty = any(read[trial][1] for trial in wanted if trial in read)
            unread = [trial for trial in wanted if trial not in read]
            narrowed = not code and bool(runner.k_flag) and runner.k_flag in argv
            trials[name] = {**read, **({trial: "left out by -k" for trial in unread} if narrowed else {})}
            # Its suite passed: a fault still fails the run, and a trial never run is no pass.
            if faulty and not code:
                failed.append(f"{name} trial")
            elif unread and not narrowed and not code:
                idle.append(f"{name} trial")
    lines = trial_lines(sel, trials) if sel else []
    if lines:
        print("\n" + "\n".join(lines))
    outcome = []
    if failed:
        outcome.append("FAILED in " + ", ".join(failed))
    if idle:
        outcome.append("RAN NOTHING in " + ", ".join(idle))
    print(f"\n=== affected tests: {'; '.join(outcome) or 'all passed'} ===")
    return 1 if outcome else 0


def _run_one(argv: Sequence[str], workspace: Path, env: dict, log: Path) -> int:
    """Run one runner, its output into *log*, and return its exit code.

    On pythontk's private desktop where it can hide one (Windows): no window a
    test opens -- a tkinter probe, a console, a GUI Maya -- takes the user's
    focus or input, and nothing the runner started outlives it. Elsewhere, or
    without pythontk, a plain child."""
    launcher = affected_gates.tree_launcher()
    if launcher is not None:
        return launcher.run(
            argv[0], list(argv[1:]), cwd=str(workspace), env=env,
            output_file=str(log), hidden=True,
        ).returncode
    with open(log, "w", encoding="utf-8", errors="replace") as handle:
        return subprocess.run(
            argv, cwd=str(workspace), env=env, stdout=handle, stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
        ).returncode


def _tolerant_output() -> None:
    """Let stdout / stderr replace what their code page cannot encode.

    A child's log is read back as UTF-8 and its tail printed here, and a
    banner's box drawing ('\\u2551') on a cp1252 console or redirect raised
    UnicodeEncodeError mid-run: the runner died and the packages after the
    one it was printing never ran."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")
        except (AttributeError, ValueError):  # not a TextIOWrapper; leave it
            pass


def main(argv: Optional[Sequence[str]] = None) -> int:
    _tolerant_output()
    parser = argparse.ArgumentParser(
        description="Select (and run) the tests a change reaches.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__.split("Usage:", 1)[1] if "Usage:" in __doc__ else None,
    )
    parser.add_argument("paths", nargs="*", help="changed files (default: dirty files touched within --since)")
    parser.add_argument("--since", type=_duration, default=None, help="with no paths: window, e.g. 45m, 3h (default 3h)")
    parser.add_argument("--run", action="store_true", help="run the selection (sequential, headless, no badge)")
    parser.add_argument("-k", dest="k", default=None, help="test-name filter passed to every runner that has one")
    parser.add_argument("--downstream", action="store_true", help="also select dependent packages' tests")
    parser.add_argument("--no-gui", action="store_true", help="never start a GUI host (tentacle runs plain; Maya-hosted tests skip, "
                             "and a run of only those reads RAN NOTHING)")
    parser.add_argument("--explain", action="store_true", help="say why each module was selected")
    parser.add_argument("--on", metavar="MACHINE", default=None,
                        help="with --run: run them on a machine you have named (ptk.RemoteWorkspace.hosts), the repos sent there first")
    args = parser.parse_args(argv)
    if args.on and not args.run:
        parser.error("--on applies only with --run")

    paths = [Path(p) for p in args.paths]
    if not paths:
        window = args.since if args.since is not None else 3 * 3600
        paths = recent_dirty(window)
        if not paths:
            print("No dirty file was touched in that window; pass the changed files.")
            return 2
        shown = [p.relative_to(WORKSPACE).as_posix() for p in paths]
        print(f"Changed (dirty, touched in the last {window / 3600:.1f} h): " + ", ".join(shown[:30])
              + (f" +{len(shown) - 30} more" if len(shown) > 30 else ""))
    elif args.since is not None:
        parser.error("--since applies only when no paths are given")

    sel = select(paths, downstream=args.downstream)
    cmds = commands(sel, k=args.k, gui=not args.no_gui)
    running = args.run and bool(cmds)
    print(report(sel, cmds, args.explain, k=args.k, running=running))
    if not running:
        return 0
    if not args.on:
        return run(cmds, sel=sel)
    _workspace_pythontk()
    from remote_tree import RemoteTree

    reached = {RUNNERS[name].unit if name in RUNNERS and RUNNERS[name].unit else name for name, _argv, _modules in cmds}
    with RemoteTree(args.on, sorted({*sync_workspace.load()["cascade"], "m3trik", *reached})) as tree:
        print(f"{args.on}: {tree.send()} changed file(s) sent", flush=True)
        return run(cmds, sel=sel, tree=tree)


if __name__ == "__main__":
    sys.exit(main())
