#!/usr/bin/python
# coding=utf-8
"""The transfer matrix's Blender side, run in a Blender the suite starts.

    blender --background --factory-startup --python blender_driver.py -- <job.json>

The job (``{"step", "roots", "out", "fixtures", "cases", "results"}``) names
one step:

- ``measure``: open each ``.blend`` a send wrote and hold it to Maya's truth
  (``<fixture>.truth.json``): each node's world place through its keys and
  its move since the first frame, each mesh's points, the skins, the bones'
  drawn length, the parents, what never arrived and what Maya never had (an
  object's turn is its axes against Maya's, which both hold alike, a scene
  store aside; a bone's, its move since the first frame, its axes being
  Blender's own); and
  pull each rig's Maya scene as the Reference Manager does (``<fixture>.pull``:
  the real ``MayaSceneImport``, whose importer re-points each bone) and hold
  that to the truth too;
- ``edit``: edit a landed ``.blend`` as a person would (``EDITS``) and save it
  as ``<fixture>.auto.<edit>.blend`` for Maya's ``edit`` step, with where each
  of its nodes stands (``.places.json``) and the curves the edit left
  (``.curves.json``).

It writes the job's ``results`` and prints ``===STEP OK===`` last.
"""

import json
import logging
import math
import os
import re
import sys
import traceback

import bpy
from mathutils import Matrix, Quaternion, Vector, kdtree

JOB = json.load(open(sys.argv[sys.argv.index("--") + 1], encoding="utf-8"))
for _root in reversed(JOB["roots"]):
    if _root not in sys.path:
        sys.path.insert(0, _root)
_here = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [_here, os.path.dirname(_here)]

import key_fidelity as kf  # noqa: E402
import section_watch  # noqa: E402

section_watch.watch()

#: The ``keys.attribute`` edit's curve, as ``maya_driver.py`` reads it back.
DIAL_KEYS = ((1, 0.0), (20, 5.0))
#: Maya's Y up onto Blender's Z up.
C = Matrix(((1, 0, 0, 0), (0, 0, -1, 0), (0, 1, 0, 0), (0, 0, 0, 1)))


def leaf(path):
    return path.rsplit("|", 1)[-1]


def to_blender(m16):
    """A Maya world matrix (row vectors, cm) as a Blender one (columns, m)."""
    m = Matrix([m16[0:4], m16[4:8], m16[8:12], m16[12:16]]).transposed()
    for row in range(3):
        m[row][3] *= 0.01
    return C @ m


class Scene:
    """The landed scene's objects and bones by name."""

    def __init__(self):
        self.objects = {o.name: o for o in bpy.data.objects}
        self.bones = {}
        for arm in bpy.data.objects:
            if arm.type == "ARMATURE":
                for bone in arm.pose.bones:
                    self.bones.setdefault(bone.name, []).append((arm, bone))

    def find(self, name):
        """``("object", obj)``, ``("bone", (armature, pose bone))``,
        ``("ambiguous", n)`` or ``None``."""
        hits = []
        for candidate in (name, name.rsplit(":", 1)[-1]):
            if candidate in self.objects:
                hits.append(("object", self.objects[candidate]))
            hits += [("bone", pair) for pair in self.bones.get(candidate, [])]
            if hits:
                break
        if not hits:
            return None
        if len(hits) > 1:
            bones = [h for h in hits if h[0] == "bone"]  # an armature named as its root bone
            return bones[0] if len(bones) == 1 else ("ambiguous", len(hits))
        return hits[0]

    def apart(self, paths):
        """``{path: ("object", obj)}`` for the paths of one leaf name: the
        objects of that name, Blender's number aside, each given the path most
        of whose groups stand above it. None for a name a bone holds too, or
        where that does not tell them apart."""
        name = leaf(paths[0])
        objects = [o for o in bpy.data.objects if re.sub(r"(\.\d{3}|_\d+)$", "", o.name) == name]
        if name in self.bones or len(objects) != len(paths):
            return None
        above = {}
        for obj in objects:
            at, names = obj.parent, set()
            while at is not None:
                names.add(re.sub(r"(\.\d{3}|_\d+)$", "", at.name))
                at = at.parent
            above[obj] = names
        out = {p: max(objects, key=lambda o: len(above[o] & set(p.split("|")))) for p in paths}
        return {p: ("object", o) for p, o in out.items()} if len(set(out.values())) == len(paths) else None

    @staticmethod
    def world(hit):
        kind, item = hit
        if kind == "object":
            return item.matrix_world.copy()
        arm, bone = item
        return arm.matrix_world @ bone.matrix


def mesh_points(obj):
    graph = bpy.context.evaluated_depsgraph_get()
    evaluated = obj.evaluated_get(graph)
    mesh = evaluated.to_mesh()
    points = [evaluated.matrix_world @ v.co for v in mesh.vertices]
    evaluated.to_mesh_clear()
    return points


def mesh_error(points, maya_points):
    """cm: each of Maya's points to its nearest here."""
    target = [C.to_3x3() @ (Vector(p) * 0.01) for p in maya_points]
    if not points:
        return None
    tree = kdtree.KDTree(len(points))
    for i, p in enumerate(points):
        tree.insert(p, i)
    tree.balance()
    return max(tree.find(p)[2] for p in target) * 100.0


def axes_error(b, m):
    """How far an object's axes are from Maya's: the unit 3x3's largest
    element gap. An object holds its axes as Maya's node does, a light and a
    camera too (both shine and look down their -Z)."""
    db, dm = b.to_3x3().normalized(), m.to_3x3().normalized()
    return max(abs(db[r][c] - dm[r][c]) for r in range(3) for c in range(3))


def turn_error(b0, b, m0, m):
    """How far the node's move since the first state is from Maya's: the
    3x3's largest element gap."""
    try:
        db, dm = b @ b0.inverted(), m @ m0.inverted()
    except ValueError:
        return None
    return max(abs(db[r][c] - dm[r][c]) for r in range(3) for c in range(3))


#: A transform family's data paths here, its own first.
PATHS = {
    "translate": ("location",),
    "rotate": ("rotation_euler", "rotation_quaternion", "rotation_axis_angle"),
    "scale": ("scale",),
}


def channels(hit, attr):
    """What :func:`key_fidelity.tally` holds *attr*'s curve to on *hit* (an
    object, or a pose bone): each keyed channel it may have landed on."""
    from blendertk import AnimUtils

    kind, item = hit
    obj, prefix = (item, "") if kind == "object" else (item[0], f'pose.bones["{item[1].name}"].')
    if attr[:-1] in PATHS and attr[-1:] in ("X", "Y", "Z"):
        paths = [prefix + p for p in PATHS[attr[:-1]]]
    elif attr == "visibility":
        paths = ["hide_viewport", "hide_render"] if kind == "object" else []
    else:
        paths = [f'{prefix}["{attr}"]']
    return [
        (f"{fc.data_path}[{fc.array_index}]", [k.co[0] for k in fc.keyframe_points], fc.evaluate)
        for fc in AnimUtils.get_fcurves([obj])
        if fc.data_path in paths and len(fc.keyframe_points)
    ]


def keys_of(truth, lookup):
    """The source's curves held to what landed here, each node found by
    name as :func:`measure` finds it."""

    def arrived(name, attr):
        hit = lookup.find(name)
        return None if hit is None or hit[0] == "ambiguous" else channels(hit, attr)

    frames = truth["frames"]
    return kf.tally(truth.get("curves") or {}, arrived, frames[0], frames[-1])


def show_all():
    """Show every object, its keyed visibility muted: Blender keeps a hidden
    object's last place, so each node is measured where it is (the file is not
    saved; its keys are read off the curves, which muting leaves)."""
    from blendertk import AnimUtils

    for obj in bpy.data.objects:
        for fc in AnimUtils.get_fcurves([obj]):
            if fc.data_path in ("hide_viewport", "hide_render"):
                fc.mute = True
        obj.hide_viewport = False


def measure(truth, blend, rigged=False):
    """What landed of *truth* in *blend*, held to it; *rigged*: its rig came
    along, so its controls are moved too."""
    bpy.ops.wm.open_mainfile(filepath=blend)
    scene = bpy.context.scene
    lookup = Scene()
    frames = truth["frames"]
    first = truth["states"][str(frames[0])]
    machinery = {leaf(n) for n in truth.get("machinery") or ()}
    named = {}
    for path in first["nodes"]:
        named.setdefault(leaf(path), []).append(path)
    hits, missing, ambiguous = {}, [], []
    twins = set()
    for name, paths in named.items():
        apart = lookup.apart(paths) if len(paths) > 1 else None
        if apart:
            hits.update(apart)
            twins.update(hit[1].name for hit in apart.values())
            continue
        hit = lookup.find(name) if len(paths) == 1 else ("ambiguous", len(paths))
        if hit is None:
            if name not in machinery:
                missing.append(name)
        elif hit[0] == "ambiguous":
            ambiguous.append(name)
        else:
            hits[paths[0]] = hit
    known = set(named) | {n.rsplit(":", 1)[-1] for n in named}
    # A scene store holds records, not a place: the receiver makes it at its own
    # identity, so its axes say nothing.
    import pythontk as ptk

    stores = {ptk.SceneStoreBase.name(scope) for scope in ptk.Scope}
    show_all()
    pos, turn, mesh, start = {}, {}, {}, {}
    for frame in frames:
        scene.frame_set(frame)
        bpy.context.view_layer.update()
        want = truth["states"][str(frame)]
        for path, hit in hits.items():
            if path in truth["skins"]:
                continue  # a skinned mesh's node: its points are compared
            here, there = Scene.world(hit), to_blender(want["nodes"][path]["m"])
            name = leaf(path)
            pos[name] = max(pos.get(name, 0.0), (here.translation - there.translation).length * 100.0)
            if frame == frames[0]:
                start[path] = (here, there)
            if hit[0] == "object":
                d = None if name in stores else axes_error(here, there)
            elif frame != frames[0]:
                d = turn_error(start[path][0], here, start[path][1], there)
            else:
                d = None
            if d is not None:
                turn[name] = max(turn.get(name, 0.0), d)
        for path, points in want["meshes"].items():
            hit, name = hits.get(path), leaf(path)
            if hit is None or hit[0] != "object" or hit[1].type != "MESH":
                continue
            mesh[name] = max(mesh.get(name, 0.0), mesh_error(mesh_points(hit[1]), points) or 0.0)
    return {
        **({"drives": driven(truth, hits)} if rigged and truth.get("drives") else {}),
        **({"tool": tube_tool()} if rigged else {}),
        "astray": astray(first, hits),
        "pos_cm": round(max(pos.values(), default=0.0), 4),
        "pos_at": max(pos, key=pos.get, default="") if max(pos.values(), default=0.0) >= 1e-3 else "",
        "turn": round(max(turn.values(), default=0.0), 5),
        "turn_at": max(turn, key=turn.get, default="") if max(turn.values(), default=0.0) >= 1e-2 else "",
        "mesh_cm": round(max(mesh.values(), default=0.0), 4),
        "missing": sorted(missing),
        "ambiguous": sorted(ambiguous),
        "extra": sorted(o.name for o in bpy.data.objects if o.name not in known | twins and o.type != "CAMERA"),
        "skins_bad": skins_bad(truth, hits),
        "parents_bad": parents_bad(first, hits),
        "long_bones": long_bones(first),
        "keys": keys_of(truth, lookup),
    }


def pull(out, name, mode):
    """The fixture's Maya scene pulled in rig *mode* as the Reference Manager
    pulls one (``MayaSceneImport``), its ``.ma`` read with no Maya, saved as
    ``<fixture>.pull.blend``; the rig verdicts it logged, ``"<kind> <record>"``."""
    from blendertk import MayaSceneImport

    said = []

    class Keep(logging.Handler):
        def emit(self, record):
            said.append(record.getMessage())

    importer = MayaSceneImport()
    keep = Keep(level=logging.INFO)
    importer.logger.addHandler(keep)
    try:
        bpy.ops.wm.read_factory_settings(use_empty=True)
        importer.import_scene(os.path.join(out, f"{name}.ma"), rig_mode=mode, use_cache=False)
    finally:
        importer.logger.removeHandler(keep)
    blend = os.path.join(out, f"{name}.pull.blend")
    bpy.ops.wm.save_as_mainfile(filepath=blend)
    verdicts = sorted({f"{m.group(1)} {m.group(2)}" for m in re.finditer(r"Rig (\w+): (\S+)", "\n".join(said))})
    return blend, verdicts


def tube_tool():
    """What the Tube Rig tool misreads of a tube rig that arrived: its chain, its name or
    its ends (it constrains an end to a plug on them)."""
    from blendertk.rig_utils.tube_rig._tube_rig import TubeRig

    bad = []
    for armature in bpy.data.objects:
        if armature.type != "ARMATURE" or not armature.get(TubeRig.DATA_ATTR):
            continue
        rig = TubeRig._from_armature(armature)
        strangers = [n for n in rig.joints if not n.startswith(f"{rig.rig_name}_") or rig.mesh.vertex_groups.get(n) is None]
        if rig.mesh is None or len(rig.joints) < 2 or strangers:
            bad.append(f"{armature.name}: chain {strangers or rig.joints}")
        for index in (0, -1):
            control = rig._end_control(armature, rig.joints, index)
            if control is None or not control.name.endswith("_CTRL"):
                bad.append(f"{armature.name}: end {index} control {control and control.name}")
    return bad


def skins_bad(truth, hits):
    """Each skinned mesh whose binding or method is not Maya's, and why."""
    out = {}
    for path, skin in truth["skins"].items():
        if skin["geo_type"] != "mesh":
            continue
        hit, name, why = hits.get(path), leaf(path), []
        if hit is None or hit[0] != "object":
            out[name] = "mesh missing"
            continue
        mods = [m for m in hit[1].modifiers if m.type == "ARMATURE"]
        groups = {g.name for g in hit[1].vertex_groups}
        lacking = [i for i in skin["influences"] if leaf(i) not in groups and leaf(i).rsplit(":", 1)[-1] not in groups]
        if not mods:
            why.append("no armature modifier")
        if lacking:
            why.append(f"{len(lacking)} influence(s) without a group")
        if mods and bool(skin["method"] == 1) != bool(mods[0].use_deform_preserve_volume):
            why.append("its method is not Maya's")
        if why:
            out[name] = "; ".join(why)
    return out


def parents_bad(first, hits):
    """``[node, Maya's parent, its parent here]`` where both ends arrived and
    differ (an armature standing in for a joint's other parent aside)."""
    out = []
    for path, hit in hits.items():
        parent = first["nodes"][path]["parent"]
        if not parent or parent not in hits:
            continue
        want = leaf(parent).rsplit(":", 1)[-1]
        kind, item = hit
        if kind == "object":
            got = item.parent_bone if item.parent_type == "BONE" else (item.parent.name if item.parent else None)
        else:
            arm, bone = item
            got = bone.parent.name if bone.parent else arm.name
        if got is None or got.rsplit(":", 1)[-1] == want:
            continue
        if kind == "bone" and hits[parent][0] == "object":
            arm = item[0]
            if want in (arm.name, arm.parent.name if arm.parent else None):
                continue
        out.append([leaf(path), want, got])
    return sorted(out)


def long_bones(first):
    """Bones drawn more than half again the span to their nearest child."""
    spans = []
    for path, entry in first["nodes"].items():
        parent = entry["parent"]
        if entry["type"] == "joint" and parent in first["nodes"] and first["nodes"][parent]["type"] == "joint":
            d = math.dist(first["nodes"][parent]["m"][12:15], entry["m"][12:15]) * 0.01
            if d > 1e-6:
                spans.append(d)
    longest = max(spans, default=0.0)
    out = []
    for arm in bpy.data.objects:
        if arm.type != "ARMATURE":
            continue
        unit = sum(arm.matrix_world.to_scale()) / 3.0
        for bone in arm.data.bones:
            # in the armature's own space: an uneven scale above it stretches a
            # bone that does not point at its child, which is no defect
            kids = [k for k in ((c.head_local - bone.head_local).length for c in bone.children) if k > 1e-6]
            want = min(kids) * unit if kids else (bone.parent.length * unit if bone.parent else None)
            if bone.length * unit > 1.5 * (want or longest or 1e9):
                out.append(bone.name)
    return sorted(out)


def astray(first, hits):
    """Bones that point another way than at the next joint, where one of their
    own axes runs to it: a chain drawn across itself."""
    down = {}
    for path, hit in hits.items():
        parent = first["nodes"][path]["parent"]
        if hit[0] == "bone" and hits.get(parent, ("",))[0] == "bone":
            down.setdefault(parent, []).append(hit[1])
    out = []
    for path, kids in down.items():
        arm, bone = hits[path][1]
        if len(kids) != 1 or kids[0][0] != arm:
            continue
        rest = arm.data.bones[bone.name]
        run = arm.data.bones[kids[0][1].name].head_local - rest.head_local
        if run.length <= 1e-6:
            continue
        along = [rest.matrix_local.to_3x3().normalized().col[i].dot(run.normalized()) for i in range(3)]
        if along[1] < max(map(abs, along)) - 0.01:
            out.append(bone.name)
    return sorted(out)


def driven(truth, hits):
    """Each control moved alone as it was in Maya, and what the meshes do:
    how far the worst stands from Maya's (cm), and the controls that move in
    Maya what they do not move here."""
    scene, first = bpy.context.scene, truth["states"][str(truth["frames"][0])]
    gap, at, idle = 0.0, "", []
    for push in truth.get("drives") or ():
        hit, label = hits.get(push["node"]), f"{push['push']} {leaf(push['node'])}"
        if hit is None or hit[0] != "object":
            idle.append(label)
            continue
        scene.frame_set(truth["frames"][0])
        obj = hit[1]
        held = obj.animation_data.action if obj.animation_data else None
        if held is not None:
            obj.animation_data.action = None
        scene.frame_set(truth["frames"][0])
        rest = {path: mesh_points(hits[path][1]) for path in push["meshes"] if path in hits}
        before = obj.matrix_basis.copy()
        # by the move Maya made, not to its matrix: an Empty keeps the file's
        # unit in its scale
        stood = first["nodes"][push["node"]]["m"]
        obj.matrix_world = to_blender(push["m"]) @ to_blender(stood).inverted() @ obj.matrix_world
        bpy.context.view_layer.update()
        for path, want in push["meshes"].items():
            if path not in rest:
                continue
            now = mesh_points(hits[path][1])
            off = mesh_error(now, want) or 0.0
            if off > gap:
                gap, at = off, label
            if max(((a - b).length for a, b in zip(now, rest[path])), default=0.0) * 100.0 <= 1e-3:
                idle.append(label)
        obj.matrix_basis = before
        if held is not None:
            obj.animation_data.action = held
        bpy.context.view_layer.update()
    scene.frame_set(truth["frames"][0])
    return {"gap_cm": round(gap, 4), "at": at, "idle": sorted(set(idle))}


# ---------------------------------------------------------------------- edit
def _bone(name):
    for obj in bpy.data.objects:
        if obj.type == "ARMATURE" and name in obj.pose.bones:
            return obj.pose.bones[name]
    raise LookupError(name)


def _fcurves(obj):
    from blendertk.anim_utils._anim_utils import AnimUtils

    return AnimUtils.get_fcurves(obj)


def _rekey(scene):
    """A keyed joint turned at a new key mid-range."""
    bone = _bone("j1")
    scene.frame_set(10)
    if bone.rotation_mode == "QUATERNION":
        bone.rotation_quaternion = bone.rotation_quaternion @ Quaternion((1, 0, 0), 0.4)
        bone.keyframe_insert("rotation_quaternion", frame=10)
    else:
        bone.rotation_euler.x += 0.4
        bone.keyframe_insert("rotation_euler", frame=10)


def _move(scene):
    """An unkeyed joint turned."""
    bone = _bone("j4")
    if bone.rotation_mode == "QUATERNION":
        bone.rotation_quaternion = bone.rotation_quaternion @ Quaternion((1, 0, 0), 0.4)
    else:
        bone.rotation_euler.x += 0.4


def _reshape(scene):
    bpy.data.objects["skin"].data.vertices[0].co.x += 0.05


def _reshade(scene):
    """A value of the skin's material."""
    material = bpy.data.objects["skin"].material_slots[0].material
    principled = next((n for n in material.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
    principled.inputs["Roughness"].default_value = 0.93


def _delete(scene):
    bpy.data.objects.remove(bpy.data.objects["seg3"])


def _rekey_driven(scene):
    """A node the rig drove in Maya (it arrived baked), its keys moved."""
    for curve in _fcurves(bpy.data.objects["seg2"]):
        if curve.data_path == "location" and curve.array_index == 0:
            for k in curve.keyframe_points:
                k.co.y += 0.05
                k.handle_left.y += 0.05
                k.handle_right.y += 0.05


def _rekey_prop(scene):
    """A prop's keys changed as a person changes them: one added between two,
    one made a step; what arrives in Maya is held to these curves."""
    fc = next(f for f in _fcurves(bpy.data.objects["prop"]) if f.data_path == "location" and f.array_index == 0)
    fc.keyframe_points.insert(15, fc.evaluate(15) + 0.03)
    fc.keyframe_points[1].interpolation = "CONSTANT"
    fc.update()
    return ["prop"]


def _reparent(scene):
    """A node hung under another, where it stands kept (the baked segments
    land side by side)."""
    obj = bpy.data.objects["seg2"]
    world = obj.matrix_world.copy()
    obj.parent = bpy.data.objects["seg1"]
    obj.matrix_world = world


def _hide(scene):
    """The skin hidden by the outliner's eye."""
    bpy.data.objects["skin"].hide_set(True)


def _relight(scene):
    """A light made brighter."""
    bpy.data.objects["spot_LGT"].data.energy *= 2.0


def _attribute(scene):
    """The prop given an attribute of a person's own, and a channel of theirs
    keyed: neither moves it."""
    prop = bpy.data.objects["prop"]
    prop["note"], prop["dial"] = "checked", 1.0
    for frame, value in DIAL_KEYS:
        prop["dial"] = value
        prop.keyframe_insert('["dial"]', frame=frame)


#: ``<fixture>.<edit>``: what a person does to the landed scene.
EDITS = {
    "chain.keys": _rekey,
    "chain.place": _move,
    "chain.mesh": _reshape,
    "chain.material": _reshade,
    "chain.hide": _hide,
    "aimed_light.light": _relight,
    "telescope.delete": _delete,
    "telescope.keys": _rekey_driven,
    "telescope.parent": _reparent,
    "keys.attribute": _attribute,
    "keys.prop": _rekey_prop,
}


def places(frames):
    """Where each object and each bone stands at each of *frames*, in Maya's
    world (cm, Y up), by name; a name two of them share aside."""
    show_all()
    lookup = Scene()
    hits = {name: ("object", obj) for name, obj in lookup.objects.items() if name not in lookup.bones}
    hits.update(
        (name, ("bone", pairs[0])) for name, pairs in lookup.bones.items() if len(pairs) == 1 and name not in lookup.objects
    )
    out = {name: {} for name in hits}
    for frame in frames:
        bpy.context.scene.frame_set(frame)
        bpy.context.view_layer.update()
        for name, hit in hits.items():
            x, y, z = Scene.world(hit).translation * 100.0
            out[name][str(frame)] = [x, z, -y]
    return out


def edit(out, case):
    name, change = case.split(".", 1)
    bpy.ops.wm.open_mainfile(filepath=os.path.join(out, f"{name}.auto.blend"))
    held = EDITS[case](bpy.context.scene) or ()
    edited = os.path.join(out, f"{name}.auto.{change}")
    bpy.ops.wm.save_as_mainfile(filepath=edited + ".blend", copy=True)
    if held:  # the edited curves, for Maya to hold what arrives to
        from blendertk import MayaBridge

        curves = MayaBridge.key_curves([bpy.data.objects[n] for n in held])
        with open(edited + ".curves.json", "w", encoding="utf-8") as fh:
            json.dump(curves, fh)
    with open(os.path.join(out, f"{name}.truth.json"), encoding="utf-8") as fh:
        frames = json.load(fh)["frames"]
    with open(edited + ".places.json", "w", encoding="utf-8") as fh:  # and where each node stands there
        json.dump(places(frames), fh)
    return {"edited": True}


# ---------------------------------------------------------------------- main
def main():
    out = JOB["out"]
    results = {}
    if JOB["step"] == "measure":
        for name in JOB.get("fixtures") or ():
            path = os.path.join(out, f"{name}.truth.json")
            if not os.path.exists(path):
                continue
            with open(path, encoding="utf-8") as fh:
                truth = json.load(fh)
            for mode, sent in truth["sends"].items():
                key = f"{name}.{mode}"
                if not sent.get("ok"):
                    continue
                if JOB.get("again"):  # the second landing, held to the same truth
                    key += ".again"
                    if not os.path.exists(os.path.join(out, f"{key}.blend")):
                        continue
                try:
                    results[key] = measure(truth, os.path.join(out, f"{key}.blend"), rigged=mode == "rig")
                except Exception:  # noqa: BLE001 - the row says it
                    results[key] = {"error": traceback.format_exc()[-2000:]}
            if not JOB.get("again"):  # pulled as a person pulls one, too
                mode = "rig" if "rig" in truth["sends"] else "auto"
                try:
                    blend, verdicts = pull(out, name, mode)
                    results[f"{name}.pull"] = dict(measure(truth, blend, rigged=mode == "rig"), rig=verdicts)
                except Exception:  # noqa: BLE001 - the row says it
                    results[f"{name}.pull"] = {"error": traceback.format_exc()[-2000:]}
    else:
        for case in JOB.get("cases") or ():
            try:
                results[case] = edit(out, case)
            except Exception:  # noqa: BLE001
                results[case] = {"error": traceback.format_exc()[-2000:]}
    with open(JOB["results"], "w", encoding="utf-8") as fh:
        json.dump(results, fh, indent=1, sort_keys=True)
    print("===STEP OK===", flush=True)


main()
