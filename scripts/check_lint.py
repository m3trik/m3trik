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
that is not the pinned one (its rules are not the pull request's), a version
asked for as anything but one pin, a command only a shell could read, a lint
named in a form this cannot run (quoted, after another command, an action), a
linter that broke. A release stops on 2 as it does on 1: a check that could not
run has held nothing. A repo whose workflows name no lint has nothing to hold,
and passes.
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
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import sync_workspace as sync  # noqa: E402  (which folders are repos is read once, there)

#: A workflow line that runs the linter: a step's own ``run:`` value, or one line
#: of its block, the linter called by name or as the interpreter's module. A
#: step's ``name:`` and a comment start with something else.
COMMAND = re.compile(r"^\s*(?:-\s+)?(?:run:\s*)?(?:python3?\s+-m\s+)?(ruff\s+check\b[^#\r\n]*)")
#: The lint named any other way: quoted, after another command, as an action.
NAMED = re.compile(r"\bruff[\s\"']+check\b|\bruff-action\b")
#: The version a workflow installs.
PIN = re.compile(r"\bruff==(\d+(?:\.\d+)+)")
#: A version a workflow asks of the linter, however it is written; the one form that pins.
ASKED = re.compile(r"\bruff((?:[<>]=?|[=~!]=)[^\s\"',;]*)")
EXACT = re.compile(r"==\d+(?:\.\d+)+")
#: Where a line's own text starts, and where its comment does.
_LEAD, _COMMENT = re.compile(r"^\s*(?:-\s+)?"), re.compile(r"(?:^|\s)#.*")
#: What only a shell could read: such a command is reported, never guessed at.
SHELL = re.compile(r"[|&;<>$`(){}*?]")
#: The most lines of one command's report this prints.
SHOWN = 60


def _workflows(repo: Path) -> List[Path]:
    folder = repo / ".github" / "workflows"
    return sorted(path for pattern in ("*.yml", "*.yaml") for path in folder.glob(pattern))


def _lines(repo: Path) -> List[Tuple[str, str]]:
    """``(workflow file, line)`` for every line of *repo*'s workflows, in file order."""
    return [
        (path.name, line)
        for path in _workflows(repo)
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines()
    ]


def _said(line: str) -> str:
    """What *line* itself says: no indent, no list dash, no comment."""
    return _LEAD.sub("", _COMMENT.sub("", line)).strip()


def commands(repo: Path) -> List[Tuple[str, str]]:
    """``(workflow file, command)`` for each distinct ``ruff check`` *repo*'s
    workflows run, in file order."""
    found: List[Tuple[str, str]] = []
    for workflow, line in _lines(repo):
        match = COMMAND.match(line)
        if not match:
            continue
        command = " ".join(match.group(1).split())
        if all(command != seen for _, seen in found):
            found.append((workflow, command))
    return found


def unread(repo: Path) -> List[Tuple[str, str]]:
    """``(workflow file, line)`` for each line that names the lint and is no command
    :func:`commands` reads: quoted, after another command, an action. A step's
    ``name:`` and a comment name nothing."""
    found = []
    for workflow, line in _lines(repo):
        said = _said(line)
        if NAMED.search(said) and not said.startswith("name:") and not COMMAND.match(line):
            found.append((workflow, said))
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
    loose = sorted({spec for _, line in _lines(repo) for spec in ASKED.findall(_said(line)) if not EXACT.fullmatch(spec)})
    if loose:
        return f"its workflows ask for ruff{loose[0]}: which linter that is, no one can say here, so they pin one (ruff==X.Y.Z)"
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
        found, named = commands(repo), unread(repo)
        for workflow, line in named:
            print(
                f"[lint] NO ANSWER for {name}: `{line}` ({workflow}) names the lint in a form this cannot run: "
                "give `ruff check` a line of its own"
            )
            unanswered = True
        if not found:
            if not named:
                print(f"[lint] {name}: no `ruff check` in its workflows, nothing to hold.")
            continue
        why = _unanswered(repo, ruff, here)
        if why:
            print(f"[lint] NO ANSWER for {name}: {why}")
            unanswered = True
            continue
        for workflow, command in found:
            try:
                words = [] if SHELL.search(command) else shlex.split(command)[1:]
            except ValueError:  # an open quote, a line carried on to the next
                words = []
            if not words:
                print(f"[lint] NO ANSWER for {name}: cannot run `{command}` ({workflow}) as written: a shell reads it")
                unanswered = True
                continue
            try:
                done = subprocess.run(
                    [*ruff, *words], cwd=str(repo), stdin=subprocess.DEVNULL,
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


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("repos", nargs="*", help="repo folders under the workspace (default: all)")
    parser.add_argument("--workspace", default=str(WORKSPACE))
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="backslashreplace")  # a report may hold what the console cannot print

    names = list(args.repos) or sync.repos(Path(args.workspace))
    if not names:  # nothing checked is not clean
        print(f"[lint] no git repo under {args.workspace}")
        return 2
    return check(names, Path(args.workspace), linter())


if __name__ == "__main__":
    sys.exit(main())
