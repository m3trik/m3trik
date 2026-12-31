#!/usr/bin/python
# coding=utf-8
"""The odd cases' Maya side, run in a mayapy ``test_odd_cases.py`` starts.

    mayapy odd_maya.py <job.json>

The job (``{"step", "roots", "out", "land", "results"}``) names one step:

- ``make``: build the Maya scene of odd cases (:func:`scene`) and save it;
- ``write``: open it and carry it out by the real ``BlenderBridge``: saved as
  a ``.blend``, and as a transfer file;
- ``land``: bring each of ``land``'s files in (:func:`land`) and read what
  arrived (:func:`look`).

It writes the job's ``results`` and prints ``===STEP OK===`` last.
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
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import maya.standalone  # noqa: E402

maya.standalone.initialize(name="python")

import maya.cmds as cmds  # noqa: E402
import maya.api.OpenMaya as om  # noqa: E402

import section_watch  # noqa: E402

section_watch.watch()

OUT = JOB["out"]
FRAMES = (1, 10, 20)


def key(node, attr, values, step=False):
    for frame, value in zip(FRAMES, values):
        cmds.setKeyframe(node, attribute=attr, time=frame, value=value)
    if step:
        cmds.keyTangent(node, attribute=attr, outTangentType="step")


def cube(name, x, parent=None):
    node = cmds.polyCube(name=name, constructionHistory=False)[0]
    cmds.setAttr(node + ".translate", x, 0, 0)
    return cmds.parent(node, parent)[0] if parent else node


def group(name, parent=None, **attrs):
    node = cmds.group(empty=True, name=name, **({"parent": parent} if parent else {}))
    for attr, value in attrs.items():
        cmds.setAttr(f"{node}.{attr}", *value)
    return node


def textured(name, path):
    """A standardSurface whose color is the file *path*; its shading group."""
    shader = cmds.shadingNode("standardSurface", asShader=True, name=name)
    shading = cmds.sets(renderable=True, noSurfaceShader=True, empty=True, name=name + "SG")
    cmds.connectAttr(shader + ".outColor", shading + ".surfaceShader")
    image = cmds.shadingNode("file", asTexture=True, name=name + "_file")
    cmds.setAttr(image + ".fileTextureName", path, type="string")
    cmds.connectAttr(image + ".outColor", shader + ".baseColor")
    return shading


def scene():
    """One object per case a scene meets and the rigs' fixtures hold none of."""
    cmds.file(new=True, force=True)
    cmds.playbackOptions(minTime=1, maxTime=20, animationStartTime=1, animationEndTime=20)
    # Hidden each way a screen hides.
    cube("by_layer", 1)
    layer = cmds.createDisplayLayer(name="odd_layer", number=1, empty=True)
    cmds.editDisplayLayerMembers(layer, "by_layer")
    cmds.setAttr(layer + ".visibility", 0)
    cube("by_override", 2)
    cmds.setAttr("by_override.overrideEnabled", 1)
    cmds.setAttr("by_override.overrideVisibility", 0)
    cube("by_shape", 3)
    cmds.setAttr("by_shapeShape.visibility", 0)
    cube("by_itself", 4)
    cmds.setAttr("by_itself.visibility", 0)
    group("off_grp", visibility=(0,))
    cube("under_off", 5, "off_grp")
    # Shown and hidden in time, on an object and on what holds one.
    cube("blink", 6)
    key("blink", "visibility", (1, 0, 1), step=True)
    group("blink_grp")
    cube("under_blink", 7, "blink_grp")
    key("blink_grp", "visibility", (0, 1, 0), step=True)
    # A group, an empty one, a locator.
    group("holds_one")
    cube("held", 8, "holds_one")
    group("holds_none")
    cmds.spaceLocator(name="point")
    cmds.setAttr("point.translate", 9, 0, 0)
    cmds.setAttr("point.localScale", 3, 3, 3)
    # One mesh, three places.
    cube("shared_a", 10)
    for index, name in enumerate(("shared_b", "shared_c")):
        cmds.instance("shared_a", name=name)
        cmds.setAttr(name + ".translateX", 11 + index)
    # Controls as they draw.
    cmds.circle(name="wide", radius=5, constructionHistory=False)
    key("wide", "translateX", (0, 5, 0))
    cmds.circle(name="narrow", radius=0.5, constructionHistory=False)
    # Told apart by color: an override by its RGB, a wireframe color.
    for attr, value in (("overrideEnabled", (1,)), ("overrideRGBColors", (1,)), ("overrideColorRGB", (0.8, 0.1, 0.05))):
        cmds.setAttr(f"wideShape.{attr}", *value)
    cmds.color("narrow", rgbColor=(0.1, 0.4, 0.9))
    # One short name under two parents, one of them hidden.
    for index, parent in enumerate(("first", "second")):
        group(parent)
        group("twin", parent)
        cube("twin_mesh", 13 + index, f"{parent}|twin")
        key(f"{parent}|twin", "translateY", (0, 2 + index, 0))
    cmds.setAttr("second|twin.visibility", 0)
    # A texture that is there, one that is lost.
    cube("lost", 15)
    cmds.sets("lost", forceElement=textured("LOST", "sourceimages/not_there.png"))
    cube("found", 16)
    cmds.sets("found", forceElement=textured("FOUND", os.path.join(OUT, "tex.png").replace("\\", "/")))
    # Two materials, a face at a time, on a mesh whose history is live.
    cube("striped", 17)
    cmds.sets("striped.f[1:2]", "striped.f[4:5]", forceElement=textured("UPPER", ""))
    cmds.sets("striped.f[0]", "striped.f[3]", forceElement=textured("LOWER", ""))
    cmds.select(clear=True)
    cmds.skinCluster(cmds.joint(name="striped_jnt", position=(17, 0, 0)), "striped", toSelectedBones=True)
    key("striped_jnt", "translateY", (0, 2, 0))
    cmds.setAttr("striped_jnt.drawStyle", 2)
    # A deformer no carrier states.
    cmds.polyCylinder(name="bent", subdivisionsHeight=6, constructionHistory=False)
    cmds.setAttr("bent.translate", 18, 0, 0)
    _, cage, _ = cmds.lattice("bent", divisions=(2, 3, 2), objectCentered=True)
    key(cage, "rotateZ", (0, 40, 0))
    # A channel keyed still, a node that ignores its parent, a shear, a squash.
    cube("still", 20)
    key("still", "translateY", (3, 3, 3))
    key("still", "translateX", (20, 22, 20))
    group("raised", translate=(0, 10, 0))
    cube("stays", 21, "raised")
    cmds.setAttr("stays.inheritsTransform", 0)
    cube("sheared", 22)
    cmds.setAttr("sheared.shearXY", 0.5)
    group("squash", scale=(1, 3, 1))
    cube("turned", 23, "squash")
    cmds.setAttr("turned.rotateZ", 30)
    key("turned", "rotateX", (0, 60, 0))
    # A person's own attributes, one keyed.
    cube("noted", 24)
    cmds.addAttr("noted", longName="glow", attributeType="double", keyable=True)
    key("noted", "glow", (0, 1, 0))
    cmds.addAttr("noted", longName="note", dataType="string")
    cmds.setAttr("noted.note", "hi", type="string")
    cmds.camera(name="view1")
    cmds.directionalLight(name="sun1", intensity=2)
    # What only Maya sets: a control's color, its line, its limits, an outliner's; how a mesh is drawn and rendered.
    cmds.setAttr("noted.overrideEnabled", 1)
    cmds.setAttr("noted.overrideColor", 13)
    cmds.setAttr("noted.useOutlinerColor", 1)
    cmds.setAttr("noted.outlinerColor", 1, 0.5, 0, type="double3")
    cmds.transformLimits("noted", translationX=(-50, 50), enableTranslationX=(1, 1), rotationZ=(-30, 45), enableRotationZ=(1, 0))
    cmds.setAttr("notedShape.displaySmoothMesh", 2)
    cmds.setAttr("notedShape.smoothLevel", 3)
    cmds.setAttr("notedShape.castsShadows", 0)
    cmds.polyCrease("noted.e[0:3]", value=3)
    cmds.polyCrease("noted.vtx[5]", vertexValue=1.5)
    cmds.delete("noted", constructionHistory=True)
    cmds.setAttr("view1Shape1.displayResolution", 1)
    # A bend whose handle is turned as it plays, a twist about an object's own axis.
    for name, x in (("curled", 25), ("wrung", 28)):
        cmds.polyCylinder(name=name, height=4, radius=0.5, subdivisionsHeight=8, constructionHistory=False)
        cmds.setAttr(name + ".translate", x, 0, 0)
    bend, handle = cmds.nonLinear("curled", type="bend", curvature=60)
    cmds.setAttr(handle + ".rotateZ", 10)
    key(handle, "rotateY", (0, 90, 0))
    twist, _ = cmds.nonLinear("wrung", type="twist")
    key(twist, "endAngle", (0, 120, 0))
    # Turned about one point and sized about another, sheared or not; a lamp that turns about a pivot.
    for index, (name, shear) in enumerate((("two_points", 0), ("two_sheared", 0.4))):
        cube(name, 33 + 3 * index)
        for attr, value in (("scale", (2, 3, 1)), ("rotatePivot", (1, 0, 0)), ("rotatePivotTranslate", (0, 0, 0.5)), ("scalePivot", (0, 1, 0)), ("scalePivotTranslate", (0, 0.25, 0))):
            cmds.setAttr(f"{name}.{attr}", *value)
        cmds.setAttr(name + ".shearXY", shear)
        key(name, "rotateZ", (0, 45, 90))
    lamp = cmds.listRelatives(cmds.pointLight(name="swung", intensity=2), parent=True)[0]
    cmds.xform(lamp, translation=(40, 0, 0), pivots=(2, 0, 0))
    key(lamp, "rotateZ", (0, 45, 90))
    # A mesh over a joint, and one between two.
    cube("carries", 43)
    key("carries", "rotateZ", (0, 30, 0))
    cmds.select(clear=True)
    cmds.joint(name="root_jnt", position=(46, 0, 0))
    cmds.parent(cmds.joint(name="carried_jnt", position=(0, 0, 0)), "carries", relative=True)
    cube("between", 1, "root_jnt")
    cmds.parent(cmds.joint("root_jnt", name="tip_jnt"), "between", relative=True)
    cmds.setAttr("tip_jnt.translate", 0, 2, 0)
    key("root_jnt", "rotateZ", (0, 30, 0))
    # A sky that brightens, and a strand of hair.
    cmds.loadPlugin("mtoa", quiet=True)
    sky = cmds.createNode("aiSkyDomeLight", name="duskShape", parent=cmds.group(empty=True, name="dusk"))
    cmds.setAttr(sky + ".color", 0.2, 0.3, 0.5, type="double3")
    key(sky, "intensity", (0.5, 2, 0.5))
    strand = cmds.curve(name="strand", degree=3, point=[(30, 0, 0), (30, 1, 0), (31, 2, 0), (31, 3, 0), (30, 4, 1)])
    cmds.setAttr(strand + ".aiRenderCurve", 1)
    cmds.setAttr(strand + ".aiCurveWidth", 0.2)


def write():
    """The Maya scene of odd cases, carried out both ways."""
    from mayatk import BlenderBridge

    cmds.workspace(OUT, openWorkspace=True)  # a person's scene is open in its project
    cmds.file(os.path.join(OUT, "m.ma"), open=True, force=True)
    bridge = BlenderBridge()
    sent = bridge.save_as(os.path.join(OUT, "m.sent.blend"))
    written = bridge.write_transfer(os.path.join(OUT, "file", "m.ma"))
    return {"sent": bool(sent), "written": bool(written)}


def land(how, path):
    """The scene *path* becomes: ``open`` (as it was saved), ``pull`` (the
    real ``BlenderSceneImport``), ``read`` (a transfer file, with no Blender to
    be found)."""
    from mayatk import BlenderSceneImport

    if how == "open":
        cmds.file(path, open=True, force=True)
        return
    cmds.file(new=True, force=True)
    importer = BlenderSceneImport(log_level="WARNING")
    if how == "pull":
        importer.import_scene(path, use_cache=False)
        return
    found = type(importer).blender_path
    type(importer).blender_path = property(lambda self: None)
    try:
        importer.import_payload(path, scene_settings=True)
    finally:
        type(importer).blender_path = found


def rounded(values):
    return [round(float(v), 6) + 0.0 for v in values]


def plain(path):
    """*path* as it reads wherever the run's folder is."""
    return str(path).replace("\\", "/").replace(OUT.replace("\\", "/"), "<out>")


def on_screen(node):
    """Whether Maya draws *node* (its shape, where it has one), whatever hides
    it: a flag on any node of its path, a layer, an override."""
    shapes = cmds.listRelatives(node, shapes=True, fullPath=True, noIntermediate=True)
    found = om.MSelectionList()
    for path in shapes or [node]:
        found.add(path)
    return any(found.getDagPath(i).isVisible() for i in range(found.length()))


def worn(shapes):
    """``{each material of the meshes *shapes*: how many faces of them wear it}``."""
    count = Counter()
    for shape in shapes:
        path = om.MGlobal.getSelectionListByName(shape).getDagPath(0)
        if path.apiType() != om.MFn.kMesh:
            continue
        groups, faces = om.MFnMesh(path).getConnectedShaders(path.instanceNumber())
        shaders = [cmds.listConnections(om.MFnDependencyNode(group).name() + ".surfaceShader") or [None] for group in groups]
        count.update(shaders[face][0] for face in faces if face >= 0)
    return {name: faces for name, faces in count.items() if name}


def keyed(curve):
    """``{the frame of each of *curve*'s keys, as it is written: its value}``."""
    times, values = (cmds.keyframe(curve, query=True, **{asked: True}) or [] for asked in ("timeChange", "valueChange"))
    return {f"{time:.6g}": round(value, 6) + 0.0 for time, value in zip(times, values)}


def told(node):
    """``{attribute: its value}`` of each of *node*'s own that Maya itself says is not at its
    default: whatever a trip loses of a node shows here, listed by no one."""
    held, out = om.MGlobal.getSelectionListByName(node).getDependNode(0), {}
    fn = om.MFnDependencyNode(held)
    for index in range(fn.attributeCount()):
        attr = om.MFnAttribute(fn.attribute(index))
        if attr.array or not attr.writable or attr.hidden or attr.dynamic or attr.name in STANDS:
            continue
        above, arrayed = attr.parent, False
        while not above.isNull() and not arrayed:
            arrayed, above = om.MFnAttribute(above).array or om.MFnAttribute(above).name in STANDS, om.MFnAttribute(above).parent
        plug = om.MPlug(held, fn.attribute(index))
        if arrayed or plug.isCompound or plug.isDestination or plug.isDefaultValue():
            continue
        if attr.name.endswith("Limit") and not cmds.getAttr(f"{node}.{attr.name}Enable"):
            continue  # one that is off
        try:
            value = cmds.getAttr(f"{node}.{attr.name}")
        except (RuntimeError, ValueError):
            continue
        if isinstance(value, (bool, int, float, str)):
            out[attr.name] = round(value, 6) if isinstance(value, float) else plain(value)
    return out


#: What :func:`told` leaves to the rows beside it: where a node stands, and what Maya notes for itself.
STANDS = frozenset("translate rotate scale rotatePivot scalePivot rotatePivotTranslate scalePivotTranslate shear currentUVSet uvPivotX uvPivotY tweak showManipDefault handleWidth vertexColorSource".split())


def look():
    """``{node: what a person sees of it}`` of the open scene."""
    started = {cmds.listRelatives(c, parent=True)[0] for c in cmds.ls(cameras=True) if cmds.camera(c, query=True, startupCamera=True)}
    nodes = [n for n in cmds.ls(type="transform", long=True) if n.split("|")[1] not in started]
    rows = {n: {"at": {}, "box": {}, "shown": {}} for n in nodes}
    for frame in FRAMES:
        cmds.currentTime(frame)
        for node, row in rows.items():
            row["at"][str(frame)] = rounded(cmds.xform(node, query=True, matrix=True, worldSpace=True))
            row["shown"][str(frame)] = on_screen(node)
            if cmds.listRelatives(node, shapes=True, noIntermediate=True, type="mesh"):
                row["box"][str(frame)] = rounded(cmds.exactWorldBoundingBox(node))
    for node, row in rows.items():
        shapes = cmds.listRelatives(node, shapes=True, fullPath=True, noIntermediate=True) or []
        row["kind"] = sorted(cmds.nodeType(s) for s in shapes)
        row["shares"] = sorted({p.rsplit("|", 1)[-1] for s in shapes for p in cmds.listRelatives(s, allParents=True, fullPath=True)})
        row["notes"] = {a: str(cmds.getAttr(f"{node}.{a}"))[:60] for a in cmds.listAttr(node, userDefined=True) or []}
        curves = cmds.listConnections(node, source=True, destination=False, type="animCurve", connections=True) or []
        row["keys"] = {
            plug.rsplit(".", 1)[-1]: keyed(curve)
            for plug, curve in zip(curves[::2], curves[1::2])
        }
        row["materials"] = worn(shapes)
        row["set"] = {f"{at}{name}": value for at, held in [("", node), *(("shape.", s) for s in shapes[:1])] for name, value in told(held).items()}
        if "nurbsCurve" in row["kind"]:
            row["draws"] = [
                [cmds.getAttr(s + ".degree"), cmds.getAttr(s + ".spans"), rounded([cmds.getAttr(s + ".aiCurveWidth")]) if cmds.attributeQuery("aiRenderCurve", node=s, exists=True) and cmds.getAttr(s + ".aiRenderCurve") else None]
                for s in shapes
            ]
    built_in = os.path.dirname(os.path.dirname(os.path.dirname(os.__file__))).replace("\\", "/").lower()
    files = {plain(cmds.getAttr(f + ".fileTextureName") or "") for f in cmds.ls(type="file")}
    sky = {}
    for dome in cmds.ls(type="aiSkyDomeLight") if cmds.pluginInfo("mtoa", query=True, loaded=True) else ():
        sky[dome] = [rounded([*cmds.getAttr(dome + ".color", time=frame)[0], cmds.getAttr(dome + ".intensity", time=frame)]) for frame in FRAMES]
    rows["(scene)"] = {
        "rate": cmds.currentUnit(query=True, time=True),
        "range": rounded([cmds.playbackOptions(query=True, minTime=True), cmds.playbackOptions(query=True, maxTime=True)]),
        "sky": sky,
        "looks": {name: told(name) for name in sorted({name for row in rows.values() for name in row["materials"]})},
        "textures": sorted(f for f in files if f and "/presets/" not in f and not f.lower().startswith(built_in)),
    }
    return rows


def main():
    if JOB["step"] == "make":
        scene()
        cmds.file(rename=os.path.join(OUT, "m.ma"))
        cmds.file(save=True, type="mayaAscii", force=True)
        results = {}
    elif JOB["step"] == "write":
        results = write()
    else:
        results = {}
        for name, (how, path, keep) in JOB["land"].items():
            try:
                land(how, path)
                results[name] = look()
                if keep:
                    cmds.file(rename=keep)
                    cmds.file(save=True, type="mayaAscii", force=True)
            except Exception:  # noqa: BLE001 - the row says it
                results[name] = {"error": traceback.format_exc()[-2000:]}
    with open(JOB["results"], "w", encoding="utf-8") as fh:
        json.dump(results, fh, indent=1, sort_keys=True)
    print("===STEP OK===", flush=True)


main()
maya.standalone.uninitialize()
