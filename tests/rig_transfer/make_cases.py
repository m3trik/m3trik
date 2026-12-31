#!/usr/bin/python
# coding=utf-8
"""Cases for ``blendertk/tests/test_maya_scene_trip.py``, made in a mayapy of their own.

    mayapy make_cases.py <folder> [case ...]

Each :func:`case` builds a scene; Maya saves it, opens it again as anyone would, plays it, and this
writes ``<name>.ma.gz`` and ``<name>.json.gz`` to *folder*: where every node a person sees stands,
where the points of its meshes are, and what the plugs it names say, at its frames, and after a hand
moved each of its controls. Put into ``pythontk/tests/fixtures`` with a row of ``SCENES``, that is a
case. The scenes here are the whole rigs, whose parts hang on each other; a fault found in one is
better cut down to a case of its own.
"""

import gzip
import itertools
import json
import math
import os
import sys

import maya.standalone

maya.standalone.initialize(name="python")
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), *[os.pardir] * 3, "pythontk")))

import maya.api.OpenMaya as om  # noqa: E402
import pythontk as ptk  # noqa: E402
from maya import cmds  # noqa: E402

CASES = {}
#: What of a scene stands for no thing a person sees: what works it out, by its kind or its shape's, and Maya's cameras.
WORKS = ("constraint", "ikHandle", "ikEffector", "baseLattice")
CAMERAS = ("persp", "top", "front", "side")


#: Where the files are made, and those the scene at hand is.
FOLDER, BESIDE = [], []


def case(frames=(1, 5, 8.5, 12, 17, 20.5, 24), moved=(), plugs=(), points=()):
    """A scene, by its function's name: *frames* it is looked at, *moved* the channels a hand moves at the
    first, where a node stands or a number of its own, each with by how much, *plugs* read as well, *points*
    the meshes and curves whose points are held too."""

    def wrap(make):
        CASES[f"ma_{make.__name__}"] = make, frames, moved, plugs, points
        return make

    return wrap


# --------------------------------------------------------------------- what a rig is made with
def group(name, under=None, **attrs):
    node = cmds.group(empty=True, name=name, **({"parent": under} if under else {}))
    return setting(node, **attrs)


def setting(node, **attrs):
    for attr, value in attrs.items():
        cmds.setAttr(f"{node}.{attr}", *(value if isinstance(value, (tuple, list)) else (value,)))
    return node


def control(name, under, at=(0, 0, 0), size=1.5, normal=(0, 1, 0), turn=(0, 0, 0)):
    """A curve a person moves, in a group that stands where it rests."""
    home = group(f"{name}_home", under)
    cmds.xform(home, worldSpace=True, translation=at)
    cmds.setAttr(f"{home}.rotate", *turn)
    node = cmds.circle(name=name, radius=size, normal=normal, constructionHistory=False)[0]
    return cmds.parent(node, home, relative=True)[0]


def keys(node, attr, values, **tangents):
    for frame, value in values.items():
        cmds.setKeyframe(node, attribute=attr, time=frame, value=value, **tangents)


def box(name, under=None, at=(0, 0, 0), width=1, height=1, depth=1, **attrs):
    node = cmds.polyCube(name=name, width=width, height=height, depth=depth, constructionHistory=False)[0]
    if under:
        cmds.parent(node, under, relative=True)
    return setting(node, translate=at, **attrs)


def chain(names, places, under=None):
    """Joints at *places* in the world, each aimed down the chain by X."""
    cmds.select(clear=True)
    for name, place in zip(names, places):
        cmds.joint(name=name, position=place)
    cmds.joint(names[0], edit=True, orientJoint="xyz", secondaryAxisOrient="yup", children=True, zeroScaleOrient=True)
    setting(names[-1], jointOrient=(0, 0, 0))
    if under:
        cmds.parent(names[0], under)
    return list(names)


def wired(node_type, name, **inputs):
    """A node of *node_type* whose *inputs* are plugs, or numbers."""
    node = cmds.createNode(node_type, name=name, skipSelect=True)
    for attr, value in inputs.items():
        attr = attr.replace("__", ".")
        if isinstance(value, str):
            cmds.connectAttr(value, f"{node}.{attr}")
        else:
            cmds.setAttr(f"{node}.{attr}", *(value if isinstance(value, (tuple, list)) else (value,)))
    return node


def driven(plug, by, points, tangent="spline"):
    for at, value in points:
        cmds.setDrivenKeyframe(plug, currentDriver=by, driverValue=at, value=value, inTangentType=tangent, outTangentType=tangent)


def given(node, name, value=0.0, least=None, most=None, **more):
    cmds.addAttr(node, longName=name, attributeType=more.pop("kind", "double"), defaultValue=value, keyable=True, **({"minValue": least} if least is not None else {}), **({"maxValue": most} if most is not None else {}), **more)
    return f"{node}.{name}"


# --------------------------------------------------------------------- the whole rigs
def matrix(node):
    """Where *node* stands and how it is turned; how it is sized stays with it."""
    held = om.MTransformationMatrix(om.MMatrix(cmds.xform(node, query=True, worldSpace=True, matrix=True)))
    return held.setScale((1, 1, 1), om.MSpace.kTransform).setShear((0, 0, 0), om.MSpace.kTransform).asMatrix()


def homes(name, side, lead, over=None):
    """A control of one side of a body, resting as the joint *lead* does in *over*, or in the body: both
    sides by the numbers of the left, for the right is it in a mirror."""
    home = group(f"{side}_{name}_home", f"{side}_{over}" if over else f"{side}_side")
    cmds.xform(home, matrix=list(matrix(f"l_{lead}") * (matrix(f"l_{over}") if over else om.MMatrix()).inverse()))
    node = cmds.circle(name=f"{side}_{name}", radius=6, normal=(1, 0, 0), constructionHistory=False)[0]
    return cmds.parent(node, home, relative=True)[0]


def spine():
    """A back of five joints along a curve three controls bend, by clusters, that stretches with it."""
    hips, waist, chest = (control(name, "main", at, size) for name, at, size in (("hips", (0, 100, 0), 16), ("waist", (0, 119, 3), 13), ("chest", (0, 138, 0), 15)))
    cmds.pointConstraint(hips, chest, "waist_home", maintainOffset=True)
    cmds.select(clear=True)
    for at, z in enumerate((0, 1.6, 2.4, 1.6, 0)):
        cmds.joint(name=f"spine{at}", position=(0, 100 + 9.5 * at, z))
    cmds.joint("spine0", edit=True, orientJoint="xyz", secondaryAxisOrient="zup", children=True, zeroScaleOrient=True)
    cmds.parent("spine0", "bones")
    line = cmds.curve(name="spine_line", degree=3, point=[(0, 100, 0), (0, 108, 2), (0, 119, 3), (0, 130, 2), (0, 138, 0)])
    cmds.parent(line, "works")
    for lead, cvs in ((hips, "0:1"), (waist, "2"), (chest, "3:4")):
        handle = cmds.cluster(f"{line}.cv[{cvs}]", name=f"{lead}_pull")[1]
        cmds.parent(handle, lead)
    ik = cmds.ikHandle(name="spine_ik", solver="ikSplineSolver", startJoint="spine0", endEffector="spine4", curve=line, createCurve=False, parentCurve=False, rootOnCurve=True)[0]
    cmds.parent(ik, "works")
    setting(ik, dTwistControlEnable=True, dWorldUpType=4, dForwardAxis=0, dWorldUpAxis=0, dWorldUpVector=(0, 0, 1), dWorldUpVectorEnd=(0, 0, 1))
    cmds.connectAttr(f"{hips}.worldMatrix[0]", f"{ik}.dWorldUpMatrix")
    cmds.connectAttr(f"{chest}.worldMatrix[0]", f"{ik}.dWorldUpMatrixEnd")
    long = wired("curveInfo", "spine_long", inputCurve=f"{cmds.listRelatives(line, shapes=True)[0]}.worldSpace[0]")
    share = wired("multiplyDivide", "spine_share", operation=2, input1X=f"{long}.arcLength", input2X=cmds.getAttr(f"{long}.arcLength"))
    for at in range(4):
        cmds.connectAttr(f"{share}.outputX", f"spine{at}.scaleX")
    pelvis = cmds.joint("bones", name="pelvis", position=(0, 98, 0))
    cmds.parentConstraint(hips, pelvis, maintainOffset=True)
    head = control("face", "chest", (0, 158, 0), 11)
    cmds.select("spine4")
    cmds.joint(name="neck", position=(0, 146, 0))
    cmds.joint(name="head", position=(0, 156, 1))
    cmds.joint("neck", edit=True, orientJoint="xyz", secondaryAxisOrient="zup", children=True, zeroScaleOrient=True)
    cmds.orientConstraint(head, "head", maintainOffset=True)


def skeleton(size):
    """The joints of both sides: the left's, and the right's as Maya mirrors them by behavior."""
    cmds.select("spine4")
    cmds.joint(name="l_collar", position=(4, 139, 1))
    for name, at in (("l_arm0", (17, 139, 0)), ("l_arm1", (42, 139, -3)), ("l_arm2", (66, 139, 0)), ("l_arm3", (75, 139, 0))):
        cmds.joint(name=name, position=at)
    cmds.joint("l_collar", edit=True, orientJoint="xyz", secondaryAxisOrient="yup", children=True, zeroScaleOrient=True)
    cmds.setAttr("l_arm3.jointOrient", 0, 0, 0)
    over = group("l_leg_size", "pelvis")
    cmds.select(over)
    for name, at in (("l_leg0", (9, 95, 0)), ("l_leg1", (9, 53, 4)), ("l_leg2", (9, 10, 0)), ("l_leg3", (9, 3, 9)), ("l_leg4", (9, 3, 16))):
        cmds.joint(name=name, position=at)
    cmds.joint("l_leg0", edit=True, orientJoint="xyz", secondaryAxisOrient="zup", children=True, zeroScaleOrient=True)
    cmds.setAttr("l_leg4.jointOrient", 0, 0, 0)
    for top in ("l_collar", "l_leg0"):
        cmds.mirrorJoint(top, mirrorYZ=True, mirrorBehavior=True, searchReplace=("l_", "r_"))
    cmds.parent("r_leg0", "pelvis")
    # the leg an IK bends alone, and the arm it does, beside the one that is bound
    for side in "lr":
        cmds.duplicate(f"{side}_arm0", name=f"{side}_reach0", renameChildren=True)
        kids = cmds.listRelatives(f"{side}_reach0", allDescendents=True, fullPath=True)
        for at, kid in sorted(enumerate(sorted(kids, key=len), 1), reverse=True):
            cmds.rename(kid, f"{side}_reach{at}")
        cmds.parent(f"{side}_reach0", f"{side}_collar")
    setting("l_leg_size", scale=size)


def arm(side):
    """An arm: three controls that turn it, a hand it reaches for in one of two spaces, for the right of three (the
    left hand's too), bent toward a pole and stretched past its length; a switch between the two."""
    cmds.parentConstraint(f"{side}_collar", group(f"{side}_fk", f"{side}_side"), maintainOffset=True)
    over = None
    for at in range(3):
        node = homes(f"fk{at}", side, f"arm{at}", over)
        if at == 0:
            cmds.parent(f"{side}_fk0_home", f"{side}_fk")
        over = f"fk{at}"
        assert node == f"{side}_fk{at}"
    hand, pole = homes("hand", side, "arm2"), homes("elbow", side, "arm1")
    cmds.move(0, 0, -40, f"{side}_elbow_home", relative=True, worldSpace=True)
    switch = given(hand, "ik", 1.0, 0.0, 1.0)
    overs = ("main", "chest", "l_arm2")[: 3 if side == "r" else 2]
    space = given(hand, "space", 0, kind="enum", enumName=":".join(overs))
    # the space it is in
    spaces = [cmds.spaceLocator(name=f"{side}_hand_in_{name}")[0] for name in overs]
    for node, over in zip(spaces, overs):
        cmds.matchTransform(node, f"{side}_arm2")
        cmds.parent(node, over)
    held = cmds.parentConstraint(*spaces, f"{side}_hand_home", maintainOffset=True)[0]
    for at, weight in enumerate(cmds.parentConstraint(held, query=True, weightAliasList=True)):
        driven(f"{held}.{weight}", space, [(way, float(way == at)) for way in range(len(overs))], "linear")
    # the reach, and its stretch
    ik = cmds.ikHandle(name=f"{side}_arm_ik", solver="ikRPsolver", startJoint=f"{side}_reach0", endEffector=f"{side}_reach2")[0]
    cmds.parent(ik, "works")
    cmds.pointConstraint(hand, ik)
    cmds.poleVectorConstraint(pole, ik)
    root = group(f"{side}_arm_root", f"{side}_collar")
    cmds.matchTransform(root, f"{side}_reach0", position=True)
    far = wired("distanceBetween", f"{side}_arm_far", inMatrix1=f"{root}.worldMatrix[0]", inMatrix2=f"{hand}.worldMatrix[0]")
    long = sum(abs(cmds.getAttr(f"{side}_reach{at}.translateX")) for at in (1, 2))
    past = wired("multiplyDivide", f"{side}_arm_past", operation=2, input1X=f"{far}.distance", input2X=long)
    pull = wired("condition", f"{side}_arm_pull", operation=2, firstTerm=f"{far}.distance", secondTerm=long, colorIfTrueR=f"{past}.outputX", colorIfFalseR=1.0)
    for at in (1, 2):
        rest = cmds.getAttr(f"{side}_reach{at}.translateX")
        grown = wired("multDoubleLinear", f"{side}_arm_grown{at}", input1=f"{pull}.outColorR", input2=rest)
        cmds.connectAttr(f"{grown}.output", f"{side}_reach{at}.translateX")
        mix = wired("blendTwoAttr", f"{side}_arm_long{at}", attributesBlender=switch)
        cmds.setAttr(f"{mix}.input[0]", rest)
        cmds.connectAttr(f"{side}_reach{at}.translateX", f"{mix}.input[1]")
        cmds.connectAttr(f"{mix}.output", f"{side}_arm{at}.translateX")
    # which of the two it goes by
    back = wired("reverse", f"{side}_arm_back", inputX=switch)
    for at in range(3):
        led = cmds.orientConstraint(f"{side}_fk{at}", f"{side}_reach{at}" if at < 2 else hand, f"{side}_arm{at}", maintainOffset=True)[0]
        cmds.setAttr(f"{led}.interpType", 2)
        for source, weight in zip((f"{back}.outputX", switch), cmds.orientConstraint(led, query=True, weightAliasList=True)):
            cmds.connectAttr(source, f"{led}.{weight}")
    # half of how the wrist rolls, on a joint of its own
    roll = cmds.duplicate(f"{side}_arm2", name=f"{side}_roll", parentOnly=True)[0]
    cmds.setAttr(f"{roll}.translateX", cmds.getAttr(f"{side}_arm2.translateX") / 2.0)
    away = wired("multMatrix", f"{side}_roll_away")
    cmds.connectAttr(f"{side}_arm2.worldMatrix[0]", f"{away}.matrixIn[0]")
    cmds.connectAttr(f"{side}_arm1.worldInverseMatrix[0]", f"{away}.matrixIn[1]")
    parts = wired("decomposeMatrix", f"{side}_roll_parts", inputMatrix=f"{away}.matrixSum")
    turn = wired("quatToEuler", f"{side}_roll_turn", inputQuatX=f"{parts}.outputQuatX", inputQuatW=f"{parts}.outputQuatW")
    half = wired("multDoubleLinear", f"{side}_roll_half", input1=f"{turn}.outputRotateX", input2=0.5)
    cmds.connectAttr(f"{half}.output", f"{roll}.rotateX")


def leg(side):
    """A leg an IK bends toward a knee, over a foot that rolls about its heel, its ball and its toe."""
    foot, knee = homes("foot", side, "leg2"), homes("knee", side, "leg1")
    cmds.move(0, 0, 45, f"{side}_knee_home", relative=True, worldSpace=True)
    roll, twist = given(foot, "roll", 0.0, -40.0, 80.0), given(foot, "twist", 0.0)
    over = group(f"{side}_sole", foot)
    cmds.xform(over, matrix=list(matrix("l_foot").inverse()))
    was = (0, 0, 0)
    for name, at in (("heel", (9, 0, -4)), ("tip", (9, 0, 16)), ("ball", (9, 3, 9))):
        over = group(f"{side}_{name}", over, translate=[now - then for now, then in zip(at, was)])
        was = at
    driven(f"{side}_heel.rotateX", roll, [(-40, -40), (0, 0)])
    driven(f"{side}_ball.rotateX", roll, [(0, 0), (35, 35), (60, 10)])
    driven(f"{side}_tip.rotateX", roll, [(30, 0), (80, 50)])
    cmds.transformLimits(f"{side}_ball", rotationX=(0, 30), enableRotationX=(True, True))
    for name, first, last, solver, under in (("leg", 0, 2, "ikRPsolver", "ball"), ("sole", 2, 3, "ikSCsolver", "ball"), ("toe", 3, 4, "ikSCsolver", "tip")):
        ik = cmds.ikHandle(name=f"{side}_{name}_ik", solver=solver, startJoint=f"{side}_leg{first}", endEffector=f"{side}_leg{last}")[0]
        cmds.parent(ik, f"{side}_{under}")
    cmds.poleVectorConstraint(knee, f"{side}_leg_ik")
    cmds.connectAttr(twist, f"{side}_leg_ik.twist")


def body():
    """What the joints bend: one mesh, shapes that mend its elbows and knees by how far those are bent, a cluster
    over its belly; a skull in a lattice a cluster pulls."""
    parts = []
    for name, radius, height, place, turn in (
        ("trunk", 11, 44, (0, 119, 0), (0, 0, 0)), ("l_sleeve", 4, 56, (47, 139, -1), (0, 0, 90)), ("r_sleeve", 4, 56, (-47, 139, -1), (0, 0, 90)),
        ("l_boot", 5, 88, (9, 52, 1), (0, 0, 0)), ("r_boot", 5, 88, (-9, 52, 1), (0, 0, 0)),
    ):  # fmt: skip
        part = cmds.polyCylinder(name=name, radius=radius, height=height, subdivisionsAxis=8, subdivisionsHeight=8, constructionHistory=False)[0]
        parts.append(setting(part, translate=place, rotate=turn))
    skin = cmds.polyUnite(*parts, name="skin", constructionHistory=False)[0]
    cmds.polyAutoProjection(f"{skin}.f[*]", constructionHistory=False)
    cmds.delete(skin, constructionHistory=True)
    cmds.parent(skin, "geo")
    mended = []
    for name, spot in (("l_elbow_fix", (42, 139, -3)), ("r_elbow_fix", (-42, 139, -3)), ("l_knee_fix", (9, 53, 4))):
        target = cmds.duplicate(skin, name=name)[0]
        for at in range(cmds.polyEvaluate(target, vertex=True)):
            place = cmds.pointPosition(f"{target}.vtx[{at}]", world=True)
            gap = math.dist(place, spot)
            if gap < 14:
                out = [(p - s) * 0.35 * (1 - gap / 14) for p, s in zip(place, spot)]
                cmds.move(*out, f"{target}.vtx[{at}]", relative=True)
        mended.append(target)
    bones = ["pelvis", *(f"spine{at}" for at in range(5)), "head"]
    bones += [f"{side}_{name}" for side in "lr" for name in ("arm0", "arm1", "arm2", "roll", "leg0", "leg1", "leg2")]
    cmds.skinCluster(*bones, skin, toSelectedBones=True, maximumInfluences=3, dropoffRate=4, name="skin_bend")
    shapes = cmds.blendShape(*mended, skin, name="mends", frontOfChain=True)[0]
    cmds.delete(mended)
    driven(f"{shapes}.l_elbow_fix", "l_arm1.rotateY", [(-100, 1), (0, 0)])
    driven(f"{shapes}.r_elbow_fix", "r_arm1.rotateY", [(-100, 1), (0, 0)])
    bent = wired("remapValue", "l_knee_bent", inputValue="l_leg1.rotateZ", inputMin=0, inputMax=-90)
    cmds.connectAttr(f"{bent}.outValue", f"{shapes}.l_knee_fix")
    paunch = [f"{skin}.vtx[{at}]" for at in range(cmds.polyEvaluate(skin, vertex=True)) if math.dist(cmds.pointPosition(f"{skin}.vtx[{at}]", world=True), (0, 112, 11)) < 12]
    pull, handle = cmds.cluster(*paunch, name="paunch", relative=True)
    cmds.percent(pull, *paunch[::2], value=0.5)
    cmds.parent(handle, "waist")
    control("belly", "waist", (0, 112, 14), 5, (0, 0, 1))
    cmds.connectAttr("belly.translate", f"{handle}.translate")
    skull = cmds.polySphere(name="skull", radius=9, subdivisionsAxis=8, subdivisionsHeight=6, constructionHistory=False)[0]
    setting(skull, translate=(0, 165, 1))
    cmds.parent(skull, "geo")
    cmds.parentConstraint("head", skull, maintainOffset=True)
    _ffd, cage, base = cmds.lattice(skull, divisions=(2, 3, 2), objectCentered=True, name="crown")
    cmds.parent(cage, base, "head")
    control("hat", "face", (0, 176, 1), 6)
    cmds.parent(cmds.cluster(f"{cage}.pt[0:1][2][0:1]", name="hat_pull")[1], "hat")


def spot_of(mesh, place):
    """How far along the map of *mesh* the middle of its face nearest to *place* is."""
    held = om.MFnMesh(om.MSelectionList().add(mesh).getDagPath(0).extendToShape(0))
    face = held.getClosestPoint(om.MPoint(*place), om.MSpace.kWorld)[1]
    corners = [held.getPolygonUV(face, at) for at in range(held.polygonVertexCount(face))]
    return [sum(row) / len(corners) for row in zip(*corners)]


def carried():
    """What it carries: three rivets on its bent skin, a bag that goes from one of them to a hand, what hangs on the
    bag and looks at the face, a hose from its back to the bag, a ram along its leg."""
    shape = cmds.listRelatives("skin", shapes=True, noIntermediate=True)[0]
    hook = group("hook", "geo")
    follicle = cmds.createNode("follicle", name="hookShape", parent=hook)
    cmds.connectAttr(f"{shape}.outMesh", f"{follicle}.inputMesh")
    cmds.connectAttr(f"{shape}.worldMatrix[0]", f"{follicle}.inputWorldMatrix")
    cmds.connectAttr(f"{follicle}.outTranslate", f"{hook}.translate")
    cmds.connectAttr(f"{follicle}.outRotate", f"{hook}.rotate")
    u, v = spot_of("skin", (6, 124, 10))
    setting(follicle, parameterU=u, parameterV=v)
    clasp = cmds.spaceLocator(name="clasp")[0]
    cmds.parent(clasp, "geo")
    ride = cmds.pointOnPolyConstraint("skin", clasp)[0]
    u, v = spot_of("skin", (-6, 122, -10))
    setting(ride, skinU0=u, skinV0=v)
    badge = setting(cmds.polyCube(name="badge", width=4, height=4, depth=1, constructionHistory=False)[0])
    cmds.parent(badge, "geo")
    u, v = spot_of("skin", (-30, 143, -1))
    cmds.setAttr(f"{shape}.quadSplit", 0)
    before = next(each for each in cmds.listRelatives("skin", shapes=True) if cmds.getAttr(f"{each}.intermediateObject"))
    pin = wired("uvPin", "badge_pin", deformedGeometry=f"{shape}.worldMesh[0]", originalGeometry=f"{before}.outMesh")
    cmds.setAttr(f"{pin}.coordinate[0]", u, v)
    cmds.connectAttr(f"{pin}.outputMatrix[0]", f"{badge}.offsetParentMatrix")
    # the bag
    bag = setting(cmds.polyCube(name="bag", width=10, height=12, depth=6, constructionHistory=False)[0], translate=(12, 112, 16))
    cmds.parent(bag, "geo")
    held = cmds.parentConstraint(hook, "l_hand", bag, maintainOffset=True)[0]
    for alias, values in zip(cmds.parentConstraint(held, query=True, weightAliasList=True), ({1: 1, 10: 1, 16: 0}, {1: 0, 10: 0, 16: 1})):
        keys(held, alias, values)
    tag = setting(cmds.polyCone(name="tag", radius=2, height=7, subdivisionsAxis=6, constructionHistory=False)[0], translate=(12, 103, 20))
    cmds.parent(tag, "geo")
    cmds.pointConstraint(bag, tag, maintainOffset=True)
    cmds.aimConstraint("face", tag, aimVector=(0, 1, 0), upVector=(0, 0, 1), worldUpType="objectrotation", worldUpVector=(1, 0, 0), worldUpObject="chest", maintainOffset=False)
    # the hose
    cmds.select(clear=True)
    for at in range(6):
        cmds.joint(name=f"hose{at}", position=(-6 + 3.4 * at, 122 - 1.6 * at, -10 + 4.8 * at))
    cmds.joint("hose0", edit=True, orientJoint="xyz", secondaryAxisOrient="yup", children=True, zeroScaleOrient=True)
    cmds.setAttr("hose5.jointOrient", 0, 0, 0)
    cmds.parent("hose0", "bones")
    line = cmds.curve(name="hose_line", degree=3, point=[(-6 + 17.0 * at / 4, 122 - 8.0 * at / 4, -10 + 24.0 * at / 4) for at in range(5)])
    cmds.parent(line, "works")
    for name, cvs, over in (("hose_from", "0:1", clasp), ("hose_mid", "2", "waist"), ("hose_to", "3:4", bag)):
        cmds.parent(cmds.cluster(f"{line}.cv[{cvs}]", name=name)[1], over)
    ik = cmds.ikHandle(name="hose_ik", solver="ikSplineSolver", startJoint="hose0", endEffector="hose5", curve=line, createCurve=False, parentCurve=False)[0]
    cmds.parent(ik, "works")
    # the ram
    for name, over, at in (("ram", "l_leg0", (14, 84, 2)), ("rod", "l_leg1", (14, 38, 4))):
        node = cmds.polyCylinder(name=name, radius=1.2, height=18, axis=(1, 0, 0), subdivisionsAxis=6, constructionHistory=False)[0]
        cmds.xform(node, worldSpace=True, translation=at)
        cmds.parent(node, over)
    for one, two, over in (("ram", "rod", "l_leg0"), ("rod", "ram", "l_leg1")):
        cmds.aimConstraint(two, one, aimVector=(1, 0, 0), upVector=(0, 1, 0), worldUpType="objectrotation", worldUpVector=(0, 0, 1), worldUpObject=over)


def shown_by(main):
    """What the main control sets of how it looks: a cloth's color, how bright a lamp is, which of two flags shows."""
    cloth = cmds.shadingNode("lambert", asShader=True, name="cloth")
    group_ = cmds.sets(renderable=True, noSurfaceShader=True, empty=True, name="clothSG")
    cmds.connectAttr(f"{cloth}.outColor", f"{group_}.surfaceShader")
    cmds.sets("skin", edit=True, forceElement=group_)
    blush, glow = given(main, "blush", 0.2, 0.0, 1.0), given(main, "glow", 1.0, 0.0)
    cmds.connectAttr(blush, f"{cloth}.colorR")
    cool = wired("reverse", "cloth_cool", inputX=blush)
    cmds.connectAttr(f"{cool}.outputX", f"{cloth}.colorG")
    lamp = cmds.pointLight(name="lampShape")
    lamp = cmds.rename(cmds.listRelatives(lamp, parent=True)[0], "lamp")
    setting(lamp, translate=(0, 180, 14))
    cmds.parent(lamp, "face")
    bright = wired("multDoubleLinear", "lamp_bright", input1=glow, input2=0.5)
    cmds.connectAttr(f"{bright}.output", f"{cmds.listRelatives(lamp, shapes=True)[0]}.intensity")
    for name, source in (("flag_ik", "l_hand.ik"), ("flag_fk", "l_arm_back.outputX")):
        flag = setting(cmds.polyCube(name=name, width=3, constructionHistory=False)[0], translate=(0, 30, 0))
        cmds.parent(flag, "l_hand", relative=True)
        cmds.connectAttr(source, f"{flag}.visibility")


def walker_plays():
    """The keys, and the layers over them."""
    keys("main", "translateZ", {1: 0, 24: 40})
    keys("main", "blush", {1: 0.1, 12: 0.9, 24: 0.3})
    keys("main", "glow", {1: 0.5, 24: 3})
    keys("hips", "translateY", {1: 0, 7: -6, 13: 0, 19: -6, 24: 0})
    keys("hips", "rotateY", {1: 12, 13: -12, 24: 12})
    keys("chest", "rotateY", {1: -14, 13: 14, 24: -14})
    keys("chest", "translateX", {1: 0, 12: 7, 24: 0})
    keys("chest", "translateY", {1: 0, 12: 5, 24: -4})
    keys("face", "rotateY", {1: -30, 14: 35, 24: 0})
    for side, first in (("l", 1), ("r", 13)):
        lift = {1: 0, 7: -14, 13: 0, 24: 0} if side == "l" else {1: 0, 13: 0, 19: -14, 24: 0}
        keys(f"{side}_foot", "translateX", lift)
        keys(f"{side}_foot", "roll", {1: -20, 7: 45, 13: 0, 19: 70, 24: -20} if first == 1 else {1: 0, 8: 60, 13: -20, 24: 30})
        keys(f"{side}_foot", "twist", {1: 0, 12: 15, 24: -10})
        for at, attr, by in ((0, "rotateY", 35), (0, "rotateZ", -50), (1, "rotateY", -70), (2, "rotateX", 60)):
            keys(f"{side}_fk{at}", attr, {1: by * 0.2, 12: by, 24: by * (0.5 if side == "l" else 0.1)})
    keys("l_hand", "translateX", {1: -8, 9: -20, 15: 14, 24: -12})
    keys("l_hand", "translateZ", {1: 10, 12: 26, 24: 4})
    keys("l_hand", "rotateX", {1: 0, 12: 80, 24: -30})
    keys("l_hand", "ik", {1: 1, 14: 1, 20: 0, 24: 0})
    keys("r_hand", "ik", {1: 0, 6: 0, 12: 1, 24: 1})
    keys("r_hand", "space", {1: 0, 10: 1, 18: 2}, inTangentType="linear", outTangentType="step")
    cmds.transformLimits("l_fk1", rotationY=(-60, 0), enableRotationY=(True, True))
    layer = cmds.animLayer("Breathe")
    for node, attr, values in (("chest", "rotateX", {1: 0, 12: 9, 24: 0}), ("l_fk1", "rotateY", {1: 0, 12: -12, 24: 5}), ("face", "rotateY", {1: 0, 12: 8, 24: 0})):
        cmds.animLayer(layer, edit=True, attribute=f"{node}.{attr}")
        for frame, value in values.items():
            cmds.setKeyframe(node, attribute=attr, time=frame, value=value, animLayer=layer)
    cmds.animLayer(layer, edit=True, weight=0.7)
    layer = cmds.animLayer("Fix", override=True)
    cmds.animLayer(layer, edit=True, attribute="l_hand.translateZ")
    for frame, value in {1: 0, 24: 18}.items():
        cmds.setKeyframe("l_hand", attribute="translateZ", time=frame, value=value, animLayer=layer)
    keys(layer, "weight", {1: 0, 12: 0.5, 24: 1})


WALKER = dict(
    moved=(("waist.translateX", 6), ("l_elbow.translateY", 25), ("r_elbow.translateY", 25), ("l_knee.translateX", 18), ("r_hand.translateX", -12), ("belly.translateZ", 5), ("hat.translateY", 6)),
    plugs=("flag_ik.visibility", "flag_fk.visibility"),
    points=("skin", "skull"),
)


def walk(size=(1.0, 1.0, 0.85)):
    rig = group("walker")
    for name in ("controls", "bones", "works", "geo"):
        group(name, rig)
    control("main", "controls", size=40)
    group("l_side", "main")
    spine()
    skeleton(size)
    group("r_side", "main", scale=(-1, 1, 1))
    for side in "lr":
        arm(side)
        leg(side)
    body()
    carried()
    shown_by("main")
    walker_plays()


@case(**WALKER)
def walker():
    """A character whose parts hang on each other."""
    walk()


# --------------------------------------------------------------------- a machine
def ram(name, lead, ends, over):
    """A barrel under one of *over* and a rod under the other, at the two *ends*, each facing the other."""
    for node, under, at in zip((f"{name}_barrel", f"{name}_rod"), over, ends):
        cmds.polyCylinder(name=node, radius=2, height=20, axis=(1, 0, 0), subdivisionsAxis=6, constructionHistory=False)
        cmds.xform(node, worldSpace=True, translation=at)
        cmds.parent(node, under)
    for one, two, up in ((f"{name}_barrel", f"{name}_rod", over[0]), (f"{name}_rod", f"{name}_barrel", over[1])):
        cmds.aimConstraint(two, one, aimVector=(1, 0, 0), upVector=(0, 1, 0), worldUpType="objectrotation", worldUpVector=(0, 0, 1), worldUpObject=lead if up is None else up)


def undercarriage():
    """What drives by how far it went: a chassis, eight links of one shape along a closed track, a wheel that rolls
    and stands on ground that swells, faced as that faces."""
    went = given("drive", "went", 0.0)
    chassis = group("chassis", "drive")
    cmds.connectAttr(went, f"{chassis}.translateZ")
    track = cmds.circle(name="track", radius=30, normal=(1, 0, 0), sections=12, constructionHistory=False)[0]
    for at in range(12):
        x, y, z = cmds.pointPosition(f"{track}.cv[{at}]")
        cmds.move(x, y * 0.5, z * 1.8, f"{track}.cv[{at}]")
    cmds.parent(setting(track, translate=(40, 15, 0)), chassis)
    long = wired("curveInfo", "track_long", inputCurve=f"{cmds.listRelatives(track, shapes=True)[0]}.local")
    first = None
    for at in range(8):
        link = group(f"link{at}", "links")
        if first is None:
            first = box("shoe", link, width=12, height=2, depth=14)
        else:
            cmds.parent(first, link, addObject=True, relative=True)
        path = cmds.pathAnimation(link, track, fractionMode=True, follow=True, followAxis="z", upAxis="y", worldUpType="objectrotation", worldUpObject=chassis, worldUpVector=(1, 0, 0), startTimeU=1, endTimeU=24)
        cmds.delete(cmds.listConnections(f"{path}.uValue", source=True, destination=False))
        cmds.expression(name=f"runs{at}", string=f"$at = {went} / {long}.arcLength + {at / 8};\n{path}.uValue = $at - floor($at);")
    ground = cmds.polyPlane(name="ground", width=60, height=240, subdivisionsX=3, subdivisionsY=12, constructionHistory=False)[0]
    swelled = cmds.duplicate(ground, name="ground_swelled")[0]
    for at in range(cmds.polyEvaluate(ground, vertex=True)):
        x, _y, z = cmds.pointPosition(f"{ground}.vtx[{at}]")
        cmds.move(0, 5 * math.sin(z / 19.0) + 0.04 * x, 0, f"{swelled}.vtx[{at}]", relative=True)
    cmds.parent(setting(ground, translate=(-60, 0, 40)), "digger")
    shapes = cmds.blendShape(swelled, ground, name="swells")[0]
    cmds.delete(swelled)
    keys(shapes, "ground_swelled", {1: 0.2, 12: 1, 24: 0.4})
    axle = cmds.spaceLocator(name="axle")[0]
    cmds.parent(setting(axle, translate=(-60, 12, 20)), chassis)
    wheel = group("wheel", "digger")
    cmds.pointConstraint(axle, wheel)
    cmds.geometryConstraint(ground, wheel)
    cmds.normalConstraint(ground, wheel, aimVector=(0, 1, 0), upVector=(0, 0, 1), worldUpType="objectrotation", worldUpObject=chassis, worldUpVector=(0, 0, 1))
    tire = cmds.polyCylinder(name="tire", radius=12, height=8, axis=(1, 0, 0), subdivisionsAxis=8, constructionHistory=False)[0]
    cmds.parent(setting(tire, translate=(0, 12, 0)), wheel, relative=True)
    cmds.expression(name="rolls", string=f"{tire}.rotateX = {went} / 12 * 57.29577951;")


def boom():
    """An arm of three joints a lever swings: one by driven keys, one held within its limits, and the bucket by where
    the hand of who holds the lever is turned to; three rams along it, a sleeve bent over it, a lamp on the sleeve."""
    chain([f"boom{at}" for at in range(4)], [(0, 50, 20), (0, 110, 70), (0, 80, 130), (0, 55, 135)], "cab")
    lever = control("lever", "cab", (16, 60, 14), 5, (0, 0, 1))
    grip = cmds.spaceLocator(name="grip")[0]
    cmds.parent(setting(grip, translate=(0, 16, 0)), lever, relative=True)
    trim = given("drive", "trim", 0.0, -1.0, 1.0)
    was = [cmds.getAttr(f"boom{at}.rotateZ") for at in range(3)]
    driven("boom0.rotateZ", f"{lever}.rotateX", [(-40, was[0] + 25), (0, was[0]), (40, was[0] - 35)])
    reach = wired("setRange", "boom_reach", valueX=f"{lever}.rotateX", oldMinX=-40, oldMaxX=40, minX=-50, maxX=60)
    more = wired("multDoubleLinear", "boom_trim", input1=trim, input2=30)
    both = wired("addDoubleLinear", "boom_both", input1=f"{reach}.outValueX", input2=f"{more}.output")
    cmds.connectAttr(f"{both}.output", "boom1.rotateZ")
    cmds.transformLimits("boom1", rotationZ=(-35, 45), enableRotationZ=(True, True))
    # who holds it
    chain([f"mate{at}" for at in range(3)], [(26, 84, -2), (30, 62, 0), (16, 76, 14)], "cab")
    ik = cmds.ikHandle(name="mate_ik", solver="ikRPsolver", startJoint="mate0", endEffector="mate2")[0]
    cmds.parent(ik, "cab")
    cmds.pointConstraint(grip, ik)
    elbow = cmds.spaceLocator(name="mate_elbow")[0]
    cmds.parent(setting(elbow, translate=(60, 40, -30)), "cab")
    cmds.poleVectorConstraint(elbow, ik)
    cmds.orientConstraint(grip, "mate2", maintainOffset=True)
    # the bucket
    seen_ = wired("multMatrix", "hand_in_cab")
    cmds.connectAttr("mate2.worldMatrix[0]", f"{seen_}.matrixIn[0]")
    cmds.connectAttr("cab.worldInverseMatrix[0]", f"{seen_}.matrixIn[1]")
    rest = om.MMatrix(cmds.getAttr(f"{seen_}.matrixSum")).inverse()
    cmds.setAttr(f"{seen_}.matrixIn[2]", list(rest), type="matrix")
    parts = wired("decomposeMatrix", "hand_parts", inputMatrix=f"{seen_}.matrixSum")
    curl = wired("remapValue", "bucket_curl", inputValue=f"{parts}.outputRotateX", inputMin=-40, inputMax=40, outputMin=50, outputMax=-60)
    cmds.connectAttr(f"{curl}.outValue", "boom2.rotateZ")
    # what runs along it
    for name, lead, one, two, over in (
        ("lift", "cab", (10, 40, 40), (8, 84, 52), ("cab", "boom0")), ("push", "boom0", (8, 92, 50), (8, 104, 90), ("boom0", "boom1")), ("tip", "boom1", (8, 100, 92), (8, 74, 132), ("boom1", "boom2")),
    ):  # fmt: skip
        ram(name, lead, (one, two), over)
    sleeve = cmds.polyCylinder(name="sleeve", radius=6, height=120, axis=(0, 0, 1), subdivisionsAxis=8, subdivisionsHeight=9, constructionHistory=False)[0]
    for at in range(cmds.polyEvaluate(sleeve, vertex=True)):
        x, y, z = cmds.pointPosition(f"{sleeve}.vtx[{at}]")
        run = z + 60
        cmds.move(x, y + (50 + 1.2 * run if run < 50 else 110 - 0.5 * (run - 50)), 20 + run, f"{sleeve}.vtx[{at}]")
    cmds.polyAutoProjection(f"{sleeve}.f[*]", constructionHistory=False)
    cmds.delete(sleeve, constructionHistory=True)
    cmds.parent(sleeve, "digger")
    cmds.skinCluster("boom0", "boom1", "boom2", sleeve, toSelectedBones=True, maximumInfluences=2, name="sleeve_bend")
    near = [f"{sleeve}.vtx[{at}]" for at in range(cmds.polyEvaluate(sleeve, vertex=True)) if math.dist(cmds.pointPosition(f"{sleeve}.vtx[{at}]"), (0, 116, 70)) < 18]
    _pull, handle = cmds.cluster(*near, name="dent", relative=True)
    dent = control("dent_by", "boom0", (0, 124, 70), 5)
    cmds.connectAttr(f"{dent}.translate", f"{handle}.translate")
    cmds.parent(handle, "digger")  # under a joint of the skin it would move its points twice
    lamp = cmds.spaceLocator(name="lamp_on")[0]
    cmds.parent(lamp, "digger")
    ride = cmds.pointOnPolyConstraint(sleeve, lamp)[0]
    u, v = spot_of(sleeve, (0, 98, 40))
    setting(ride, **{f"{sleeve}U0": u, f"{sleeve}V0": v})
    light = cmds.spotLight(name="beamShape", coneAngle=30)
    beam = cmds.rename(cmds.listRelatives(light, parent=True)[0], "beam")
    cmds.parent(beam, lamp, relative=True)
    cmds.aimConstraint("boom2", beam, aimVector=(0, 0, -1), upVector=(0, 1, 0), worldUpType="object", worldUpObject="cab")


def fittings():
    """What tells how it stands: a gauge by its color, a lamp and a flag; a horn that looks at the bucket out of a
    pod sized unevenly; the same rack on both sides, one of them a mirror's; a fan that goes by the clock."""
    strain = wired("setRange", "strain", valueX="boom0.rotateZ", oldMinX=cmds.getAttr("boom0.rotateZ") - 35, oldMaxX=cmds.getAttr("boom0.rotateZ") + 25, minX=1, maxX=0)
    gauge = box("gauge", "cab", (0, 70, 30), width=8, height=8, depth=2)
    paint = cmds.shadingNode("lambert", asShader=True, name="gauge_paint")
    wears = cmds.sets(renderable=True, noSurfaceShader=True, empty=True, name="gaugeSG")
    cmds.connectAttr(f"{paint}.outColor", f"{wears}.surfaceShader")
    cmds.sets(gauge, edit=True, forceElement=wears)
    cmds.connectAttr(f"{strain}.outValueX", f"{paint}.colorR")
    cmds.connectAttr(f"{wired('reverse', 'ease', inputX=f'{strain}.outValueX')}.outputX", f"{paint}.colorG")
    cmds.connectAttr(f"{strain}.outValueX", f"{paint}.incandescenceR")
    cmds.connectAttr(f"{wired('multDoubleLinear', 'beam_bright', input1=f'{strain}.outValueX', input2=3.0)}.output", "beamShape.intensity")
    over = wired("condition", "too_much", operation=2, firstTerm=f"{strain}.outValueX", secondTerm=0.6, colorIfTrueR=1, colorIfFalseR=0)
    flag = box("flag", "cab", (0, 96, 0), width=2, height=12, depth=2)
    cmds.connectAttr(f"{over}.outColorR", f"{flag}.visibility")
    pod = group("pod", "cab", translate=(-20, 60, 10), rotate=(0, 25, 10), scale=(1.0, 1.3, 0.8))
    horn = cmds.polyCone(name="horn", radius=4, height=14, axis=(1, 0, 0), subdivisionsAxis=6, constructionHistory=False)[0]
    cmds.parent(horn, pod, relative=True)
    at = control("horn_at", "cab", (-10, 60, 110), 6)
    held = cmds.aimConstraint("boom3", at, horn, aimVector=(1, 0, 0), upVector=(0, 1, 0), worldUpType="scene", maintainOffset=False)[0]
    first, second = cmds.aimConstraint(held, query=True, weightAliasList=True)
    keys(held, first, {1: 1, 24: 0.2})
    keys(held, second, {1: 0, 24: 1})
    rack = group("rack_l", "cab")
    for i in range(2):
        box(f"can{i}", rack, (24, 40 + 10 * i, -20 - 4 * i), width=6, height=8, depth=5, rotateX=15 * i)
    other = cmds.instance(rack, name="rack_r")[0]
    setting(other, scaleX=-1)
    fan = box("fan", "cab", (0, 60, -30), width=20, height=3, depth=1)
    cmds.expression(name="spins", string=f"{fan}.rotateZ = time * 300;")


@case(
    frames=(1, 4.5, 8, 12, 15.5, 20, 24),
    moved=(("drive.translateX", 25), ("drive.trim", 0.4), ("dent_by.translateY", 6), ("horn_at.translateY", 40), ("mate_elbow.translateY", 20), *((f"{name}_barrel.translateY", 4) for name in ("lift", "push", "tip"))),
    plugs=("flag.visibility",),
    points=("sleeve", "ground"),
)
def digger():
    """A machine: what drives it, what digs, who holds its lever, and what tells of it, each hung on another."""
    group("links", group("digger"))
    control("drive", "digger", size=80)
    undercarriage()
    cab = control("cab", "chassis", (0, 30, 0), 30)
    boom()
    fittings()
    keys("drive", "went", {1: 0, 12: 70, 24: 110}, inTangentType="linear", outTangentType="linear")
    keys(cab, "rotateY", {1: 0, 10: 35, 24: -50})
    keys("lever", "rotateX", {1: 0, 7: -35, 14: 30, 20: 38, 24: 5})
    layer = cmds.animLayer("Shakes")
    for node, attr, values in ((cab, "rotateY", {1: 0, 6: 3, 9: -3, 14: 2, 24: 0}), ("lever", "rotateX", {1: 0, 12: 6, 24: -4})):
        cmds.animLayer(layer, edit=True, attribute=f"{node}.{attr}")
        for frame, value in values.items():
            cmds.setKeyframe(node, attribute=attr, time=frame, value=value, animLayer=layer)
    cmds.animLayer(layer, edit=True, weight=0.8)


# --------------------------------------------------------------------- the words no other case says
@case(moved=(("dials.lean", 0.3), ("dials.most", 20), ("dials.side", 15), ("dials.front", 25), ("bend.translateY", 2)))
def path_dials():
    """Two nodes along one curve that lean into its bends, one by keys and one by what a control says:
    how much, how far at most, and their turns about the axis across the way and the way itself."""
    line = cmds.curve(name="road", degree=3, point=[(0, 0, 0), (4, 0, 0), (8, 0, 5), (12, 1, 5), (16, 2, -4), (22, 0, -4)])
    cmds.parent(cmds.cluster(f"{line}.cv[2:3]", name="bend_pull")[1], control("bend", None, (10, 1, 5)))
    dials = group("dials")
    says = {name: given(dials, name, value) for name, value in (("lean", 0.8), ("most", 50), ("side", 10), ("front", 5))}
    for name, by in (("keyed", False), ("dialled", True)):
        node = box(name)
        path = cmds.pathAnimation(node, line, fractionMode=True, follow=True, bank=True, followAxis="x", upAxis="y", worldUpType="scene", startTimeU=1, endTimeU=24)
        for attr, word, values in (("bankScale", "lean", {1: 0.2, 12: 1.4, 24: 0.6}), ("bankLimit", "most", {1: 80, 24: 20}), ("sideTwist", "side", {1: 0, 12: 30, 24: -10}), ("frontTwist", "front", {1: 0, 24: 40})):
            if by:
                cmds.connectAttr(says[word], f"{path}.{attr}")
            else:
                keys(path, attr, values)


@case(moved=(("dials.aimY", 0.4), ("dials.upX", 0.5), ("dials.offX", 20), ("mark.translateX", 3)))
def aim_dials():
    """Nodes that aim, the axis that points and the one of another node that is up said by a control, and
    turned past where they point in an order of their own."""
    mark, over = control("mark", None, (6, 2, 0)), control("over", None, (0, 6, 0))
    keys(over, "rotateX", {1: 0, 24: 50})
    dials = group("dials")
    aim, up, off = given(dials, "aimY", 0.2), given(dials, "upX", 0.1), given(dials, "offX", 10)
    for at, name in enumerate(("by_axis", "by_up", "by_order")):
        node = box(name, at=(0, 0, 3 * at), rotateOrder=at)
        held = cmds.aimConstraint(mark, node, aimVector=(1, 0, 0), upVector=(0, 1, 0), worldUpType="objectrotation", worldUpObject=over, worldUpVector=(0, 1, 0), offset=(0, 20, 30) if at == 2 else (0, 0, 0))[0]
        cmds.connectAttr((aim, up, off)[at], f"{held}.{('aimVectorY', 'worldUpVectorX', 'offsetX')[at]}")


@case(moved=(("dials.pole", 0.8), ("goal1.translateY", 2), ("goal0.translateZ", 2)))
def ik_dials():
    """Limbs whose bend goes along a way no node says: one keyed, one a control says, one turned by keys;
    and a lone bone whose twist is keyed."""
    dials = group("dials")
    pole = given(dials, "pole", 0.2)
    for at in range(4):
        z = 5 * at
        names = chain([f"limb{at}_{i}" for i in range(2 if at == 3 else 3)], [(0, 0, z), (4, 1, z), (8, 0, z)][: 2 if at == 3 else 3])
        goal = control(f"goal{at}", None, (4, 1, z) if at == 3 else (7, 0, z))
        keys(goal, "translateX", {1: 0, 12: -2, 24: -1})
        ik = cmds.ikHandle(name=f"ik{at}", solver="ikRPsolver", startJoint=names[0], endEffector=names[-1])[0]
        if at == 1:  # the way is told in what it hangs under
            cmds.parent(ik, group("turned", rotate=(20, 0, 0)))
            cmds.connectAttr(pole, f"{ik}.poleVectorZ")
        elif at == 0:
            keys(ik, "poleVectorZ", {1: 0, 24: 3})
        else:
            keys(ik, "twist", {1: 0, 12: 40, 24: -30})
        cmds.pointConstraint(goal, ik)


def lines(*names):
    """A chain laid along a curve of its own for each of *names*, the ends of the curves on one control: ``(the
    name, its handle)`` of each."""
    top = control("line_top", None, (0, 12, 0))
    keys(top, "translateZ", {1: 0, 12: 4, 24: -3})
    for at, name in enumerate(names):
        x = 5 * at
        line = cmds.curve(name=f"{name}_line", degree=3, point=[(x, 0, 0), (x, 3, 1), (x, 6, 1), (x, 9, 0), (x, 12, 0)])
        cmds.parent(cmds.cluster(f"{line}.cv[3:4]", name=f"{name}_pull")[1], top)
        joints = chain([f"{name}{i}" for i in range(5)], [(x, 2.2 * i, 0) for i in range(5)])
        yield name, cmds.ikHandle(name=f"{name}_ik", solver="ikSplineSolver", startJoint=joints[0], endEffector=joints[-1], curve=line, createCurve=False, parentCurve=False)[0]


@case(moved=(("line_top.translateX", 2), ("dials.roll", 20)))
def spline_dials():
    """Chains laid along a curve, their roll and twists keyed, by a ramp too, or said by a control."""
    roll, up = given(group("dials"), "roll", 10), group("up")
    keys(up, "rotateY", {1: 0, 24: 60})
    for name, ik in lines("keyed", "told", "ramped"):
        if name == "told":
            cmds.connectAttr(roll, f"{ik}.roll")
        else:
            keys(ik, "roll", {1: 0, 24: 30})
        if name == "keyed":
            keys(ik, "twist", {1: 0, 24: 90})
            continue
        setting(ik, dTwistControlEnable=True, dWorldUpType=3, dForwardAxis=0, dWorldUpAxis=0, dWorldUpVector=(0, 0, 1), dTwistValueType=2 if name == "ramped" else 1)
        cmds.connectAttr(f"{up}.worldMatrix[0]", f"{ik}.dWorldUpMatrix")
        if name == "told":
            keys(ik, "dTwistStart", {1: 10, 24: -20})
            keys(ik, "dTwistEnd", {1: 0, 24: 70})
            continue
        ramp = cmds.createNode("ramp", name="twists", skipSelect=True)
        for i, (place, value) in enumerate(((0, 0.1), (0.5, 0.9), (1, 0.4))):
            cmds.setAttr(f"{ramp}.colorEntryList[{i}].position", place)
            cmds.setAttr(f"{ramp}.colorEntryList[{i}].color", value, value, value, type="double3")
        cmds.connectAttr(f"{ramp}.outColor", f"{ik}.dTwistRamp")
        keys(ik, "dTwistRampMult", {1: 20, 24: 120})


@case(moved=(("lead.translateX", 1), ("dials.sized", 0.3), ("skin.dialV", 0.2)))
def held_off_dials():
    """What holds a node off what it follows, said by a control: how it is sized, and where on a mesh it rides."""
    lead, dials = control("lead", None), group("dials")
    keys(lead, "scaleY", {1: 1, 24: 1.6})
    held = cmds.scaleConstraint(lead, box("sized", at=(4, 0, 0)))[0]
    cmds.connectAttr(given(dials, "sized", 1.2), f"{held}.offsetY")
    mesh = cmds.polyPlane(name="skin", width=8, height=6, subdivisionsX=4, subdivisionsY=3, constructionHistory=False)[0]
    cmds.move(0, 1.5, 0, f"{mesh}.vtx[7]", f"{mesh}.vtx[11:12]", relative=True)
    keys(mesh, "rotateX", {1: 0, 24: 30})
    follicle = cmds.createNode("follicle", name="pinShape", parent=group("pin"), skipSelect=True)
    shape = cmds.listRelatives(mesh, shapes=True)[0]
    for out, into in ((f"{shape}.outMesh", "inputMesh"), (f"{shape}.worldMatrix[0]", "inputWorldMatrix"), (given(mesh, "dialV", 0.3, 0, 1), "parameterV")):
        cmds.connectAttr(out, f"{follicle}.{into}")
    keys(follicle, "parameterU", {1: 0.2, 24: 0.8})
    for what in ("Translate", "Rotate"):
        cmds.connectAttr(f"{follicle}.out{what}", f"pin.{what.lower()}")


@case(moved=(("dials.at", 7.0),))
def driven_ends():
    """Driven keys that go on past their first and their last each way Maya has, over a control that plays past both."""
    dials = group("dials")
    at, still = given(dials, "at", 1.0), given(dials, "plays")
    keys(dials, "plays", {1: -7, 24: 13})
    for row, way in enumerate(("constant", "linear", "cycle", "cycleRelative", "oscillate")):
        node = box(way, at=(0, 0, 2 * row))
        for by, axis in ((at, "X"), (still, "Y")):
            driven(f"{node}.translate{axis}", by, [(0, 0.0), (1, 1.5), (3, 1.0)])
            cmds.setInfinity(f"{node}.translate{axis}", preInfinite=way, postInfinite=way)


@case(moved=(("bone0.translateY", 1),), points=("tube0", "tube1", "tube2", "rope0", "rope1"))
def skin_methods():
    """A mesh and a curve on joints that twist, bound linear and by dual quaternions, and a mesh by a blend of
    the two, point by point."""
    joints = chain(["bone0", "bone1", "bone2"], [(0, 0, 0), (4, 0, 0), (8, 0, 0)])
    keys("bone1", "rotateX", {1: 0, 24: 150})
    keys("bone1", "rotateZ", {1: 0, 12: 50, 24: 20})
    for at in range(3):
        tube = cmds.polyCylinder(name=f"tube{at}", radius=1, height=8, subdivisionsX=8, subdivisionsY=8, axis=(1, 0, 0), constructionHistory=False)[0]
        cmds.move(4, 0, 0, f"{tube}.vtx[*]", relative=True)
        rope = [cmds.curve(name=f"rope{at}", degree=3, point=[(i, 1.5, 0.5 * (i % 2)) for i in range(9)])] if at < 2 else []
        for node in (tube, *rope):
            skin = cmds.skinCluster(*joints, node, toSelectedBones=True, maximumInfluences=2, skinMethod=at, name=f"{node}_skin")[0]
            for i in range(cmds.polyEvaluate(tube, vertex=True)) if at == 2 else ():
                cmds.setAttr(f"{skin}.blendWeights[{i}]", (i % 5) / 4.0)


@case(moved=(("grip.translateY", 1), ("drawn.translateZ", 1), ("rail.translateX", 1)))
def controls_at_ends():
    """What a hand moves that rests at the very end of the bone of the joint it hangs from, where another joint
    may too: a control, a joint drawn by a curve, and a locator."""
    for at, name in enumerate(("grip", "drawn", "rail")):
        top, end = f"{name}_from", (4, 0, 5 * at)
        cmds.select(clear=True)
        cmds.joint(name=top, position=(0, 0, 5 * at))
        keys(top, "rotateY", {1: 0, 24: 30})
        if name == "drawn":
            cmds.joint(name=name, position=end)
            circle = cmds.circle(radius=1, constructionHistory=False)[0]
            cmds.parent(cmds.listRelatives(circle, shapes=True)[0], name, shape=True, relative=True)
            cmds.delete(circle)
        else:
            cmds.joint(name=f"{name}_beside", position=end)
            node = cmds.circle(name=name, radius=1, constructionHistory=False)[0] if name == "grip" else cmds.spaceLocator(name=name)[0]
            cmds.move(*end, cmds.parent(node, top, relative=True)[0], worldSpace=True)
        cmds.setAttr(f"{cmds.joint(name, name=f'{name}_held')}.translateX", 1)


@case(moved=(("over0.translateX", 1), ("over3.translateZ", 1)))
def normals_counted():
    """Nodes that stand on a mesh and point as it faces, one for each way Maya counts the faces about a point in
    its normal; and faces of four parted each way it has."""
    for at in range(4):
        mesh = cmds.polyPlane(name=f"hill{at}", width=8, height=6, subdivisionsX=4, subdivisionsY=3, constructionHistory=False)[0]
        for i, up in ((6, 1.5), (7, 0.4), (11, 2.2), (12, -0.8), (13, 1.0)):
            cmds.move(0.3 * up, up, 0, f"{mesh}.vtx[{i}]", relative=True)
        cmds.move(9 * at, 0, 0, mesh)
        cmds.makeIdentity(mesh, apply=True, translate=True)
        cmds.setAttr(f"{mesh}.vertexNormalMethod", at)
        cmds.setAttr(f"{mesh}.quadSplit", at % 3)
        over = control(f"over{at}", None, (9 * at - 1, 4, -1))
        keys(over, "translateX" if at == 3 else "translateZ", {1: 0, 24: 2})
        node = box(f"faces{at}", at=(9 * at, 5, 0))
        cmds.pointConstraint(over, node)
        cmds.normalConstraint(mesh, node, aimVector=(0, 1, 0), upVector=(1, 0, 0), worldUpType="vector", worldUpVector=(1, 0, 0))


@case(frames=(1,))
def walkers():
    """Nodes on a ground, one that no channel sets, over ground that moves, and one keyed along one axis alone:
    Maya counts each from where it last stood."""
    ground = cmds.polyPlane(name="ground", width=20, height=20, subdivisionsX=6, subdivisionsY=6, constructionHistory=False)[0]
    for i in range(0, 49, 3):
        cmds.move(0, 1.0 + 0.5 * (i % 4), 0, f"{ground}.vtx[{i}]", relative=True)
    keys(ground, "rotateX", {1: 0, 8: 20})
    for name, at in (("walks", (2, 5, 1)), ("led", (-3, 5, 2))):
        node = box(name, at=at)
        if name == "led":
            keys(node, "translateX", {1: -3, 8: 4})
        cmds.geometryConstraint(ground, node)


@case()
def spline_netted():
    """A chain laid along a curve, its up that of a matrix no node of the scene is."""
    up = group("up")
    keys(up, "rotateY", {1: 0, 24: 60})
    for _name, ik in lines("netted"):
        setting(ik, dTwistControlEnable=True, dWorldUpType=3, dForwardAxis=0, dWorldUpAxis=0, dWorldUpVector=(0, 0, 1))
        half = cmds.createNode("multMatrix", name="up_turned", skipSelect=True)
        cmds.setAttr(f"{half}.matrixIn[0]", 0, 1, 0, 0, -1, 0, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, type="matrix")
        cmds.connectAttr(f"{up}.worldMatrix[0]", f"{half}.matrixIn[1]")
        cmds.connectAttr(f"{half}.matrixSum", f"{ik}.dWorldUpMatrix")


@case(moved=(("size.translateY", 2), ("lead.translateZ", 4)))
def sizes_untold():
    """Joints that turn by an orient and an aim constraint under a joint sized unevenly: the constraint of each told
    that size, as Maya's own commands do, and not, as a script that wires one itself leaves it."""
    lead = control("lead", None, (8, 6, 3))
    keys(lead, "rotateY", {1: 0, 24: 50})
    keys(lead, "translateY", {1: 0, 24: 4})
    size = cmds.createNode("joint", name="size", skipSelect=True)
    setting(size, translate=(0, 2, 0), rotate=(10, 20, 5))
    keys(size, "scaleX", {1: 1, 12: 1.8, 24: 1.2})
    for name, constrain, at in (("turned", cmds.orientConstraint, 4), ("aimed", cmds.aimConstraint, 9)):
        for told in (True, False):
            joint = cmds.createNode("joint", name=f"{name}_{'told' if told else 'untold'}", parent=size, skipSelect=True)
            if not cmds.listConnections(f"{joint}.inverseScale"):
                cmds.connectAttr(f"{size}.scale", f"{joint}.inverseScale")
            setting(joint, translate=(at, 0, 2 if told else -2), radius=0.5)
            held = constrain(lead, joint)[0]
            if not told:
                cmds.disconnectAttr(f"{joint}.inverseScale", f"{held}.inverseScale")


@case(moved=(("lead.translateX", 3), ("dials.off", 40)))
def offsets_on_axes():
    """Nodes held off what they follow by numbers that play, their own axes and those of what they follow turned
    past their rotation (``rotateAxis``), in an order of their own."""
    lead = control("lead", None, (2, 3, 1))
    setting(lead, rotateAxis=(20, -35, 50), rotateOrder=1)
    keys(lead, "rotateY", {1: 0, 24: 70})
    keys(lead, "rotateX", {1: 10, 24: -30})
    said = given(group("dials"), "off", 25)
    for at, constrain in enumerate((cmds.orientConstraint, cmds.parentConstraint)):
        for way, axes in (("own", (0, 0, 0)), ("both", (-15, 40, 10))):
            node = box(f"held{at}_{way}", at=(4 * at + 4, 0, 3 * (way == "both")), rotateAxis=axes, rotateOrder=3)
            held = constrain(lead, node)[0]
            turn, place = ("offset{}", "") if constrain is cmds.orientConstraint else ("target[0].targetOffsetRotate{}", "target[0].targetOffsetTranslate{}")
            keys(held, turn.format("X"), {1: 0, 24: 60})
            cmds.connectAttr(said, f"{held}.{turn.format('Y')}")
            if place:
                keys(held, place.format("Z"), {1: 1, 24: 5})


def painted(node, name):
    """The material *node* wears from here."""
    shade = cmds.shadingNode("lambert", asShader=True, name=name)
    worn = cmds.sets(renderable=True, noSurfaceShader=True, empty=True, name=f"{name}SG")
    cmds.connectAttr(f"{shade}.outColor", f"{worn}.surfaceShader")
    cmds.sets(node, edit=True, forceElement=worn)
    return shade


def ball(name, at):
    node = cmds.polySphere(name=name, radius=1, subdivisionsAxis=8, subdivisionsHeight=6, constructionHistory=False)[0]
    return setting(node, translate=(3 * at, 0, 0))


@case()
def left_behind():
    """What has no like in another app, or only Maya works out, a node of each, so that all that is said of
    such is said by a scene: each stands still there, or as near as it can, and nothing of it is lost in silence."""
    lead = control("lead", None, (0, 3, 0))
    keys(lead, "translateY", {1: 0, 24: 2})

    # a lattice whose points a shape moves, under keys of their own; one with nothing to bend; a cluster that is a joint
    caged = ball("left_caged", 0)
    _ffd, cage, _base = cmds.lattice(caged, divisions=(2, 2, 2), objectCentered=True, name="left_cage")
    leaning = cmds.duplicate(cage, name="left_leaning")[0]
    cmds.setAttr(f"{leaning}.pt[0][1][0]", 0.3, 0, 0)
    weight = f"{cmds.blendShape(leaning, cage, name='left_cage_shapes')[0]}.w[0]"
    for frame, value in {1: 0, 24: 1}.items():
        cmds.setKeyframe(weight, time=frame, value=value)
        cmds.setKeyframe(f"{cmds.listRelatives(cage, shapes=True)[0]}.controlPoints[7].zValue", time=frame, value=value / 4)
    pulled = ball("left_pulled", 1)
    cmds.select(clear=True)
    puller = cmds.joint(name="left_puller", position=(3, 1, 0))
    keys(puller, "translateY", {1: 1, 24: 2})
    cmds.cluster(f"{pulled}.vtx[0:15]", name="left_pull", weightedNode=(puller, puller))
    # a mesh whose bend is set by what only Maya works out
    bent = ball("left_bent", 2)
    bend = cmds.nonLinear(bent, type="bend", name="left_bend")[0]
    noise = cmds.createNode("noise", name="left_noise")
    cmds.connectAttr("time1.outTime", f"{noise}.time")
    cmds.connectAttr(f"{noise}.outColorR", f"{bend}.curvature")

    # a curve by a step of its own, with one that runs along it; a surface with a hole cut in it
    line = cmds.curve(name="left_line", degree=3, point=[(0, 0, 4), (2, 1, 4), (4, 0, 4), (6, 1, 4), (8, 0, 4)])
    cmds.rename(cmds.textureDeformer(line, name="left_line_push", strength=0.2)[1], "left_line_handle")
    sheet = cmds.nurbsPlane(name="left_sheet", width=4, patchesU=3, patchesV=3, constructionHistory=False)[0]
    setting(sheet, translate=(12, 0, 4))
    cmds.curveOnSurface(sheet, name="left_hole", degree=1, positionUV=[(0.4, 0.4), (0.7, 0.4), (0.7, 0.7), (0.4, 0.7), (0.4, 0.4)])
    cmds.trim(sheet, selected=0, locatorU=0.1, locatorV=0.1, constructionHistory=False, replaceOriginal=True)

    # what stands on a surface that moves by a weight keyed to nothing
    ground = cmds.polyPlane(name="left_ground", subdivisionsX=2, subdivisionsY=2, width=3, height=3, constructionHistory=False)[0]
    cmds.parentConstraint(lead, ground, maintainOffset=True)
    stuck = group("left_stuck", translate=(0.4, 2, 0.3))
    on = cmds.geometryConstraint(ground, stuck)[0]
    keys(on, "left_groundW0", {1: 1, 12: 0, 24: 1})

    # a face with a hole in it; a light that lights one thing alone; a shape of a plug-in's
    cmds.polyCreateFacet(name="left_holed", constructionHistory=False, point=[(-1, 0, 8), (-1, 0, 10), (1, 0, 10), (1, 0, 8), (), (-0.4, 0, 8.6), (0.4, 0, 8.6), (0.4, 0, 9.4), (-0.4, 0, 9.4)])
    cmds.parent(cmds.pointLight(name="left_lamp"), group("left_lamp_home"), shape=False)
    cmds.lightlink(light="left_lamp", object=pulled, b=True)

    # a smooth mesh by settings only Maya has, one that something stands on, one whose smoothness is keyed
    for at, name in enumerate(("left_creased", "left_ridden", "left_smoother")):
        box(name, at=(3 * at, 0, 12))
        cmds.setAttr(f"{name}Shape.displaySmoothMesh", 2)
    cmds.setAttr("left_creasedShape.useGlobalSmoothDrawType", 0)
    cmds.setAttr("left_creasedShape.smoothDrawType", 0)
    cmds.setAttr("left_creasedShape.keepBorder", 1)
    ride = cmds.createNode("follicle", name="left_rideShape", parent=group("left_ride"))
    cmds.connectAttr("left_riddenShape.outMesh", f"{ride}.inputMesh")
    cmds.connectAttr("left_riddenShape.worldMatrix[0]", f"{ride}.inputWorldMatrix")
    cmds.connectAttr(f"{ride}.outTranslate", "left_ride.translate")
    setting(ride, parameterU=0.4, parameterV=0.1)
    keys("left_smootherShape", "smoothLevel", {1: 0, 24: 3})

    # a skin whose weights add up to less than one
    skinned = ball("left_skinned", 4)
    bones = chain(["left_bone0", "left_bone1"], [(12, -1, 0), (12, 1, 0)])
    skin = cmds.skinCluster(*bones, skinned, name="left_skin", toSelectedBones=True, normalizeWeights=0)[0]
    cmds.setAttr(f"{skin}.weightList[3].weights[0]", 0.2)
    cmds.setAttr(f"{skin}.weightList[3].weights[1]", 0.3)

    # what is no object: a shot, assets, a character set, a muted sound, a clip of the Time Editor
    cmds.shot("left_shot", startTime=1, endTime=24)
    cmds.container(name="left_asset", addNode=[noise])
    played = ball("left_played", 5)
    cmds.character(f"{cmds.nonLinear(played, type='bend', name='left_played_bend')[0]}.curvature", name="left_character")
    keys("left_character", "angularValues[1]", {1: 0, 24: 60})
    cmds.setAttr(f"{cmds.createNode('audio', name='left_sound')}.mute", True)
    acted = box("left_acted", at=(0, 0, 16))
    keys(acted, "translateX", {1: 0, 24: 4})
    cmds.select(acted)
    cmds.timeEditor(mute=False)
    cmds.timeEditorComposition("left_composition")
    cmds.timeEditorClip("left_clip", track="left_composition:-1", addSelectedObjects=True, type=["animCurveTL"], startTime=1, removeSceneAnimation=True)
    # one that waits in another composition, of a box and of what it wears; a number of a map that plays
    waits = box("left_waiting", at=(3, 0, 16))
    paint, tiles = painted(waits, "left_paint"), painted(box("left_tiled", at=(12, 0, 16)), "left_tiles")
    checks = cmds.shadingNode("checker", asTexture=True, name="left_checks")
    cmds.connectAttr(f"{checks}.outColor", f"{tiles}.color")
    keys(checks, "contrast", {1: 1, 24: 0.2})
    keys(waits, "translateY", {1: 0, 24: 2})
    keys(paint, "diffuse", {1: 1, 24: 0.3})
    cmds.timeEditorComposition("left_unplayed")
    cmds.select(waits, paint)
    cmds.timeEditorClip("left_idle_clip", track="left_unplayed:-1", addSelectedObjects=True, type=["animCurveTL", "animCurveTU"], startTime=1, removeSceneAnimation=True)
    cmds.timeEditorComposition("left_composition", edit=True, active=True)

    # a shape with one on the way to it, under an envelope that plays; a shape of a plug-in's
    stepped = box("left_stepped", at=(6, 0, 16))
    far, near = cmds.duplicate(stepped, name="left_far")[0], cmds.duplicate(stepped, name="left_near")[0]
    cmds.move(0, 2, 0, f"{far}.vtx[2:5]", relative=True)
    cmds.move(1, 0.5, 0, f"{near}.vtx[2:5]", relative=True)
    steps = cmds.blendShape(far, stepped, name="left_steps")[0]
    cmds.blendShape(steps, edit=True, inBetween=True, target=(stepped, 0, near, 0.5))
    cmds.delete(far, near)
    keys(steps, "left_far", {1: 0, 24: 1})
    keys(steps, "envelope", {1: 1, 24: 0.5})
    cmds.loadPlugin("mayaUsdPlugin", quiet=True)
    cmds.createNode("mayaUsdProxyShape", name="left_drawnShape", parent=group("left_drawn"))
    # a constraint's share on a node only Maya has; a lattice that bones bend by weights blended
    shares = cmds.createNode("network", name="left_shares")
    held = box("left_held", at=(9, 0, 16))
    cmds.connectAttr(given(shares, "follow", 0.7), f"{cmds.pointConstraint(lead, 'left_ground', held)[0]}.leadW0")
    rounded = ball("left_rounded", 6)
    _ffd, soft, _base = cmds.lattice(rounded, divisions=(2, 3, 2), objectCentered=True, name="left_soft")
    ends = chain(["left_end0", "left_end1"], [(18, -1, 0), (18, 1, 0)])
    keys(ends[1], "rotateZ", {1: 0, 24: 40})
    cmds.skinCluster(*ends, soft, name="left_soft_skin", toSelectedBones=True, skinMethod=2)
    # hair whose strands wear two materials
    cmds.loadPlugin("mtoa", quiet=True)
    hair = group("left_hair", translate=(6, 0, 20))
    for at in (0, 1):
        strand = cmds.curve(name=f"left_strand{at}", degree=3, point=[(at, 0, 0), (at, 1, 0), (at, 2, 0.5), (at, 3, 1)])
        shape = cmds.parent(cmds.listRelatives(strand, shapes=True)[0], hair, shape=True, relative=True)[0]
        cmds.delete(strand)
        cmds.setAttr(f"{shape}.aiRenderCurve", True)
        shade = cmds.shadingNode("aiStandardHair", asShader=True, name=f"left_strands{at}")
        cmds.connectAttr(f"{shade}.outColor", f"{shape}.aiCurveShader")


def tube(name, start, end, radius=0.8):
    """A mesh along X from *start* to *end*, its points in the world."""
    node = cmds.polyCylinder(name=name, height=end[0] - start[0], radius=radius, subdivisionsHeight=12, subdivisionsAxis=8, axis=(1, 0, 0), constructionHistory=False)[0]
    cmds.setAttr(f"{node}.translate", *((a + b) / 2 for a, b in zip(start, end)))
    cmds.makeIdentity(node, apply=True, translate=True)
    return node


def limb(under=None):
    """An arm by an IK, its hand turned by the control that pulls it, skinned."""
    names = chain(["shoulder", "elbow", "wrist"], [(2, 10, 0), (6, 10, -1), (10, 10, 0)], under)
    hand, pole = control("hand", under, (10, 10, 0)), control("pole", under, (6, 10, -8))
    ik = cmds.parent(cmds.ikHandle(name="arm_ik", solver="ikRPsolver", startJoint=names[0], endEffector=names[-1])[0], hand)[0]
    cmds.poleVectorConstraint(pole, ik)
    cmds.orientConstraint(hand, names[-1], maintainOffset=True)
    cmds.skinCluster(*names, tube("arm", (2, 10, 0), (10, 10, 0)), toSelectedBones=True)
    return hand


def swung(hand, main):
    for attr, values in (("translateY", {1: 0, 12: 4, 24: -3}), ("translateX", {1: 0, 12: -2, 24: -1}), ("rotateZ", {1: 0, 24: 50}), ("rotateX", {1: 0, 24: 20})):
        keys(hand, attr, values)
    keys(main, "rotateY", {1: 0, 24: 30})


@case(moved=(("hero:pole.translateY", 3), ("twin:pole.translateX", 2)), points=("hero:arm", "twin:arm"))
def referenced():
    """A rig that is a file of its own, twice: one under a sized group of this file, both with numbers of
    theirs set otherwise here, wires in from here and between the two, and an animation layer over their keys."""
    limb(control("main", None, size=4))
    rig = beside("ref_limb")
    for space in ("hero", "twin"):
        cmds.file(rig, reference=True, namespace=space)
    stage = group("stage", translate=(20, 0, 5), scale=(1.5, 1.5, 1.5), rotateY=30)
    cmds.parent("twin:main_home", stage)
    setting("hero:pole", translate=(1, 2, 0))
    setting("twin:hand", rotateOrder=3)
    for space in ("hero", "twin"):
        swung(f"{space}:hand", f"{space}:main")
    knob = control("knob", None, (0, 0, 8))
    cmds.cutKey("hero:hand", attribute="rotateX", clear=True)
    keys(knob, "rotateX", {1: 0, 24: 90})
    cmds.connectAttr(f"{knob}.rotateX", "hero:hand.rotateY")
    layer = cmds.animLayer("lift")
    cmds.animLayer(layer, edit=True, attribute=["hero:hand.translateY", "twin:hand.translateY", "hero:hand.rotateZ"])
    for node, attr, values in (("hero:hand", "translateY", {1: 0, 12: 4.5}), ("hero:hand", "rotateZ", {1: 0, 24: -30}), ("twin:hand", "translateY", {1: 0, 20: -1})):
        for frame, value in values.items():
            cmds.setKeyframe(node, attribute=attr, animLayer=layer, time=frame, value=value)
    keys(layer, "weight", {1: 1, 24: 0.4})
    cmds.parentConstraint("hero:wrist", "twin:pole_home", maintainOffset=True)


@case(moved=(("pole.translateY", 3),), points=("arm",))
def mirrored_arm():
    """An arm mirrored by a group under a control that is sized, its hand turned by its control, skinned."""
    main = control("main", None, size=8)
    side = group("side", main)
    hand = limb(side)
    setting(side, scaleX=-1)
    setting(main, scale=(1.4, 1.4, 1.4))
    swung(hand, main)


@case(frames=(1, 5, 8.5, 12, 17, 24), moved=(("car.wheel", 0.4),), points=("cab",))
def wheels():
    """A car: its wheels turn by how far it went, each stands on ground that is not flat, and the cab rides on the four."""
    ground = cmds.polyPlane(name="ground", width=60, height=60, subdivisionsX=15, subdivisionsY=15, constructionHistory=False)[0]
    for at, (x, _y, z) in enumerate(cmds.xform(f"{ground}.vtx[{i}]", query=True, translation=True) for i in range(256)):
        cmds.setAttr(f"{ground}.pt[{at}].pnty", math.sin(x * 0.3) * 1.2 + math.cos(z * 0.2) * 0.8)
    cmds.polyTriangulate(ground, constructionHistory=False)
    cmds.delete(ground, constructionHistory=True)
    car = control("car", None, size=6)
    wide, steer = given(car, "wheel", 1.3), given(car, "steer", 0, -30, 30)
    for attr, values in (("translateZ", {1: -12, 24: 18}), ("translateX", {1: 0, 12: 4, 24: -3}), ("rotateY", {1: 0, 12: -10, 24: 12}), ("steer", {1: 0, 8: 20, 20: -25})):
        keys(car, attr, values)
    hits, turns = [], []
    for name, x, z in (("fl", 3, 4), ("fr", -3, 4), ("bl", 3, -4), ("br", -3, -4)):
        over = group(f"{name}_over", car, translate=(x, 0, z))
        hit = cmds.spaceLocator(name=f"{name}_hit")[0]
        cmds.pointConstraint(over, hit)
        cmds.geometryConstraint(ground, hit)
        hits.append(hit)
        rides = group(f"{name}_rides", car, translate=(x, 0, z))
        cmds.pointConstraint(hit, rides, skip=("x", "z"))
        led = group(f"{name}_led", rides)
        if name[0] == "f":
            cmds.connectAttr(steer, f"{led}.rotateY")
        wheel = cmds.parent(cmds.polyCylinder(name=f"{name}_wheel", radius=1.3, height=0.8, axis=(1, 0, 0), subdivisionsAxis=12, constructionHistory=False)[0], led, relative=True)[0]
        setting(wheel, translateY=1.3)
        turns.append(f"{wheel}.rotateX = {car}.translateZ / (2 * 3.14159265 * {wide}) * 360;")
    cmds.expression(name="rolls", string="\n".join(turns))
    cab = group("cab_rides", car)
    cmds.pointConstraint(*hits, cab)
    ahead, aside = group("ahead", car), group("aside", car)
    cmds.pointConstraint("fl_hit", "fr_hit", ahead)
    cmds.pointConstraint("fl_hit", "bl_hit", aside)
    cmds.aimConstraint(ahead, cab, aimVector=(0, 0, 1), upVector=(1, 0, 0), worldUpType="object", worldUpObject=aside)
    box("cab", cab, at=(0, 3, 0), width=5, height=2, depth=11)
    cmds.expression(name="shakes", string=f"cab.translateY = 3 + 0.1 * sin(time * 20) * ({steer} / 30);")


@case(frames=(1, 4.25, 5, 8.5, 9.5, 12, 17, 24), moved=(("lead.translateX", 3),))
def keys_apart():
    """Keys between the frames in every tangent, a curve that goes on past its ends, what reads one, and
    matrices with one end alone: a distance from nothing, a place by a number."""
    lead = control("lead", None, (0, 0, -4))
    own = box("own")
    keys(own, "translateX", {1: 0, 4.25: 3, 9.6: -2, 17.3: 6, 24: 0})
    keys(own, "translateY", {2.5: 0, 7.125: 4})
    cmds.setInfinity(own, attribute="translateY", preInfinite="oscillate", postInfinite="cycleRelative")
    keys(own, "rotateX", {1: 0, 5.5: 200, 12.75: 500, 24: 720})
    cmds.keyTangent(own, attribute="rotateX", weightedTangents=True)
    cmds.keyTangent(own, attribute="rotateX", time=(5.5, 5.5), lock=False, inAngle=60, outAngle=-20, inWeight=2, outWeight=3)
    keys(own, "scaleY", {1: 1, 6.5: 2, 13.5: 1})
    cmds.keyTangent(own, attribute="scaleY", outTangentType="step", time=(6.5, 6.5))
    keys(own, "translateZ", {1: 0, 6.5: 2, 13.5: 1})
    cmds.keyTangent(own, attribute="translateZ", outTangentType="stepnext")
    reads = box("reads", at=(3, 0, 0))
    cmds.connectAttr(f"{own}.translateX", f"{reads}.translateY")
    cmds.expression(name="counts", string=f"{reads}.rotateY = frame * 10; {reads}.translateX = time * 3;")
    far = wired("distanceBetween", "far", inMatrix1=f"{lead}.worldMatrix[0]")
    cmds.connectAttr(f"{far}.distance", f"{box('off')}.translateY")
    held = cmds.createNode("multMatrix", name="moved", skipSelect=True)
    cmds.setAttr(f"{held}.matrixIn[0]", 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 5, 0, 0, 1, type="matrix")
    cmds.connectAttr(f"{lead}.worldMatrix[0]", f"{held}.matrixIn[1]")
    cmds.connectAttr(f"{held}.matrixSum", f"{box('placed')}.offsetParentMatrix")


@case(moved=(("lead.share", 0.4), ("lead.translateX", 3)))
def quaternions_worked():
    """Turns put together out of quaternions by every sum there is of them, and a matrix turned round."""
    lead, over = control("lead", None, (0, 0, -4)), control("over", None, (4, 0, -4))
    keys(lead, "rotateX", {1: 0, 24: 70})
    keys(over, "rotateZ", {1: 10, 24: -50})
    one, two = (wired("eulerToQuat", f"{name}_parts", inputRotate=f"{name}.rotate") for name in ("lead", "over"))
    ends = {
        "added": wired("quatAdd", "added_sum", input1Quat=f"{one}.outputQuat", input2Quat=f"{two}.outputQuat"),
        "taken": wired("quatSub", "taken_sum", input1Quat=f"{one}.outputQuat", input2Quat=(0.1, 0, 0, 0.3)),
        "turned": wired("quatConjugate", "turned_back", inputQuat=f"{one}.outputQuat"),
        "opposed": wired("quatNegate", "opposed_to", inputQuat=f"{two}.outputQuat"),
    }
    for at, (name, node) in enumerate(ends.items()):
        whole = wired("quatNormalize", f"{name}_whole", inputQuat=f"{node}.outputQuat")
        told = wired("quatToEuler", f"{name}_angles", inputQuat=f"{whole}.outputQuat")
        cmds.connectAttr(f"{told}.outputRotate", f"{box(name, at=(3 * at, 0, 0))}.rotate")
    cmds.connectAttr(given(lead, "share", 0.2), "taken_sum.input2QuatY")
    back = wired("inverseMatrix", "seen_back", inputMatrix=f"{lead}.worldMatrix[0]")
    parts = wired("decomposeMatrix", "seen_parts", inputMatrix=f"{back}.outputMatrix")
    seen = box("seen")
    cmds.connectAttr(f"{parts}.outputTranslate", f"{seen}.translate")
    cmds.connectAttr(f"{parts}.outputRotate", f"{seen}.rotate")


@case(plugs=("dials.kind", "dials.few", "dials.many", "dials.on", "dials.much"))
def layered_counts():
    """An animation layer over a choice, whole numbers short and long, a switch and a plain number, each of
    which moves something."""
    dials = control("dials", None, (0, 0, -4))
    numbers = {"kind": {"kind": "enum", "enumName": "low:middle:high:top"}, "few": {"kind": "short"}, "many": {"kind": "long"}, "on": {"kind": "bool"}, "much": {}}
    layer = cmds.animLayer("Counts")
    for at, (name, how) in enumerate(numbers.items()):
        plug = given(dials, name, 0, **how)
        keys(dials, name, {1: 0, 12: 1} if name == "on" else {1: 0, 12: 2, 20: 1})
        cmds.animLayer(layer, edit=True, attribute=plug)
        for frame, value in ({6: 1, 17: 0} if name == "on" else {1: 0, 6: 1, 17: 3}).items():
            cmds.setKeyframe(dials, attribute=name, time=frame, value=value, animLayer=layer)
        cmds.connectAttr(plug, f"{box(f'{name}_shown', at=(3 * at, 0, 0))}.translateY")


@case(moved=(("dials.roll", 200), ("dials.pitch", 110), ("dials.yaw", -160)))
def skipped_turns():
    """Constraints that leave their node one of its three angles, or two, each keyed past a quarter turn, off what turns
    past a half and round: an orient and a parent constraint, one held off, one of two targets, on plain nodes and on
    joints that have an orient."""
    lead, dials, turned = control("lead", None, (0, 0, 6)), group("dials"), control("turned", None, (6, 0, 6))
    for axis, values in zip("XYZ", ({1: 20, 12: 190, 24: 400}, {1: -30, 12: 100, 24: -130}, {1: 0, 12: -170, 24: 250})):
        keys(lead, f"rotate{axis}", values)
    for axis, name in zip("XYZ", ("roll", "pitch", "yaw")):
        cmds.connectAttr(given(dials, name, 10.0), f"{turned}.rotate{axis}")
    ways = {
        "orient": lambda node, left: cmds.orientConstraint(lead, node, skip=left),
        "parent": lambda node, left: cmds.parentConstraint(lead, node, skipRotate=left, maintainOffset=True),
        "held": lambda node, left: cmds.orientConstraint(turned, node, skip=left, offset=(40, -25, 70)),
        "both": lambda node, left: cmds.orientConstraint(turned, lead, node, skip=left),
    }
    for row, left in enumerate((["x"], ["y"], ["z"], ["x", "z"])):
        for at, (way, holds) in enumerate(ways.items()):
            name, place = f"{way}_{''.join(left)}", (3 * at, 0, -3 * row)
            node = box(name, at=place) if row % 2 else chain([name, f"{name}_end"], [place, (place[0] + 1, 1, place[2])])[0]
            for turn, axis in enumerate(left):
                keys(node, f"rotate{axis.upper()}", {1: 0, 12: 100 - 30 * turn, 24: -140 + 60 * turn})
            holds(node, left)


# --------------------------------------------------------------------- what Maya plays of it
@case(moved=(("dials.share", 0.25), ("dials.other", 0.3)))
def turn_shares():
    """The turn of an orient constraint, two axes of it taken by one number's share and the third by one of its own: one
    that stands, one that keys play, one another number turns, each on each axis; and sizes given along some axes alone."""
    lead, dials = control("lead", None, (0, 0, 4)), group("dials")
    keys(lead, "rotateX", {1: 0, 24: 50})
    keys(lead, "rotateZ", {1: 10, 12: -20, 24: 30})
    given(dials, "share", 0.5)
    given(dials, "other", 0.8)
    for at, (axis, way) in enumerate(itertools.product("XYZ", ("stands", "keyed", "led"))):
        node = box(f"part{at}", at=(3 * at, 0, 0), width=2)
        held = cmds.orientConstraint(lead, node)[0]
        for axes in ("XYZ".replace(axis, ""), axis):
            mix = wired("pairBlend", f"{node}_{axes}", **{f"inRotate{one}1": 5.0 * "XYZ".index(one) for one in axes}, **{f"inRotate{one}2": f"{held}.constraintRotate{one}" for one in axes})
            if axes != axis or way == "led":
                cmds.connectAttr("dials.share" if axes != axis else "dials.other", f"{mix}.weight")
            elif way == "stands":
                cmds.setAttr(f"{mix}.weight", 0.4)
            else:
                keys(mix, "weight", {1: 0, 24: 1})
            for one in axes:
                cmds.connectAttr(f"{mix}.outRotate{one}", f"{node}.rotate{one}", force=True)
    big = control("big", None, (0, 0, 8))
    keys(big, "scaleX", {1: 1, 24: 2})
    keys(big, "scaleY", {1: 1, 24: 0.6})
    keys(big, "scaleZ", {1: 1, 12: 1.5, 24: 1})
    for at, axis in enumerate("xyz"):
        node = box(f"grown{at}", at=(3 * at, 3, 0), scale=(1.1, 1.2, 1.3))
        cmds.scaleConstraint(big, node, skip=axis)
        keys(node, f"scale{axis.upper()}", {1: 1.1, 24: 0.7})


@case()
def left_unsaid():
    """What of a scene falls short in another app, unseen till it is looked for: a tangent a studio's script may give, a
    UV seam cut and not moved apart on a mesh shown smooth, points of a curve a hand moved over what bends it."""
    lead = control("lead", None)
    keys(lead, "translateX", {1: 0, 9: 3, 24: 1})
    cmds.keyTangent(lead, attribute="translateX", inTangentType="autocustom", outTangentType="autocustom")
    cut = cmds.polyPlane(name="left_cut", subdivisionsX=4, subdivisionsY=4, width=3, height=3, constructionHistory=False)[0]
    setting(cut, translate=(5, 0, 0))
    seam = cmds.polyListComponentConversion([f"{cut}.vtx[{at}]" for at in (2, 7, 12)], fromVertex=True, toEdge=True, internal=True)
    cmds.polyMapCut(seam)
    cmds.delete(cut, constructionHistory=True)
    cmds.setAttr("left_cutShape.displaySmoothMesh", 2)
    way = cmds.curve(name="left_way", degree=3, point=[(0, 0, 4), (2, 1, 4), (4, 0, 4), (6, 1, 4), (8, 0, 4)])
    bones = chain(["left_way0", "left_way1"], [(0, 0, 4), (4, 0, 4)])
    keys(bones[1], "rotateZ", {1: 0, 24: 30})
    cmds.skinCluster(*bones, way, name="left_way_skin", toSelectedBones=True)
    cmds.setAttr(f"{cmds.listRelatives(way, shapes=True, noIntermediate=True)[0]}.controlPoints[2]", 0, 0.5, 0)


@case(moved=[("main.translateX", 5)])
def clips_beside_keys():
    """A chain one joint of which a clip of the Time Editor plays, stretched, the next keys of its own."""
    control("main", None, size=3)
    upper, lower, _end = chain(("upper", "lower", "end"), ((0, 0, 0), (0, 4, 0), (0, 8, 0)), "main")
    keys(upper, "rotateZ", {1: 0, 7: 40, 12: -20})
    composition = cmds.timeEditorComposition("Composition1")
    cmds.timeEditorTracks(composition, edit=True, addTrack=-1, trackName="Arm")
    clip = cmds.timeEditorClip("swing", track=f"{composition}|Arm", addObjects=upper, startTime=1, type=("animCurveTA",), recursively=False)
    cmds.timeEditorClip(edit=True, clipId=clip, scaleEnd=24)
    keys(lower, "rotateZ", {1: 0, 12: -50, 24: 10})
    box("sleeve", lower, (0, 6, 0), 1, 3, 1)


def seen():
    """Every transform and joint a person sees, by its shortest name."""
    out = []
    for node in cmds.ls(type="transform") or []:
        kinds = {kind for each in (node, *(cmds.listRelatives(node, shapes=True, fullPath=True) or [])) for kind in cmds.nodeType(each, inherited=True)}
        if "->" not in node and "|" not in node and not kinds.intersection(WORKS) and node not in CAMERAS:  # nor what stands in a curve's own space, or at several places
            out.append(node)
    return out


def stands(node):
    held = cmds.getAttr(f"{node}.worldMatrix[0]")
    pivot = [*cmds.getAttr(f"{node}.rotatePivot")[0], 1.0]
    return [round(v, 7) + 0.0 for v in held + [sum(pivot[i] * held[4 * i + j] for i in range(4)) for j in range(3)]]


def drawn(node):
    """``(the word its points are held by, where each is)`` of the mesh, the surface or the curve *node* draws."""
    shape = cmds.listRelatives(node, shapes=True, noIntermediate=True, fullPath=True)[0]
    path, kind = om.MSelectionList().add(shape).getDagPath(0), cmds.nodeType(shape)
    spots = om.MFnMesh(path).getPoints(om.MSpace.kWorld) if kind == "mesh" else (om.MFnNurbsSurface(path) if kind == "nurbsSurface" else om.MFnNurbsCurve(path)).cvPositions(om.MSpace.kWorld)
    return "points" if kind == "mesh" else "cv", [round(v, 6) + 0.0 for spot in spots for v in list(spot)[:3]]


def played(nodes, plugs, points):
    out = {node: stands(node) for node in nodes}
    out.update({plug: [float(cmds.getAttr(plug))] for plug in plugs})
    for node in points:
        word, spots = drawn(node)
        out[f"{node}.{word}"] = spots
    return out


def fresh():
    cmds.file(new=True, force=True)
    for plugin in ("matrixNodes", "quatNodes"):
        cmds.loadPlugin(plugin, quiet=True)
    cmds.currentUnit(linear="cm", angle="deg", time="film")
    cmds.playbackOptions(minTime=1, maxTime=24, animationStartTime=1, animationEndTime=24)


def saved(name):
    path = f"{FOLDER[0]}{name}.ma"
    cmds.file(rename=path)
    cmds.file(save=True, type="mayaAscii", force=True)
    BESIDE.append(path)
    return path


def beside(name):
    """What is in the scene, as a file of its own that the scene made after may reference: its path."""
    path = saved(name)
    fresh()
    return path


def packed(path):
    """The file at *path* zipped, each file it names beside it by its name alone: where one was made is nobody's to know."""
    with open(path, "rb") as said, gzip.GzipFile(f"{path}.gz", "wb", mtime=0) as out:
        out.write(said.read().replace(FOLDER[0].encode("utf-8"), b""))
    os.remove(path)


def make(name, folder):
    build, frames, moved, plugs, points = CASES[name]
    FOLDER[:], BESIDE[:] = [f"{os.path.abspath(folder)}/".replace(os.sep, "/")], []
    fresh()
    build()
    cmds.currentTime(1)
    path = saved(name)
    cmds.evaluationManager(mode="parallel")
    cmds.file(path, open=True, force=True, prompt=False)
    nodes = seen()
    for frame in (24, *frames):  # what rides a mesh stands as it was saved until a second frame is shown
        cmds.currentTime(frame)
    out = {}
    for frame in frames:
        cmds.currentTime(frame)
        out[f"{frame:g}"] = played(nodes, plugs, points)
    cmds.currentTime(frames[0])
    by_hand = {}
    for plug, by in moved:
        node = plug.partition(".")[0]
        was = cmds.getAttr(plug)
        if any(cmds.connectionInfo(led, isDestination=True) for led in (plug, f"{node}.translate")):
            raise RuntimeError(f"{plug} is keyed or driven: a hand's move of it is a key")
        cmds.setAttr(plug, was + by)
        by_hand[plug] = played(nodes, (*plugs, *(() if plug.split(".")[1].startswith("translate") else (plug,))), points)
        cmds.setAttr(plug, was)
    out["moved"], inside = by_hand, len(cmds.ls())
    cmds.file(new=True, force=True)
    for file in BESIDE:
        packed(file)
    with gzip.GzipFile(f"{FOLDER[0]}{name}.json.gz", "wb", mtime=0) as plays:
        plays.write(json.dumps(out, separators=(",", ":")).encode("utf-8"))
    print(f"MADE {name}: {len(nodes)} nodes, {inside} in all, {len(frames)} frames, {len(by_hand)} moved", flush=True)


def main(words):
    folder, *names = words
    faults = 0
    for name in names or CASES:
        try:
            make(name, folder)
        except Exception as error:  # noqa: BLE001 - the next is made all the same
            import traceback

            traceback.print_exc()
            print(f"FAULT {name}: {error}", flush=True)
            faults += 1
    ptk.ProcessExit.hard_exit(int(bool(faults)))


if __name__ == "__main__":
    main(sys.argv[1:])
