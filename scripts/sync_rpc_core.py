#!/usr/bin/python
# coding=utf-8
"""Stage pythontk's in-application RPC core into each installed plugin payload.

``pythontk/net_utils/rpc/plugin_core.py`` is the single source of truth for the
server that runs *inside* a host application: the op registry, the main-thread
marshaler, and the HTTP routes :class:`pythontk.RpcClient` speaks to. Everything
host-specific is data on ``RpcPlugin`` (label / host module / env prefix / port),
so one implementation serves every host.

Why a copy exists at all
------------------------
The mayatk / blendertk plugins are *installed* into the host's own plugin folder
(``PluginInstaller`` symlinks, or copies where Developer Mode is off), and Toolbag
/ Painter have no ``pythontk`` on ``sys.path``. Their payloads must therefore be
self-contained, so the core ships inside each one as ``_rpc_core.py``.

extapps' Substance Scripts vendors mayatk's ``substance_rpc`` payload
(``test_vendor_sync.py``), so its copy is staged here too.

The mirrors are committed rather than generated at install time, for the same
reason ``sync_shared_bat.py``'s are: the payload has to be complete on disk before
anything copies it, and a symlink install serves the repo tree verbatim. Drift is
caught by ``--check`` (CI gate) and by ``pythontk/tests/test_sync_rpc_core.py``.

**Never hand-edit a staged ``_rpc_core.py``** — edit the source and re-run this.

Usage:
    python sync_rpc_core.py            # write mirrors (idempotent)
    python sync_rpc_core.py --check    # verify mirrors match the SSoT; exit 1 on drift
"""
import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from mirrored_files import MirroredFile, main  # noqa: E402

# This file: _scripts/m3trik/scripts/sync_rpc_core.py -> repo root is parents[2].
REPO_ROOT = Path(__file__).resolve().parents[2]
SOURCE = REPO_ROOT / "pythontk" / "pythontk" / "net_utils" / "rpc" / "plugin_core.py"

#: The file name the core takes inside a payload. Leading underscore because it is
#: a staged artifact, not part of the plugin's own surface.
STAGED_NAME = "_rpc_core.py"

#: ``(package, bridge subpath, plugin package name)`` for every payload whose
#: ``plugin_src`` runs in a host app's own Python (installed into its plugin
#: folder, or loaded in place by an app a bridge launches), which has no
#: pythontk: each must carry its own copy.
_PAYLOADS = (
    ("mayatk", ("mat_utils", "marmoset_bridge"), "marmoset_rpc"),
    ("mayatk", ("mat_utils", "substance_bridge"), "substance_rpc"),
    ("blendertk", ("mat_utils", "marmoset_bridge"), "marmoset_rpc"),
    ("blendertk", ("mat_utils", "substance_bridge"), "substance_rpc"),
    ("extapps", ("substance_scripts",), "substance_rpc"),
)


def mirrors(repo_root: Path = REPO_ROOT):
    """Absolute destination paths for the staged core, in a checked-out monorepo.

    A payload whose package isn't checked out is skipped rather than fabricated —
    the ecosystem repos are cloned independently, and a standalone pythontk
    checkout has no siblings to stage into.
    """
    out = []
    for package, subpath, plugin in _PAYLOADS:
        root = repo_root / package / package
        if not root.is_dir():
            continue
        out.append(
            root.joinpath(*subpath) / plugin / "plugin_src" / plugin / STAGED_NAME
        )
    return out


def core() -> MirroredFile:
    """The core and its staged copies."""
    return MirroredFile(SOURCE, tuple(mirrors()))


if __name__ == "__main__":
    sys.exit(
        main("sync_rpc_core", "Stage pythontk's RPC plugin core into each installed plugin payload.", (core(),))
    )
