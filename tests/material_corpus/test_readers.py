#!/usr/bin/python
# coding=utf-8
"""Every reader of a shading network, held to one corpus.

A material's shading network is read by several pieces of code: each app's
delivery reader, the bridges' own, and the copies the pull scripts carry
(which cannot count on the other toolkit being installed). They have drifted
before. ``ptk.MaterialCorpus`` states, as host-free data, a set of graph
cases and the reading each should give; this suite builds every case in each
app's own nodes (``blender_driver.py``, ``maya_driver.py``, each in a
headless app this run starts and waits on, never one a person opened), runs
every reader over it and judges the reading it stated by the corpus's one
rule (``MaterialCorpus.verdict``): the channels, their files and each map's
path. A bridge's reader is its manifest entry. One row is no reader but each
app's builder (``MatManifest.wire``): the case's expected maps built on a bare
material and read back, which must give those maps again.

A pull script carries its own copy of the node table its app's toolkit reads
by (the toolkit may be absent where the script runs); the drivers compare the
two, and a difference fails the run.

The outcome is a table, ``readers_today.json``: per app, case and reader, what
that reader made of the case. It is the statement of where the readers stand,
so a reader that changes fails this suite until the table is written again on
purpose (``MATERIAL_CORPUS_WRITE=1``), and the diff is the review. It lives at
the workspace's level because no toolkit may reach the other's readers.

A test skips, saying why, where its app is missing.
"""

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
WORKSPACE = HERE.parents[2]
SCRIPTS = WORKSPACE / "m3trik" / "scripts"
for extra in (str(SCRIPTS), str(WORKSPACE / "pythontk")):
    if extra not in sys.path:
        sys.path.insert(0, extra)

import pythontk as ptk  # noqa: E402

#: The table of record.
TABLE = HERE / "readers_today.json"
#: The package roots an app's driver imports from.
ROOTS = [str(WORKSPACE / name) for name in ("pythontk", "uitk", "blendertk", "mayatk")]
#: The pull scripts whose readers are copies, by the app whose graphs they read.
PULL_SCRIPTS = {
    "blender": {
        "FBX": WORKSPACE / "mayatk/mayatk/env_utils/blender_bridge/templates/_import_scene.py",
        "USD": WORKSPACE / "mayatk/mayatk/env_utils/blender_bridge/templates/_import_scene_usd.py",
    },
    "maya": {
        "FBX": WORKSPACE / "blendertk/blendertk/env_utils/maya_bridge/templates/_import_scene.py",
        "USD": WORKSPACE / "blendertk/blendertk/env_utils/maya_bridge/templates/_import_scene_usd.py",
    },
}
#: The texts those scripts share, by the placeholder each is placed at (the
#: scripts' renderer owns the pairing: its ``_shared_texts``).
PULL_SHARED = {
    "blender": {
        "MATERIAL_READERS": WORKSPACE / "mayatk/mayatk/env_utils/blender_bridge/templates/_material_readers.py",
        "SCENE_READERS": WORKSPACE / "mayatk/mayatk/env_utils/blender_bridge/templates/_scene_readers.py",
    },
    "maya": {
        "MATERIAL_READERS": WORKSPACE / "blendertk/blendertk/env_utils/maya_bridge/templates/_material_readers.py",
        "SCENE_READERS": WORKSPACE / "blendertk/blendertk/env_utils/maya_bridge/templates/_scene_readers.py",
    },
}
#: Seconds an app's run may take.
TIMEOUT = 900
#: The row that is no reader but what the app's delivery states of the case
#: (its ``MaterialRecords.entries``): held to what a delivery should state.
DELIVERY = "delivery statement"
#: A statement's texture keys, by the logical channel each states.
STATEMENT_SLOTS = {
    "baseColorTexture": "baseColor",
    "metallicTexture": "metallic",
    "roughnessTexture": "roughness",
    "normalTexture": "normal",
    "occlusionTexture": "ambientOcclusion",
    "emissiveTexture": "emission",
}


def statement_maps(statement: dict) -> list:
    """What a statement holds, as a reading's ``maps``: each texture by its
    channel, its file and how the statement says it is read (``reads``)."""
    reads = statement.get("reads") or {}
    return [
        dict(reads.get(channel) or {}, channel=channel, file=statement[key])
        for key, channel in STATEMENT_SLOTS.items()
        if statement.get(key)
    ]


def find_blender():
    """blendertk's Blender, or ``None``."""
    for root in reversed(ROOTS):
        if root not in sys.path:
            sys.path.insert(0, root)
    try:
        from blendertk import BlenderConnection
    except ImportError:
        return None
    return BlenderConnection.find_blender()


def find_mayapy():
    """The samples' mayapy, or ``None``."""
    import sync_unity_samples as samples

    return samples.find_mayapy()


def run_app(app: str, executable: str, out_root: Path) -> dict:
    """The raw results of *app*'s driver: ``{"cases": {case: {reader: {"maps",
    "files"}}}, "node_tables": {script: [node type]}}``.

    Raises:
        RuntimeError: The run wrote no results (the message carries its log's tail).
    """
    out_root.mkdir(parents=True, exist_ok=True)
    job, out, log = out_root / "job.json", out_root / "results.json", out_root / f"{app}.log"
    job.write_text(
        json.dumps(
            {
                "roots": [r for r in ROOTS if not (app == "blender" and r.endswith("mayatk")) and not (app == "maya" and r.endswith("blendertk"))],
                "images": str(out_root / "images"),
                "out": str(out),
                "scripts": {route: str(path) for route, path in PULL_SCRIPTS[app].items()},
                "shared": {placeholder: str(path) for placeholder, path in PULL_SHARED[app].items()},
            }
        ),
        encoding="utf-8",
    )
    env = dict(ptk.AppLauncher.process_environ())
    env.update(PYTHONIOENCODING="utf-8", MAYA_SKIP_USERSETUP_PY="1", MAYA_DEBUG_NO_SAVE_ON_CRASH="1")
    env[ptk.UserConfig.CONFIG_ROOT_ENV_VAR] = str(out_root / "config")
    if app == "blender":
        command = [executable, "--background", "--factory-startup", "--python-exit-code", "1",
                   "--python", str(HERE / "blender_driver.py"), "--", str(job)]
    else:
        command = [executable, str(HERE / "maya_driver.py"), str(job)]
    with open(log, "w", encoding="utf-8") as fh:
        proc = subprocess.run(command, stdout=fh, stderr=subprocess.STDOUT, env=env, timeout=TIMEOUT)
    if not out.is_file():
        tail = log.read_text(encoding="utf-8", errors="replace")[-4000:]
        raise RuntimeError(f"{app} (exit {proc.returncode}) wrote no results:\n{tail}")
    return json.loads(out.read_text(encoding="utf-8"))


def table_of(raw: dict) -> dict:
    """*raw* (a driver's ``cases``) judged: ``{case: {reader: what it made of
    the case}}``.

    A cell is the corpus's verdict on the maps a reader stated; where it
    stated none of them but carries the file in its flat list, the cell says
    so, since that file still crosses and is placed by its name.
    """
    judged = {}
    for name, readers in raw.items():
        case = ptk.MaterialCorpus.case(name)
        if "build" in readers:
            judged[name] = {"(the case)": "not built: " + readers["build"]}
            continue
        wanted = {os.path.basename(f).casefold() for files in ptk.MaterialCorpus.images(case).values() for f in files}
        # What a delivery should state of the case: its expected reading, reduced to glTF's model.
        should = statement_maps(
            ptk.MaterialFamilies.statement({"name": name, "family": "pbr", "maps": list(case["expect"])})
        )
        delivery = dict(case, expect=should)
        cells = {}
        for reader, found in readers.items():
            if "error" in found:
                cells[reader] = "raises: " + found["error"]
                continue
            verdict = ptk.MaterialCorpus.verdict(delivery if reader == DELIVERY else case, found["maps"])
            cell = verdict["result"]
            for key in ("missing", "wrong", "extra", "path"):
                if verdict[key]:
                    cell += f"; {key}: {', '.join(verdict[key])}"
            if found.get("absent"):
                cell += f"; names a file not on disk: {', '.join(found['absent'])}"
            carried = {os.path.basename(f.replace("\\", "/")).casefold() for f in found["files"]}
            if found["files"] and verdict["result"] != "reads":
                cell += "; files carried" if wanted & carried else "; files not carried"
            cells[reader] = cell
        judged[name] = cells
    return judged


class TestReadersAgainstTheCorpus(unittest.TestCase):
    maxDiff = None

    def _held(self, app: str, find) -> None:
        executable = find()
        if not executable:
            self.skipTest(f"no {app} to run the corpus in")
        store = ptk.TempArtifacts("material_corpus")
        raw = run_app(app, executable, Path(store.dir_path()) / app)
        self.assertEqual(
            {script: kinds for script, kinds in raw["node_tables"].items() if kinds},
            {},
            f"a pull script's copy of {app}'s node table states these node types differently than the toolkit's",
        )
        judged = table_of(raw["cases"])
        recorded = json.loads(TABLE.read_text(encoding="utf-8")) if TABLE.is_file() else {}
        if os.environ.get("MATERIAL_CORPUS_WRITE") == "1":
            recorded[app] = judged
            TABLE.write_text(json.dumps(recorded, indent=1, sort_keys=True) + "\n", encoding="utf-8")
            return
        self.assertIn(app, recorded, f"{TABLE.name} holds no table for {app}: write it with MATERIAL_CORPUS_WRITE=1")
        self.assertEqual(
            judged,
            recorded[app],
            f"a reader of {app}'s networks reads the corpus differently than {TABLE.name} records: "
            "if that is the change you meant, write the table again (MATERIAL_CORPUS_WRITE=1) and review its diff",
        )

    def test_blenders_readers(self):
        self._held("blender", find_blender)

    def test_mayas_readers(self):
        self._held("maya", find_mayapy)


class TestTheTable(unittest.TestCase):
    """What the recorded table must hold, with no app needed."""

    def test_it_covers_every_case_each_app_can_build(self):
        if not TABLE.is_file():
            self.skipTest("no table written yet")
        recorded = json.loads(TABLE.read_text(encoding="utf-8"))
        features = {"blender": ("group", "packed", "tiles", "split"), "maya": ("tiles",)}
        for app, have in features.items():
            if app in recorded:
                self.assertEqual(sorted(recorded[app]), sorted(ptk.MaterialCorpus.names(features=have)), app)


if __name__ == "__main__":
    unittest.main()
