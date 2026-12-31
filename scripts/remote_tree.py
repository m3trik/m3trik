#!/usr/bin/python
# coding=utf-8
"""This workspace on another machine: its repos sent there, a runner's command run in them.

``affected_tests.py --on <machine>`` uses it: a laptop at work picks the tests, an idle machine runs them.
The machine is one this user has named (``ptk.RemoteWorkspace.hosts``), whose ``programs`` hold a Python with
the tests' packages (:attr:`RemoteTree.PYTHON`). Only what changed since the last send travels, and all of it
stays in the machine's own job folder. Each content sent stands in a folder of its own there
(``ptk.RemoteWorkspace.send_version``), so a run ends on the code it was started on, whatever is sent meanwhile.
"""

import sys
from pathlib import Path
from typing import Mapping, Optional, Sequence

SCRIPTS = Path(__file__).resolve().parent
WORKSPACE = SCRIPTS.parents[1]


class RemoteTree:
    """The repos of *workspace* on the machine *name*, as its commands see them.

    Parameters:
        name: A machine of ``ptk.RemoteWorkspace.hosts``.
        repos: The repos sent, by folder name.
        remote: A connection already made, in place of the named one.
    """

    #: The folder there whose folders each hold them as one send found them, side by side as here.
    FOLDER = "trees"
    #: The program (the machine's ``programs``) a test runs under: a Python with the tests' packages.
    PYTHON = "tests_python"
    #: Never sent: history (a test that reads git's skips there), caches, build copies, scratch, and the docs' films, which
    #: no test reads.
    SKIP = (
        ".git", "__pycache__", "*.pyc", ".pytest_cache", ".ruff_cache", ".venv", "venv", "node_modules", "build", "dist",
        "temp_tests", "Library", "*/docs/*.mp4", "*/docs/*.gif",
    )  # fmt: skip

    def __init__(self, name: str, repos: Sequence[str], workspace: Path = WORKSPACE, remote=None):
        import pythontk as ptk

        self.name, self.repos, self.workspace = name, tuple(repos), Path(workspace)
        self.remote = ptk.RemoteWorkspace.named(name) if remote is None else remote
        #: Where they stand there, once :meth:`send` brought them.
        self.folder = ""
        if self.PYTHON not in self.remote.programs:
            raise ValueError(f"{name} names no {self.PYTHON!r} program in its settings: a Python with the tests' packages.")

    def __enter__(self) -> "RemoteTree":
        self.remote.__enter__()
        return self

    def __exit__(self, *exc) -> None:
        self.remote.__exit__(*exc)

    def send(self) -> int:
        """Bring the repos there as they are now, for the runs that follow; returns how many files traveled."""
        copy = self.remote.send_version({repo: self.workspace / repo for repo in self.repos}, self.FOLDER, exclude=self.SKIP)
        self.folder = copy.path
        return len(copy.sent)

    def takes(self, argv: Sequence[str]) -> bool:
        """Whether that machine has the program *argv* runs: a Python, or one its settings name."""
        return argv[0] == sys.executable or argv[0] in self.remote.programs

    def there(self, text: str) -> str:
        """An argument as that machine reads it: this Python is its own, a path in the workspace is where the repos were
        sent."""
        if text == sys.executable:
            return "{%s}" % self.PYTHON
        here = str(self.workspace)
        if text.lower().startswith(here.lower()):
            return self.folder + text[len(here):].replace("\\", "/")
        return text

    def run(
        self,
        argv: Sequence[str],
        env: Optional[Mapping[str, str]] = None,
        log: Optional[Path] = None,
        screen: bool = False,
    ) -> int:
        """Run *argv* in the workspace there, its output into *log* (this console when ``None``), and return its exit
        code. Stopped here, it ends there. *screen*: it opens windows, which on Windows takes the session of whoever is
        signed in there."""
        joined = (";" if self.remote.windows else ":").join("%s/%s" % (self.folder, repo) for repo in self.repos)
        values = {"PYTHONPATH": joined, **{key: self.there(str(value)) for key, value in (env or {}).items()}}
        command = [self.there(str(each)) for each in argv]
        if argv[0] in self.remote.programs:
            command[0] = "{%s}" % argv[0]
        how = dict(cwd=self.folder, env=values, screen=screen and self.remote.windows, uses=[self.folder])
        if log is None:
            return self.remote.run(command, **how)
        with open(log, "w", encoding="utf-8", errors="replace", newline="") as handle:
            return self.remote.run(command, on_output=handle.write, **how)
