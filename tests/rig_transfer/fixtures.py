#!/usr/bin/python
# coding=utf-8
"""The transfer matrix's fixtures: every skeleton shape and rig family a send
from Maya meets, each built in Maya's own nodes by one function.

Run in mayapy only (``maya_driver.py`` imports it). A fixture returns what its
measurement needs beyond the scene: ``frames`` (the states it is read at, when
not :data:`FRAMES`), ``controls`` (the rig's controls) and a ``note``.
:data:`RIGS` names the fixtures a send also carries with their rig.
"""

import math
import os
import sys

import maya.cmds as cmds
import maya.mel as mel

import pythontk as ptk

#: The frames a fixture is read at.
FRAMES = (1, 6, 12, 18, 24)
#: The workspace, for a fixture that builds from another suite's builder.
WORKSPACE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
#: Where a fixture writes files of its own (the run's folder), set by the driver.
WORK = {"out": ""}


# ---------------------------------------------------------------- helpers
def leaf(node):
    return node.rsplit("|", 1)[-1]


def key(node, attr, values, frames=(1, 12, 24)):
    for frame, value in zip(frames, values):
        cmds.setKeyframe(node, attribute=attr, time=frame, value=value)


def chain(names, points, parent=None, orient="xyz", sao="yup"):
    cmds.select(parent or [], replace=True) if parent else cmds.select(clear=True)
    joints = [cmds.joint(name=n, position=p) for n, p in zip(names, points)]
    if orient:
        cmds.joint(joints[0], edit=True, orientJoint=orient, secondaryAxisOrient=sao,
                   children=True, zeroScaleOrient=True)
        cmds.setAttr(joints[-1] + ".jointOrient", 0, 0, 0)
    cmds.select(clear=True)
    return joints


def tube_along_y(name, height, radius=1.0, base=0.0, sy=16):
    mesh = cmds.polyCylinder(name=name, height=height, radius=radius,
                             subdivisionsY=sy, subdivisionsX=12)[0]
    cmds.xform(mesh, worldSpace=True, translation=(0, base + height / 2.0, 0))
    cmds.makeIdentity(mesh, apply=True, translate=True)
    cmds.delete(mesh, constructionHistory=True)
    return mesh


def bind(joints, mesh, **kw):
    kw.setdefault("toSelectedBones", True)
    kw.setdefault("maximumInfluences", 4)
    return cmds.skinCluster(joints, mesh, **kw)[0]


def playback(end=24):
    cmds.playbackOptions(min=1, max=end, animationStartTime=1, animationEndTime=end)
    cmds.currentTime(1)


# ---------------------------------------------------------------- skeletons
def fx_chain():
    j = chain(["j0", "j1", "j2", "j3", "j4"], [(0, 4 * i, 0) for i in range(5)])
    bind(j, tube_along_y("skin", 16))
    key(j[1], "rotateZ", (0, 40, -25))
    key(j[2], "rotateY", (0, 30, 60))
    key(j[3], "rotateX", (0, -50, 20))
    key(j[0], "translateX", (0, 3, -2))
    return {}


def fx_branch():
    spine = chain(["root", "spine1", "spine2", "neck", "head"],
                  [(0, 10, 0), (0, 14, 0), (0, 18, 0.5), (0, 21, 0.3), (0, 24, 0)])
    arm = chain(["L_clav", "L_upper", "L_lower", "L_hand"],
                [(1, 19, 0), (4, 19.5, 0), (9, 19, -0.5), (14, 19, 0)],
                parent=spine[2])
    cmds.mirrorJoint(arm[0], mirrorYZ=True, mirrorBehavior=True,
                     searchReplace=("L_", "R_"))
    leg = chain(["L_hip", "L_knee", "L_foot"], [(2, 9, 0), (2, 5, 0.5), (2, 0.5, 0)],
                parent=spine[0])
    cmds.mirrorJoint(leg[0], mirrorYZ=True, mirrorBehavior=True,
                     searchReplace=("L_", "R_"))
    body = cmds.polyCube(name="body", width=30, height=25, depth=4,
                         subdivisionsX=14, subdivisionsY=12, subdivisionsZ=2)[0]
    cmds.xform(body, worldSpace=True, translation=(0, 12.5, 0))
    cmds.makeIdentity(body, apply=True, translate=True)
    cmds.delete(body, constructionHistory=True)
    joints = cmds.listRelatives("root", allDescendents=True, type="joint") + ["root"]
    bind(joints, body)
    key("L_upper", "rotateZ", (0, -45, 30))
    key("R_upper", "rotateZ", (0, -45, 30))
    key("L_lower", "rotateY", (0, 60, 10))
    key("R_lower", "rotateY", (0, 20, 70))
    key("spine1", "rotateX", (0, 20, -15))
    key("neck", "rotateY", (0, 35, -35))
    key("L_knee", "rotateZ", (0, 50, 0))
    key("root", "translateY", (10, 12, 9))
    key("root", "rotateY", (0, 25, -40))
    return {}


def fx_orders():
    j = chain(["o0", "o1", "o2", "o3"], [(0, 0, 0), (3, 4, 0), (5, 8, 2), (4, 12, 3)])
    for joint, order, axis in zip(j, (0, 2, 4, 5), ((0, 0, 0), (10, 20, 30), (0, 45, 0), (15, 0, -20))):
        cmds.setAttr(joint + ".rotateOrder", order)
        cmds.setAttr(joint + ".rotateAxis", *axis)
    bind(j, tube_along_y("skin", 12))
    for joint in j[:3]:
        key(joint, "rotateX", (0, 35, -70))
        key(joint, "rotateY", (0, 50, 15))
        key(joint, "rotateZ", (0, -40, 80))
    return {}


def fx_scaled():
    """A keyed joint scale under segment scale compensate (Maya's default)."""
    j = chain(["s0", "s1", "s2", "s3"], [(0, 4 * i, 0) for i in range(4)])
    bind(j, tube_along_y("skin", 12))
    key(j[1], "scaleX", (1, 2.0, 0.6))
    key(j[1], "scaleY", (1, 1.0, 1.5))
    key(j[2], "rotateZ", (0, 45, -30))
    return {}


def fx_grouped():
    """A skeleton and its mesh under a moved, turned, unevenly scaled group."""
    j = chain(["g0", "g1", "g2", "g3"], [(0, 4 * i, 0) for i in range(4)])
    mesh = tube_along_y("skin", 12)
    bind(j, mesh)
    grp = cmds.group(j[0], name="char_GRP")
    cmds.setAttr(grp + ".translate", 5, 2, -3)
    cmds.setAttr(grp + ".rotate", 20, 45, -10)
    cmds.setAttr(grp + ".scale", 1.5, 0.75, 2.0)
    key(grp, "translateX", (5, 9, 1))
    key(j[1], "rotateZ", (0, 60, -20))
    key(j[2], "rotateX", (0, -40, 35))
    return {}


def _grouped(translate=(5, 2, -3), rotate=(20, 45, -10), scale=(1, 1, 1), pivot=True, skin=True, keyed=True):
    j = chain(["g0", "g1", "g2", "g3"], [(0, 4 * i, 0) for i in range(4)])
    if skin:
        bind(j, tube_along_y("skin", 12))
    grp = cmds.group(j[0], name="char_GRP")
    if not pivot:
        cmds.xform(grp, pivots=(0, 0, 0), worldSpace=True)
    cmds.setAttr(grp + ".translate", *translate)
    cmds.setAttr(grp + ".rotate", *rotate)
    cmds.setAttr(grp + ".scale", *scale)
    if keyed:
        key(j[1], "rotateZ", (0, 60, -20))
        key(j[2], "rotateX", (0, -40, 35))
    return {}


def fx_g_pivot():
    return _grouped()


def fx_g_nopivot():
    return _grouped(pivot=False)


def fx_g_uniform():
    return _grouped(scale=(2, 2, 2), pivot=False)


def fx_g_nonuniform():
    return _grouped(scale=(1.5, 0.75, 2.0), pivot=False)


def fx_g_nonuniform_norot():
    return _grouped(rotate=(0, 0, 0), scale=(1.5, 0.75, 2.0), pivot=False)


def fx_g_nonuniform_noskin():
    return _grouped(scale=(1.5, 0.75, 2.0), pivot=False, skin=False)


def fx_g_pivot_noskin():
    return _grouped(skin=False)


def _nested(scale_before_bind, scale=(2, 2, 2), late=False):
    """rig > skeleton group > joints, the mesh under a sibling group that does
    not inherit the rig's move (a skinned mesh moved twice otherwise): the
    usual character layout, its global scale on the top group. *late* makes
    the groups after the bind, so no bind pose names them."""
    j = chain(["k0", "k1", "k2", "k3"], [(0, 4 * i, 0) for i in range(4)])
    mesh = tube_along_y("skin", 12)
    if late:
        bind(j, mesh)
    skel = cmds.group(j[0], name="skeleton_GRP")
    geo = cmds.group(mesh, name="geo_GRP")
    cmds.setAttr(geo + ".inheritsTransform", 0)
    top = cmds.group(skel, geo, name="rig_GRP")
    cmds.xform(skel, pivots=(0, 0, 0), worldSpace=True)
    cmds.xform(top, pivots=(0, 0, 0), worldSpace=True)
    cmds.setAttr(skel + ".translate", 1, 0.5, 0)
    cmds.setAttr(skel + ".rotate", 0, 30, 0)
    if scale_before_bind:
        cmds.setAttr(top + ".scale", *scale)
    if not late:
        bind(j, mesh)
    cmds.setAttr(top + ".translate", 5, 2, -3)
    cmds.setAttr(top + ".rotate", 20, 45, -10)
    cmds.setAttr(top + ".scale", *scale)
    key(j[1], "rotateZ", (0, 60, -20))
    key(j[2], "rotateX", (0, -40, 35))
    key(top, "translateX", (5, 9, 1))
    return {}


def fx_nested_after():
    return _nested(False)


def fx_nested_before():
    return _nested(True)


def fx_nested_mirror():
    return _nested(False, scale=(-1, 1, 1))


def fx_nested_late():
    return _nested(False, late=True)


def fx_nested_nonuniform():
    return _nested(False, scale=(1.5, 0.75, 2.0), late=True)


def fx_g_scale_keyed():
    j = chain(["g0", "g1", "g2", "g3"], [(0, 4 * i, 0) for i in range(4)])
    bind(j, tube_along_y("skin", 12))
    grp = cmds.group(j[0], name="char_GRP")
    cmds.xform(grp, pivots=(0, 0, 0), worldSpace=True)
    for axis in "XYZ":
        key(grp, "scale" + axis, (1, 2.5, 0.5))
    key(j[1], "rotateZ", (0, 60, -20))
    return {}


def fx_ssc_off():
    j = chain(["s0", "s1", "s2", "s3"], [(0, 4 * i, 0) for i in range(4)])
    for joint in j:
        cmds.setAttr(joint + ".segmentScaleCompensate", 0)
    bind(j, tube_along_y("skin", 12))
    key(j[1], "scaleX", (1, 2.0, 0.6))
    key(j[1], "scaleY", (1, 1.0, 1.5))
    key(j[2], "rotateZ", (0, 45, -30))
    return {}


def fx_root_free():
    """The root joint carries no weight, is in no bind pose and has moved."""
    j = chain(["r0", "r1", "r2", "r3"], [(0, 4 * i, 0) for i in range(4)])
    bind(j[1:], tube_along_y("skin", 8, base=4))
    for pose in cmds.ls(type="dagPose"):
        cmds.delete(pose)
    cmds.setAttr(j[0] + ".translate", 3, 2, 1)
    cmds.setAttr(j[0] + ".rotate", 10, 40, -25)
    cmds.setAttr(j[0] + ".scale", 1.5, 1.5, 1.5)
    key(j[2], "rotateZ", (0, 45, -30))
    return {}


def fx_interleaved():
    """joint > group > joint: a transform between the bones of one skin."""
    a = chain(["i0", "i1"], [(0, 0, 0), (0, 4, 0)])
    mid = cmds.group(empty=True, name="mid_GRP", parent=a[1])
    cmds.setAttr(mid + ".translate", 4, 0.5, 0)
    cmds.setAttr(mid + ".rotate", 0, 30, 10)
    b = chain(["i2", "i3"], [(0, 8, 0), (0, 12, 0)], parent=mid)
    cmds.xform(b[0], worldSpace=True, translation=(0, 8, 0))
    bind(a + b, tube_along_y("skin", 12))
    key(a[1], "rotateZ", (0, 30, -30))
    key(mid, "rotateX", (0, 25, -10))
    key(mid, "translateY", (0.5, 1.5, 0))
    key(b[0], "rotateZ", (0, -45, 20))
    return {}


def fx_interleaved_scaled():
    """joint > group > joint, the group scaled after the bind."""
    a = chain(["i0", "i1"], [(0, 0, 0), (0, 4, 0)])
    mid = cmds.group(empty=True, name="mid_GRP", parent=a[1])
    cmds.setAttr(mid + ".translate", 4, 0.5, 0)
    b = chain(["i2", "i3"], [(0, 8, 0), (0, 12, 0)], parent=mid)
    cmds.xform(b[0], worldSpace=True, translation=(0, 8, 0))
    bind(a + b, tube_along_y("skin", 12))
    cmds.setAttr(mid + ".scale", 1.5, 1.5, 1.5)
    key(a[1], "rotateZ", (0, 30, -30))
    key(b[0], "rotateZ", (0, -45, 20))
    return {}


def fx_bind_scaled_joint():
    """A joint that had a scale when the skin was bound, and keeps it."""
    j = chain(["q0", "q1", "q2", "q3"], [(0, 4 * i, 0) for i in range(4)])
    cmds.setAttr(j[1] + ".scale", 2, 2, 2)
    bind(j, tube_along_y("skin", 20))
    key(j[2], "rotateZ", (0, 45, -30))
    key(j[0], "rotateX", (0, 20, -20))
    return {}


def fx_lone_joints():
    """Joints with no joint above or below, each drawn at its radius; one group
    at the origin over joints far from it."""
    lone = []
    for i, radius in enumerate((0.5, 1.0, 3.0)):
        cmds.select(clear=True)
        joint = cmds.joint(name=f"lone{i}", position=(i * 6, 0, 0))
        cmds.setAttr(joint + ".radius", radius)
        lone.append(joint)
    grp = cmds.group(empty=True, name="drivers_GRP")
    far = []
    for i in range(3):
        cmds.select(clear=True)
        joint = cmds.joint(name=f"driver{i}", position=(200 + i * 10, 50, 0))
        cmds.setAttr(joint + ".radius", 2.0)
        far.append(cmds.parent(joint, grp)[0])
    cmds.select(clear=True)
    key(lone[0], "translateY", (0, 5, -5))
    key(far[1], "translateY", (50, 60, 40))
    return {}


def fx_mesh_xform():
    """The mesh's own transform stood moved, turned and scaled at the bind."""
    j = chain(["x0", "x1", "x2", "x3"], [(0, 4 * i, 0) for i in range(4)])
    mesh = cmds.polyCylinder(name="skin", height=6, radius=0.5, subdivisionsY=16, subdivisionsX=12)[0]
    cmds.setAttr(mesh + ".translate", 0.5, 6, 0.25)
    cmds.setAttr(mesh + ".rotate", 0, 30, 4)
    cmds.setAttr(mesh + ".scale", 2, 2, 2)
    cmds.delete(mesh, constructionHistory=True)
    bind(j, mesh)
    key(j[1], "rotateZ", (0, 60, -20))
    key(j[2], "rotateX", (0, -40, 35))
    return {}


def fx_rigid():
    """A mechanism: rigid meshes parented under joints, no skin."""
    j = chain(["m0", "m1", "m2", "m3"], [(0, 0, 0), (0, 5, 0), (4, 8, 0), (9, 8, 0)])
    for i, joint in enumerate(j[:3]):
        cube = cmds.polyCube(name=f"part{i}", width=1.5, height=3, depth=1.5)[0]
        cmds.parent(cube, joint)
        cmds.setAttr(cube + ".translate", 2, 0.3 * i, 0)
        cmds.setAttr(cube + ".rotate", 10 * i, 0, 15)
    loc = cmds.spaceLocator(name="tool_LOC")[0]
    cmds.parent(loc, j[3])
    cmds.setAttr(loc + ".translate", 1, 0, 0)
    key(j[0], "rotateY", (0, 90, 180))
    key(j[1], "rotateZ", (0, 40, -40))
    key(j[2], "rotateZ", (0, -60, 20))
    key(j[2], "translateX", (cmds.getAttr(j[2] + ".tx"), 7, 4))
    return {}


def fx_bindpose():
    """Frame 1 is not the bind pose; an unkeyed joint sits off its bind too."""
    j = chain(["b0", "b1", "b2", "b3"], [(0, 4 * i, 0) for i in range(4)])
    bind(j, tube_along_y("skin", 12))
    key(j[1], "rotateZ", (55, -10, 30))
    key(j[2], "rotateX", (-35, 20, 60))
    cmds.setAttr(j[0] + ".rotate", 15, 25, -30)
    cmds.setAttr(j[0] + ".translate", 3, 1, -2)
    return {}


def fx_static_pose():
    """Nothing keyed: a skinned chain left posed off its bind."""
    j = chain(["p0", "p1", "p2", "p3"], [(0, 4 * i, 0) for i in range(4)])
    bind(j, tube_along_y("skin", 12))
    cmds.setAttr(j[1] + ".rotate", 0, 20, 55)
    cmds.setAttr(j[2] + ".rotate", -40, 0, 10)
    return {"frames": (1,)}


def fx_dqs():
    j = chain(["d0", "d1", "d2", "d3"], [(0, 4 * i, 0) for i in range(4)])
    skin = bind(j, tube_along_y("skin", 12))
    cmds.setAttr(skin + ".skinningMethod", 1)
    key(j[1], "rotateY", (0, 90, 160))
    key(j[2], "rotateZ", (0, 70, -70))
    return {}


def fx_multi_skin():
    """Two meshes on one skeleton, and one mesh on two skeletons."""
    a = chain(["a0", "a1", "a2"], [(0, 0, 0), (0, 4, 0), (0, 8, 0)])
    b = chain(["c0", "c1", "c2"], [(6, 0, 0), (6, 4, 0), (6, 8, 0)])
    inner = tube_along_y("inner", 8, radius=0.6)
    outer = tube_along_y("outer", 8, radius=1.4)
    bridge = cmds.polyCube(name="bridge", width=8, height=8, depth=1,
                           subdivisionsX=8, subdivisionsY=8)[0]
    cmds.xform(bridge, worldSpace=True, translation=(3, 4, 0))
    cmds.makeIdentity(bridge, apply=True, translate=True)
    cmds.delete(bridge, constructionHistory=True)
    bind(a, inner)
    bind(a, outer)
    bind(a + b, bridge)
    key(a[1], "rotateZ", (0, 35, -35))
    key(b[1], "rotateZ", (0, -50, 25))
    key(b[0], "translateX", (6, 8, 5))
    return {}


def fx_blendshape():
    j = chain(["h0", "h1", "h2"], [(0, 0, 0), (0, 4, 0), (0, 8, 0)])
    mesh = tube_along_y("skin", 8)
    target = cmds.duplicate(mesh, name="bulge")[0]
    cmds.select(target + ".vtx[60:140]")
    cmds.scale(1.6, 1, 1.6, relative=True)
    cmds.select(clear=True)
    shape = cmds.blendShape(target, mesh, name="face_BS")[0]
    cmds.delete(target)
    bind(j, mesh)
    key(shape, "bulge", (0, 1, 0.4))
    key(j[1], "rotateZ", (0, 45, -20))
    return {}


def fx_no_skin():
    j = chain(["n0", "n1", "n2", "n3"], [(0, 0, 0), (2, 4, 0), (2, 8, 3), (0, 12, 3)])
    key(j[0], "translateZ", (0, 4, -4))
    key(j[1], "rotateZ", (0, 60, -30))
    key(j[2], "rotateX", (0, -45, 45))
    return {}


def fx_namespace():
    cmds.namespace(add="charA")
    j = chain(["charA:root", "charA:mid", "charA:tip"], [(0, 0, 0), (0, 4, 0), (0, 8, 0)])
    bind(j, tube_along_y("charA:skin", 8))
    key(j[1], "rotateZ", (0, 45, -45))
    return {}


def fx_twins():
    """Two skeletons whose joints share their leaf names."""
    for side, x in (("L", -5), ("R", 5)):
        j = chain(["root", "mid", "tip"], [(x, 0, 0), (x, 4, 0), (x, 8, 0)])
        mesh = tube_along_y(f"{side}_skin", 8)
        cmds.xform(mesh, worldSpace=True, translation=(x, 0, 0))
        cmds.makeIdentity(mesh, apply=True, translate=True)
        bind(j, mesh)
        key(j[1], "rotateZ", (0, 45 if side == "L" else -60, 10))
        cmds.group(j[0], mesh, name=f"{side}_GRP")
    return {}


def _tangents(node, attr, time, **kw):
    cmds.keyTangent(node, attribute=attr, time=(time, time), **kw)


def fx_keys():
    """Every kind of key a person sets, on a skinned chain and on props: flat,
    linear, broken and weighted tangents, a step and a step to the next key,
    a key between frames, cycles, channels of one node keyed apart, a keyed
    custom attribute and keyed visibility; and the shot that holds the props."""
    j = chain(["kj0", "kj1", "kj2"], [(0, 0, 0), (0, 4, 0), (0, 8, 0)])
    bind(j, tube_along_y("skin", 8))
    key(j[1], "rotateZ", (0, 50, -30, 10), frames=(1, 7.5, 16, 24))
    _tangents(j[1], "rotateZ", 7.5, inTangentType="flat", outTangentType="flat")
    key(j[2], "rotateX", (0, 40, 40, -20), frames=(1, 8, 14, 24))
    _tangents(j[2], "rotateX", 8, outTangentType="step")
    prop = cmds.polyCube(name="prop")[0]
    key(prop, "translateX", (0, 4, 4.5, -1, 0), frames=(1, 6, 12, 18, 24))
    _tangents(prop, "translateX", 6, inTangentType="linear", outTangentType="linear")
    _tangents(prop, "translateX", 12, inAngle=10.0, outAngle=-25.0, lock=False)
    key(prop, "translateY", (0, 3, 0), frames=(1, 12, 24))
    cmds.keyTangent(prop, attribute="translateY", edit=True, weightedTangents=True)
    _tangents(prop, "translateY", 12, lock=False, weightLock=False, inAngle=30.0, inWeight=8.0, outAngle=-10.0, outWeight=2.0)
    key(prop, "rotateY", (0, 90, 90, 180), frames=(1, 8, 16, 24))
    _tangents(prop, "rotateY", 8, outTangentType="stepnext")
    cmds.addAttr(prop, longName="glow", attributeType="double", keyable=True)
    key(prop, "glow", (0, 1, 0.25), frames=(1, 10, 24))
    key(prop, "visibility", (1, 0, 1), frames=(1, 9, 17))
    spin = cmds.polyCylinder(name="spinner")[0]
    key(spin, "rotateY", (0, 120), frames=(1, 8))
    cmds.setInfinity(spin, attribute="rotateY", postInfinite="cycleRelative")
    key(spin, "translateY", (0, 2, 0), frames=(1, 5, 9))
    cmds.setInfinity(spin, attribute="translateY", preInfinite="cycle", postInfinite="cycle")
    from mayatk import ShotStore

    ShotStore.clear_active()
    ShotStore.active().define_shot("props", 1, 24, objects=[prop, spin])
    return {"frames": (1, 4, 8, 12, 18, 24)}


def fx_hik():
    for plugin in ("mayaHIK", "mayaCharacterization", "OneClick"):
        cmds.loadPlugin(plugin, quiet=True)
    for script in ("hikGlobalUtils", "hikCharacterControlsUI", "hikDefinitionOperations", "hikInputSourceUtils"):
        mel.eval('source "%s.mel";' % script)
    from maya.app.quickRig import quickRigUI

    char = mel.eval('hikCreateCharacter("c")')
    quickRigUI.createHikSkeleton(char, {
        "NeckCount": 1, "ShoulderCount": 1, "SpineCount": 3, "WantIndexFinger": 1,
        "WantMiddleFinger": 1, "WantRingFinger": 1, "WantPinkyFinger": 1,
        "WantThumb": 1, "WantHipsTranslation": 1})
    quickRigUI.hikCreateControlRig(char)
    # Its source is its control rig (the character panel's "Control Rig"): the solver
    # reads the controls and poses the skeleton. A character set as its own source
    # retargets onto itself, and its controls move nothing.
    mel.eval('hikSetCurrentCharacter("c"); hikUpdateCharacterList(); hikSetRigInput("c");')
    joints = cmds.ls(type="joint")
    skeleton = [j for j in joints if cmds.listConnections(j, type="HIKState2SK")
                or cmds.listConnections(j, type="HIKCharacterNode")]
    box = cmds.exactWorldBoundingBox(skeleton)
    body = cmds.polyCube(name="body", width=box[3] - box[0], height=box[4] - box[1],
                         depth=20, subdivisionsX=20, subdivisionsY=20, subdivisionsZ=2)[0]
    cmds.xform(body, worldSpace=True, translation=((box[0] + box[3]) / 2, (box[1] + box[4]) / 2, 0))
    cmds.makeIdentity(body, apply=True, translate=True)
    cmds.delete(body, constructionHistory=True)
    bind(skeleton, body)
    effectors = {leaf(n): n for n in cmds.ls(type="hikIKEffector")}
    controls = []
    for name, delta in (("c_Ctrl_LeftWristEffector", (10, 25, 15)),
                        ("c_Ctrl_RightAnkleEffector", (0, 20, 20)),
                        ("c_Ctrl_HipsEffector", (5, -8, 0))):
        node = effectors.get(name)
        if not node:
            continue
        controls.append(node)
        base = cmds.getAttr(node + ".translate")[0]
        for axis, b, d in zip("XYZ", base, delta):
            key(node, "translate" + axis, (b, b + d, b - d / 2.0))

    def stood(frame):
        cmds.currentTime(frame)
        return [cmds.xform(j, query=True, worldSpace=True, translation=True) for j in skeleton]

    rest, posed = stood(1), stood(12)
    moved = sum(1 for one, two in zip(rest, posed) if max(abs(a - b) for a, b in zip(one, two)) > 1e-3)
    cmds.currentTime(1)
    if not moved:  # the fixture's own proof: a rig whose controls move nothing tests nothing
        raise RuntimeError("the HumanIK control rig does not drive its skeleton")
    return {"controls": controls, "note": f"{len(skeleton)} joints ({moved} moved by the rig), {len(controls)} keyed effectors"}


# ---------------------------------------------------------------- rigs
def _tube(mode_index):
    import mayatk as mtk

    curve = cmds.curve(ep=[(0, 0, 0), (20, 10, 0), (40, 0, 10), (60, -10, 0)], d=3)
    tube = mtk.CurveToTube.create(curve, output_type="polygon", radius=1.5,
                                  path_divisions=6, caps=False)[0]
    mode = mtk.TubeRig.MODES[mode_index]
    mtk.TubeRig.for_build(tube).build(
        mode.strategy, enable_stretch=True, enable_squash=True, enable_volume=True,
        enable_auto_bend=mode.enable_auto_bend, enable_twist=mode.enable_twist)
    cmds.delete(curve)
    controls = [c for c in cmds.ls("*_CTRL", type="transform")]
    return controls


def _key_controls(controls, moves):
    """Key each control's keyable translate/rotate through *moves* (deltas)."""
    keyed = []
    for i, control in enumerate(controls):
        for attr, d1, d2 in moves[i % len(moves)]:
            plug = f"{control}.{attr}"
            if not cmds.objExists(plug) or cmds.getAttr(plug, lock=True):
                continue
            if cmds.listConnections(plug, source=True, destination=False):
                continue
            base = cmds.getAttr(plug)
            key(control, attr, (base, base + d1, base + d2))
            keyed.append(plug)
    return keyed


TUBE_MOVES = [
    [("translateY", 8, -4), ("translateZ", 5, 3)],
    [("translateY", -5, 6), ("rotateZ", 25, -15)],
    [("translateX", 3, -3), ("translateZ", -6, 4)],
]


def fx_tube_spline():
    controls = _tube(0)
    keyed = _key_controls(controls, TUBE_MOVES)
    return {"controls": controls, "note": f"{len(keyed)} keyed plugs"}


def fx_tube_docked():
    """A hose docked as a production module docks its hoses: 4 m from the
    origin under a turned, keyed group, each end constrained to a connector,
    its controls unkeyed. Its scene holds a second group of the same names
    (another configuration of the assembly), a hose of its own in it."""
    import mayatk as mtk

    controls = []
    for side, (turn, x) in {"bay_a": (35, 400), "bay_b": (-20, 480)}.items():
        curve = cmds.curve(ep=[(0, 0, 0), (6, 8, 2), (14, 12, -2), (20, 6, 0)], d=3)
        tube = mtk.CurveToTube.create(curve, output_type="polygon", radius=0.6, path_divisions=6, caps=False)[0]
        cmds.delete(curve)
        cmds.group(cmds.group(tube, name="hoses"), name=side)
        dock = f"|{side}|hoses"
        tube = cmds.listRelatives(dock, children=True, fullPath=True)[0]
        rig = f"{side}_hose"
        mtk.TubeRig.for_build(tube, rig_name=rig).build(
            "spline", enable_stretch=True, enable_squash=True, enable_volume=True)
        plugs = []
        for end, at in (("start", (0, 0, 0)), ("end", (20, 6, 0))):
            plug = cmds.parent(cmds.spaceLocator(name=f"{side}_{end}_plug")[0], dock)[0]
            cmds.xform(plug, worldSpace=True, translation=at)
            plugs.append(plug)
        skin = cmds.ls(cmds.listHistory(tube), type="skinCluster")[0]
        chain = cmds.skinCluster(skin, query=True, influence=True)
        cmds.select([chain[0]] + plugs)
        mtk.TubeRig.constrain_ends_from_selection("spline")
        cmds.select(clear=True)
        cmds.rename(tube, "hose")
        cmds.xform(side, worldSpace=True, translation=(x, 100, 60), rotation=(0, turn, 0))
        key(side, "rotateY", (turn, turn + 15, turn - 10))
        key(plugs[1], "translateY", (6, 14, 3))
        controls += plugs + cmds.ls(f"{rig}*_CTRL", type="transform")
    return {"controls": controls, "note": f"{len(controls)} controls and connectors, {len(chain)} joints a hose"}


def fx_tube_anchor():
    controls = _tube(1)
    keyed = _key_controls(controls, TUBE_MOVES)
    return {"controls": controls, "note": f"{len(keyed)} keyed plugs"}


def fx_tube_fk():
    controls = _tube(2)
    keyed = _key_controls(controls, [[("rotateZ", 20, -15), ("rotateY", 10, 5)]])
    return {"controls": controls, "note": f"{len(keyed)} keyed plugs"}


def fx_telescope():
    from mayatk import TelescopeRig

    base = cmds.spaceLocator(n="base_loc")[0]
    end = cmds.spaceLocator(n="end_loc")[0]
    cmds.xform(end, ws=True, t=(0, 10, 0))
    segments = []
    for i in range(3):
        seg = cmds.polyCube(n=f"seg{i + 1}")[0]
        cmds.xform(seg, ws=True, t=(0, 1 + i * 2, 0))
        segments.append(seg)
    TelescopeRig().setup_telescope_rig(base, end, segments, collapsed_distance=2.0)
    key(end, "translateY", (10, 16, 5))
    key(end, "translateX", (0, 6, -3))
    key(base, "translateZ", (0, 2, -4))
    return {"controls": [base, end]}


def fx_articulated():
    sys.path.insert(0, os.path.join(WORKSPACE, "mayatk", "tests"))
    import test_articulated_rig as tar
    from mayatk import ArticulatedRig

    arm = tar.build_arm()
    plan = ArticulatedRig.analyze(arm)
    rig = ArticulatedRig.create(plan["links"], plan["joints"])
    controls = [c for c in cmds.ls("*_CTRL", "*CTRL*", type="transform")]
    controls = sorted(set(controls))
    keyed = _key_controls(controls, [[("rotateX", 15, -10), ("rotateY", 20, -20),
                                      ("rotateZ", 12, -18), ("translateY", 2, -1)]])
    end = getattr(rig, "end_control", None)
    return {"controls": controls, "note": f"{len(keyed)} keyed plugs; end={end}"}


def fx_wheel():
    from mayatk import WheelRig

    control = cmds.polyCube(n="Car")[0]
    w1 = cmds.polyCylinder(n="Wheel1", axis=(1, 0, 0))[0]
    w2 = cmds.polyCylinder(n="Wheel2", axis=(1, 0, 0))[0]
    cmds.xform(w1, translation=[2, 0, 0], worldSpace=True)
    cmds.xform(w2, translation=[-2, 0, 0], worldSpace=True)
    cmds.xform(w2, rotation=[0, 180, 0], worldSpace=True)
    cmds.parent(w1, w2, control)
    rig = WheelRig(control, [w1, w2], rig_name="car_rig")
    rig.rig_rotation(movement_axis="translateZ", wheel_height=2.0, wheels=[w1, w2])
    key(control, "translateZ", (0, 9, -4))
    return {"controls": [control]}


def fx_constraints():
    """The stock constraint kinds, an RP IK arm, a driven key, a direct wire,
    an expression and a utility chain: what a hand-built prop rig is made of."""
    arm = chain(["ik0", "ik1", "ik2"], [(0, 10, 0), (5, 10, -1), (10, 10, 0)])
    bind(arm, _box_between("arm_skin", (0, 10, 0), (10, 10, 0)))
    handle = cmds.ikHandle(startJoint=arm[0], endEffector=arm[2], solver="ikRPsolver", name="arm_IK")[0]
    hand = cmds.circle(name="hand_CTRL", normal=(1, 0, 0), radius=2)[0]
    cmds.xform(hand, worldSpace=True, translation=(10, 10, 0))
    pole = cmds.spaceLocator(name="pole_CTRL")[0]
    cmds.xform(pole, worldSpace=True, translation=(5, 10, -8))
    cmds.parent(handle, hand)
    cmds.poleVectorConstraint(pole, handle)
    cmds.orientConstraint(hand, arm[2], maintainOffset=True)

    main = cmds.circle(name="main_CTRL", normal=(0, 1, 0), radius=4)[0]
    cmds.addAttr(main, longName="follow", attributeType="double", min=0, max=1, defaultValue=0, keyable=True)
    cmds.addAttr(main, longName="spin", attributeType="double", keyable=True)
    a = cmds.spaceLocator(name="spaceA")[0]
    b = cmds.spaceLocator(name="spaceB")[0]
    cmds.xform(a, worldSpace=True, translation=(-6, 2, 0))
    cmds.xform(b, worldSpace=True, translation=(-6, 8, 4), rotation=(0, 60, 0))
    box = cmds.polyCube(name="follower")[0]
    cmds.xform(box, worldSpace=True, translation=(-8, 4, 1))
    pc = cmds.parentConstraint(a, b, box, maintainOffset=True)[0]
    rev = cmds.createNode("reverse", name="follow_REV")
    cmds.connectAttr(main + ".follow", f"{pc}.{b}W1")
    cmds.connectAttr(main + ".follow", rev + ".inputX")
    cmds.connectAttr(rev + ".outputX", f"{pc}.{a}W0")

    aimed = cmds.polyCone(name="aimer", axis=(1, 0, 0))[0]
    cmds.xform(aimed, worldSpace=True, translation=(-6, 14, 0))
    cmds.aimConstraint(hand, aimed, aimVector=(1, 0, 0), upVector=(0, 1, 0), worldUpType="scene")
    pointed = cmds.polySphere(name="pointer", radius=0.5)[0]
    cmds.pointConstraint(hand, pole, pointed)
    scaled = cmds.polyCube(name="scaler")[0]
    cmds.xform(scaled, worldSpace=True, translation=(-12, 0, 0))
    cmds.scaleConstraint(main, scaled)

    driven = cmds.polyCube(name="door")[0]
    cmds.xform(driven, worldSpace=True, translation=(0, 0, 8))
    cmds.setDrivenKeyframe(driven + ".rotateY", currentDriver=main + ".translateX", driverValue=0, value=0)
    cmds.setDrivenKeyframe(driven + ".rotateY", currentDriver=main + ".translateX", driverValue=5, value=90)
    wired = cmds.polyCube(name="wired")[0]
    cmds.xform(wired, worldSpace=True, translation=(4, 0, 8))
    cmds.connectAttr(main + ".spin", wired + ".rotateZ")
    gear = cmds.polyCylinder(name="gear")[0]
    cmds.xform(gear, worldSpace=True, translation=(8, 0, 8))
    md = cmds.createNode("multiplyDivide", name="gear_MD")
    cmds.setAttr(md + ".input2X", -2.5)
    cmds.connectAttr(main + ".spin", md + ".input1X")
    cmds.connectAttr(md + ".outputX", gear + ".rotateY")
    bob = cmds.polySphere(name="bobber")[0]
    cmds.xform(bob, worldSpace=True, translation=(12, 0, 8))
    cmds.expression(name="bob_EXP", string=f"{bob}.translateY = sin({main}.spin * 0.05) * 3 + {main}.translateX;")

    key(hand, "translateY", (10, 14, 7))
    key(hand, "translateX", (10, 8, 6))
    key(hand, "rotateX", (0, 40, -30))
    key(pole, "translateY", (10, 16, 4))
    key(main, "follow", (0, 1, 0.35))
    key(main, "spin", (0, 120, -45))
    key(main, "translateX", (0, 5, 2))
    key(main, "scaleY", (1, 2, 0.5))
    key(a, "rotateZ", (0, 45, 90))
    key(b, "translateY", (8, 11, 6))
    return {"controls": [hand, pole, main, a, b]}


def fx_frozen():
    """Controls as a rigger leaves them: moved into place, then frozen, so each one's
    translate reads zero and its place stands in its pivots. One at the scene's root and
    one under a turned group; each one's own translate drives a turn, by a wire through a
    multiply and by a driven key."""
    slide = cmds.circle(name="slide_CTRL", normal=(0, 0, 1), radius=1)[0]
    cmds.xform(slide, worldSpace=True, translation=(6, 12, -3))
    panel = cmds.group(empty=True, name="panel_GRP")
    cmds.xform(panel, worldSpace=True, translation=(-4, 5, 2), rotation=(0, 30, 0))
    knob = cmds.parent(cmds.circle(name="knob_CTRL", normal=(0, 0, 1), radius=1)[0], panel, relative=True)[0]
    cmds.xform(knob, objectSpace=True, translation=(3, 2, 1))
    for control in (slide, knob):
        cmds.delete(control, constructionHistory=True)
        cmds.makeIdentity(control, apply=True, translate=True, rotate=True, scale=True)
    dial = cmds.polyCylinder(name="dial")[0]
    cmds.xform(dial, worldSpace=True, translation=(0, 0, 6))
    turn = cmds.createNode("multiplyDivide", name="dial_MD")
    cmds.setAttr(turn + ".input2X", 9)
    cmds.connectAttr(slide + ".translateY", turn + ".input1X")
    cmds.connectAttr(turn + ".outputX", dial + ".rotateY")
    lid = cmds.polyCube(name="lid")[0]
    cmds.xform(lid, worldSpace=True, translation=(4, 0, 6))
    cmds.setDrivenKeyframe(lid + ".rotateX", currentDriver=knob + ".translateX", driverValue=0, value=0)
    cmds.setDrivenKeyframe(lid + ".rotateX", currentDriver=knob + ".translateX", driverValue=4, value=60)
    key(slide, "translateY", (0, 4, -2))
    key(knob, "translateX", (0, 4, 1))
    return {"controls": [slide, knob]}


def fx_aimed_light():
    """A spot light an aim constraint keeps on a keyed target: a rig whose
    driven node arrives as a light."""
    shape = cmds.spotLight(name="spot_LGT")
    light = cmds.listRelatives(cmds.ls(shape, long=True)[0], parent=True, fullPath=True)[0]
    cmds.xform(light, worldSpace=True, translation=(0, 10, 10))
    target = cmds.spaceLocator(name="look_CTRL")[0]
    cmds.aimConstraint(target, light, aimVector=(0, 0, -1), upVector=(0, 1, 0), worldUpType="scene")
    key(target, "translateX", (0, 8, -6))
    key(target, "translateY", (0, 3, 1))
    return {"controls": [target]}


def fx_shadow():
    """A Shadow Rig: a ground plane an expression keeps under a keyed caster,
    turned away from its source."""
    from mayatk import ShadowRig

    project = os.path.join(WORK["out"], "shadow_project")
    ptk.Workspace.create(project)
    cmds.workspace(project, openWorkspace=True)
    cart = cmds.polyCube(name="cart", width=2, height=1, depth=3)[0]
    cmds.xform(cart, worldSpace=True, translation=(0, 2, 0))
    ShadowRig.create([cart], light_pos=(5, 10, 5), texture_res=32)
    key(cart, "translateX", (0, 6, -3))
    key(cart, "translateY", (2, 4, 1))
    return {"controls": [cart]}


def fx_switch():
    """Limbs an IK takes by a share, their joints keyed under it: none of it, all of it,
    keyed across, and by a control's attribute (that one bends a mesh)."""
    control = cmds.circle(name="switch_ctl", radius=2, constructionHistory=False)[0]
    cmds.addAttr(control, longName="ikFk", attributeType="double", min=0, max=1, keyable=True)
    key(control, "ikFk", (0, 0.3, 1))
    for i, how in enumerate(("off", "whole", "keyed", "driven")):
        z = 6 * i
        points = [(0, 0, z), (4, 0, z + 0.6), (8, 0, z), (10, 0, z)]
        joints = chain([f"{how}_j{k}" for k in range(4)], points)
        if how == "driven":
            box = _box_between("limb", points[0], points[3])
            bind(joints[:3], box)
        for joint, turns in zip(joints, ((10, 20, 5), (0, -35, 15), (5, 5, 30))):
            for axis, turn in zip("XYZ", turns):
                key(joint, "rotate" + axis, (turn, 0.5 * turn), (1, 24))
        handle = cmds.ikHandle(name=f"{how}_ik", startJoint=joints[0], endEffector=joints[2], solver="ikRPsolver")[0]
        pole = cmds.spaceLocator(name=f"{how}_pole")[0]
        cmds.xform(pole, worldSpace=True, translation=(4, 0, z + 6))
        cmds.poleVectorConstraint(pole, handle)
        key(handle, "translateX", (6, 7, 5))
        key(handle, "translateY", (0, 2, 3))
        if how == "keyed":
            key(handle, "ikBlend", (1, 0.4, 0))
        elif how == "driven":
            cmds.connectAttr(control + ".ikFk", handle + ".ikBlend")
        else:
            cmds.setAttr(handle + ".ikBlend", float(how == "whole"))
    return {"controls": [control]}


def fx_weights():
    """Constraints whose strength is keyed: two weights one over the other, one weight a key
    or a control's attribute takes to none, and a node with keys of its own beneath."""
    lead, other = cmds.spaceLocator(name="lead")[0], cmds.spaceLocator(name="other")[0]
    key(lead, "translateY", (4, 6, 3))
    key(lead, "rotateZ", (0, 40, 20))
    cmds.xform(other, translation=(5, 0, 2), rotation=(0, 0, 60))
    control = cmds.circle(name="weights_ctl", radius=2, constructionHistory=False)[0]
    cmds.addAttr(control, longName="follow", attributeType="double", min=0, max=1, defaultValue=1, keyable=True)
    key(control, "follow", (1, 0, 1))
    makes = {"point": cmds.pointConstraint, "orient": cmds.orientConstraint, "parent": cmds.parentConstraint, "aim": cmds.aimConstraint}

    def held(name, z, kind, *targets):
        box = cmds.polyCube(name=name, constructionHistory=False)[0]
        cmds.xform(box, translation=(-3, 1, z), rotation=(10, 20, 30))
        made = makes[kind](*targets, box, maintainOffset=kind != "aim")[0]
        return made, makes[kind](made, query=True, weightAliasList=True)

    for i, kind in enumerate(makes):
        made, weights = held(f"switched_{kind}", 4 * i, kind, lead, other)
        key(made, weights[0], (1, 0, 0.25))
        key(made, weights[1], (0, 1, 0.75))
        # Made where its lead stands otherwise than at the first frame, and led by one that moves:
        # let go, it goes back to where it stood then, so a letting go that is lost is seen.
        cmds.currentTime(24)
        made, weights = held(f"let_go_{kind}", 4 * i + 20, kind, lead)
        cmds.connectAttr(f"{control}.follow", f"{made}.{weights[0]}")
        cmds.currentTime(1)
    for i, kind in enumerate(("point", "orient")):
        box = cmds.polyCube(name=f"mixed_{kind}", constructionHistory=False)[0]
        cmds.xform(box, translation=(-8, 0, 4 * i))
        # About the one axis its target turns about: Maya mixes other turns angle by angle.
        channel = {"point": "translateX", "orient": "rotateZ"}[kind]
        key(box, channel, (-8, -6, -9) if kind == "point" else (0, 30, 60))
        makes[kind](other, box)
        key(box, {"point": "blendPoint1", "orient": "blendOrient1"}[kind], (0, 1, 1))
    return {"controls": [control]}


def _box_between(name, a, b, thick=1.2):
    length = math.dist(a, b)
    box = cmds.polyCube(name=name, width=length, height=thick, depth=thick, subdivisionsX=12)[0]
    cmds.xform(box, worldSpace=True, translation=[(x + y) / 2.0 for x, y in zip(a, b)])
    cmds.makeIdentity(box, apply=True, translate=True)
    cmds.delete(box, constructionHistory=True)
    return box


FIXTURES = {
    "chain": fx_chain, "branch": fx_branch, "orders": fx_orders, "scaled": fx_scaled,
    "grouped": fx_grouped, "g_pivot": fx_g_pivot, "g_nopivot": fx_g_nopivot,
    "g_uniform": fx_g_uniform, "nested_after": fx_nested_after,
    "nested_before": fx_nested_before, "nested_mirror": fx_nested_mirror,
    "nested_late": fx_nested_late, "nested_nonuniform": fx_nested_nonuniform,
    "g_scale_keyed": fx_g_scale_keyed, "ssc_off": fx_ssc_off, "root_free": fx_root_free, "g_nonuniform": fx_g_nonuniform,
    "g_nonuniform_norot": fx_g_nonuniform_norot,
    "g_nonuniform_noskin": fx_g_nonuniform_noskin, "g_pivot_noskin": fx_g_pivot_noskin, "interleaved": fx_interleaved, "rigid": fx_rigid,
    "interleaved_scaled": fx_interleaved_scaled, "bind_scaled_joint": fx_bind_scaled_joint,
    "lone_joints": fx_lone_joints, "mesh_xform": fx_mesh_xform,
    "bindpose": fx_bindpose, "static_pose": fx_static_pose, "dqs": fx_dqs,
    "multi_skin": fx_multi_skin, "blendshape": fx_blendshape, "no_skin": fx_no_skin,
    "namespace": fx_namespace, "twins": fx_twins, "keys": fx_keys, "hik": fx_hik,
    "tube_spline": fx_tube_spline, "tube_docked": fx_tube_docked, "tube_anchor": fx_tube_anchor, "tube_fk": fx_tube_fk,
    "telescope": fx_telescope, "articulated": fx_articulated, "wheel": fx_wheel,
    "constraints": fx_constraints, "frozen": fx_frozen, "aimed_light": fx_aimed_light, "shadow": fx_shadow,
    "switch": fx_switch, "weights": fx_weights,
}
RIGS = {"hik", "tube_spline", "tube_docked", "tube_anchor", "tube_fk", "telescope", "articulated",
        "wheel", "constraints", "frozen", "aimed_light", "shadow", "switch", "weights"}

