#!/usr/bin/python
# coding=utf-8
"""Files kept as verbatim copies of one source, and the command line that holds them to it.

A copy is committed where it ships to a place its source is not (a wheel, a plugin folder).
``sync_shared_bat.py`` and ``sync_rpc_core.py`` each declare theirs as :class:`MirroredFile` rows
and hand them to :func:`main`.
"""

import argparse
import sys
from pathlib import Path
from typing import List, NamedTuple, Optional, Sequence, Tuple


def _norm(data: bytes) -> bytes:
    """Normalize line endings so EOL churn is not reported as content drift."""
    return data.replace(b"\r\n", b"\n").replace(b"\r", b"\n")


class MirroredFile(NamedTuple):
    """One source and the copies that must match it."""

    source: Path
    mirrors: Tuple[Path, ...]

    def out_of_sync(self) -> List[Path]:
        """The mirrors whose content differs from the source (a missing one does)."""
        held = _norm(self.source.read_bytes())
        return [m for m in self.mirrors if not m.is_file() or _norm(m.read_bytes()) != held]

    def sync(self) -> List[Path]:
        """Write the source verbatim over each mirror :meth:`out_of_sync` names, so one
        that differs only in line endings is left alone. Returns those written.

        Raises:
            FileNotFoundError: A mirror's folder is not there: its package is not checked
                out, or its tree has moved. A folder is never made up.
        """
        written = []
        for mirror in self.out_of_sync():
            if not mirror.parent.is_dir():
                raise FileNotFoundError(f"mirror dir missing (repo not checked out?): {mirror.parent}")
            mirror.write_bytes(self.source.read_bytes())
            written.append(mirror)
        return written


def main(
    script: str,
    description: str,
    files: Sequence[MirroredFile],
    argv: Optional[Sequence[str]] = None,
) -> int:
    """The command line of a script that owns *files*.

    Parameters:
        script: The script's name without its suffix, which leads each line said.
        description: What it mirrors, for its help.
        files: What it owns.
        argv: The arguments; the process's own by default.

    Returns:
        0 when every mirror matches, 1 when ``--check`` found drift, 2 when a source or a
        mirror's folder is missing.
    """
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument(
        "--check", action="store_true", help="verify the mirrors match their source; exit 1 on drift (CI gate)"
    )
    args = parser.parse_args(argv)

    for file in files:
        if not file.source.is_file():
            print(f"[{script}] source not found: {file.source}", file=sys.stderr)
            return 2
    count = sum(len(file.mirrors) for file in files)
    if args.check:
        drift = [mirror for file in files for mirror in file.out_of_sync()]
        if drift:
            print(f"[{script}] OUT OF SYNC (run `python {script}.py`):", file=sys.stderr)
            for mirror in drift:
                print(f"  - {mirror}", file=sys.stderr)
            return 1
        print(f"[{script}] {count} mirror(s) in sync")
        return 0

    try:
        written = [mirror for file in files for mirror in file.sync()]
    except FileNotFoundError as error:
        print(f"[{script}] {error}", file=sys.stderr)
        return 2
    for mirror in written:
        print(f"[{script}] wrote {mirror}")
    if not written:
        print(f"[{script}] {count} mirror(s) already in sync")
    return 0
