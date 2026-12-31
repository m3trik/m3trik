#!/usr/bin/python
# coding=utf-8
"""Every skeleton shape and rig family a send from Maya meets, there and back.

The fixtures (``fixtures.py``: chains, branches, rotate orders, groups above
and between joints scaled before and after the bind, rigid parts, blend
shapes, dual quaternion, namespaces, twins; HumanIK, the Tube Rig's three
modes, the Telescope, Articulated, Wheel and Shadow Rigs, and a hand-built rig
of the stock constraints, an IK arm, a driven key, a wire, a utility chain and
an expression) are each built in a mayapy this run starts and

* sent by the real ``BlenderBridge().save_as``, baked and (a rig) with its
  rig, and the ``.blend`` held to Maya: each node's world place through its
  keys, each mesh's points, the skins, the bones' drawn length, the parents,
  what never arrived and what Maya never had, each rig record the
  receiver built, demoted or refused, the bones that face another way than
  their chain, and, with the rig, what each control moves when a person moves
  it (``blender_driver.py``);
* converted back by the real ``BlenderSceneImport`` into an empty scene, and
  held to Maya again (``maya_driver.py``); a rig's scene Blender pulled itself
  goes back the same way (``.pull``);
* sent there again from the scene that return made, and held to Maya's source
  as the first landing was (``.again``);
* returned again from that second landing, held to Maya's source as the first
  return was and counted against it (``.twice``);
* edited in Blender as a person would, and converted: what the edit changed in
  what arrives, each node held to where Blender had it.

Each conversion stands alone: a file in, a file out, nothing of the scene it
was taken from beside it. The outcome is a table, ``transfer_today.json``: per
fixture and mode, how far it stands from Maya, what the receiver made of it
and what did not come back; per edit, what it changed. It is the statement of
where every transfer stands, its known defects included (each in the
backlog), so a transfer that changes, better or worse, fails this suite until
the table is written again on purpose (``RIG_TRANSFER_WRITE=1``), and the diff
is the review. Three things hold whatever the table says: a scene that went
there and back draws there again what it drew, a scene that went there and
back twice is the scene that went once, and an edit made in Blender arrives in
Maya as it was made. What two readings may differ by and be one is
``nearness.py``'s, and a run with a step that failed writes no table.

Every app is one this run starts and waits on, never one a person opened
(``RIG_TRANSFER_WORKERS`` lanes at once, each a mayapy and a Blender in
turn). A test skips, saying why, where an app is missing. It lives at the
workspace's level because no toolkit may reach the other's.
"""

import ast
import json
import os
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
WORKSPACE = HERE.parents[2]
#: The package roots an app's driver imports from.
ROOTS = [str(WORKSPACE / name) for name in ("pythontk", "uitk", "blendertk", "mayatk")]
for _root in reversed(ROOTS):
    if _root not in sys.path:
        sys.path.insert(0, _root)

for _here in (HERE.parent, HERE):
    if str(_here) not in sys.path:
        sys.path.insert(0, str(_here))

import pythontk as ptk  # noqa: E402

import nearness  # noqa: E402
import section_watch  # noqa: E402

#: The table of record.
TABLE = HERE / "transfer_today.json"
#: Set, the run writes the table instead of holding to it.
WRITE_ENV = "RIG_TRANSFER_WRITE"
#: Set (``chain,keys``), the run carries those fixtures alone and holds (or
#: writes) their rows alone.
ONLY_ENV = "RIG_TRANSFER_FIXTURES"
#: How many lanes run at once (default: :data:`WORKERS`).
WORKERS_ENV = "RIG_TRANSFER_WORKERS"
WORKERS = 4
#: Seconds one app's step may take.
TIMEOUT = 3600
#: How a send carries a fixture: baked, and (a rig) with its rig.
MODES = ("bake", "rig")
#: What an edit made in Blender changes in what arrives in Maya: ``(the facet
#: of ``maya_driver.changed`` that tells it, the node it names)``.
EDITS = {
    "chain.keys": ("moved", "j1"),
    "chain.place": ("moved", "j4"),
    "chain.mesh": ("reshaped", "skin"),
    "chain.material": ("reshaded", "skin"),
    "chain.hide": ("hid", "skin"),
    "aimed_light.light": ("relit", "spot_LGT"),
    "telescope.delete": ("gone", "seg3"),
    "telescope.keys": ("moved", "seg2"),
    "telescope.parent": ("hung", "seg2"),
    "keys.attribute": ("own", "prop.dial"),
    "keys.prop": ("moved", "prop"),
}
#: How far (cm) a node may arrive from where Blender had it.
REACH_CM = 0.01
#: How far past the first landing the second may draw from Maya's source: its
#: worst node and its worst mesh point (cm), and its worst axis.
AGAIN = {"pos_cm": REACH_CM, "mesh_cm": REACH_CM, "turn": 1e-3, "size": 1e-3}
#: What of a row says a thing is gone, new or otherwise than it was: each empty, or named below.
TOLD = ("lost", "gained", "hung", "set", "missing", "extra", "ambiguous", "astray", "skins_bad", "parents_bad", "long_bones", "mesh_bad")
#: What a rig baked leaves by the person's own choice (:data:`MODES`): what moved it stays behind, and
#: what it moved comes keyed.
BAKED = {"lost", "missing", "gained keyed", "keys absent", "keys off"}
#: What else a row of the table may tell of, and why: ``{(what of the row, the fixtures): why}``.
KNOWN = {
    ("gained controller", ("constraints", "frozen", "switch", "weights")): "a curve that leads others comes home tagged as the control it is",
    ("gained dagPose", ("root_free",)): "a skin with no bind pose is given the one it stands bound in",
    ("gained locator", ("tube_spline.bake", "tube_docked.bake")): "a group baking left empty comes home drawn as a locator",
    ("set segmentScaleCompensate", ("tube_spline.bake", "tube_docked.bake")): "a stretched chain's bones take all of their parent's size, its solver gone or not",
    ("lost link", ("shadow",)): "its rig's members hold the ground plane's history and Maya's own note of its material: the plane lands as a mesh",
    ("lost attribute", ("shadow",)): "the tools' own notes on one file (`data_internal`: what it was saved from, who writes its shadows) stay with that file",
    ("lost keyed", ("weights",)): "two pair blends nobody named come home numbered in the other order",
    ("gained keyed", ("weights",)): "the same two",
    ("keys absent", ("weights",)): "a constraint's own keyed weights are its influence there, on no node; the way home holds them",
}
#: A fixture's lane cost, heaviest first: lanes take them in turn.
HEAVY = ("tube_docked", "tube_spline", "tube_anchor", "tube_fk", "hik", "articulated", "constraints", "shadow", "branch")


def fixtures():
    """``(names in order, the rigs)``, read from ``fixtures.py`` without Maya."""
    tree = ast.parse((HERE / "fixtures.py").read_text(encoding="utf-8"))
    names, rigs = [], set()
    for node in tree.body:
        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
            if node.targets[0].id == "FIXTURES":
                names = [k.value for k in node.value.keys]
            elif node.targets[0].id == "RIGS":
                rigs = set(ast.literal_eval(node.value))
    return names, rigs


def lanes(names, count):
    """*names* dealt into *count* lanes, the heaviest first."""
    order = [n for n in HEAVY if n in names] + [n for n in names if n not in HEAVY]
    dealt = [[] for _ in range(max(1, count))]
    for i, name in enumerate(order):
        dealt[i % len(dealt)].append(name)
    return [lane for lane in dealt if lane]


def find_blender():
    """blendertk's Blender, or ``None``."""
    try:
        from blendertk import BlenderSceneFiles
    except ImportError:
        return None
    return BlenderSceneFiles.find_blender()


def find_mayapy():
    """mayatk's mayapy, or ``None``."""
    try:
        from mayatk import MayaSceneFiles
    except ImportError:
        return None
    return MayaSceneFiles.find_mayapy()


def child_env(work, lane):
    """The environment of an app this run starts: its temp, its config and its
    cache under *work*, *lane*'s own, nothing of a person's read or written."""
    temp = Path(work) / "temp" / lane
    temp.mkdir(parents=True, exist_ok=True)
    env = dict(ptk.AppLauncher.process_environ())
    env.update(
        PYTHONIOENCODING="utf-8",
        MAYA_SKIP_USERSETUP_PY="1",
        MAYA_DEBUG_NO_SAVE_ON_CRASH="1",
        MAYA_DISABLE_CER="1",
        TEMP=str(temp),
        TMP=str(temp),
    )
    env[ptk.UserConfig.CONFIG_ROOT_ENV_VAR] = str(Path(work) / "config")
    env[ptk.TempArtifacts.ROOT_ENV_VAR] = env[ptk.TestSandbox.ROOT_ENV_VAR] = str(temp)
    return env


def differences(today, recorded, near=nearness.NEAR):
    """Each row of *today* that is not *recorded*'s (:func:`nearness.same`), as a line."""
    lines = []
    for key in sorted(set(today) | set(recorded)):
        if key not in recorded:
            lines.append(f"{key}: new, {json.dumps(today[key], sort_keys=True)[:300]}")
        elif key not in today:
            lines.append(f"{key}: gone")
        else:
            for field in sorted(set(today[key]) | set(recorded[key])):
                told = [field, *(measure for measure, at in nearness.MEASURED.items() if at == field)]
                now, was = ({f: row[f] for f in told if f in row} for row in (today[key], recorded[key]))
                if not nearness.same(now, was, near):
                    lines.append(f"{key}.{field}: {json.dumps(was.get(field))[:200]} -> {json.dumps(now.get(field))[:200]}")
    return lines


def told_of(row):
    """What *row* says is not as it was (:data:`TOLD`), each as ``field kind``: a count by its
    kind, a setting by its name, anything else by the field alone; and its keys that are not."""
    out = {f"keys {how}" for how in ("off", "absent", "refit") if row.get("keys", {}).get(how)}
    for field in TOLD:
        held = row.get(field)
        if field in ("lost", "gained"):
            out.update(f"{field} {kind}" for kind in held or ())
        elif field == "set":
            out.update(f"set {attr}" for line in held or () for attr in line.partition(": ")[2].split(", "))
        elif held:
            out.add(field)
    return out


def unnamed(rows):
    """Each thing *rows* (``{key: row}``) tell of that neither baking nor :data:`KNOWN` names, as a line."""
    lines = []
    for key, row in sorted(rows.items()):
        name = key.split(".", 1)[0]
        for what in sorted(told_of(row)):
            if ".bake" in key and name in fixtures()[1] and (what in BAKED or what.split(" ")[0] in BAKED):
                continue
            at_row = key.split(" ", 1)[0]  # less which way it went
            if not any(what == told and any(at_row == at or at_row.startswith(f"{at}.") for at in where) for told, where in KNOWN):
                lines.append(f"{key}: {what}")
    return lines


def faults(parts):
    """Each row of *parts* (``{part: {key: row}}``) that tells of no transfer, as a line: a step
    that failed, a send that was refused, a number nothing measured. No table holds one."""
    lines = []
    for part, rows in sorted(parts.items()):
        for key, row in sorted(rows.items()):
            if "error" in row or row.get("ok") is False:
                lines.append(f"{part} {key}: {str(row.get('error', row))[-600:]}")
            elif nearness.unmeasured(row):
                lines.append(f"{part} {key}: not measured, {json.dumps({k: v for k, v in row.items() if nearness.unmeasured(v) or k == 'mesh_bad'})[:300]}")
    return lines


class TestChildEnv(unittest.TestCase):
    def test_an_app_this_run_starts_raises_a_fault_where_it_is_met(self):
        with tempfile.TemporaryDirectory() as work:
            env = dict(child_env(work, "one"), PYTHONPATH=os.path.dirname(os.path.dirname(ptk.__file__)))
            said = subprocess.run([sys.executable, "-c", "import pythontk as ptk; print(ptk.Containment().strict)"], capture_output=True, text=True, env=env)
        self.assertEqual(said.stdout.strip(), "True", said.stderr)


class TestRigTransfer(unittest.TestCase):
    maxDiff = None

    @classmethod
    def setUpClass(cls):
        cls.apps = {"blender": find_blender(), "mayapy": find_mayapy()}
        absent = sorted(app for app, path in cls.apps.items() if not path)
        if absent:
            raise unittest.SkipTest(f"no {' or '.join(absent)} to carry a rig there and back")
        cls.work = Path(ptk.TempArtifacts("rig_transfer", large=True).dir_path())
        cls.out = cls.work / "out"
        cls.out.mkdir()
        #: Each step's ``(sections, problems)`` of the documents it wrote or read.
        cls.documents = {}
        names = cls.chosen()
        count = int(os.environ.get(WORKERS_ENV) or WORKERS)
        with ThreadPoolExecutor(max_workers=count) as pool:
            done = list(pool.map(cls.lane, enumerate(lanes(names, count))))
        cls.sends, cls.there, cls.back = {}, {}, {}
        for sends, there, back, again in done:
            cls.sends.update(sends)
            cls.there.update(there)
            cls.there.update(again)
            cls.back.update(back)
        cls.edits = {}
        cases = [case for case in sorted(EDITS) if case.split(".", 1)[0] in names]
        if cases:
            cls.step("blender", "edit", {"cases": cases}, "edits")
            cls.edits = cls.step("mayapy", "edit", {"cases": cases}, "edits")
        #: What went wrong on the way: such a run is no table of record.
        cls.faults = faults(cls.today())
        if os.environ.get(WRITE_ENV) and not cls.faults:
            table = cls.recorded()
            for part, rows in cls.today().items():
                table[part] = dict(cls.others(table.get(part) or {}), **rows)
            TABLE.write_text(json.dumps(table, indent=1, sort_keys=True) + "\n", encoding="utf-8")

    @classmethod
    def chosen(cls):
        """The fixtures this run carries: :data:`ONLY_ENV`'s, else all."""
        names, _rigs = fixtures()
        only = [n.strip() for n in (os.environ.get(ONLY_ENV) or "").split(",") if n.strip()]
        unknown = sorted(set(only) - set(names))
        if unknown:
            raise ValueError(f"{ONLY_ENV} names no fixture {unknown}")
        return [n for n in names if n in only] if only else names

    @classmethod
    def others(cls, rows):
        """*rows* of the fixtures this run does not carry."""
        names = set(cls.chosen())
        return {key: row for key, row in rows.items() if key.split(".", 1)[0] not in names}

    @staticmethod
    def recorded():
        return json.loads(TABLE.read_text(encoding="utf-8")) if TABLE.exists() else {}

    @classmethod
    def lane(cls, numbered):
        index, names = numbered
        job = {"fixtures": names, "modes": list(MODES)}
        sends = cls.step("mayapy", "send", job, f"lane{index}")
        there = cls.step("blender", "measure", job, f"lane{index}")
        back = cls.step("mayapy", "back", dict(job, modes=[*MODES, "pull"]), f"lane{index}")
        resent = cls.step("mayapy", "again", job, f"lane{index}")
        again = cls.step("blender", "measure", dict(job, again=True), f"lane{index}_again")
        back.update(cls.step("mayapy", "twice", job, f"lane{index}"))
        for key, row in resent.items():  # what Maya said of the scene the return left, opened again
            returned = back.get(key[: -len(".again")])
            if returned is not None:
                returned["reopened"] = row.get("said", {})
        return sends, there, back, dict(again, **{f"{k}.sent": v for k, v in resent.items() if not v.get("ok")})

    @classmethod
    def step(cls, app, step, job, lane):
        """Run *step* of *app*'s driver; the results it wrote.

        Raises:
            RuntimeError: It did not reach its end (the message carries its log's tail).
        """
        name = f"{lane}_{step}_{app}"
        job = dict(job, step=step, out=str(cls.out), results=str(cls.work / f"{name}.json"))
        job["roots"] = [r for r in ROOTS if not (app == "blender" and r.endswith("mayatk"))]
        path = cls.work / f"{name}.job.json"
        path.write_text(json.dumps(job), encoding="utf-8")
        if app == "blender":
            driver = HERE / "blender_driver.py"
            command = [cls.apps[app], "--background", "--factory-startup", "--python", str(driver), "--", str(path)]
        else:
            command = [cls.apps[app], str(HERE / "maya_driver.py"), str(path)]
        proc = subprocess.run(
            command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=child_env(cls.work, lane), timeout=TIMEOUT
        )
        text = proc.stdout.decode("utf-8", errors="replace")
        (cls.work / f"{name}.log").write_text(text, encoding="utf-8")
        if "===STEP OK===" not in text:
            raise RuntimeError(f"{name} (exit {proc.returncode}) did not finish:\n{text[-3000:]}")
        cls.documents[name] = section_watch.said(text)
        return json.loads(Path(job["results"]).read_text(encoding="utf-8"))

    @classmethod
    def today(cls):
        """The run as the table holds it."""
        sends = {
            f"{name}.{mode}": {k: v for k, v in sent.items() if k != "seconds"}
            for name, row in cls.sends.items()
            for mode, sent in (row.get("sends") or {}).items()
        }
        sends.update({name: row for name, row in cls.sends.items() if "error" in row})
        return {"sends": sends, "there": cls.there, "back": cls.back, "edits": cls.edits}

    def held(self, part):
        if os.environ.get(WRITE_ENV):
            return  # written in setUpClass
        today = self.today()
        rows = self.recorded().get(part) or {}
        lines = differences(today[part], {k: v for k, v in rows.items() if k not in self.others(rows)})
        self.assertEqual(
            lines, [], f"the {part} differ from {TABLE.name}; where that is the change's aim, write it again ({WRITE_ENV}=1)"
        )

    def test_every_step_carried_every_fixture(self):
        """A crash, a refused send, a lap no one took and a number that is none are no row of
        the table, and a run that has one writes none. Added: 2026-12-23"""
        self.assertEqual(self.faults, [])
        _names, rigs = fixtures()
        sent = {f"{name}.{mode}" for name in self.chosen() for mode in MODES if mode != "rig" or name in rigs}
        pulled = {f"{name}.pull" for name in self.chosen()}
        self.assertEqual(set(self.today()["sends"]), sent)
        self.assertEqual(set(self.there), sent | pulled | {f"{key}.again" for key in sent})
        self.assertEqual(set(self.back), sent | pulled | {f"{key}.twice" for key in sent})
        self.assertEqual(set(self.edits), {case for case in EDITS if case.split(".", 1)[0] in self.chosen()})

    def test_whatever_is_not_as_it_was_has_its_reason(self):
        """The table takes any number of lost nodes; what of a rig, or of a scene with none, is
        gone, new or set otherwise is named here with its reason, or is a fault, and no reason
        outlives its difference. Added: 2026-12-23"""
        rows = {f"{key} ({way})": row for way, held in (("there", self.there), ("back", self.back)) for key, row in held.items()}
        self.assertEqual(unnamed(rows), [])
        told = {(what, key.split(".", 1)[0]) for key, row in rows.items() for what in told_of(row)}
        named = {(what, at.split(".", 1)[0]) for what, where in KNOWN for at in where}
        self.assertEqual([known for known in sorted(named - told) if known[1] in self.chosen()], [], "told no more")

    def test_a_control_moves_in_blender_what_it_moves_in_maya(self):
        """Each rig names controls a person handles, and each thing one moves in Maya it moves
        there; by how much is the table's. Added: 2026-12-23"""
        _names, rigs = fixtures()
        for key, row in sorted(self.there.items()):
            if key.split(".")[0] in rigs and ".bake" not in key:
                with self.subTest(key):
                    self.assertIn("drives", row, "no control of it moves anything in Maya")
                    self.assertEqual(row["drives"]["idle"], [])

    def test_each_send_holds_to_the_table(self):
        self.held("sends")

    def test_each_landing_in_blender_holds_to_the_table(self):
        self.held("there")

    def test_each_return_to_maya_holds_to_the_table(self):
        self.held("back")

    def test_each_edit_holds_to_the_table(self):
        self.held("edits")

    def test_the_tube_rig_tool_reads_a_tube_that_arrived(self):
        """Its chain, its name and its end controls: what Constrain Ends acts on."""
        for key, row in sorted(self.there.items()):
            if key.startswith("tube_") and ".bake" not in key:
                with self.subTest(case=key):
                    self.assertEqual(row["tool"], [])

    def test_each_document_holds_what_its_sections_declare(self):
        """What both sides wrote into each payload is the shape
        ``TransferSections`` states. Added: 2026-12-15"""
        for name, (_sections, problems) in sorted(self.documents.items()):
            with self.subTest(name):
                self.assertEqual(problems, [])
        carried = set().union(*(sections for sections, _ in self.documents.values()))
        sections = set() if os.environ.get(ONLY_ENV) else {"materials", "scene", "shots"}  # a fixture alone may hold none
        self.assertLessEqual(sections, carried, "no document that carries these was checked")

    def test_a_scene_there_and_back_draws_there_again_what_it_drew(self):
        """There, back into an empty scene, and there again: the second landing
        draws what the first did, against the same source. What a return left
        out or rebuilt (a rig it baked, a control only Maya holds, a key it
        refit, where a control that draws nothing stands) is the table's."""
        for key, row in sorted(self.there.items()):
            if not key.endswith(".again"):
                continue
            first = self.there.get(key[: -len(".again")]) or {}
            with self.subTest(key):
                self.assertNotIn("error", row)
                for field, reach in AGAIN.items():
                    self.assertLessEqual(row[field], first[field] + reach, (field, first.get(field), row.get(field)))

    def test_a_scene_there_and_back_twice_is_the_scene_that_went_once(self):
        """There, back, there again and back again: the second return holds what the
        first held (no node, key or driven plug more or fewer), stands where it stood
        and is set as it was set. What the first return left out is the table's; a
        second lap adds nothing to it."""
        laps = {key: row for key, row in self.back.items() if key.endswith(".twice")}
        self.assertEqual(
            sorted(key[: -len(".twice")] for key in laps),
            sorted(key for key in self.back if key.endswith(tuple(f".{mode}" for mode in MODES))),
            "each return was sent there again and returned again",
        )
        for key, row in sorted(laps.items()):
            first = self.back.get(key[: -len(".twice")]) or {}
            with self.subTest(key):
                self.assertNotIn("error", row)
                self.assertEqual(row["since"], {"lost": {}, "gained": {}}, "what the second return holds that the first did not, and the reverse")
                for field in ("lost", "gained", "hung", "set", "missing", "extra", "keys", "mesh_bad"):
                    self.assertEqual(row[field], first[field], field)
                for field, reach in AGAIN.items():
                    self.assertLessEqual(row[field], first[field] + reach, (field, first.get(field), row.get(field)))

    def test_maya_opens_what_comes_home_without_a_word(self):
        """No warning and no error of Maya's as it takes a conversion in, nor as it opens the
        scene that made: a wire it refuses or an attribute it does not know is lost from the
        scene, and only Maya says so. Added: 2026-12-22"""
        for key, row in sorted(self.back.items()):
            with self.subTest(key):
                self.assertEqual(row["said"], {})
                if key.endswith(tuple(f".{mode}" for mode in MODES)):  # the scene it made was opened again, and sent
                    self.assertEqual(row["reopened"], {})

    def test_an_edit_made_in_blender_arrives_as_made(self):
        """What a person changed there shows in what arrives, where they
        changed it; each node stands where Blender had it, and keys arrive as
        they were keyed there."""
        for case, (facet, node) in sorted(EDITS.items()):
            if case not in self.edits:
                continue  # its fixture is not carried this run
            row = self.edits[case]
            with self.subTest(case):
                self.assertNotIn("error", row)
                self.assertIn(node, row[facet], row)
                self.assertLessEqual(row["pos_cm"], REACH_CM, row["pos_at"])
                self.assertLessEqual(max(row["turn"], row["size"]), AGAIN["turn"], (row["turn_at"], row["size_at"]))
                if "keys" in row:
                    self.assertEqual((row["keys"]["off"], row["keys"]["absent"]), (0, 0), row["keys"])


if __name__ == "__main__":
    unittest.main()
