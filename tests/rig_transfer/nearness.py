#!/usr/bin/python
# coding=utf-8
"""When two readings are one, for every suite here: stated once.

What is counted or named is exact: how many nodes and keys, the frame a key stands at, a
setting. What is measured is held to a gap of its own size, never to a share of itself: two
percent of a node 50 cm out is a centimeter, and of 40 keys one.

Blender holds its matrices and its points in single precision, one step of which is
``2**-24`` of the number: 6e-6 cm at 100 cm. Dozens of such steps, one matrix through
another, stay under a thousandth of a centimeter, and of an axis of length one under a ten
thousandth. A number thousands large has a few of its own steps beside.

Pure pythontk, so each app's driver imports it.
"""

import math

import pythontk as ptk

#: cm, degrees, a channel's own number.
NEAR = 1e-3
#: One number of an axis (a unit one), and a size.
AXIS = 1e-4
#: The steps of single precision a large number is given.
STEPS = 8 * 2.0**-24
#: Each measured field of a row, and the one that names whose it is.
MEASURED = {"pos_cm": "pos_at", "mesh_cm": "mesh_at", "gap_cm": "gap_at", "turn": "turn_at", "size": "size_at"}
#: Those that hold a number of an axis, or a size.
AXES = frozenset(("turn", "size"))


def one(a, b, near=NEAR):
    """Whether the measures *a* and *b* are one. What is no number is none."""
    return abs(a - b) <= near + STEPS * max(abs(a), abs(b))


def same(a, b, near=NEAR):
    """Whether two readings are one: what is measured (a float) within *near*, the rest equal,
    a count too. Whose a worst gap is says nothing where the gap is the one it was: which of
    several stands furthest is chance."""
    if isinstance(a, dict) and isinstance(b, dict):
        chance = {at for field, at in MEASURED.items() if field in a and field in b and same(a[field], b[field], AXIS if field in AXES else near)}
        return set(a) == set(b) and all(same(a[k], b[k], AXIS if k in AXES else near) for k in a if k not in chance)
    if isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)):
        return len(a) == len(b) and all(same(x, y, near) for x, y in zip(a, b))
    counted = any(isinstance(v, bool) or not isinstance(v, (int, float)) for v in (a, b))
    if counted or isinstance(a, int) and isinstance(b, int):
        return a == b
    return one(a, b, near)


def turned(axes, wanted):
    """How far the three *axes* of a node point from those *wanted*: the largest gap of a unit
    one's number. An axis of no size points nowhere."""
    gaps = [0.0]
    for axis, want in zip(axes, wanted):
        size, meant = (math.hypot(*v) for v in (axis, want))
        if not meant <= 1e-9:
            gaps += [abs(a / size - b / meant) for a, b in zip(axis, want)] if size else [math.inf]
    return ptk.RigVerify.worst(gaps)


def sized(axes, wanted):
    """How far each of the three *axes* is from the length of the one *wanted* in its place, as a
    share of it."""
    pairs = [(math.hypot(*axis), math.hypot(*want)) for axis, want in zip(axes, wanted)]
    return ptk.RigVerify.worst(abs(size - meant) / max(meant, 1e-9) if size or meant else 0.0 for size, meant in pairs)


def unmeasured(row):
    """Whether anything *row* holds, however deep, is no measure: not a number, or no end to it."""
    if isinstance(row, dict):
        return any(map(unmeasured, row.values()))
    if isinstance(row, (list, tuple)):
        return any(map(unmeasured, row))
    return isinstance(row, float) and not math.isfinite(row)


def told(gaps):
    """What a row says of *gaps* (``{field: {whose: its gap}}``): each field's worst, and whose it
    is (:data:`MEASURED`) where it is past what is one."""
    row = {}
    for field, held in gaps.items():
        worst = ptk.RigVerify.worst(held.values()) if held else 0.0
        past = not worst < (AXIS if field in AXES else NEAR)
        row[field] = round(worst, 5 if field in AXES else 4)
        row[MEASURED[field]] = min(name for name, gap in held.items() if not gap < worst) if past else ""
    return row
