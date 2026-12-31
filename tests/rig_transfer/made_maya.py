#!/usr/bin/python
# coding=utf-8
"""Rigs made in Blender, the Maya side, run in a mayapy ``test_made_in_blender.py`` starts.

    mayapy made_maya.py <job.json>

Each fixture's ``<name>.blend`` is converted with its rig by the real
``BlenderSceneImport`` into an empty scene, looked at (where each node stands at
each frame, what keys it, and the rig nodes Maya holds), and kept as
``<name>.there.ma``. It writes the job's ``results`` and prints ``===STEP OK===`` last.
"""
import json
import os
import sys
import traceback
from collections import Counter

JOB = json.load(open(sys.argv[1], encoding="utf-8"))
for _root in reversed(JOB["roots"]):
    if _root not in sys.path:
        sys.path.insert(0, _root)
_here = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [_here, os.path.dirname(_here)]

import maya.standalone  # noqa: E402

maya.standalone.initialize(name="python")

import maya.cmds as cmds  # noqa: E402

import section_watch  # noqa: E402

section_watch.watch()

OUT = JOB["out"]
FRAMES = (1, 10, 20)
#: The node types a rig is made of in Maya: what a conversion built, by count.
RIG_TYPES = (
    "ikHandle", "ikEffector", "pointConstraint", "orientConstraint", "parentConstraint", "aimConstraint", "scaleConstraint",
    "poleVectorConstraint", "expression", "animCurveUA", "animCurveUL", "animCurveUU", "multiplyDivide", "multDoubleLinear",
    "addDoubleLinear", "plusMinusAverage", "unitConversion", "multMatrix", "decomposeMatrix", "blendTwoAttr",
)  # fmt: skip


def look():
    """``{node: where it stands, its axes and what keys it}``; ``(rig)``: the rig nodes by type;
    ``(reach)``: where each IK chain ends at each frame, by the joint it starts at."""
    started = {cmds.listRelatives(c, parent=True)[0] for c in cmds.ls(cameras=True) if cmds.camera(c, query=True, startupCamera=True)}
    nodes = [n for n in cmds.ls(type="transform", long=True) if n.split("|")[1] not in started]
    rows = {n: {"kind": cmds.nodeType(n), "at": {}, "axes": {}} for n in nodes}
    ends = {
        cmds.ikHandle(h, query=True, startJoint=True).rsplit("|", 1)[-1]: cmds.ikHandle(h, query=True, endEffector=True)
        for h in cmds.ls(type="ikHandle")
    }
    reach = {start: {} for start in ends}
    for frame in FRAMES:
        cmds.currentTime(frame)
        for node, row in rows.items():
            world = cmds.xform(node, query=True, matrix=True, worldSpace=True)
            row["at"][str(frame)], row["axes"][str(frame)] = world[12:15], [world[0:3], world[4:7], world[8:11]]
        for start, effector in ends.items():
            reach[start][str(frame)] = cmds.xform(effector, query=True, translation=True, worldSpace=True)
    for node, row in rows.items():
        curves = cmds.listConnections(node, source=True, destination=False, type="animCurve", connections=True) or []
        # Keys over the time, but the one that holds a joint's pose beneath a handle: no motion.
        row["keys"] = {
            plug.rsplit(".", 1)[-1]: cmds.keyframe(curve, query=True, keyframeCount=True)
            for plug, curve in zip(curves[::2], curves[1::2])
            if cmds.nodeType(curve).startswith("animCurveT") and not cmds.attributeQuery("holdsTurn", node=curve, exists=True)
        }
    counted = Counter(cmds.nodeType(n) for n in cmds.ls(type=RIG_TYPES))
    rows["(rig)"] = dict(sorted(counted.items()))
    rows["(reach)"] = reach
    return rows


def main():
    from mayatk import BlenderSceneImport

    results = {}
    # The first lap converts the scene Blender made; the second, the one that returned to it.
    source, made = ("{}.back.blend", "{}.there2.ma") if JOB.get("lap") == 2 else ("{}.blend", "{}.there.ma")
    for name in JOB["fixtures"]:
        try:
            cmds.file(new=True, force=True)
            BlenderSceneImport(log_level="WARNING").import_scene(os.path.join(OUT, source.format(name)), rig_mode="rig", use_cache=False, reduce_keys=False)
            results[name] = look()
            cmds.file(rename=os.path.join(OUT, made.format(name)))
            cmds.file(save=True, type="mayaAscii", force=True)
        except Exception:  # noqa: BLE001 - the row says it
            results[name] = {"error": traceback.format_exc()[-3000:]}
    with open(JOB["results"], "w", encoding="utf-8") as fh:
        json.dump(results, fh, indent=1, sort_keys=True)
    print("===STEP OK===", flush=True)


main()
maya.standalone.uninitialize()
