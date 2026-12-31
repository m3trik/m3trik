#!/usr/bin/python
# coding=utf-8
"""Which static gates does a change reach? Select them -- and run them.

CI runs every gate on each push to main, long after the edit that broke one.
This picks the fast ones a change can break and runs them in the turn that made
it: the plugin's Stop hook calls it beside ``affected_tests.py`` (the tests a
change reaches), and it is the same command by hand.

    affected_gates.py <files>          the plan: one row per gate the files reach
    affected_gates.py <files> --run    run them side by side; exit 1 when one fails

A gate is one row of :data:`GATES`: a script the gates table in ``AGENTS.md``
already names, the changed paths that reach it, and what its run is narrowed to
(the ecosystem packages the change touched, the repos it touched, or nothing).
A change to the gate itself (its script, a script it imports, or a file it
declares its own: a baseline) reaches it too, and runs it whole: it can change
the verdict anywhere.
So this adds no check, only an earlier run of one. A row belongs here when its
script answers in a few seconds; the slow ones stay with CI and the release (the
twins' written-once scan, public hygiene, the API surface).

Above its verdict it names the docs that describe what the change touched
(``affected_docs.py``): no gate, and never a failure, but the one moment a page that
restates the changed code is read against it. The verdict counts them.

A pattern is ``fnmatch`` against the workspace-relative path; one that names no
folder is matched against the file's name alone, wherever the file is.
"""
import argparse
import ast
import fnmatch
import functools
import json
import os
import posixpath
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Sequence, Tuple

SCRIPTS = Path(__file__).resolve().parent
WORKSPACE = SCRIPTS.parents[1]
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import affected_docs  # noqa: E402  (the docs that describe a change: named beside its gates)
import sync_workspace as sync  # noqa: E402  (the ecosystem set is declared once, there)

#: The last lines of a failing gate's output the report carries.
TAIL = 25
#: Seconds one gate may take before it is stopped and reported as failed.
TIMEOUT = 45


@dataclass(frozen=True)
class Gate:
    """One static check and the changes that reach it."""

    name: str
    #: The gate's file, beside this one.
    script: str
    #: ``fnmatch`` patterns over workspace-relative paths (see the module docstring).
    patterns: Tuple[str, ...]
    #: Arguments every run gets; ``{workspace}`` is the workspace root.
    args: Tuple[str, ...] = ()
    #: What the run is narrowed to, appended to *args*: ``"package"`` (the touched
    #: ecosystem packages), ``"repo"`` (the touched repos, as ``sync_workspace.repos``
    #: names them) or nothing. A narrowed gate whose change touched none is not run.
    scope: str = ""
    #: Patterns of the files that are the gate's own beside its script (a baseline):
    #: a change to one, to the script or to a script it imports
    #: (:func:`imported_scripts`) runs the gate whole, never narrowed.
    own: Tuple[str, ...] = ()


#: The sources every runtime's generated copy is built from, and the copies.
_CONTRACTS = ("pythontk/*.py", "unitytk/*", "*.g.cs", "records.js")
#: What the scene records are held to beside them: the doc table, the published format
#: and schema, each host's producers, the product's entry points.
_RECORD_READERS = (
    "mayatk/docs/reference/data_nodes.md", "deliverable_format.md", "scene_records.schema.json",
    "*/env_utils/fbx_utils.py", "tentacle/pyproject.toml",
)

GATES: Tuple[Gate, ...] = (
    Gate("layers", "check_layers.py", ("*",), ("--check",), scope="package", own=("check_layers_baseline.json",)),
    Gate("saved names", "check_saved_names.py", ("*.ui", "*.py"), scope="package", own=("saved_names_baseline.json",)),
    Gate("idioms", "check_idioms.py", ("*.py",), ("--check",), scope="package", own=("check_idioms_baseline.json",)),
    Gate(
        "english", "check_english_only.py", ("*",), scope="repo",
        own=("american_spelling_baseline.json",),
    ),
    Gate("docs", "check_docs.py", ("*.md", "pyproject.toml", "m3trik/workspace.json"), ("--workspace", "{workspace}")),
    Gate("doc blocks", "sync_doc_blocks.py", ("*.md", "*__init__.py", "pyproject.toml"), ("--check",)),
    Gate(
        "workspace",
        "sync_workspace.py",
        (
            "AGENTS.md", "CLAUDE.md", ".agents/*", "*/.agents/*", "*/.claude/rules/*", "m3trik/agents/*",
            "m3trik/workspace.json", "m3trik/docs/design/CODE_STANDARD.md", "m3trik/docs/design/CODEBASE_MANIFEST.md",
            "operations.py", "operations.json", "pyproject.toml", "*/.github/workflows/*",
            "*/agent_instructions/starter/*",
        ),
        ("--check",),
    ),
    Gate(
        "context budget",
        "check_context_budget.py",
        ("AGENTS.md", "CLAUDE.md", "m3trik/workspace.json", "pyproject.toml"),
        ("--no-runtime", "--no-memory"),
    ),
    Gate("csharp", "check_csharp.py", ("*.cs", "*.asmdef"), ("--check",), own=("check_csharp_baseline.json",)),
    Gate("ui spacers", "check_ui_spacers.py", ("*.ui",)),
    Gate("scene records", "sync_scene_records.py", _CONTRACTS + _RECORD_READERS, ("--check",)),
    Gate("operation contract", "sync_operation_contract.py", _CONTRACTS, ("--check",)),
    Gate("unity contracts", "sync_unity_contracts.py", _CONTRACTS, ("--check",)),
    Gate("job queue", "sync_job_queue.py", ("job_queue.py", "QueueLayout.g.cs"), ("--check",)),
    Gate("rpc core", "sync_rpc_core.py", ("pythontk/pythontk/net_utils/rpc/plugin_core.py", "_rpc_core.py"), ("--check",)),
    Gate(
        "shadow shaders",
        "sync_shadow_shaders.py",
        ("shadow_horizon.glsl", "shadow_rig.js", "ShadowPlaneHorizon.hlsl"),
        ("--check",),
    ),
    Gate("shared bat", "sync_shared_bat.py", ("package-manager.bat", "pm_doctor.py"), ("--check",)),
    Gate("unity icons", "sync_unity_icons.py", ("uitk/uitk/icons/*.svg", "*/Kernel/Editor/Icons/*"), ("--check",)),
)


def matches(path: str, pattern: str) -> bool:
    """Whether the workspace-relative *path* is under *pattern*."""
    subject = path if "/" in pattern else posixpath.basename(path)
    return fnmatch.fnmatchcase(subject, pattern)


def relative(raw: str, workspace: Path = WORKSPACE) -> Optional[str]:
    """*raw* as a ``/``-separated path from *workspace*, or ``None`` outside it.
    A relative path is read as the shell would (from the current directory), then
    from the workspace; the file need not exist (a deleted file still reaches its gates)."""
    text = str(raw).replace("\\", "/")
    root = os.path.realpath(str(workspace))
    candidates = [text] if os.path.isabs(text) else [os.path.join(os.getcwd(), text), os.path.join(root, text)]
    for index, candidate in enumerate(candidates):
        full = os.path.realpath(candidate)
        if index == 0 and len(candidates) > 1 and not os.path.exists(full):
            continue  # not under the current directory: read it from the workspace
        try:
            inside = os.path.commonpath([os.path.normcase(full), os.path.normcase(root)]) == os.path.normcase(root)
        except ValueError:  # another drive
            inside = False
        if inside and os.path.normcase(full) != os.path.normcase(root):
            return os.path.relpath(full, root).replace("\\", "/")
    return None


def ecosystem(workspace: Path = WORKSPACE) -> Tuple[str, ...]:
    """The ecosystem packages *workspace* declares; none where it declares nothing."""
    try:
        data = json.loads((workspace / "m3trik" / "workspace.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ()
    return sync.ecosystem_packages(data)


@functools.lru_cache(maxsize=None)
def imported_scripts(script: str, scripts: Path = SCRIPTS) -> Tuple[str, ...]:
    """The scripts beside *script* that it imports, and those they import, read
    from their source: each can change the gate's verdict as its own file can.

    Weighed (CODE_STANDARD section 15): the standard library's ``modulefinder``
    follows every import, the standard library's and a package's own included,
    resolving each on ``sys.path``; only the scripts beside *script* matter here,
    and reading their import statements with ``ast`` names them without running
    or resolving anything."""
    seen, todo = set(), [script]
    while todo:
        name = todo.pop()
        if name in seen:
            continue
        seen.add(name)
        try:
            tree = ast.parse((scripts / name).read_text(encoding="utf-8"))
        except (OSError, SyntaxError, ValueError):
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                heads = [alias.name.split(".")[0] for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and not node.level and node.module:
                heads = [node.module.split(".")[0]]
            else:
                continue
            todo.extend(f"{head}.py" for head in heads if (scripts / f"{head}.py").is_file())
    return tuple(sorted(seen - {script}))


def select(
    files: Sequence[str], workspace: Path = WORKSPACE, gates: Sequence[Gate] = GATES
) -> List[Tuple[Gate, List[str]]]:
    """Each gate *files* reach, with the arguments its run gets, in table order."""
    paths = [path for path in (relative(raw, workspace) for raw in files) if path]
    packages = ecosystem(workspace)
    selected = []
    for gate in gates:
        owned = (gate.script,) + gate.own + imported_scripts(gate.script)
        whole = any(matches(path, pattern) for path in paths for pattern in owned)
        reached = [path for path in paths if any(matches(path, pattern) for pattern in gate.patterns)]
        if not (reached or whole):
            continue
        argv = [arg.replace("{workspace}", str(workspace)) for arg in gate.args]
        if gate.scope and not whole:
            heads = sorted({path.split("/", 1)[0] for path in reached if "/" in path})
            if gate.scope == "package":
                narrowed = [head for head in heads if head in packages]
            else:
                repos = sync.repos(workspace)  # a hidden folder's repo is tooling state
                narrowed = [head for head in heads if head in repos]
            if not narrowed:
                continue
            argv += narrowed
        selected.append((gate, argv))
    return selected


def _display(gate: Gate, argv: Sequence[str], workspace: Path, scripts: Path) -> str:
    script = os.path.relpath(str(scripts / gate.script), str(workspace)).replace("\\", "/")
    return " ".join(["python", script, *argv])


def tree_launcher():
    """This workspace's pythontk ``AppLauncher`` where a hidden run of it ends with
    everything it started (Windows); None elsewhere, or without pythontk."""
    if str(WORKSPACE / "pythontk") not in sys.path:
        sys.path.insert(0, str(WORKSPACE / "pythontk"))
    try:
        from pythontk.core_utils.app_launcher import AppLauncher
    except Exception:
        return None
    return AppLauncher if AppLauncher.can_hide() else None


def _run_one(gate: Gate, argv: Sequence[str], workspace: Path, scripts: Path, timeout: float) -> Tuple[Optional[int], str]:
    """``(exit code, output)`` of one gate; ``(None, "")`` when it outlasts *timeout*.

    A gate stopped at its time takes what it started with it (:func:`tree_launcher`).
    Stopped alone on Windows, it can leave a process it was starting suspended, which
    holds the output open, and so the wait for its end, for good."""
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
    args = [str(scripts / gate.script), *argv]
    launcher = tree_launcher()
    try:
        if launcher is not None:
            done = launcher.run(
                sys.executable, args, cwd=str(workspace), env=env, timeout=timeout,
                on_output=lambda line: None,  # one stream, in the order it was printed
                hidden=True,
            )
            return done.returncode, done.stdout
        done = subprocess.run(
            [sys.executable, *args], cwd=str(workspace), env=env, stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return None, ""
    except OSError as error:
        return 127, str(error)
    return done.returncode, done.stdout.decode("utf-8", "replace")


def run(
    selected: Sequence[Tuple[Gate, List[str]]],
    workspace: Path = WORKSPACE,
    scripts: Path = SCRIPTS,
    timeout: float = TIMEOUT,
    described: Sequence = (),
) -> int:
    """Run *selected* side by side (each only reads); print what failed, the docs that
    describe the change (*described*), then one summary line. 0 when every gate passed."""
    with ThreadPoolExecutor(max_workers=max(1, len(selected))) as pool:
        results = list(pool.map(lambda row: _run_one(row[0], row[1], workspace, scripts, timeout), selected))
    failed = []
    for (gate, argv), (code, output) in zip(selected, results):
        if code == 0:
            continue
        failed.append(gate.name)
        why = f"no answer in {timeout:g}s" if code is None else f"exit {code}"
        print(f"--- {gate.name}: FAILED ({why}): {_display(gate, argv, workspace, scripts)}")
        for line in output.rstrip().splitlines()[-TAIL:]:
            print("    " + line)
    if described:
        print(affected_docs.line(described))
    if failed:
        print(f"=== affected gates: FAILED: {', '.join(failed)} ===")
        return 1
    count = len(described)
    docs = f"; {count} doc{' describes' if count == 1 else 's describe'} what changed, named above" if count else ""
    print(f"=== affected gates: all passed ({', '.join(gate.name for gate, _ in selected)}){docs} ===")
    return 0


def main(
    argv: Optional[Sequence[str]] = None,
    workspace: Path = WORKSPACE,
    gates: Sequence[Gate] = GATES,
    scripts: Path = SCRIPTS,
    docs=affected_docs.describe,
) -> int:
    parser = argparse.ArgumentParser(description="The static gates a change reaches; --run runs them.")
    parser.add_argument("files", nargs="*", help="the changed files (relative or absolute)")
    parser.add_argument("--run", action="store_true", help="run the gates (default: print the plan)")
    parser.add_argument("--timeout", type=float, default=TIMEOUT, help="seconds one gate may take (default: %(default)s)")
    options = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")  # a gate's output may hold what the console cannot print

    try:
        described = docs(options.files, workspace)
    except Exception:  # a pointer, never a gate: what it cannot read it does not name
        described = []
    selected = select(options.files, workspace, gates)
    if not selected:
        if described:
            print(affected_docs.line(described))
        print("No gate reaches these changes.")
        return 0
    if options.run:
        return run(selected, workspace, scripts, options.timeout, described)
    for gate, args in selected:
        print(f"{gate.name}: {_display(gate, args, workspace, scripts)}")
    if described:
        print(affected_docs.line(described))
    return 0


if __name__ == "__main__":
    sys.exit(main())
