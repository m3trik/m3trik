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
  had it.

It writes the job's ``results`` and prints ``===STEP OK===`` last.
"""

import json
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
import section_watch  # noqa: E402

section_watch.watch()

#: A rig verdict the receiving Blender logs (``RigTransfer``'s warnings).
RIG_LINE = re.compile(r"Rig (\w+): (\S+)")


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


def transforms():
    return [n for n in cmds.ls(type="transform", long=True) if not cmds.listRelatives(n, shapes=True, type="camera")]


def roots():
    return [top for top in cmds.ls(assemblies=True, long=True) if not cmds.listRelatives(top, shapes=True, type="camera")]


def state(frame):
    """Every transform's world matrix and every mesh's world points at *frame*."""
    cmds.currentTime(frame)
    nodes, meshes = {}, {}
    for node in transforms():
        nodes[node] = {
            "m": cmds.xform(node, query=True, worldSpace=True, matrix=True),
            "type": cmds.nodeType(node),
            "parent": (cmds.listRelatives(node, parent=True, fullPath=True) or [""])[0],
        }
        points = world_points(node)
        if points:
            meshes[node] = points
    return {"nodes": nodes, "meshes": meshes}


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
            out.append((name, times, lambda t, c=anim[0]: cmds.keyframe(c, query=True, eval=True, time=(t, t))[0]))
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
    """cm: point by point where the counts agree (else ``None``), and each
    wanted point's nearest."""
    import numpy as np

    a, b = np.array(got), np.array(want)
    index = float(np.abs(a - b).max()) if a.shape == b.shape else None
    nearest = 0.0
    for i in range(0, len(b), 2048):
        d = ((b[i:i + 2048, None, :] - a[None, :, :]) ** 2).sum(-1).min(1)
        nearest = max(nearest, float(np.sqrt(d.max())))
    return index, nearest


#: What a person does to a control: moved (cm, world) and turned (degrees, world).
PUSHES = {"move": ((1.5, 1.0, -0.5), (0.0, 0.0, 0.0)), "turn": ((0.0, 0.0, 0.0), (0.0, 0.0, 12.0))}


def drives(controls, meshes):
    """What each of *controls* moves when a person moves or turns it by itself
    at the frame shown: ``[{"node", "push", "m" (where that puts it), "meshes"
    ({mesh: its points})}]``, each mesh of *meshes* (``{path: points}``) that
    moved. A control nothing follows, or whose channels something else sets, is
    left out."""
    out = []
    for control in cmds.ls(controls, long=True) or []:
        for push, (by, turn) in PUSHES.items():
            family = "translate" if push == "move" else "rotate"
            plugs = [f"{control}.{family}"] + [f"{control}.{family}{axis}" for axis in "XYZ"]
            into = [s for p in plugs for s in cmds.listConnections(p, source=True, destination=False) or []]
            if any(cmds.getAttr(p, lock=True) for p in plugs) or any(not cmds.nodeType(s).startswith("animCurve") for s in into):
                continue
            held = cmds.getAttr(plugs[0])[0]
            if push == "move":
                cmds.move(*by, control, relative=True, worldSpace=True)
            else:
                cmds.rotate(*turn, control, relative=True, worldSpace=True)
            moved = {}
            for mesh, points in meshes.items():
                now = world_points(mesh)
                if max((dist3(a, b) for a, b in zip(now, points)), default=0.0) > 1e-3:
                    moved[mesh] = now
            if moved:
                placed = cmds.xform(control, query=True, worldSpace=True, matrix=True)
                out.append({"node": control, "push": push, "m": placed, "meshes": moved})
            for plug, value in zip(plugs[1:], held):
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
        "states": {str(f): state(f) for f in frames},
    }
    cmds.currentTime(frames[0])
    truth["machinery"] = names_in(RigCensus().machinery(roots()))
    truth["curves"] = curves()
    truth["drives"] = drives(info.get("controls") or [], truth["states"][str(frames[0])]["meshes"])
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
def pull(blend, mode):
    """*blend* converted into a scene made empty for it; the transforms that
    arrived."""
    from mayatk import BlenderSceneImport

    cmds.file(new=True, force=True)
    fx.playback()
    del RIG[:]
    before = set(transforms())
    # the scene Blender pulled was pulled with its rig
    rig_mode = "rig" if mode == "pull" else mode
    BlenderSceneImport().import_scene(blend, rig_mode=rig_mode, use_cache=False, reduce_keys=False)
    return [n for n in transforms() if n not in before]


def match(truth_nodes, arrived):
    """truth path -> arrived node: the same path, namespaces dropped, else the
    one arrived node of that name."""
    by_path = {bare(n): n for n in arrived}
    by_leaf = {}
    for node in arrived:
        by_leaf.setdefault(leaf(node), []).append(node)
    out = {}
    for path in truth_nodes:
        hit = by_path.get(bare(path))
        if hit is None and len(by_leaf.get(leaf(path), ())) == 1:
            hit = by_leaf[leaf(path)][0]
        if hit is not None:
            out[path] = hit
    return out


def measure(truth, nodes):
    """*nodes* (Maya transforms) against *truth*: where each stands (a
    skinned mesh's node aside: its points are compared), each mesh's points,
    what never arrived (the rig's machinery aside) and what Maya never had."""
    frames = truth["frames"]
    first = truth["states"][str(frames[0])]
    hits = match(first["nodes"], nodes)
    machinery = set(truth.get("machinery") or [])
    skinned = {bare(p) for p in truth.get("skins") or {}}
    pos, mesh = {}, {}
    for frame in frames:
        cmds.currentTime(frame)
        want = truth["states"][str(frame)]
        for path, node in hits.items():
            if not cmds.objExists(node):
                continue
            if bare(path) not in skinned:
                err = dist(cmds.xform(node, query=True, worldSpace=True, matrix=True), want["nodes"][path]["m"])
                pos[leaf(path)] = max(pos.get(leaf(path), 0.0), err)
            points = want["meshes"].get(path)
            got = world_points(node) if points else None
            if got:
                _index, nearest = mesh_error(got, points)
                mesh[leaf(path)] = max(mesh.get(leaf(path), 0.0), nearest)
    matched = set(hits.values())
    return {
        "pos_cm": round(max(pos.values(), default=0.0), 4),
        "pos_at": max(pos, key=pos.get, default="") if max(pos.values(), default=0.0) >= 1e-3 else "",
        "mesh_cm": round(max(mesh.values(), default=0.0), 4),
        "missing": sorted(
            leaf(p) for p in first["nodes"] if p not in hits and leaf(p) not in machinery and bare(p) not in machinery
        ),
        "extra": sorted(leaf(n) for n in nodes if n not in matched),
    }


def census():
    """Each node of the open scene as ``name:type``, namespaces dropped (the
    scene's own nodes, not Maya's defaults nor its editors' records), and each
    shot as ``name:shot start-end members``."""
    from mayatk import ShotStore

    common = set(cmds.ls(defaultNodes=True) or []) | set(cmds.ls(readOnly=True) or [])
    nodes = {
        f"{leaf(n).rsplit(':', 1)[-1]}:{cmds.nodeType(n)}"
        for n in cmds.ls(long=True) or []
        if n not in common and cmds.nodeType(n) not in UNCOUNTED
    }
    ShotStore.clear_active()
    shots = {
        f"{shot.name}:shot {shot.start:g}-{shot.end:g} {','.join(sorted(leaf(o) for o in shot.objects))}"
        for shot in ShotStore.active().sorted_shots()
    }
    return sorted(nodes | shots)


#: Node types a scene holds for its editors, never for its content.
UNCOUNTED = frozenset({"nodeGraphEditorInfo", "hyperLayout", "script", "partition", "lightLinker"})


def left_out(sent, held):
    """``{type: how many}`` of what the census *sent* names and the census *held*
    does not (a shot counts as ``shot``)."""
    tally = {}
    for item in set(sent) - set(held):
        kind = item.split(":", 1)[1].split(" ", 1)[0]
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
    row = measure(truth, arrived)
    row["keys"] = keys_of(truth, arrived)
    row["rig"] = list(RIG)
    row["lost"] = left_out(sent, census())  # what left and did not come back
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
    cmds.file(os.path.join(out, f"{name}.{mode}.back.mb"), open=True, force=True)
    fx.playback()
    cmds.currentTime(frames[0])
    blend = os.path.join(out, f"{name}.{mode}.again.blend")
    del CHILD[:]
    result = BlenderBridge().save_as(blend, roots(), params={"RIG_MODE": mode, "INCLUDE_ANIMATION": True})
    return {"ok": bool(result) and os.path.exists(blend)}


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
    """``{node: {attribute: value}}`` of each node's own numbers, by short name."""
    return {
        leaf(n): {a: cmds.getAttr(f"{n}.{a}") for a in cmds.listAttr(n, keyable=True, scalar=True) or []} for n in nodes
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
        }
        for node in nodes
    }
    for frame in frames:
        cmds.currentTime(frame)
        for node in nodes:
            read[leaf(node)]["m"][str(frame)] = cmds.xform(node, query=True, worldSpace=True, matrix=True)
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


def edit(name, out, case):
    """*case*'s edited ``.blend`` and the one it was edited from, each
    converted into an empty scene: what the edit changed in what arrives
    (:func:`changed`), how far each node stands from where Blender had it
    (``pos_cm``), and its keys held to the curves the edit left there."""
    edited = os.path.join(out, f"{name}.auto.{case.split('.', 1)[1]}")
    with open(os.path.join(out, f"{name}.truth.json"), encoding="utf-8") as fh:
        frames = json.load(fh)["frames"]
    was = reading(pull(os.path.join(out, f"{name}.auto.blend"), "auto"), frames)
    arrived = pull(edited + ".blend", "auto")
    now = reading(arrived, frames)
    row = changed(was, now)
    with open(edited + ".places.json", encoding="utf-8") as fh:
        places = json.load(fh)
    gap = {
        node: max(dist3(now[node]["m"][frame][12:15], point) for frame, point in at.items())
        for node, at in places.items()
        if node in now
    }
    row["pos_cm"] = round(max(gap.values(), default=0.0), 4)
    row["pos_at"] = max(gap, key=gap.get, default="") if row["pos_cm"] >= 1e-3 else ""
    if os.path.exists(edited + ".curves.json"):
        with open(edited + ".curves.json", encoding="utf-8") as fh:
            curves = json.load(fh)
        hits = {leaf(n): n for n in arrived}
        row["keys"] = kf.tally(
            curves, lambda n, attr: channels(hits[n], attr) if n in hits else None, frames[0], frames[-1]
        )
    return row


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
