#!/usr/bin/python
# coding=utf-8
"""Rigs made in Blender, carried to Maya with their rig, and back.

Each fixture of ``made_blender.py`` (an IK with a pole, an IK that ends at a
bone's tail, chains Blender's solver bends its own way, a Spline IK, constraints, drivers) is built in Blender, converted
into Maya by the real ``BlenderSceneImport``, and the scene Maya saved of it is
pulled back by the real ``MayaSceneImport``: each conversion alone, told nothing
of the other. The scene that returned then goes there and back again, the same
way. Two things are held to the table of record, ``made_today.json``
(the matrix's rules: ``RIG_TRANSFER_WRITE=1`` writes it again on purpose):

* **there**: how far each node stands in Maya from where Blender had it, what
  did not arrive, what arrived keyed that nothing keyed (a rig baked), and the
  rig nodes Maya holds, by type. A chain no pole holds is bent by each app's own
  solver (RIG_GRAPH_SCHEMA 15.26): it is held by where it ends, and how far its
  bones stand apart is said beside it (``solver_bend_cm``), by rule;
* **back**: every difference between the scene that returned and the scene that
  left: its objects and bones, where each stands, its constraints, drivers and
  keys, and the properties it carries. A clean row is an empty list. Two things
  Maya has no place for are held by what it does have: a driver by its channel,
  what it reads and the values it plays (never its variables' names or its
  expression's spelling), a bone that ends its chain by its head and direction.

And one thing holds whatever the table says: the second lap makes in Maya what
the first made, and returns the scene the first returned (``twice``).
"""
import json
import math
import os
import subprocess
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import test_rig_transfer as matrix  # noqa: E402 - as a module: its cases stay its own

ptk, section_watch, nearness = matrix.ptk, matrix.section_watch, matrix.nearness

TABLE = HERE / "made_today.json"
FIXTURES = ("ik_pole", "ik_tip", "ik_long", "spline", "held", "driven")
#: How far a number of the returned scene may stand from the one that left (meters, or a unit axis).
NEAR = nearness.AXIS
#: A bone whose second lap Blender alone tells otherwise: its Spline IK ends a bone at one step or
#: the next of a stretched curve, and a rest pose 3e-8 m apart, single precision's own step, is
#: enough to move one of the last two 0.02 cm in one frame (measured, by such a nudge of the
#: curve). Maya holds both laps (``there``).
STEPPED = {"spline": ("spine_rig:spine3.", "spine_rig:spine4.")}


def reach(at):
    """A bone's ``at`` (head, tail) to each frame, as its head and the way it points."""
    out = {}
    for frame, (hx, hy, hz, tx, ty, tz) in at.items():
        along = (tx - hx, ty - hy, tz - hz)
        size = math.hypot(*along) or 1.0
        out[frame] = [hx, hy, hz, *(v / size for v in along)]
    return out


def returned(back, made):
    """Each way the scene *back* is not the scene *made*, as a line. A bone that ends its
    chain is held by its head and the way it points: Maya's joint has no length, so such a
    bone is as long as its parent by the landing's rule (RIG_GRAPH_SCHEMA 15.25, by rule)."""
    lines = []
    for name in sorted(set(back) | set(made)):
        if name not in made:
            lines.append(f"{name}: new ({back[name].get('kind')})")
        elif name not in back:
            lines.append(f"{name}: gone")
        else:
            for field in sorted(set(back[name]) | set(made[name])):
                now, was = back[name].get(field), made[name].get(field)
                if field == "at" and back[name].get("leaf") and made[name].get("leaf"):
                    now, was = reach(now), reach(was)
                if not nearness.same(now, was, NEAR):
                    lines.append(f"{name}.{field}: {json.dumps(was, sort_keys=True)[:260]} -> {json.dumps(now, sort_keys=True)[:260]}")
    return lines


def free_chains(made):
    """``{bone a solver lays: the bone its chain starts at}`` for each IK of the scene
    *made* that no pole holds, and ``{that first bone: the bone the chain ends at}``."""
    laid, ends = {}, {}
    for name, row in made.items():
        for held in row.get("constraints", ()):
            if held["type"] != "IK" or held.get("pole_target") or row.get("kind") != "BONE":
                continue
            owner, chain = name.partition(":")[0], [name]
            while len(chain) < held["chain_count"] and made[chain[-1]]["parent"]:
                chain.append(f"{owner}:{made[chain[-1]]['parent']}")
            laid.update({bone: chain[-1] for bone in chain[:-1]})  # its first bone's head stays
            ends[chain[-1]] = name
    return laid, ends


def arrived(there, made):
    """What Maya holds of the scene *made*: ``gap_cm`` (the furthest a node stands from
    where Blender had it), ``turn`` and ``size`` (its axes against Blender's, a bone's by the
    joint it says it is), ``missing`` (what did not arrive), ``baked`` (what arrived
    keyed that nothing keyed) and ``rig`` (the rig nodes, by type); with a chain no pole
    holds, ``solver_bend_cm`` (the furthest a bone its solver lays stands from Blender's)."""
    by_leaf = {}
    for path, row in there.items():
        by_leaf.setdefault(path.rsplit("|", 1)[-1], []).append(row)
    laid, ends = free_chains(made)
    gaps, bend, missing, baked = {"gap_cm": {}, "turn": {}, "size": {}}, 0.0, [], []
    worst = ptk.RigVerify.worst

    def apart(here, stood):
        x, y, z = stood
        return 100.0 * math.dist(here, (x / 100.0, -z / 100.0, y / 100.0))

    for name, row in sorted(made.items()):
        owner, _, bone = name.partition(":")
        found = by_leaf.get(bone or owner)
        if not found or len(found) != 1:
            missing.append(name)
            continue
        for frame, at in row["at"].items():
            here = at[:3] if bone else [at[3], at[7], at[11]]  # a bone's head; an object's place
            if name in laid:
                bend = worst((bend, apart(here, found[0]["at"][frame])))
            else:
                gaps["gap_cm"][name] = worst((gaps["gap_cm"].get(name, 0.0), apart(here, found[0]["at"][frame])))
            if name not in laid and name not in ends:  # a bone its solver turns is held by where the chain ends
                axes = [[100.0 * v for v in axis] for axis in row["axes"][frame]]  # a size of 1 is 100 there: its meters are centimeters
                for field, measure in (("turn", nearness.turned), ("size", nearness.sized)):
                    gaps[field][name] = worst((gaps[field].get(name, 0.0), measure(found[0]["axes"][frame], axes)))
        reach = there.get("(reach)", {}).get(bone) if name in ends else None
        for frame, at in (made[ends[name]]["at"].items() if reach else ()):
            gaps["gap_cm"][name] = worst((gaps["gap_cm"][name], apart(at[3:6], reach[frame])))  # the chain's end: its last bone's tail
        if name in ends and not reach:
            missing.append(f"{name}: no IK handle starts here")
        paths = made[owner]["keys"]
        keyed = any(f'pose.bones["{bone}"]' in path for path in paths) if bone else bool(paths)
        if found[0]["keys"] and not keyed:
            baked.append(f"{name}: {', '.join(sorted(found[0]['keys']))}")
    out = {**nearness.told(gaps), "missing": missing, "baked": baked, "rig": there.get("(rig)", {})}
    return dict(out, solver_bend_cm=round(bend, 4)) if ends else out


class TestMadeInBlender(unittest.TestCase):
    maxDiff = None

    @classmethod
    def setUpClass(cls):
        cls.apps = {"blender": matrix.find_blender(), "maya": matrix.find_mayapy()}
        absent = sorted(app for app, path in cls.apps.items() if not path)
        if absent:
            raise unittest.SkipTest(f"no {' or '.join(absent)} to carry a rig there and back")
        cls.work = Path(ptk.TempArtifacts("made_in_blender", large=True).dir_path())
        cls.out = cls.work / "out"
        cls.out.mkdir()
        cls.documents = {}
        chosen = [n.strip() for n in (os.environ.get(matrix.ONLY_ENV) or "").split(",") if n.strip() in FIXTURES]
        cls.names = chosen or list(FIXTURES)
        made = cls.step("blender", "make")
        there = cls.step("maya", "there")
        back = cls.step("blender", "land")
        there_again = cls.step("maya", "there", lap=2)
        back_again = cls.step("blender", "land", lap=2)
        cls.today, cls.twice = {}, {}
        for name in cls.names:
            laps = (made[name], there[name], back[name], there_again[name], back_again[name])
            failed = next((rows["error"] for rows in laps if "error" in rows), None)
            cls.today[name] = {"error": failed} if failed else {"there": arrived(there[name], made[name]), "back": returned(back[name], made[name])}
            if not failed:
                cls.twice[name] = {
                    "there": arrived(there_again[name], made[name]),
                    "back": returned(back_again[name], made[name]),
                    "since": returned(back_again[name], back[name]),
                }
        #: What went wrong on the way: such a run is no table of record.
        cls.faults = matrix.faults({"today": cls.today})
        if os.environ.get(matrix.WRITE_ENV) and not cls.faults:
            recorded = json.loads(TABLE.read_text(encoding="utf-8")) if TABLE.exists() else {}
            recorded.update(cls.today)
            TABLE.write_text(json.dumps(recorded, indent=1, sort_keys=True) + "\n", encoding="utf-8")

    @classmethod
    def step(cls, app, step, lap=1):
        name = f"{app}.{step}" + (f"{lap}" if lap > 1 else "")
        roots = [r for r in matrix.ROOTS if not (app == "blender" and r.endswith("mayatk"))]
        job = {"step": step, "lap": lap, "roots": roots, "out": str(cls.out), "fixtures": cls.names, "results": str(cls.work / f"{name}.json")}
        path = cls.work / f"{name}.job.json"
        path.write_text(json.dumps(job), encoding="utf-8")
        command = (
            [cls.apps[app], "--background", "--factory-startup", "--python", str(HERE / "made_blender.py"), "--", str(path)]
            if app == "blender"
            else [cls.apps[app], str(HERE / "made_maya.py"), str(path)]
        )
        proc = subprocess.run(
            command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=matrix.child_env(cls.work, name), timeout=matrix.TIMEOUT
        )
        text = proc.stdout.decode("utf-8", errors="replace")
        (cls.work / f"{name}.log").write_text(text, encoding="utf-8")
        if "===STEP OK===" not in text:
            raise RuntimeError(f"{name} (exit {proc.returncode}) did not finish:\n{text[-3000:]}")
        cls.documents[name] = section_watch.said(text)
        return json.loads(Path(job["results"]).read_text(encoding="utf-8"))

    def test_every_rig_went_and_returned(self):
        """Added: 2026-12-23"""
        self.assertEqual(self.faults, [])
        self.assertEqual(sorted(self.twice), sorted(self.names))

    def test_each_rig_holds_to_the_table(self):
        """Added: 2026-12-19"""
        recorded = json.loads(TABLE.read_text(encoding="utf-8")) if TABLE.exists() else {}
        for name in self.names:
            with self.subTest(name):
                self.assertNotIn("error", self.today[name], self.today[name].get("error"))
                self.assertEqual(
                    matrix.differences({name: self.today[name]}, {name: recorded.get(name, {})}),
                    [],
                    f"differs from {TABLE.name}; where that is the change's aim, write it again ({matrix.WRITE_ENV}=1)",
                )

    def test_a_rig_there_and_back_twice_is_the_rig_that_went_once(self):
        """The scene that returned, sent there and back again: Maya holds of it what
        it held of the scene Blender made, and what returns is what returned the
        first time, itself the scene that left wherever the table's row is clean."""
        for name in self.names:
            with self.subTest(name):
                self.assertNotIn("error", self.today[name], self.today[name].get("error"))
                lap = self.twice[name]
                held = {way: [line for line in lap[way] if not line.startswith(STEPPED.get(name, ("->",)))] for way in ("since", "back")}
                self.assertEqual(held["since"], [], "what the second return holds otherwise than the first")
                self.assertEqual(held["back"], self.today[name]["back"], "the second return against the scene that left")
                self.assertEqual(matrix.differences({"there": lap["there"]}, {"there": self.today[name]["there"]}), [], "what Maya made of the scene that returned")

    def test_each_document_holds_what_its_sections_declare(self):
        for name, (_sections, problems) in sorted(self.documents.items()):
            with self.subTest(name):
                self.assertEqual(problems, [])


if __name__ == "__main__":
    unittest.main()
