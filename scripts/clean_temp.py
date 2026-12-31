#!/usr/bin/env python
"""List, and with ``--delete`` remove, what our runs and tools left in our temp folders.

    python m3trik/scripts/clean_temp.py                                  # what is there, a line a kind
    python m3trik/scripts/clean_temp.py <entry>... --delete              # these
    python m3trik/scripts/clean_temp.py --older-than <days> --delete     # what nobody wrote to since

Our temp folders are ``ptk.TempArtifacts.roots()``: ``ptk`` in the system's temp
folder and, for what is big, the one ``PYTHONTK_LARGE_TEMP_ROOT`` names on a drive
with room. An entry is ``<root>/<kind>/<run>``. Old ones go by themselves (each
kind's own sweep); this is for clearing up now. A run's programs: ``stop_runs.py``.

It is safe to allow without a prompt, because what it can delete is bounded here
and not by its arguments:

- a folder outside those roots, or one that holds more than one entry, is refused
  (exit 2) and nothing is deleted, and so is a root not called ``ptk``;
- an entry in use stays whole: one with a file open or a program working in it, and
  one a running program was started on (both are found out when it is deleted);
- by age, a kind whose owner never ages it is left alone; it goes only by name;
- a link goes as the link alone.

Exit 1: an entry stayed.
"""
import argparse
import os
import sys
import time
from itertools import groupby
from pathlib import Path
from typing import List, Optional, Sequence

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(1, str(Path(__file__).resolve().parents[2] / "pythontk"))

import pythontk as ptk  # noqa: E402
from stop_runs import names_folder, our_roots, programs  # noqa: E402


def one_entry(path: str) -> str:
    """*path* made absolute, or ``ValueError`` when it is not one entry of a root."""
    folder = Path(os.path.abspath(path))
    parent = folder.parent.resolve()
    for root in our_roots():
        if parent.parent == root.resolve():
            return str(parent / folder.name)
    raise ValueError(f"{path}: not one entry of our temp folders (<root>/<kind>/<run>)")


def commands() -> List[Sequence[str]]:
    """The command lines of every running program but this one and those it runs under."""
    import psutil

    here = psutil.Process()
    spare = {here.pid} | {parent.pid for parent in here.parents()}
    return [p.info["cmdline"] or [] for p in programs() if p.pid not in spare]


def told(entries: Sequence, now: float) -> str:
    """How much *entries* hold and when one of them was last written."""
    size, written = sum(e.size for e in entries), max((e.written for e in entries), default=now)
    return f"{size / 2**20:.1f} MB, written {(now - written) / 86400:.1f} days ago"


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("entry", nargs="*", help="an entry of our temp folders")
    parser.add_argument("--older-than", type=float, metavar="DAYS", help="what nobody wrote to for this long")
    parser.add_argument("--delete", action="store_true", help="delete what is listed and not in use")
    args = parser.parse_args(argv)
    if args.delete and not args.entry and args.older_than is None:
        parser.error("name what to delete, or its age with --older-than")
    try:
        named = sorted({os.path.normcase(path): path for path in map(one_entry, args.entry)}.values())
    except ValueError as error:
        print(error, file=sys.stderr)
        return 2

    ours = our_roots()
    if len(ours) < len(ptk.TempArtifacts.roots()):
        print(f"{ptk.TempArtifacts.roots()}: one is not called ptk, so it is not ours to clear", file=sys.stderr)
        return 2
    now = time.time()
    found = ptk.TempArtifacts.entries(named or None)
    if named:
        for path in set(named) - {entry.path for entry in found}:
            print(f"{path}: not there")
    if args.older_than is not None:
        oldest = now - args.older_than * 86400
        found = [entry for entry in found if entry.written <= oldest and (named or entry.max_age_days is not None)]
    kinds = {folder: list(group) for folder, group in groupby(found, lambda entry: os.path.dirname(entry.path))}

    if not args.delete:
        for folder, group in kinds.items():
            if named:
                print("\n".join(f"{entry.path}  {told([entry], now)}" for entry in group))
            else:
                print(f"{folder}  {len(group)} entries, {told(group, now)}")
        if not named:
            print(f"in all  {len(found)} entries, {told(found, now)}")
        return 0

    running = [command for command in commands() if any(names_folder(command, root) for root in ours)]
    gone, stayed = [], 0
    for folder, group in kinds.items():
        deleted = []
        for entry in group:
            if any(names_folder(command, Path(entry.path)) for command in running):
                left = ["a running program names it"]
            else:
                left = ptk.TempArtifacts.remove_unused(entry.path)
            if left:
                print(f"{entry.path}: in use, left ({left[0]})")
                stayed += 1
            else:
                deleted.append(entry)
        if deleted:
            print(f"{folder}  {len(deleted)} deleted, {told(deleted, now)}")
        gone += deleted
    print(f"freed {sum(entry.size for entry in gone) / 2**20:.1f} MB" + (f"; {stayed} stayed" if stayed else ""))
    return 1 if stayed else 0


if __name__ == "__main__":
    sys.exit(main())
