#!/usr/bin/python
# coding=utf-8
"""Real Maya opens what the trip scenes bring home.

``blendertk/tests/test_maya_scene_trip.py`` takes scenes real Maya saved into Blender and home,
twice, and holds each home by the converter's own reading of it: what that reads wrong both ways
passes there. Here Maya itself opens each scene as it was and as each lap brought it home, and
plays it (``maya_driver.py``'s ``homes``): where each node stands and which way it is turned and
sized, where each point is, what each plug says, against what Maya played before it left; and
each node's own channels against the ones the scene left with.

The scenes go as the few their cases are joined in (``pythontk/tests/ma_cases.py``), and each is told
by itself here. It starts one Blender for the trips and one mayapy for every home, headless, never one
a person opened; it skips, saying why, where one is missing.
``RIG_TRANSFER_FIXTURES`` names some cases alone. With ``MAYA_SCENE_HOMES`` naming a folder an
earlier run of the trips left them in, those are opened and no Blender is.
"""

import ast
import json
import math
import os
import re
import subprocess
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import test_rig_transfer as matrix  # noqa: E402 - as a module: its cases stay its own

ptk, nearness = matrix.ptk, matrix.nearness
sys.path.insert(0, str(matrix.WORKSPACE / "pythontk" / "tests"))

from ma_cases import MaCases  # noqa: E402 - the workspace is told by the line above

TRIP = matrix.WORKSPACE / "blendertk" / "tests" / "test_maya_scene_trip.py"
HOMES_ENV = "MAYA_SCENE_HOMES"
#: What Maya says of every home and of no scene it saved itself: the converter writes the version
#: its scenes ask for by its year alone (``2025``), and Maya its own cut of it (``2025ff03``).
OLDER = "warning: This file is from an older version of Maya."
#: What stays behind by rule (the conversion page's known issues): a motion path's markers draw nothing.
BEHIND = ("->positionMarker", "->orientationMarker")
#: A node that shows, in the scene as it was, what was played before it (the truth is a file's that
#: is opened at that frame): Maya leaves a choice that picks an empty input at the last it picked,
#: and the joints of an IK at the bend it last gave them where its *IK Blend* is none.
STALE = {"ma_math_nodes": ("choice",), "ma_channel_warps": ("j0", "j1", "j2")}
#: What the converter gives a node for its next reading: no attribute of a person's.
MARKS = frozenset(ptk.MaNodes.MARKS)
#: What is set otherwise at home, and stands and plays as it did: ``{scene: {node.channel: why}}``.
OTHERWISE = {
    "ma_math_nodes": {"choice.translate": "played before it (STALE)"},
    # known issues of the conversion page: a rotate pivot keyed alone, an instance of a group
    "ma_two_pivots": dict.fromkeys(("r_pkeyr.scalePivot", "r_pstep.scalePivot", "k_pkeyr.scalePivot", "k_pstep.scalePivot"), "keyed beside its rotate pivot"),
    "ma_odd_reads": {"two|child": "a group of its own"},
    "ma_instanced_target": dict.fromkeys(("tree_i1|crown", "tree_i1|trunk", "tree_i2|crown", "tree_i2|trunk"), "a group of its own"),
    # a handle that is nothing but its IK's is made again with it: hidden, at the end of its chain
    "ma_limb_out_pulled": dict.fromkeys(("ik.visibility", "ik.rotate"), "made again with its IK"),
    "ma_ram_one": dict.fromkeys(("ik.visibility", "ik.rotate"), "made again with its IK"),
    # a number that only passes a control's on is no more: the control's drives what it did
    "ma_shares_past": {"led.blendParent1": "passed by"},
    # a weight is called by what its target is now, and Maya leaves it the name that had when it was made
    "ma_names_apart": {
        f"one_{node}.{ahead}{weight}": "called by its target's name of now"
        for node, weights in {"limb_pole": ("kneeW0",), "shared_mix": ("leadW0", "farW1"), "stud_rivet": ("skinW0", "skinU0", "skinV0")}.items()
        for weight in weights
        for ahead in ("", "one_")
    },
    "ma_small_sizes": {"by_parent.translate": "far out, in the axes of what is sized to next to nothing"},
}

#: How near a scene's homes stand (cm) where Maya's search bends a chain about several axes and
#: against its limits: it carries the last digit of a number Blender holds in single precision.
CARRIED = {"ma_deep_folds": 2e-3}


def scenes():
    """The names of the trip's scenes, read without Blender."""
    for node in ast.parse(TRIP.read_text(encoding="utf-8")).body:
        if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == "SCENES":
            return list(eval(compile(ast.Expression(node.value), str(TRIP), "eval"), {}))  # noqa: S307 - a table of our own: names and words
    raise LookupError(f"no SCENES in {TRIP}")


def meant(kind, held):
    """A node's channels *held* as what they mean: three angles as the turn they make, for one is
    spelled many ways, and the weights of a constraint as its shares (the conversion page: of two
    that share a node the second's is the influence, so 1 and 1 come home as a half each)."""
    out = dict(held)
    for attr in ("rotate", "rotateAxis", "jointOrient"):
        if attr in out:
            order = int(held["rotateOrder"][0]) if attr == "rotate" else 0
            out[attr] = ptk.MaMatrix.rotation([math.radians(v) for v in held[attr]], order)
    if kind.endswith("Constraint"):
        weights = [attr for attr in held if attr.rpartition("W")[2].isdigit()]
        whole = sum(held[attr][0] for attr in weights)
        out.update({attr: [held[attr][0] / whole] for attr in weights if whole})
    return out


def otherwise(was, now, issue):
    """``{node.channel: (frame, what it was, what it is)}`` of the scene *now* that is not what the
    scene *was* set to, each a ``play`` of ``maya_driver.py``; and each node one of them holds alone."""
    out = {}
    for name in sorted(set(was["channels"]) ^ set(now["channels"])):
        if not any(mark in name for mark in BEHIND):
            out[name] = ("", "there" if name in was["channels"] else "none", "there" if name in now["channels"] else "none")
    for name in set(was["channels"]) & set(now["channels"]):
        for frame, held in was["channels"][name].items():
            one, two = meant(was["kinds"][name], held), meant(now["kinds"][name], now["channels"][name][frame])
            for attr in {attr for attr in (*one, *two) if not {attr, attr[:-1]} & MARKS}:
                if not nearness.same(one.get(attr), two.get(attr)):
                    out.setdefault(f"{name}.{attr}", (frame, held.get(attr), now["channels"][name][frame].get(attr)))
    return {what: how for what, how in out.items() if not what.removeprefix("the effector under ").startswith(tuple(issue) or ("->",))}


def own(row, space, others):
    """What *row*, a ``play`` of ``maya_driver.py``, has of the case joined as *space*, by the case's own names; what
    Maya said of it, that of none of the *others*."""
    if not space:
        return row
    named, start = re.compile(rf"(?<![A-Za-z0-9_:]){space}{MaCases.APART}"), f"{space}{MaCases.APART}"
    of = lambda name: name.removeprefix("the effector under ").lstrip("|").startswith(start)  # noqa: E731
    out = {what: {named.sub("", name): held for name, held in row[what].items() if of(name)} for what in ("off", "turned", "channels", "kinds")}
    said = {line: n for line, n in row["said"].items() if named.search(line) or not any(f"{other}{MaCases.APART}" in line for other in others)}
    return {**out, "gone": [named.sub("", name) for name in row["gone"] if of(name)], "said": said, "up": row["up"]}


class TestSceneHomes(unittest.TestCase):
    maxDiff = None

    @classmethod
    def setUpClass(cls):
        given = os.environ.get(HOMES_ENV)
        cls.apps = {"blender": given or matrix.find_blender(), "mayapy": matrix.find_mayapy()}
        absent = sorted(app for app, path in cls.apps.items() if not path)
        if absent:
            raise unittest.SkipTest(f"no {' or '.join(absent)} to take a scene there and home")
        cls.work = Path(ptk.TempArtifacts("scene_homes", large=True).dir_path())
        cls.out = Path(given or cls.work / "homes")
        cls.out.mkdir(exist_ok=True)
        only = [n.strip() for n in (os.environ.get(matrix.ONLY_ENV) or "").split(",") if n.strip()]
        cls.names = [n for n in scenes() if n in only] if only else scenes()
        if not cls.names:
            raise unittest.SkipTest(f"{matrix.ONLY_ENV} names no scene of the trip's")
        joined = MaCases.wholes(cls.names)
        #: ``{a joined scene, as the trip's own test calls it: its cases}``.
        cls.wholes = {names[0] if len(names) == 1 else f"whole{at or ''}": names for at, names in enumerate(joined)}
        if not given:
            cls.trip()
        cls.homes, cls.issues = {}, {}
        for whole, laps in cls.play().items():
            names = cls.wholes[whole]
            spaces = {name: MaCases.space(name) if len(names) > 1 else "" for name in names}
            told = cls.out / f"{whole}.json"
            issue = json.loads(told.read_text(encoding="utf-8"))["issue"] if told.exists() else []
            for name, space in spaces.items():
                cls.homes[name] = laps if "error" in laps else {lap: own(row, space, spaces.values()) for lap, row in laps.items()}
                cls.issues[name] = [start[len(space) + 1 :] if space else start for start in issue if not space or start.startswith(f"{space}{MaCases.APART}")]

    @classmethod
    def run_app(cls, name, command, **env):
        proc = subprocess.run(
            command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=dict(matrix.child_env(cls.work, name), **env), timeout=matrix.TIMEOUT
        )
        text = proc.stdout.decode("utf-8", errors="replace")
        (cls.work / f"{name}.log").write_text(text, encoding="utf-8")
        return text

    @classmethod
    def trip(cls):
        """The scenes there and home twice. What the trip's own checks say is that suite's; a home it did not leave
        is told by what opens it."""
        cls.run_app("trip", [cls.apps["blender"], "--background", "--factory-startup", "--python", str(TRIP), "--", *cls.names], **{HOMES_ENV: str(cls.out)})

    @classmethod
    def play(cls):
        """Every scene and its homes, opened and played by one mayapy."""
        job, results = cls.work / "homes.job.json", cls.work / "homes.json"
        job.write_text(json.dumps({"step": "homes", "roots": matrix.ROOTS, "out": str(cls.out), "scenes": list(cls.wholes), "results": str(results)}), encoding="utf-8")
        text = cls.run_app("homes", [cls.apps["mayapy"], str(HERE / "maya_driver.py"), str(job)])
        if "===STEP OK===" not in text:
            raise RuntimeError(f"Maya did not finish:\n{text[-3000:]}")
        return json.loads(results.read_text(encoding="utf-8"))

    def laps(self, name):
        """What Maya made of the scene *name* and of its homes, by lap."""
        self.assertNotIn("error", self.homes[name], self.homes[name].get("error"))
        return self.homes[name]

    def test_each_home_plays_in_maya_as_the_scene_did(self):
        """Added: 2026-12-23"""
        for name in self.names:
            with self.subTest(name):
                laps = self.laps(name)
                issue = tuple(self.issues[name]) or ("->",)
                self.assertEqual(sorted(laps), ["0", "1", "2"])
                for lap, row in laps.items():
                    if row["up"] != laps["1"]["up"]:
                        continue  # its truth is told as its home stands, up on Y
                    self.assertTrue(row["off"], f"lap {lap}: nothing was measured")
                    self.assertEqual([node for node in row["gone"] if not node.startswith(issue)], [], f"lap {lap}: gone")
                    for what, near in (("off", nearness.NEAR), ("turned", nearness.AXIS)):
                        near, first = CARRIED.get(name, near), laps["0"][what]
                        stale = {node for node in STALE.get(name, ()) if node in first and nearness.one(first[node], row[what][node], near)}
                        off = {node: gap for node, gap in row[what].items() if not gap <= near and node not in stale and not (int(lap) and node.startswith(issue))}
                        self.assertEqual(off, {}, f"lap {lap}: how far each is {what} from how it stood")

    def test_each_node_comes_home_set_as_it_left(self):
        """Its own channels in each frame, its keys and what leads it played: nothing stands right by
        numbers that are not the person's. A second lap changes nothing of the first. Added: 2026-12-23"""
        for name in self.names:
            with self.subTest(name):
                laps = self.laps(name)
                if laps["0"]["up"] == laps["1"]["up"]:  # else each root holds the turn that stands it up on Y
                    apart = otherwise(laps["0"], laps["1"], self.issues[name])
                    known = OTHERWISE.get(name, {})
                    self.assertEqual({what: how for what, how in apart.items() if what not in known}, {}, "at home")
                    self.assertEqual(sorted(set(known) - set(apart)), [], "told as known here, and no more so")
                self.assertEqual(otherwise(laps["1"], laps["2"], self.issues[name]), {}, "the second lap against the first")

    def test_maya_opens_each_home_without_a_word(self):
        """A wire it refuses or an attribute it does not know is lost, and only Maya says so; what it
        says of the scene as it was is that scene's. Added: 2026-12-23"""
        for name in self.names:
            with self.subTest(name):
                laps = self.laps(name)
                for lap in ("1", "2"):
                    more = {said: n for said, n in laps[lap]["said"].items() if not said.startswith(OLDER) and n > laps["0"]["said"].get(said, 0)}
                    self.assertEqual(more, {}, f"lap {lap}")


if __name__ == "__main__":
    unittest.main()
