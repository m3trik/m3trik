#!/usr/bin/env python
"""List, and with ``--stop`` end, the headless processes a test run left behind.

    python m3trik/scripts/stop_runs.py <run folder>... [--stop]
    python m3trik/scripts/stop_runs.py --pid <id>... [--stop]

A run is named by the temp folder its processes were started on: an agent
session's scratchpad (``<temp>/claude/s/<id>``) or one run of the tooling
(``ptk/<kind>/<run>``, in the temp folder or in the large one), or a folder inside
either. A process belongs to
it when its command line names a path in that folder. ``--pid`` names processes
instead, for one that no folder leads to: the ids your own run logged.

It is safe to allow without a prompt, because what it can end is bounded here
and not by its arguments:

- a folder outside those two places, or one that holds more than one run, is
  refused (exit 2) and nothing is ended;
- only ``mayapy``, ``python`` and a Blender or Unity started without a window
  are ever ended: a windowed one is a person's, whatever its command line says;
- by id, ``python`` is refused too (it may be anyone's server), and one refused
  id ends nothing;
- the script itself and the processes it runs under are left alone.

Without ``--stop`` it only lists. Exit 1: a process could not be ended.
"""
import argparse
import os
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Iterable, List, Optional, Sequence, Tuple

sys.path.insert(1, str(Path(__file__).resolve().parents[2] / "pythontk"))

HEADLESS = {"python", "pythonw"}
#: An application's process with no window: always, or with one of these arguments.
WINDOWLESS = {"mayapy": None, "mayabatch": None, "blender": {"-b", "--background"}, "unity": {"-batchmode"}}


def our_roots() -> List[Path]:
    """The folders the tooling's own temp files are in (``ptk.TempArtifacts.roots()``).

    Each is called ``ptk``. A variable can name any folder, and what these commands
    may touch must not hang on one set wrong, so another name is left out.
    """
    import pythontk as ptk

    return [root for root in map(Path, ptk.TempArtifacts.roots()) if root.name.lower() == "ptk"]


def run_folder(path: str, temp: Optional[str] = None) -> Path:
    """*path* resolved, or ``ValueError`` when it is not inside one run's folder."""
    base = Path(temp or tempfile.gettempdir())
    folder = Path(path).resolve()
    #: Where runs are, and how many folders down one run is.
    places = {base / "claude" / "s": 1, base / "ptk": 2, **dict.fromkeys(our_roots(), 2)}
    for place, depth in places.items():
        place = place.resolve()
        if place in folder.parents and len(folder.parts) >= len(place.parts) + depth:
            return folder
    raise ValueError(f"{path}: not one run's folder (<temp>/claude/s/<id>, or <kind>/<run> in one of our temp folders)")


def is_windowless_app(name: str, command: Sequence[str]) -> bool:
    """Whether the process is an application's, started without a window."""
    stem = os.path.splitext(name.lower())[0]
    if stem not in WINDOWLESS:
        return False
    flags = WINDOWLESS[stem]
    return flags is None or any(part.lower() in flags for part in command[1:])


def is_headless(name: str, command: Sequence[str]) -> bool:
    """Whether the process has no window a person could be working in."""
    stem = os.path.splitext(name.lower())[0]
    return is_windowless_app(name, command) or stem in HEADLESS or stem.startswith("python3")


def names_folder(command: Sequence[str], folder: Path) -> bool:
    """Whether an argument of *command* names *folder* or a path inside it."""

    def plain(text: str) -> str:
        return text.replace("\\", "/").lower()

    wanted = plain(str(folder))
    for part in map(plain, command):
        at = part.find(wanted)
        while at >= 0:
            end = at + len(wanted)
            if end == len(part) or part[end] in "/\"';, ":
                return True
            at = part.find(wanted, at + 1)
    return False


def programs() -> List:
    """Every running program (psutil's), its ``info`` holding its name and command line.
    They are read side by side: one after another, Windows takes ten times as long."""
    import psutil

    def read(process):
        try:
            process.info = process.as_dict(["name", "cmdline"])
        except psutil.NoSuchProcess:
            return None
        return process

    with ThreadPoolExecutor(8) as readers:
        return [process for process in readers.map(read, list(psutil.process_iter())) if process]


def is_ended(process) -> bool:
    """Whether a killed *process* (psutil's) is over: on Linux it keeps its id until its parent collects it."""
    import psutil

    try:
        return process.status() == psutil.STATUS_ZOMBIE
    except psutil.NoSuchProcess:
        return True


def leftovers(folders: Iterable[Path], processes: Iterable, spare: Iterable[int]) -> List:
    """The *processes* (psutil's, or their like) that belong to *folders*."""
    folders, spare, found = list(folders), set(spare), []
    for process in processes:
        name, command = process.info["name"] or "", process.info["cmdline"] or []
        if process.pid in spare or not is_headless(name, command):
            continue
        if any(names_folder(command, folder) for folder in folders):
            found.append(process)
    return found


def by_id(ids: Iterable[int], processes: Iterable, spare: Iterable[int]) -> Tuple[List, List]:
    """The *processes* with these *ids*: the applications without a window, and the rest, which are refused."""
    ids, spare, found, refused = set(ids), set(spare), [], []
    for process in processes:
        if process.pid in ids:
            name, command = process.info["name"] or "", process.info["cmdline"] or []
            ours = process.pid not in spare and is_windowless_app(name, command)
            (found if ours else refused).append(process)
    return found, refused


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("folder", nargs="*", help="a run's temp folder")
    parser.add_argument("--pid", nargs="+", type=int, default=[], help="processes of your own run, by id")
    parser.add_argument("--stop", action="store_true", help="end what is listed")
    args = parser.parse_args(argv)
    if bool(args.folder) == bool(args.pid):
        parser.error("name a run's folder, or the ids of its processes with --pid")
    try:
        folders = [run_folder(path) for path in args.folder]
    except ValueError as error:
        print(error, file=sys.stderr)
        return 2

    import psutil

    here = psutil.Process()
    spare = [here.pid] + [parent.pid for parent in here.parents()]
    every = programs()
    found, refused = by_id(args.pid, every, spare) if args.pid else (leftovers(folders, every, spare), [])
    for process in refused:
        print(f"{process.pid} {process.info['name']}: not an application started without a window, so it may be a "
              "person's. Nothing was ended.", file=sys.stderr)
    if refused:
        return 2
    for process in found:
        print(f"{process.pid} {process.info['name']} {' '.join(process.info['cmdline'] or [])[-160:]}")
    if not found:
        print("nothing of these runs is left")
    if not (args.stop and found):
        return 0
    for process in found:
        try:
            process.kill()  # psutil checks the start time: a reused PID is not ended
        except psutil.NoSuchProcess:
            pass
        except psutil.AccessDenied:
            print(f"{process.pid}: access denied", file=sys.stderr)
    _gone, alive = psutil.wait_procs(found, timeout=15)
    alive = [process for process in alive if not is_ended(process)]
    print(f"ended {len(found) - len(alive)} of {len(found)}")
    return 1 if alive else 0


if __name__ == "__main__":
    sys.exit(main())
