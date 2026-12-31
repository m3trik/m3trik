#!/usr/bin/python
# coding=utf-8
"""The transfer suites' own rules, held to what each must not pass: no app is started.

Each case here was, or could be, a wrong scene the suites called right: a node more, a mesh with no
points, a number that is none, a bone turned a quarter, a channel five times its keys.
"""
import math
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import test_made_in_blender as made  # noqa: E402 - as modules: their cases stay their own
import test_rig_transfer as matrix  # noqa: E402

import key_fidelity  # noqa: E402

ptk, nearness = matrix.ptk, matrix.nearness

X, Y, Z = (1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)


class TestNearness(unittest.TestCase):
    """Added: 2026-12-23"""

    def differs(self, was, now):
        return matrix.differences({"row": now}, {"row": was})

    def test_a_count_is_exact_and_a_measure_near(self):
        self.assertTrue(self.differs({"gained": {"keyed": 369}}, {"gained": {"keyed": 370}}))
        self.assertTrue(self.differs({"keys": {"same": 46}}, {"keys": {"same": 45}}))
        self.assertTrue(self.differs({"pos_cm": 50.0}, {"pos_cm": 50.01}))
        self.assertEqual(self.differs({"pos_cm": 50.0}, {"pos_cm": 50.0009}), [])
        self.assertTrue(self.differs({"turn": 0.0}, {"turn": 0.0009}))
        self.assertEqual(self.differs({"turn": 0.0}, {"turn": 0.00009}), [])
        self.assertTrue(self.differs({"drives": {"turn": 0.0}}, {"drives": {"turn": 0.0009}}))

    def test_a_large_number_is_given_a_few_steps_of_its_own(self):
        self.assertTrue(nearness.one(20000.0, 20000.005))
        self.assertFalse(nearness.one(20000.0, 20000.1))

    def test_what_is_no_number_is_like_nothing(self):
        nan = float("nan")
        self.assertFalse(nearness.same({"pos_cm": nan}, {"pos_cm": 0.0}))
        self.assertFalse(nearness.same({"pos_cm": nan}, {"pos_cm": nan}))
        self.assertEqual(nearness.told({"pos_cm": {"a": 0.0, "b": nan}}), {"pos_cm": math.inf, "pos_at": "b"})
        self.assertEqual(nearness.turned((X, (nan, 0.0, 0.0), Z), (X, Y, Z)), math.inf)

    def test_whose_the_worst_is_counts_where_the_worst_changed(self):
        self.assertTrue(self.differs({"pos_cm": 0.0, "pos_at": ""}, {"pos_cm": 3.0, "pos_at": "hand"})[0].startswith("row.pos_at"))
        self.assertEqual(self.differs({"pos_cm": 3.0, "pos_at": "foot"}, {"pos_cm": 3.0, "pos_at": "hand"}), [])
        self.assertTrue(self.differs({"pos_at": "foot"}, {"pos_at": "hand"}), "with nothing measured it is a name")

    def test_an_axis_is_held_to_its_own(self):
        self.assertEqual(nearness.turned((Y, Z, X), (X, Y, Z)), 1.0)  # each lies along one of the three
        self.assertEqual(nearness.sized(((2.0, 0.0, 0.0), Y, Z), (X, (0.0, 2.0, 0.0), Z)), 1.0)  # the same sizes, sorted
        self.assertEqual((nearness.turned((X, Y, (0, 0, 0)), (X, Y, (0, 0, 0))), nearness.sized((X, Y, (0, 0, 0)), (X, Y, (0, 0, 0)))), (0.0, 0.0))
        self.assertEqual(nearness.turned((X, Y, (0, 0, 0)), (X, Y, Z)), math.inf)


class TestRows(unittest.TestCase):
    """Added: 2026-12-23"""

    def test_a_row_that_tells_of_no_transfer_is_a_fault(self):
        good = {"pos_cm": 0.0, "said": {}}
        self.assertEqual(matrix.faults({"there": {"a.rig": good}, "sends": {"a.rig": {"ok": True}}}), [])
        for part, row in (("there", {"error": "Traceback"}), ("sends", {"ok": False}), ("back", dict(good, mesh_cm=math.inf)), ("back", {"drives": {"gap_cm": float("nan")}})):
            with self.subTest(row=row):
                self.assertEqual(len(matrix.faults({part: {"a.rig": row}})), 1)

    def test_what_is_gone_or_new_needs_its_reason(self):
        self.assertEqual(matrix.unnamed({"switch.rig (back)": {"gained": {"controller": 1}}}), [])
        self.assertEqual(matrix.unnamed({"switch.bake (back)": {"lost": {"ikHandle": 4}, "keys": {"off": 6}}}), [], "a rig baked")
        self.assertEqual(matrix.unnamed({"tube_spline.bake (back)": {"gained": {"locator": 1}}}), [], "known of that one row")
        for key, row in (
            ("switch.rig (back)", {"lost": {"ikHandle": 1}}),
            ("chain.bake (back)", {"lost": {"keyed": 1}}),
            ("chain.pull (there)", {"mesh_bad": {"skin": "draws nothing"}}),
            ("chain.pull (there)", {"keys": {"same": 3, "off": 1}}),
            ("hik.rig (back)", {"set": ["hip: rotateOrder, jointOrient"]}),
        ):
            with self.subTest(key=key, row=row):
                self.assertTrue(matrix.unnamed({key: row}))


class TestKeys(unittest.TestCase):
    """Added: 2026-12-23"""

    CURVE = {"times": [1.0, 10.0], "values": [0.0, 4.0], "in": [[1.0, 0.0], [1.0, 0.0]], "out": [[1.0, 0.0], [1.0, 0.0]]}

    def verdict(self, own, scale=1.0, at=(1.0, 10.0)):
        curve = ptk.KeyCurve.from_dict(self.CURVE)
        return key_fidelity.verdict(curve, [("there", list(at), lambda t: scale * curve.evaluate(t), own)], 1.0, 10.0)[0]

    def test_a_channel_holds_its_own_numbers(self):
        self.assertEqual((self.verdict(True), self.verdict(False), self.verdict(False, 0.01)), ("same", "same", "same"))
        self.assertEqual(self.verdict(True, 5.0), "off")
        self.assertEqual((self.verdict(True, float("nan")), self.verdict(False, float("nan"))), ("off", "off"))

    def test_a_key_stands_at_its_frame(self):
        self.assertEqual(self.verdict(True, at=(1.0, 11.0)), "off")


class TestMadeInBlender(unittest.TestCase):
    """Added: 2026-12-23"""

    @staticmethod
    def sized(*axes):
        return [[100.0 * v for v in axis] for axis in axes]

    def rows(self, **bone):
        """A scene of one bone as Maya holds it, a size of 1 as 100 as real Maya does, and as Blender had it."""
        frame = {"at": {"1": [0.0, 0.0, 1.0, 0.0, 1.0, 1.0]}, "axes": {"1": [X, Y, Z]}}
        held = {"kind": "ARMATURE", "at": {}, "axes": {}, "keys": {}, "constraints": []}
        there = {"at": {"1": [0.0, 100.0, 0.0]}, "axes": {"1": self.sized(X, Y, Z)}, "keys": {}}
        return {"|rig|bone": {**there, **bone}, "|rig": dict(there, at={}, axes={})}, {"rig": held, "rig:bone": {"kind": "BONE", "parent": None, "constraints": [], **frame}}

    def test_a_bone_stands_turned_and_sized_as_it_was(self):
        self.assertEqual({k: v for k, v in made.arrived(*self.rows()).items() if k in ("gap_cm", "turn", "size")}, {"gap_cm": 0.0, "turn": 0.0, "size": 0.0})
        self.assertEqual(made.arrived(*self.rows(at={"1": [0.0, 100.02, 0.0]}))["gap_cm"], 0.02)
        self.assertEqual(made.arrived(*self.rows(axes={"1": self.sized(Y, Z, X)}))["turn"], 1.0)
        self.assertEqual(made.arrived(*self.rows(axes={"1": self.sized((2.0, 0.0, 0.0), Y, Z)}))["size"], 1.0)
        self.assertEqual(made.arrived(*self.rows(at={"1": [0.0, float("nan"), 0.0]}))["gap_cm"], math.inf)


if __name__ == "__main__":
    unittest.main()
