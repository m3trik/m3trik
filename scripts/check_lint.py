#!/usr/bin/python
# coding=utf-8
"""Each repo's own CI lint, run here: the commands its workflows run, never restated.

A package's pull request runs ``ruff check <scope>`` in a workflow job, with the
linter pinned beside it. Branch protection does not require that job in every
repo, so a release could merge with it red, and its publish, which runs the same
job, then failed with the version already on main. ``push.ps1`` runs this for
each package before it commits anything (``Test-Lint``); by hand it is the same
command.

    check_lint.py [--workspace ROOT] [repo ...]     no repo: every repo of the workspace

For each repo it reads ``.github/workflows/*.yml`` for the lines that run
``ruff check`` and for the ``ruff==X.Y.Z`` pin, then runs each command from the
repo's root (where a workflow step runs) with this interpreter's ruff. The
workflow stays the one place a package says what its lint is.

Exit 0: every command passed. 1: a finding. 2: no answer -- no ruff here, a ruff
that is not the pinned one (its rules are not the pull request's), a command
only a shell could read, a linter that broke. A release stops on 2 as it does on
1: a check that could not run has held nothing. A repo whose workflows run no
``ruff check`` has nothing to hold, and passes.
"""
import argparse
import importlib.util
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path
from typing import List, Optional, Sequence, Tuple

SCRIPTS = Path(__file__).resolve().parent
WORKSPACE = SCRIPTS.parents[1]

#: A workflow line that runs the linter: a step's own ``run:`` value, or one line
#: of its block. A step's ``name:`` and a comment start with something else.
COMMAND = re.compile(r"^\s*(?:-\s+)?(?:run:\s*)?(ruff\s+check\b[^#\r\n]*)")
#: The version a workflow installs.
PIN = re.compile(r"\bruff==(\d+(?:\.\d+)+)")
#: What only a shell could read: such a command is reported, never guessed at.
SHELL = re.compile(r"[|&;<>$`(){}*?]")
#: The most lines of one command's report this prints.
SHOWN = 60


def _workflows(repo: Path) -> List[Path]:
    folder = repo / ".github" / "workflows"
    return sorted(path for pattern in ("*.yml", "*.yaml") for path in folder.glob(pattern))


def commands(repo: Path) -> List[Tuple[str, str]]:
    """``(workflow file, command)`` for each distinct ``ruff check`` *repo*'s
    workflows run, in file order."""
    found: List[Tuple[str, str]] = []
    for path in _workflows(repo):
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            match = COMMAND.match(line)
            if not match:
                continue
            command = " ".join(match.group(1).split())
            if all(command != seen for _, seen in found):
                found.append((path.name, command))
    return found


def pins(repo: Path) -> List[str]:
    """The ruff versions *repo*'s workflows install, sorted: one where they agree."""
    found = set()
    for path in _workflows(repo):
        found.update(PIN.findall(path.read_text(encoding="utf-8", errors="replace")))
    return sorted(found)


def linter() -> Optional[List[str]]:
    """This machine's ruff as a command prefix: the interpreter's own, else the
    one on PATH, else ``None``."""
    if importlib.util.find_spec("ruff"):
        return [sys.executable, "-m", "ruff"]
    found = shutil.which("ruff")
    return [found] if found else None


def version(ruff: Sequence[str]) -> Optional[str]:
    """The version *ruff* reports, or ``None`` when it cannot say."""
    try:
        done = subprocess.run([*ruff, "--version"], capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return None
    match = re.search(r"(\d+(?:\.\d+)+)", done.stdout)
    return match.group(1) if done.returncode == 0 and match else None


def _unanswered(repo: Path, ruff: Optional[Sequence[str]], here: Optional[str]) -> str:
    """Why *repo*'s lint cannot be answered on this machine as its pull request
    answers it; empty when it can."""
    pinned = pins(repo)
    install = f"python -m pip install ruff=={pinned[0]}" if len(pinned) == 1 else "install the ruff its workflows pin"
    if len(pinned) > 1:
        return f"its workflows pin ruff {' and '.join(pinned)}: one linter answers, so they name one version"
    if not ruff:
        return f"no ruff here: {install}"
    if pinned and here != pinned[0]:
        return f"its workflows pin ruff {pinned[0]} and this machine has {here or 'one that names no version'}: {install}"
    return ""


def check(names: Sequence[str], workspace: Path = WORKSPACE, ruff: Optional[Sequence[str]] = None) -> int:
    """Run each of *names*' lint commands with *ruff* (a command prefix; ``None``
    where the machine has none) and print the verdicts. Every repo is checked
    before the answer: 1 for a finding, else 2 where one could not be answered."""
    here = version(ruff) if ruff else None
    passed, failed, unanswered = [], False, False
    for name in names:
        repo = Path(workspace) / name
        if not (repo / ".git").exists():
            print(f"[lint] not a git repo: {repo}")
            unanswered = True
            continue
        found = commands(repo)
        if not found:
            print(f"[lint] {name}: no `ruff check` in its workflows, nothing to hold.")
            continue
        why = _unanswered(repo, ruff, here)
        if why:
            print(f"[lint] NO ANSWER for {name}: {why}")
            unanswered = True
            continue
        for workflow, command in found:
            if SHELL.search(command):
                print(f"[lint] NO ANSWER for {name}: cannot run `{command}` ({workflow}) as written: a shell reads it")
                unanswered = True
                continue
            try:
                done = subprocess.run(
                    [*ruff, *shlex.split(command)[1:]], cwd=str(repo), stdin=subprocess.DEVNULL,
                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=600,
                )
                code, report = done.returncode, done.stdout.decode("utf-8", "replace")
            except (OSError, subprocess.SubprocessError) as error:
                code, report = None, str(error)
            if code == 0:
                passed.append(f"{name} ({command})")
                continue
            lines = report.rstrip().splitlines()
            for line in lines[-SHOWN:]:
                print("  " + line)
            if code == 1:
                print(f"[lint] FAIL: {name}: {command} ({workflow}). Fix what it names; this changed no file.")
                failed = True
            else:
                print(f"[lint] NO ANSWER for {name}: `{command}` ({workflow}) did not finish (exit {code})")
                unanswered = True
    if passed:
        print(f"[lint] OK: {', '.join(passed)}.")
    return 1 if failed else 2 if unanswered else 0


def repos(workspace: Path) -> List[str]:
    """The repos of *workspace*: its folders holding ``.git``. A hidden folder is
    tooling state, never a unit."""
    return sorted(path.parent.name for path in Path(workspace).glob("*/.git") if not path.parent.name.startswith("."))


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("repos", nargs="*", help="repo folders under the workspace (default: all)")
    parser.add_argument("--workspace", default=str(WORKSPACE))
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="backslashreplace")  # a report may hold what the console cannot print

    names = list(args.repos) or repos(Path(args.workspace))
    if not names:  # nothing checked is not clean
        print(f"[lint] no git repo under {args.workspace}")
        return 2
    return check(names, Path(args.workspace), linter())


if __name__ == "__main__":
    sys.exit(main())
