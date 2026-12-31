#!/usr/bin/python
# coding=utf-8
"""The transfer matrix's Maya side, run in a mayapy the suite starts.

    mayapy maya_driver.py <job.json>

The job (``{"step", "roots", "out", "fixtures", "modes", "cases", "results"}``)
names one step:

- ``send``: build each fixture, record its truth (every transform's world
  matrix and every mesh's world points at each frame, the skins, the rig's
  machinery) and send it by the real ``BlenderBridge().save_as`` in each mode,
  keeping the scene the sends left (``<fixture>.mb``), which a return is
  counted against;
- ``back``: convert each sent ``.blend``, and the one Blender pulled, by the
  real ``BlenderSceneImport`` into an empty scene, measured against the truth,
  and keep the scene that made (``<fixture>.<mode>.back.mb``);
- ``again``: send that scene there again as the first send was;
- ``edit``: convert each edited ``.blend`` (``blender_driver.py``'s ``edit``)
  and the one it was edited from, each into an empty scene: what the edit
  changed in what arrives, and how far each node stands from where Blender
  had it;
- ``homes``: open each trip scene and what each lap brought home of it (:func:`home`).

It writes the job's ``results`` and prints ``===STEP OK===`` last.
"""

import itertools
import json
import math
import os
import re
import sys
import time
import traceback

JOB = json.load(open(sys.argv[1], encoding="utf-8"))
for _root in reversed(JOB["roots"]):
    if _root not in sys.path:
        sys.path.insert(0, _root)
_here = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [_here, os.path.dirname(_here)]

import maya.standalone  # noqa: E402

maya.standalone.initialize(name="python")

import maya.cmds as cmds  # noqa: E402
import maya.api.OpenMaya as om  # noqa: E402

import pythontk as ptk  # noqa: E402

import fixtures as fx  # noqa: E402
import key_fidelity as kf  # noqa: E402
import nearness  # noqa: E402
import section_watch  # noqa: E402

section_watch.watch()

#: A rig verdict the receiving Blender logs (``RigTransfer``'s warnings).
RIG_LINE = re.compile(r"Rig (\w+): (\S+)")

#: What Maya itself warned of or refused since this was last emptied (:func:`said`).
HEARD = []
_KINDS = {om.MCommandMessage.kWarning: "warning", om.MCommandMessage.kError: "error"}
om.MCommandMessage.addCommandOutputCallback(lambda text, kind, _data=None: HEARD.append(f"{_KINDS[kind]}: {text.strip()}") if kind in _KINDS else None)


# ------------------------------------------------------------------- reading
def leaf(path):
    """A path's last name, its namespace dropped."""
    return path.rsplit("|", 1)[-1].rsplit(":", 1)[-1]


def bare(path):
    """A path with every namespace dropped."""
    return "|".join(p.rsplit(":", 1)[-1] for p in path.split("|"))


def world_points(node):
    shapes = cmds.listRelatives(node, shapes=True, noIntermediate=True, type="mesh", fullPath=True) or []
    if not shapes:
        return None
    fn = om.MFnMesh(om.MSelectionList().add(shapes[0]).getDagPath(0))
    return [list(p)[:3] for p in fn.getPoints(om.MSpace.kWorld)]


def smooth_points(node):
    """The world points of the mesh Maya draws of *node* where its smooth preview is on."""
    shape = cmds.listRelatives(node, shapes=True, noIntermediate=True, type="mesh", fullPath=True)[0]
    path = om.MSelectionList().add(shape).getDagPath(0)
    drawn = om.MFnMesh(om.MFnDependencyNode(path.node()).findPlug("outSmoothMesh", False).asMObject())
    return [list(p * path.inclusiveMatrix())[:3] for p in drawn.getPoints()]


def transforms():
    return [n for n in cmds.ls(type="transform", long=True) if not cmds.listRelatives(n, shapes=True, type="camera")]


def roots():
    return [top for top in cmds.ls(assemblies=True, long=True) if not cmds.listRelatives(top, shapes=True, type="camera")]


def pivot(node, matrix=None):
    """Where the point *node* turns and sizes about stands in the world (its scale
    pivot through its world *matrix*): where Blender has the node's origin. A node
    with no pivot of its own has it at its matrix's own origin."""
    m = matrix or cmds.xform(node, query=True, worldSpace=True, matrix=True)
    x, y, z = cmds.getAttr(node + ".scalePivot")[0]
    return [x * m[i] + y * m[4 + i] + z * m[8 + i] + m[12 + i] for i in range(3)]


def axes(matrix):
    """The three axes of a world *matrix*, each as long as the node is sized along it."""
    return [matrix[0:3], matrix[4:7], matrix[8:11]]


def stands(matrix, point, want_matrix, want_point):
    """cm between where a node stands and where it should: its matrix's origin, or
    the point it turns about where that is the one both hold (a pivot the node's
    own place takes in moves the first and leaves the second; :data:`SET` tells it)."""
    apart = dist(matrix, want_matrix)
    return apart if want_point is None else min(apart, dist3(point, want_point))


def idle(nodes):
    """Those of *nodes* that are, or hang under, an IK handle solving nothing at this frame:
    Maya snaps it to the chain by the order frames were played, so no file says where it stands."""
    handles = tuple(
        handle + "|" for handle in cmds.ls(type="ikHandle", long=True) if cmds.getAttr(handle + ".ikBlend") < 1e-6
    )
    return {node for node in nodes if (cmds.ls(node, long=True)[0] + "|").startswith(handles)}


def state(frame):
    """Every transform's world matrix, the point it turns about, and every mesh's
    world points at *frame*."""
    cmds.currentTime(frame)
    nodes, meshes = {}, {}
    for node in transforms():
        matrix = cmds.xform(node, query=True, worldSpace=True, matrix=True)
        nodes[node] = {
            "m": matrix,
            "p": pivot(node, matrix),
            "type": cmds.nodeType(node),
            "parent": (cmds.listRelatives(node, parent=True, fullPath=True) or [""])[0],
            "inherits": bool(cmds.getAttr(node + ".inheritsTransform")),
        }
        points = world_points(node)
        if points:
            meshes[node] = points
    return {"nodes": nodes, "meshes": meshes, "idle": sorted(idle(nodes))}


#: What a transform is set to, beside where that makes it stand: a scene that comes back
#: intact comes back with these as they were, not only standing where it stood.
SET = (
    "translate", "rotate", "scale", "shear", "rotateOrder", "rotateAxis", "jointOrient",
    "rotatePivot", "scalePivot", "rotatePivotTranslate", "scalePivotTranslate", "segmentScaleCompensate",
)  # fmt: skip


def sets_aside(joint):
    """What *joint*'s Segment Scale Compensate does, whatever the switch says: under a joint it
    sets aside the size wired or given to ``inverseScale``, and with none nothing. (One under no
    joint says it for the joint it may be hung on: as it is set.)"""
    under = cmds.listRelatives(joint, parent=True, fullPath=True, type="joint")
    plug = f"{joint}.inverseScale"
    aside = cmds.listConnections([plug, *(plug + axis for axis in "XYZ")], source=True, destination=False) or cmds.getAttr(plug)[0] != (1.0, 1.0, 1.0)
    return bool(cmds.getAttr(f"{joint}.segmentScaleCompensate") and (aside or not under))


#: What is set as a turn: its angles may be spelled another way and make the same one.
TURNS = ("jointOrient", "rotateAxis")


def stated(nodes):
    """``{node: {attribute: value}}`` of what each of *nodes* is set to (:data:`SET`),
    an attribute something keys or drives left out: it is told by its keys. So is the
    rotate of a joint an IK handle solves, which no person sets, and the place and turn of a
    spline IK's handle: Maya's solver stands it at the chain's end each time it solves
    (measured in 2025: a turn set by hand is gone at the next read)."""
    solved, led = set(), set()
    for handle in cmds.ls(type="ikHandle", long=True):
        solved.update(cmds.ls(cmds.ikHandle(handle, query=True, jointList=True) or [], long=True))
        if "ikSplineSolver" in (cmds.ls(cmds.listConnections(handle + ".ikSolver") or [], showType=True) or []):
            led.add(handle)
    out = {}
    for node in nodes:
        row = out[node] = {}
        at = (cmds.ls(node, long=True) or [node])[0]
        own = ("rotate",) if at in solved else ("translate", "rotate") if at in led else ()
        for attr in SET:
            if attr in own or not cmds.attributeQuery(attr, node=node, exists=True):
                continue
            plug = f"{node}.{attr}"
            kids = cmds.attributeQuery(attr, node=node, listChildren=True) or []
            if any(cmds.listConnections(f"{node}.{name}", source=True, destination=False) for name in [attr, *kids]):
                continue
            value = sets_aside(node) if attr == "segmentScaleCompensate" else cmds.getAttr(plug)
            row[attr] = list(value[0]) if isinstance(value, list) else value
    return out


def unset(was, now, within=2e-3):
    """The attributes of *was* that *now* sets otherwise, one both state; a turn
    (:data:`TURNS`) by the turn its angles make."""
    out = []
    for attr, value in was.items():
        got = now.get(attr)
        if got is None:
            continue
        one, two = (list(v) if isinstance(v, list) else [float(v)] for v in (value, got))
        if attr in TURNS and len(one) == len(two) == 3:
            # each as its matrix, a hundredfold: *within* is then about a thousandth of a degree
            one, two = ([1e2 * v for v in om.MEulerRotation(*map(math.radians, angles)).asMatrix()] for angles in (one, two))
        if len(one) != len(two) or not all(abs(a - b) <= within for a, b in zip(one, two)):
            out.append(attr)
    return out


def skins():
    out = {}
    for skin in cmds.ls(type="skinCluster"):
        for geo in cmds.skinCluster(skin, query=True, geometry=True) or []:
            parent = (cmds.listRelatives(geo, parent=True, fullPath=True) or [geo])[0]
            out[parent] = {
                "influences": cmds.skinCluster(skin, query=True, influence=True),
                "method": cmds.getAttr(skin + ".skinningMethod"),
                "geo_type": cmds.nodeType(geo),
            }
    return out


def riding():
    """Each node that takes nothing of what it hangs under and holds skinned meshes
    alone, with what hangs under it: a skin alone shows where it stands, so where its
    node stands is no part of how the scene draws (a rig's geometry group)."""
    bound, out = set(skins()), set()
    for node in transforms():
        if cmds.getAttr(node + ".inheritsTransform"):
            continue
        under = cmds.listRelatives(node, allDescendents=True, fullPath=True) or []
        shapes = cmds.ls(under, shapes=True, noIntermediate=True, long=True) if under else []
        drawn = {(cmds.listRelatives(shape, parent=True, fullPath=True) or [""])[0] for shape in shapes}
        if drawn and drawn <= bound:
            out.update([node, *cmds.ls(under, type="transform", long=True)])
    return sorted(out)


def names_in(section):
    """Every name a section lists, whatever its shape."""
    found = set()

    def walk(value):
        if isinstance(value, str):
            found.add(value)
        elif isinstance(value, dict):
            for item in value.values():
                walk(item)
        elif isinstance(value, (list, tuple, set)):
            for item in value:
                walk(item)

    walk(section)
    return sorted(found)


def curves():
    """Every hand-set curve on a transform, ``{node: {attr: KeyCurve data}}``
    by short name (a bake keyed on every frame, and a name two nodes share,
    aside)."""
    from mayatk import AnimUtils

    anim = cmds.listConnections(transforms(), type="animCurve", source=True, destination=False) or []
    out, seen = {}, {}
    for curve in AnimUtils.get_key_curves(sorted(set(anim))):
        node, _, attr = curve.label.rpartition(".")
        if ptk.MathUtils.keyed_every_frame(curve.times(), [k.value for k in curve.keys]):
            continue
        seen.setdefault(leaf(node), set()).add(node)
        out.setdefault(leaf(node), {})[attr] = curve.to_dict()
    return {name: attrs for name, attrs in out.items() if len(seen[name]) == 1}


def channels(node, attr):
    """What :func:`key_fidelity.tally` holds *attr*'s curve to on *node*:
    each keyed channel of its family."""
    out = []
    for name in kf.family(attr):
        plug = f"{node}.{name}"
        if not cmds.objExists(plug):
            continue
        anim = cmds.listConnections(plug, type="animCurve", source=True, destination=False) or []
        if anim:
            times = cmds.keyframe(anim[0], query=True, timeChange=True) or []
            out.append((name, times, lambda t, c=anim[0]: cmds.keyframe(c, query=True, eval=True, time=(t, t))[0], name == attr))
    return out


def keys_of(truth, nodes):
    """The source's curves held to *nodes* (each truth node's match)."""
    hits = {leaf(path): node for path, node in match(truth["states"][str(truth["frames"][0])]["nodes"], nodes).items()}
    frames = truth["frames"]
    return kf.tally(
        truth.get("curves") or {},
        lambda name, attr: channels(hits[name], attr) if name in hits and cmds.objExists(hits[name]) else None,
        frames[0],
        frames[-1],
    )


def dist(m1, m2):
    return sum((m1[12 + i] - m2[12 + i]) ** 2 for i in range(3)) ** 0.5


def mesh_error(got, want):
    """``(cm, what is wrong with it)`` of a mesh's points *got* against *want*: each point
    against its own; one that holds another number of them against none."""
    import numpy as np

    if not got:
        return math.inf, "draws nothing"
    if len(got) != len(want):
        return math.inf, f"{len(got)} points, not {len(want)}"
    return ptk.RigVerify.worst([float(np.linalg.norm(np.subtract(got, want), axis=1).max())]), ""


#: What a person does to a control: moved (cm, world) and turned (degrees, world).
PUSHES = {"move": ((1.5, 1.0, -0.5), (0.0, 0.0, 0.0)), "turn": ((0.0, 0.0, 0.0), (0.0, 0.0, 12.0))}


def handled(control):
    """``{what a person does to *control*: the plugs that takes}``: moves it, turns it, and sets each
    number they added to it. What is locked, or what something but its keys sets, is none."""
    found = {push: [f"{control}.{family}{axis}" for axis in ("", *"XYZ")] for push, family in (("move", "translate"), ("turn", "rotate"))}
    for attr in cmds.listAttr(control, userDefined=True, keyable=True, scalar=True) or []:
        if cmds.getAttr(f"{control}.{attr}", type=True) in ("double", "float", "doubleLinear", "doubleAngle"):
            found[f"set {attr}"] = [f"{control}.{attr}"]
    free = lambda plug: not cmds.getAttr(plug, lock=True) and all(cmds.nodeType(s).startswith("animCurve") for s in cmds.listConnections(plug, source=True, destination=False) or [])  # noqa: E731
    return {push: plugs for push, plugs in found.items() if all(map(free, plugs))}


def tries(plug):
    """What a person may set *plug* to that it does not hold: its furthest limit (a constraint let
    go of is one of that alone) and a third of the way from it, or one more."""
    node, attr = plug.rsplit(".", 1)
    held = cmds.getAttr(plug)
    if not (cmds.attributeQuery(attr, node=node, minExists=True) and cmds.attributeQuery(attr, node=node, maxExists=True)):
        return [held + 1.0]
    lo, hi = cmds.attributeQuery(attr, node=node, range=True)
    far = max((lo, hi), key=lambda end: abs(end - held))
    return [far, far + (held - far) / 3.0]


def drives(controls, stood):
    """What each of *controls* moves when a person does one thing to it (:func:`handled`)
    at the frame shown, by what *stood* there (a :func:`state`): ``[{"node", "push", "m"
    (where its own channels put it under what it hung under before: a solver may turn that one
    for it) or "attr" and "value" (what it was set to), "meshes" ({mesh: its
    points}), "nodes" ({node: its matrix and the point it turns about})}]``, each mesh and
    node that moved with it. What nothing follows is left out, and an IK handle whose blend is 0:
    Maya stands it at its chain's end or at its keys, whatever was done (:func:`idle`)."""
    out = []
    asked = [
        (control, push, plugs, value)
        for control in cmds.ls(controls, long=True) or []
        for push, plugs in handled(control).items()
        for value in ([None] if push in PUSHES else tries(plugs[0]))
    ]
    for control, push, plugs, value in asked:
        numbers = plugs[1:] or plugs
        held = [cmds.getAttr(plug) for plug in numbers]
        row = {"node": control, "push": push, "meshes": {}, "nodes": {}}
        if push in PUSHES:
            by, turn = PUSHES[push]
            over = om.MMatrix(cmds.getAttr(f"{control}.matrix")).inverse() * om.MMatrix(cmds.xform(control, query=True, worldSpace=True, matrix=True))
            (cmds.move if push == "move" else cmds.rotate)(*(by if push == "move" else turn), control, relative=True, worldSpace=True)
            row["m"] = list(om.MMatrix(cmds.getAttr(f"{control}.matrix")) * over)
        else:
            row.update(push=f"{push} to {value:.3g}", attr=plugs[0].rsplit(".", 1)[1], value=value)
            cmds.setAttr(plugs[0], value)
        for mesh, points in stood["meshes"].items():
            now = world_points(mesh)
            if not mesh_error(now, points)[0] <= 1e-3:
                row["meshes"][mesh] = now
        aside = {control, *stood["idle"], *idle(stood["nodes"])}
        for node, was in stood["nodes"].items():
            matrix = cmds.xform(node, query=True, worldSpace=True, matrix=True)
            still = dist(matrix, was["m"]) <= 1e-3 and nearness.turned(axes(matrix), axes(was["m"])) <= nearness.AXIS
            if node not in aside and not still:
                row["nodes"][node] = {"m": matrix, "p": pivot(node, matrix)}
        if row["meshes"] or row["nodes"]:
            out.append(row)
        for plug, value in zip(numbers, held):
            cmds.setAttr(plug, value)
        cmds.currentTime(cmds.currentTime(query=True))
    return out


def dist3(a, b):
    return sum((a[i] - b[i]) ** 2 for i in range(3)) ** 0.5


# ------------------------------------------------------------------- capture
CHILD = []
RIG = []


def capture():
    """Keep the headless Blender's output (its rig verdicts) and each rig
    build on the way back."""
    inner = ptk.ScriptRunDeliverer.run

    def run(*args, **kwargs):
        try:
            result = inner(*args, **kwargs)
        except Exception as error:  # noqa: BLE001 - kept, then raised again
            CHILD.append(str(getattr(error, "output", "")) + "\n" + str(error))
            raise
        CHILD.append(str(getattr(result, "output", result)))
        return result

    ptk.ScriptRunDeliverer.run = staticmethod(run)

    apply = ptk.RigTransfer.apply.__func__

    def applied(cls, *args, **kwargs):
        result = apply(cls, *args, **kwargs)
        if result is not None:
            RIG.append(
                {
                    "built": len(result.get("built") or ()),
                    "baked": len(result.get("baked") or ()),
                    "demoted": sorted(f"{e.get('kind')} {e.get('record')}" for e in ptk.RigVerify.demoted(result)),
                }
            )
        return result

    ptk.RigTransfer.apply = classmethod(applied)


def rig_verdicts(text):
    """Each rig verdict the child logged, ``"<kind> <record>"``, sorted."""
    return sorted({f"{m.group(1)} {m.group(2)}" for m in RIG_LINE.finditer(text)})


# ---------------------------------------------------------------------- send
def send(name, out, modes):
    from mayatk import BlenderBridge, RigCensus

    cmds.file(new=True, force=True)
    fx.playback()
    info = fx.FIXTURES[name]() or {}
    fx.playback()
    frames = info.get("frames", fx.FRAMES)
    truth = {
        "fixture": name,
        "frames": list(frames),
        "skins": skins(),
        "riding": riding(),
        "states": {str(f): state(f) for f in frames},
    }
    cmds.currentTime(frames[0])
    truth["set"] = stated(transforms())
    truth["machinery"] = names_in(RigCensus().machinery(roots()))
    truth["curves"] = curves()
    truth["drives"] = drives(info.get("controls") or [], truth["states"][str(frames[0])])
    row = {"note": info.get("note", ""), "sends": {}}
    for mode in modes:
        if mode == "rig" and name not in fx.RIGS:
            continue
        blend = os.path.join(out, f"{name}.{mode}.blend")
        cmds.currentTime(frames[0])
        started = time.time()
        entry = {}
        del CHILD[:]
        try:
            result = BlenderBridge().save_as(blend, roots(), params={"RIG_MODE": mode, "INCLUDE_ANIMATION": True})
            entry["ok"] = bool(result) and os.path.exists(blend)
        except Exception:  # noqa: BLE001 - the row says it
            entry["ok"] = False
            entry["error"] = traceback.format_exc()[-1500:]
        entry["seconds"] = round(time.time() - started, 1)
        entry["rig"] = rig_verdicts("\n".join(CHILD))
        # a send leaves the scene as it found it
        after = set(transforms())
        entry["scene_changed"] = sorted(leaf(n) for n in after ^ set(truth["states"][str(frames[0])]["nodes"]))
        row["sends"][mode] = entry
        with open(os.path.join(out, f"{name}.{mode}.log"), "w", encoding="utf-8") as fh:
            fh.write("\n".join(CHILD))
    # the scene as text, which Blender's own pull reads with no Maya
    cmds.file(rename=os.path.abspath(os.path.join(out, f"{name}.ma")).replace(os.sep, "/"))
    cmds.file(save=True, type="mayaAscii", force=True)
    # the scene the sends left, as they left it: what a return is counted against
    cmds.file(rename=os.path.abspath(os.path.join(out, f"{name}.mb")).replace(os.sep, "/"))
    cmds.file(save=True, type="mayaBinary", force=True)
    truth["sends"] = row["sends"]
    with open(os.path.join(out, f"{name}.truth.json"), "w", encoding="utf-8") as fh:
        json.dump(truth, fh)
    return row


# ---------------------------------------------------------------------- back
def said():
    """``{what Maya said: how often}`` since :data:`HEARD` was last emptied, the file and line
    it names left out and each thing of one kind told by its first: a wire it refused, an
    attribute it does not know. A scene that opens so is not the one that was written."""
    out, first = {}, {}
    for text in HEARD:
        text = re.sub(r"^(\w+: ).*? line \d+: ", r"\1", text)
        kind = re.sub(r"'[^']*'|\"[^\"]*\"|\d+", "#", text)
        told = first.setdefault(kind, text[:240])
        out[told] = out.get(told, 0) + 1
    del HEARD[:]
    return out


def pull(blend, mode):
    """*blend* converted into a scene made empty for it; the transforms that
    arrived."""
    from mayatk import BlenderSceneImport

    cmds.file(new=True, force=True)
    fx.playback()
    del RIG[:], HEARD[:]
    before = set(transforms())
    # the scene Blender pulled was pulled with its rig
    rig_mode = "rig" if mode == "pull" else mode
    BlenderSceneImport().import_scene(blend, rig_mode=rig_mode, use_cache=False, reduce_keys=False)
    return [n for n in transforms() if n not in before]


def match(truth_nodes, arrived):
    """truth path -> arrived node: the same path, namespaces dropped, else the
    one arrived node of that name. An effector under Maya's own number is the one that
    ends the same chain: its number is no content (the conversion page's known issues)."""
    ends = lambda path: re.sub(r"\|effector\d+$", "|effector", bare(path))  # noqa: E731
    by_path = {ends(n): n for n in arrived}
    by_leaf = {}
    for node in arrived:
        by_leaf.setdefault(leaf(node), []).append(node)
    out = {}
    for path in truth_nodes:
        hit = by_path.get(ends(path))
        if hit is None and len(by_leaf.get(leaf(path), ())) == 1:
            hit = by_leaf[leaf(path)][0]
        if hit is not None:
            out[path] = hit
    return out


def measure(truth, nodes):
    """*nodes* (Maya transforms) against *truth*: where each stands, which way its axes
    point and how long they are (a skinned mesh's node aside: its points are compared),
    each mesh's points, what hangs under another node than it did or takes another share of it,
    what is set otherwise than it was (:data:`SET`), what never arrived (the rig's
    machinery aside) and what Maya never had. An IK handle, with what hangs under it, is left
    out at a frame where its blend is 0: Maya snaps it to its chain's end there or leaves it at its keys, by the order
    the frames were played in (measured in 2025, one file played both ways)."""
    frames = truth["frames"]
    first = truth["states"][str(frames[0])]
    hits = match(first["nodes"], nodes)
    machinery = set(truth.get("machinery") or [])
    skinned = {bare(p) for p in truth.get("skins") or {}}
    worst = ptk.RigVerify.worst
    pos, turn, size, mesh, bad = {}, {}, {}, {}, {}
    for frame in frames:
        cmds.currentTime(frame)
        want = truth["states"][str(frame)]
        snapped = idle([node for node in hits.values() if cmds.objExists(node)])
        for path, node in hits.items():
            if not cmds.objExists(node):
                continue
            if bare(path) not in skinned and node not in snapped:
                matrix, was = cmds.xform(node, query=True, worldSpace=True, matrix=True), want["nodes"][path]
                name, (here, there) = leaf(path), (axes(matrix), axes(was["m"]))
                for gaps, gap in (
                    (pos, stands(matrix, pivot(node, matrix), was["m"], was.get("p"))),
                    (turn, nearness.turned(here, there)),
                    (size, nearness.sized(here, there)),
                ):
                    gaps[name] = worst((gaps.get(name, 0.0), gap))
            points = want["meshes"].get(path)
            if points:
                gap, why = mesh_error(world_points(node), points)
                mesh[leaf(path)] = worst((mesh.get(leaf(path), 0.0), gap))
                if why:
                    bad[leaf(path)] = why
    matched = set(hits.values())
    hung = []  # each node that hangs under another than it did, or takes another share of it
    for path, node in hits.items():
        was = first["nodes"][path]
        want = hits.get(was["parent"]) if was["parent"] else ""
        if want is None or not cmds.objExists(node):
            continue  # what it hung under never arrived: that is told as missing
        above = (cmds.listRelatives(node, parent=True, fullPath=True) or [""])[0]
        if above != want or bool(cmds.getAttr(node + ".inheritsTransform")) != was.get("inherits", True):
            hung.append(leaf(path))
    cmds.currentTime(frames[0])
    told = stated([node for node in hits.values() if cmds.objExists(node)])
    reset = []  # each node set otherwise than it was, with what of it is
    for path, node in hits.items():
        off = unset((truth.get("set") or {}).get(path) or {}, told.get(node) or {})
        if off:
            reset.append(f"{leaf(path)}: {', '.join(off)}")
    return {
        "hung": sorted(hung),
        "set": sorted(reset),
        **nearness.told({"pos_cm": pos, "turn": turn, "size": size, "mesh_cm": mesh}),
        "mesh_bad": bad,
        "missing": sorted(
            leaf(p) for p in first["nodes"] if p not in hits and leaf(p) not in machinery and bare(p) not in machinery
        ),
        "extra": sorted(leaf(n) for n in nodes if n not in matched),
    }


def census():
    """The open scene's census (``mtk.SceneCensus``, counted with Maya's own commands) as
    the items this matrix records: each node as ``name:type``, each attribute added to
    one as ``name.attribute:attribute``, each node such an attribute links it to as
    ``name.attribute>node:link`` (a plug a network drives, ``>node.plug``), each plug a
    network drives as ``name.plug:driven``, each keyed channel as ``name.attr:keyed``,
    what is counted by kind alone as ``where#n:kind``, and each shot as
    ``name:shot start-end members``. Names, not paths: a node that moved is no item lost."""
    from mayatk import SceneCensus

    def leaf(path):
        return path.rsplit("|", 1)[-1]

    def end(text):
        path, dot, plug = text.partition(".")
        return leaf(path) + (dot + plug if dot else "")

    counted = SceneCensus.of_scene()
    items, seen = set(), {}
    for path, entry in counted.nodes.items():
        name = leaf(path)
        if entry.get("type"):
            items.add(f"{name}:{entry['type']}")
        # What the converter gives a node for its next reading is no attribute of a person's.
        items.update(f"{name}.{attr}:attribute" for attr in entry.get("attributes", ()) if attr not in ptk.MaNodes.MARKS)
        for link in entry.get("links", ()):
            attr, _, to = link.partition(">")
            items.add(f"{name}.{attr}>{end(to)}:link")
        items.update(f"{name}.{plug}:driven" for plug in entry.get("driven", ()))
        items.update(f"{name}.{plug}:keyed" for plug in entry.get("keyed", ()))
    for key, count in counted.counted.items():
        where, kind = ("#", key) if ":" not in key else key.rsplit(":", 1)
        if where != "#":
            above, word = where.rsplit("|", 1)
            where = f"{leaf(above)}|{word}"
        first = seen.get((where, kind), 0)
        items.update(f"{where}#{first + at}:{kind}" for at in range(count))
        seen[(where, kind)] = first + count
    for name, text in counted.shots.items():
        span, _, members = text.partition(" ")
        items.add(f"{name}:shot {span} {','.join(sorted(leaf(m) for m in members.split(',') if m))}")
    return sorted(items)


def left_out(sent, held):
    """``{type: how many}`` of what the census *sent* names and the census *held*
    does not (a shot counts as ``shot``, an added attribute as ``attribute``)."""
    tally = {}
    for item in set(sent) - set(held):
        kind = item.rsplit(":", 1)[1] if item.endswith((":driven", ":keyed", ":attribute", ":link")) else item.split(":", 1)[1].split(" ", 1)[0]
        tally[kind] = tally.get(kind, 0) + 1
    return dict(sorted(tally.items()))


def back(name, out, mode):
    """*mode*'s ``.blend`` converted into an empty scene: how far that stands
    from the truth, and what of the scene that was sent it does not hold."""
    with open(os.path.join(out, f"{name}.truth.json"), encoding="utf-8") as fh:
        truth = json.load(fh)
    cmds.file(os.path.join(out, f"{name}.mb"), open=True, force=True)
    sent = census()
    arrived = pull(os.path.join(out, f"{name}.{mode}.blend"), mode)
    heard = said()
    row = measure(truth, arrived)
    row["said"] = heard  # by Maya, as it took the conversion in
    row["keys"] = keys_of(truth, arrived)
    row["rig"] = list(RIG)
    held = census()
    row["lost"] = left_out(sent, held)  # what left and did not come back
    row["gained"] = left_out(held, sent)  # what came back and never left
    # What this return holds, as it arrived: a second return is counted against it (a
    # saved scene holds more, what Maya and a renderer add of their own on a save).
    with open(os.path.join(out, f"{name}.{mode}.back.census.json"), "w", encoding="utf-8") as fh:
        json.dump(held, fh)
    # the scene the conversion made, for the way there again
    cmds.file(rename=os.path.abspath(os.path.join(out, f"{name}.{mode}.back.mb")).replace(os.sep, "/"))
    cmds.file(save=True, type="mayaBinary", force=True)
    return row


def again(name, out, mode):
    """The scene a return made, sent there again as the first send was: a
    scene that went there and back goes on as it first left."""
    from mayatk import BlenderBridge

    with open(os.path.join(out, f"{name}.truth.json"), encoding="utf-8") as fh:
        frames = json.load(fh)["frames"]
    del HEARD[:]
    cmds.file(os.path.join(out, f"{name}.{mode}.back.mb"), open=True, force=True)
    heard = said()
    fx.playback()
    cmds.currentTime(frames[0])
    blend = os.path.join(out, f"{name}.{mode}.again.blend")
    del CHILD[:]
    result = BlenderBridge().save_as(blend, roots(), params={"RIG_MODE": mode, "INCLUDE_ANIMATION": True})
    return {"ok": bool(result) and os.path.exists(blend), "said": heard}


def twice(name, out, mode):
    """The ``.blend`` the second send made (:func:`again`) converted into an empty
    scene: the second return. It is held to the truth as the first was, and counted
    against the scene that was sent (``lost``, ``gained``) and against the first
    return (``since``): a scene that went there and back twice is the scene that went
    once."""
    with open(os.path.join(out, f"{name}.truth.json"), encoding="utf-8") as fh:
        truth = json.load(fh)
    cmds.file(os.path.join(out, f"{name}.mb"), open=True, force=True)
    sent = census()
    with open(os.path.join(out, f"{name}.{mode}.back.census.json"), encoding="utf-8") as fh:
        first = json.load(fh)  # the first return as it arrived (:func:`back`)
    arrived = pull(os.path.join(out, f"{name}.{mode}.again.blend"), mode)
    heard = said()
    row = measure(truth, arrived)
    row["said"] = heard
    row["keys"] = keys_of(truth, arrived)
    row["rig"] = list(RIG)
    held = census()
    row["lost"], row["gained"] = left_out(sent, held), left_out(held, sent)
    row["since"] = {"lost": left_out(first, held), "gained": left_out(held, first)}
    return row


# ---------------------------------------------------------------------- edit
def own_attributes(node):
    """``{attribute: its value, or its keys}`` of what a person added to *node*."""
    found = {}
    for attr in cmds.listAttr(node, userDefined=True) or []:
        times = cmds.keyframe(f"{node}.{attr}", query=True, timeChange=True) or []
        values = cmds.keyframe(f"{node}.{attr}", query=True, valueChange=True) or []
        found[attr] = [list(k) for k in zip(times, values)] or cmds.getAttr(f"{node}.{attr}")
    return found


def rest_points(node):
    """A mesh's own points before anything deforms it (its orig shape's, where
    it has one), in its own space."""
    shapes = cmds.listRelatives(node, shapes=True, type="mesh", fullPath=True) or []
    if not shapes:
        return None
    orig = [s for s in shapes if cmds.getAttr(f"{s}.intermediateObject")]
    fn = om.MFnMesh(om.MSelectionList().add((orig or shapes)[0]).getDagPath(0))
    return [list(p)[:3] for p in fn.getPoints(om.MSpace.kObject)]


def settings(nodes):
    """``{node: {attribute: value}}`` of each node's own numbers, by short name (an
    element of an array no index names, as a shader's light data, is none)."""
    return {
        leaf(n): {a: cmds.getAttr(f"{n}.{a}") for a in cmds.listAttr(n, keyable=True, scalar=True) or [] if cmds.objExists(f"{n}.{a}")}
        for n in nodes
    }


def lit(node):
    """*node*'s light, as its numbers."""
    shapes = cmds.listRelatives(node, shapes=True, fullPath=True) or []
    return settings(cmds.ls(shapes, type="light", long=True) if shapes else [])


def worn(node):
    """What *node*'s mesh wears, each material as its numbers."""
    shapes = cmds.listRelatives(node, shapes=True, noIntermediate=True, type="mesh", fullPath=True) or []
    engines = sorted(set(cmds.listConnections(shapes, type="shadingEngine") or [])) if shapes else []
    shaders = cmds.listConnections([f"{e}.surfaceShader" for e in engines]) if engines else []
    return settings(sorted(set(shaders or [])))


def reading(nodes, frames):
    """What a conversion made of *nodes*, by short name: where each stands at
    each of *frames*, what it hangs under, whether it shows, what a person
    added to it, its mesh's own points, its light and what it wears."""
    cmds.currentTime(frames[0])
    read = {
        leaf(node): {
            "above": leaf((cmds.listRelatives(node, parent=True, fullPath=True) or [""])[0]),
            "shown": bool(cmds.getAttr(f"{node}.visibility")),
            "own": own_attributes(node),
            "points": rest_points(node),
            "light": lit(node),
            "wears": worn(node),
            "m": {},
            "p": {},
        }
        for node in nodes
    }
    for frame in frames:
        cmds.currentTime(frame)
        for node in nodes:
            matrix = cmds.xform(node, query=True, worldSpace=True, matrix=True)
            read[leaf(node)]["m"][str(frame)] = matrix
            read[leaf(node)]["p"][str(frame)] = pivot(node, matrix)
    return read


def alike(a, b, within=1e-4):
    """Whether two readings are one, numbers within *within*."""
    if isinstance(a, dict) and isinstance(b, dict):
        return set(a) == set(b) and all(alike(a[k], b[k], within) for k in a)
    if isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)):
        return len(a) == len(b) and all(alike(x, y, within) for x, y in zip(a, b))
    if isinstance(a, bool) or isinstance(b, bool) or not isinstance(a, (int, float)) or not isinstance(b, (int, float)):
        return a == b
    return abs(a - b) <= within


#: What an edit changes in what arrives, and the reading that tells it.
FACETS = {"hung": "above", "hid": "shown", "reshaped": "points", "relit": "light", "reshaded": "wears"}


def changed(was, now):
    """What stands in *now* (a :func:`reading`) that did not in *was*: the
    nodes ``gone`` and ``new``, those that ``moved`` (cm, world, at any
    frame), each of :data:`FACETS`, and what a person added (``own``:
    ``{node.attribute: as it arrived}``)."""
    both = sorted(set(was) & set(now))
    row = {"gone": sorted(set(was) - set(now)), "new": sorted(set(now) - set(was))}
    row["moved"] = [n for n in both if not alike(was[n]["m"], now[n]["m"], 1e-3)]
    for facet, read in FACETS.items():
        row[facet] = [n for n in both if not alike(was[n][read], now[n][read])]
    row["own"] = {
        f"{n}.{attr}": state for n in both for attr, state in now[n]["own"].items() if not alike(state, was[n]["own"].get(attr))
    }
    return row


#: How many of Maya's units one of Blender's is (a meter, a radian), by a channel's family.
UNITS = {"translate": 100.0, "rotate": math.degrees(1.0)}


def edit(name, out, case):
    """*case*'s edited ``.blend`` and the one it was edited from, each
    converted into an empty scene: what the edit changed in what arrives
    (:func:`changed`), how far each node stands from where Blender had it (``pos_cm``, and
    its axes, ``turn`` and ``size``), what of Blender's did not arrive (``absent``), and its
    keys held to the curves the edit left there."""
    edited = os.path.join(out, f"{name}.bake.{case.split('.', 1)[1]}")
    with open(os.path.join(out, f"{name}.truth.json"), encoding="utf-8") as fh:
        frames = json.load(fh)["frames"]
    was = reading(pull(os.path.join(out, f"{name}.bake.blend"), "bake"), frames)
    arrived = pull(edited + ".blend", "bake")
    now = reading(arrived, frames)
    row = changed(was, now)
    with open(edited + ".places.json", encoding="utf-8") as fh:
        places = json.load(fh)
    # Blender has a node at the point it turns about: its matrix's origin, or its pivot
    gaps = {"pos_cm": {}, "turn": {}, "size": {}}
    for node in set(places) & set(now):
        m, p = now[node]["m"], now[node]["p"]
        met = [(axes(m[frame]), at["axes"]) for frame, at in places[node].items() if at["axes"]]
        gaps["pos_cm"][node] = ptk.RigVerify.worst(min(dist3(m[frame][12:15], at["p"]), dist3(p[frame], at["p"])) for frame, at in places[node].items())
        for field, gap in (("turn", nearness.turned), ("size", nearness.sized)) if met else ():
            gaps[field][node] = ptk.RigVerify.worst(gap(*pair) for pair in met)
    row.update(nearness.told(gaps), absent=sorted(set(places) - set(now)))
    if os.path.exists(edited + ".curves.json"):
        with open(edited + ".curves.json", encoding="utf-8") as fh:
            curves = json.load(fh)
        # Bug, fixed 2026-12-25: told in Blender's units, each was held to Maya's own numbers.
        for said in curves.values():
            for attr, curve in said.items():
                said[attr] = ptk.KeyCurve.from_dict(curve).with_values_mapped(UNITS.get(attr[:-1], 1.0)).to_dict()
        hits = {leaf(n): n for n in arrived}
        row["keys"] = kf.tally(
            curves, lambda n, attr: channels(hits[n], attr) if n in hits else None, frames[0], frames[-1]
        )
    return row


# --------------------------------------------------------------------- homes
#: What a scene is played to in a person's Maya; batch's own default can leave a node that rides a
#: mesh where it stood (measured in 2025).
PLAYED = "parallel"


def plugs_of(node):
    """What *node* is set to and shows, by name: :data:`SET`, whether it shows, and the numbers a
    person added to it."""
    own = [attr for attr in cmds.listAttr(node, userDefined=True, scalar=True) or [] if cmds.getAttr(f"{node}.{attr}", type=True) != "string"]
    return [attr for attr in (*SET, "visibility", *own) if cmds.attributeQuery(attr, node=node, exists=True)]


def shown(node):
    """``{attribute: its numbers}`` of *node* at the frame shown."""
    row = {}
    for attr in plugs_of(node):
        value = sets_aside(node) if attr == "segmentScaleCompensate" else cmds.getAttr(f"{node}.{attr}")
        row[attr] = [float(v) for v in (value[0] if isinstance(value, list) else [value])]
    return row


def called(node):
    """*node*'s name; an effector's by the joint its chain ends at, for its own is Maya's count."""
    if cmds.nodeType(node) == "ikEffector":
        return f"the effector under {cmds.ls(cmds.listRelatives(node, parent=True, fullPath=True))[0]}"
    return cmds.ls(node)[0]


def strewn(points, wanted):
    """How far the farthest of either's points is from the nearest of the other's."""
    import numpy as np

    if len(points) != len(wanted):
        return math.inf
    gaps = np.linalg.norm(np.asarray(points)[:, None] - np.asarray(wanted)[None], axis=2)
    return ptk.RigVerify.worst((float(gaps.min(0).max()), float(gaps.min(1).max())))


#: How far along each way of a NURBS surface, and along a curve, it is held to where it should run. Short
#: of the end: there Maya has a curve that comes round at its start again, wherever it runs to.
SHARES = [min(step / 24, 1.0 - 1e-6) for step in range(25)]


def runs(node):
    """Where the NURBS surface, or the curve, *node* draws runs in the world, by :data:`SHARES` of each
    of its ways: the points it is told by may be others at home, and it the same."""
    shape = cmds.listRelatives(node, shapes=True, noIntermediate=True, type=("nurbsSurface", "nurbsCurve"), fullPath=True)[0]
    path = om.MSelectionList().add(shape).getDagPath(0)
    if cmds.nodeType(shape) == "nurbsCurve":
        net = om.MFnNurbsCurve(path)
        ways = [net.knotDomain]
    else:
        net = om.MFnNurbsSurface(path)
        ways = [net.knotDomainInU, net.knotDomainInV]
    steps = [[low + (high - low) * share for share in SHARES] for low, high in ways]
    return [v for spot in itertools.product(*steps) for v in list(net.getPointAtParam(*spot, om.MSpace.kWorld))[:3]]


def wanted_runs(net, points):
    """:func:`runs` of *net*, a ``ptk.MaNurbsSurface`` or a ``ptk.MaCurveShape``, its points at *points*."""
    points = [points[at : at + 3] for at in range(0, len(points), 3)]
    if isinstance(net, ptk.MaCurveShape):
        low, high = net.domain
        net = ptk.MaCurveShape(net.degree, net.form, net.knots, points, net.weights)
        return [float(v) for share in SHARES for v in net.at(low + (high - low) * share)]
    net = net.bent(points)
    return [float(v) for u, v in itertools.product(SHARES, repeat=2) for v in net.at(net.parameter(0, u), net.parameter(1, v))[0]]


def play(path, plays):
    """The scene file *path* opened and played over the frames of *plays* (``{frame: {node, node.plug,
    mesh.points, mesh.smooth or surface.cv (:func:`runs`): its numbers}}``): what Maya ``said`` as it opened, how far each stands from its
    numbers (``off``: cm, or a channel's own number) and each node's axes from theirs (``turned``),
    what is ``gone``, and every transform's type (``kinds``) and own channels (``channels``)."""
    def far(held, name, has, want):
        """Hold how far the numbers *has* are from those they should be, at most, of any frame."""
        apart = ptk.RigVerify.worst(abs(a - b) for a, b in zip(has, want)) if has and len(has) == len(want) else math.inf
        held[name] = max(held.get(name, 0.0), apart)

    cmds.evaluationManager(mode=PLAYED)
    del HEARD[:]
    refused = {}
    try:
        cmds.file(os.path.abspath(path).replace(os.sep, "/"), open=True, force=True)
    except RuntimeError as error:  # a line it cannot take: it opens the rest
        refused = {line.rpartition("/")[2]: 1 for line in str(error).splitlines() if line}
    row = {"said": {**said(), **refused}, "up": ptk.MaEval(ptk.MaText.load(path)).up, "off": {}, "turned": {}, "gone": [], "channels": {}}
    nodes = {called(node): node for node in transforms()}
    row["kinds"] = {name: cmds.nodeType(node) for name, node in nodes.items()}
    told = {what: cmds.currentUnit(query=True, **{what: True}) for what in ("linear", "angle")}
    # Until a second frame is shown, what a mesh carries (a follicle, a geometry constraint's node)
    # stands on that as it was saved (measured in 2025), in any scene; and what is laid on a surface
    # goes on from where it last lay. So the frames are shown once before any is read.
    for frame in plays:
        cmds.currentTime(float(frame))
    for frame, wanted in plays.items():
        cmds.currentUnit(**told)
        cmds.currentTime(float(frame))
        cmds.currentUnit(linear="cm", angle="deg")  # read as the truth is, whatever units it plays in
        for name, want in wanted.items():
            node, _dot, plug = name.partition(".")
            if len(cmds.ls(node)) != 1:
                row["gone"] = sorted({*row["gone"], node})
                continue
            if plug == "smooth":  # numbered by the cage's edges, whose order is a file's own
                apart = strewn(smooth_points(node), [want[at : at + 3] for at in range(0, len(want), 3)])
                row["off"][name] = max(row["off"].get(name, 0.0), apart)
                continue
            if plug == "cv":
                far(row["off"], name, runs(node), want)
                continue
            if plug:
                has = [v for point in world_points(node) or [] for v in point] if plug == "points" else [cmds.getAttr(name)]
                far(row["off"], name, has, want if plug == "points" else want[:16])
                continue
            has = cmds.xform(node, query=True, worldSpace=True, matrix=True)
            far(row["off"], name, has[12:15], want[12:15])
            far(row["turned"], name, has[:12], want[:12])
        cases = {name.partition(":")[0] for name in wanted} if all(":" in name for name in wanted) else ()  # of a joined scene, those looked at here
        for name, node in nodes.items():
            if not cases or name.rpartition(" ")[2].lstrip("|").partition(":")[0] in cases:
                row["channels"].setdefault(name, {})[frame] = shown(node)
    return row


def home(name, out):
    """A trip scene (``blendertk/tests/test_maya_scene_trip.py``) as Maya wrote it and as each lap
    through Blender brought it home (``<name>.0.ma``, ``.1``, ``.2``), each opened and played here."""
    with open(os.path.join(out, f"{name}.json"), encoding="utf-8") as fh:
        plays = json.load(fh)["plays"]
    nets, values = {}, ptk.MaEval(ptk.MaText.load(os.path.join(out, f"{name}.0.ma")))
    for said in plays.values():  # a surface's truth is the points it has there: what it is of those is the file's
        for plug in [plug for plug in said if plug.endswith(".cv")]:
            if plug not in nets:
                kinds = {"nurbsSurface": ptk.MaNurbsSurface, "nurbsCurve": ptk.MaCurveShape}
                held = values.scene.find(plug.partition(".")[0])[0]
                nets[plug] = next(kinds[shape.type].of(values, shape) for shape in ptk.MaMesh.under(values, held) if shape.type in kinds)
            said[plug] = wanted_runs(nets[plug], said[plug])
    return {str(lap): play(os.path.join(out, f"{name}.{lap}.ma"), plays) for lap in range(3)}


# ---------------------------------------------------------------------- main
def main():
    out = JOB["out"]
    fx.WORK["out"] = out
    capture()
    results = {}
    for name in JOB.get("fixtures") or ():
        try:
            if JOB["step"] == "send":
                results[name] = send(name, out, JOB["modes"])
            elif JOB["step"] == "back":
                for mode in JOB["modes"]:
                    if os.path.exists(os.path.join(out, f"{name}.{mode}.blend")):
                        results[f"{name}.{mode}"] = back(name, out, mode)
            elif JOB["step"] == "again":
                for mode in JOB["modes"]:
                    if os.path.exists(os.path.join(out, f"{name}.{mode}.back.mb")):
                        results[f"{name}.{mode}.again"] = again(name, out, mode)
            elif JOB["step"] == "twice":
                for mode in JOB["modes"]:
                    if os.path.exists(os.path.join(out, f"{name}.{mode}.again.blend")):
                        results[f"{name}.{mode}.twice"] = twice(name, out, mode)
        except Exception:  # noqa: BLE001 - the row says it
            results[name] = {"error": traceback.format_exc()[-2000:]}
    for name in JOB.get("scenes") or ():
        try:
            results[name] = home(name, out)
        except Exception:  # noqa: BLE001 - the row says it
            results[name] = {"error": traceback.format_exc()[-2000:]}
    for case in JOB.get("cases") or ():
        try:
            results[case] = edit(case.split(".", 1)[0], out, case)
        except Exception:  # noqa: BLE001
            results[case] = {"error": traceback.format_exc()[-2000:]}
    with open(JOB["results"], "w", encoding="utf-8") as fh:
        json.dump(results, fh, indent=1, sort_keys=True)
    print("===STEP OK===", flush=True)


main()
maya.standalone.uninitialize()
