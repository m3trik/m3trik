#!/usr/bin/python
# coding=utf-8
"""Mirror the shared package-manager.bat into the DCC packages that ship it.

The interpreter-agnostic menu (``m3trik/package-manager.bat``) is the single
source of truth. The mayatk / blendertk thin wrappers detect their DCC, resolve
the interpreter, and hand off to it. After a bare ``pip install`` there is no
``m3trik/`` on disk to fall back to, so a copy must physically ship inside each
wheel, next to the wrapper. This script mirrors the SSoT into those
``env_utils/`` dirs; each package's wheel ``package-data`` (``*.bat``) then picks
the mirror up so the wrapper's sibling-path handoff resolves post-install.

The mirrors are committed (not generated at build time) so the wheel ships them
regardless of the build path — unlike the runtime-regenerated ``*_ui.py`` files,
nothing recreates a mirror on load. Drift is caught by ``--check`` (CI gate) and
by ``m3trik/tests/test_sync_shared_bat.py``.

Usage:
    python sync_shared_bat.py            # write mirrors (idempotent)
    python sync_shared_bat.py --check    # verify mirrors match the SSoT; exit 1 on drift
"""

import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from mirrored_files import MirroredFile, main  # noqa: E402

# This file: _scripts/m3trik/scripts/sync_shared_bat.py -> repo root is parents[2].
REPO_ROOT = Path(__file__).resolve().parents[2]
SOURCE = REPO_ROOT / "m3trik" / "package-manager.bat"

# Each DCC package whose wrapper hands off to the shared menu ships a verbatim
# mirror next to its wrapper, so the copy resolves after a bare pip install.
MIRRORS = (
    REPO_ROOT / "mayatk" / "mayatk" / "env_utils" / "package-manager.bat",
    REPO_ROOT / "blendertk" / "blendertk" / "env_utils" / "package-manager.bat",
)

# The shadow doctor rides along: the menu calls it as a sibling (%~dp0pm_doctor.py),
# so it must ship in each wheel next to the menu, mirrored from the same SSoT dir.
DOCTOR_SOURCE = REPO_ROOT / "m3trik" / "pm_doctor.py"
DOCTOR_MIRRORS = tuple(m.parent / DOCTOR_SOURCE.name for m in MIRRORS)

#: Every file the sync owns.
FILES = (MirroredFile(SOURCE, MIRRORS), MirroredFile(DOCTOR_SOURCE, DOCTOR_MIRRORS))


if __name__ == "__main__":
    sys.exit(
        main("sync_shared_bat", "Mirror the shared package-manager.bat into the DCC packages that ship it.", FILES)
    )
