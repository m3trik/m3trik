#!/usr/bin/python
# coding=utf-8
"""The transfer matrix's Blender side, run in a Blender the suite starts.

    blender --background --factory-startup --python blender_driver.py -- <job.json>

The job (``{"step", "roots", "out", "fixtures", "cases", "results"}``) names
one step:

- ``measure``: open each ``.blend`` a send wrote and hold it to Maya's truth
  (``<fixture>.truth.json``): each node's world place through its keys, its
  axes and their sizes (a scene store's aside; a bone's as its joint's, by what
  the bone says of it), each mesh's points, each against its own, the skins, the
  bones' drawn length, the parents, what never arrived and what Maya never had; and
  pull each rig's Maya scene as the Reference Manager does (``<fixture>.pull``:
  the real ``MayaSceneImport``, whose importer re-points each bone) and hold
  that to the truth too;
- ``edit``: edit a landed ``.blend`` as a person would (``EDITS``) and save it
  as ``<fixture>.bake.<edit>.blend`` for Maya's ``edit`` step, with where each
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
from mathutils import Euler, Matrix, Quaternion, Vector

JOB = json.load(open(sys.argv[sys.argv.index("--") + 1], encoding="utf-8"))
for _root in reversed(JOB["roots"]):
    if _root not in sys.path:
        sys.path.insert(0, _root)
_here = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [_here, os.path.dirname(_here)]

import pythontk as ptk  # noqa: E402

import key_fidelity as kf  # noqa: E402
import nearness  # noqa: E402
import section_watch  # noqa: E402
from blendertk.rig_utils._rig_root import RigRoot  # noqa: E402

section_watch.watch()

#: The ``keys.attribute`` edit's curve, as ``maya_driver.py`` reads it back.
DIAL_KEYS = ((1, 0.0), (20, 5.0))
#: Maya's Y up onto Blender's Z up.
C = Matrix(((1, 0, 0, 0), (0, 0, -1, 0), (0, 1, 0, 0), (0, 0, 0, 1)))


def leaf(path):
    return path.rsplit("|", 1)[-1]


def to_blender(m16):
    """A Maya world matrix (row vectors, cm) as a Blender one (columns, m): a node of size
    one is a hundredth here, for its own numbers stay centimeters."""
    m = Matrix([m16[0:4], m16[4:8], m16[8:12], m16[12:16]]).transposed()
    return C @ Matrix.Diagonal((0.01, 0.01, 0.01, 1.0)) @ m


def to_blender_point(point):
    """A Maya world point (cm) as a Blender one (m)."""
    x, y, z = point
    return Vector((x, -z, y)) * 0.01


class Scene:
    """The landed scene's objects and bones by name."""

    def __init__(self):
        self.objects = {o.name: o for o in bpy.data.objects}
        self.bones = {}
        self.constraints = {c.name for o in bpy.data.objects for c in o.constraints}
        for arm in bpy.data.objects:
            if arm.type == "ARMATURE":
                for bone in arm.pose.bones:
                    self.bones.setdefault(bone.name, []).append((arm, bone))
                    self.constraints.update(c.name for c in bone.constraints)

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
        if name in self.bones:
            return self._bones_apart(name, paths)
        objects = [o for o in bpy.data.objects if re.sub(r"(\.\d{3}|_\d+)$", "", o.name) == name]
        if len(objects) != len(paths):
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

    def _bones_apart(self, name, paths):
        """``{path: ("bone", pair)}`` for bones of one name in as many armatures, each
        given the path most of whose groups stand above it (its bones, its armature and
        what holds that); None where that does not tell them apart."""
        pairs = self.bones.get(name, [])
        if len(pairs) != len(paths):
            return None
        above = {}
        for arm, bone in pairs:
            names, at = set(), bone.parent
            while at is not None:
                names.add(at.name)
                at = at.parent
            node = arm
            while node is not None:
                names.add(re.sub(r"(\.\d{3}|_\d+)$", "", node.name))
                node = node.parent
            above[(arm.name, bone.name)] = names
        out = {p: max(pairs, key=lambda pair: len(above[(pair[0].name, pair[1].name)] & set(p.split("|")))) for p in paths}
        chosen = [(pair[0].name, pair[1].name) for pair in out.values()]
        return {p: ("bone", pair) for p, pair in out.items()} if len(set(chosen)) == len(paths) else None

    @staticmethod
    def world(hit):
        from blendertk import NodeUtils

        kind, item = hit
        if kind == "object":  # one of a loop of aims by the empty beneath it that turns for it
            return NodeUtils.turners().get(item, item).matrix_world.copy()
        arm, bone = item
        # Where it is drawn and picked: a control of HumanIK's stands on the joint it moves.
        drawn = bone.custom_shape_transform if bone.custom_shape is not None else None
        return arm.matrix_world @ (drawn or bone).matrix

    @classmethod
    def node(cls, hit):
        """The world matrix of the node *hit* landed from: an object's own, a bone's less what
        the bone says it stands at its joint's place times (``NodeUtils.joint_frame``). None
        where it is drawn otherwise than its node stands: a bone drawn at another's place, and
        a control or an effector of HumanIK's, which rests at its orient and whose type says
        the rotate axis that undoes it (any other bone holds its own by name). A light's
        size is its reach (an area's) and never its node's, told here as a node's of one."""
        from blendertk import NodeUtils

        kind, item = hit
        if kind == "object":
            world = NodeUtils.turners().get(item, item).matrix_world.copy()
            if item.type == "LIGHT":
                world = Matrix.LocRotScale(*world.decompose()[:2], Vector((0.01, 0.01, 0.01)))
            return None if NodeUtils.oriented(item) else world
        arm, bone = item
        if bone.custom_shape is not None and bone.custom_shape_transform is not None or NodeUtils.stands_for(bone.bone) in ptk.MaHumanIk.ALIGNED:
            return None
        axis = Euler([math.radians(v) for v in bone.get(ptk.MaNodes.AXIS, (0.0, 0.0, 0.0))]).to_matrix().to_4x4()
        return arm.matrix_world @ bone.matrix @ NodeUtils.joint_frame(bone.bone).inverted() @ axis


def mesh_points(obj):
    graph = bpy.context.evaluated_depsgraph_get()
    evaluated = obj.evaluated_get(graph)
    mesh = evaluated.to_mesh()
    points = [evaluated.matrix_world @ v.co for v in mesh.vertices]
    evaluated.to_mesh_clear()
    return points


def mesh_error(hit, maya_points):
    """``(cm, what is wrong with it)`` of the mesh *hit* landed as against Maya's points: each
    against its own; one that holds another number of them against none."""
    if hit[0] != "object" or hit[1].type != "MESH":
        return math.inf, f"arrived as {'a bone' if hit[0] == 'bone' else hit[1].type}"
    points = mesh_points(hit[1])
    if len(points) != len(maya_points):
        return math.inf, f"{len(points)} points, not {len(maya_points)}"
    return ptk.RigVerify.worst((p - to_blender_point(q)).length * 100.0 for p, q in zip(points, maya_points)), ""


def axes(matrix):
    """The three axes of a node's world *matrix*, each as long as it is sized along it."""
    return [tuple(matrix.col[i])[:3] for i in range(3)]


def stands(here, want):
    """cm between where the world matrix *here* stands and Maya's node *want*: its matrix's origin,
    or the point it turns about, which is where a node stands here."""
    at = [to_blender(want["m"]).translation, *(to_blender_point(p) for p in (want.get("p"),) if p)]
    return min((here.translation - point).length for point in at) * 100.0


def turn_error(b0, b, m0, m):
    """How far the node's move since the first state is from Maya's: the
    3x3's largest element gap."""
    if not (b0.determinant() and m0.determinant()):
        return 0.0 if b0.determinant() == m0.determinant() else math.inf
    db, dm = b @ b0.inverted(), m @ m0.inverted()
    return ptk.RigVerify.worst(abs(db[r][c] - dm[r][c]) for r in range(3) for c in range(3))


#: A transform family's data paths here, its own first.
PATHS = {
    "translate": ("location",),
    "rotate": ("rotation_euler", "rotation_quaternion", "rotation_axis_angle"),
    "scale": ("scale",),
}


#: How much of its constraints Maya's node takes over its own keys: the influence of each here, or
#: a property of its name, where one constraint's expression mixes the two.
SHARES = frozenset(f"blend{kind}{n}" for kind in ("Point", "Orient", "Parent", "Aim", "Scale") for n in range(1, 5))


def channels(hit, attr):
    """What :func:`key_fidelity.tally` holds *attr*'s curve to on *hit* (an
    object, or a pose bone): each keyed channel it may have landed on."""
    from blendertk import AnimUtils

    kind, item = hit
    obj, prefix = (item, "") if kind == "object" else (item[0], f'pose.bones["{item[1].name}"].')
    if attr[:-1] in PATHS and attr[-1:] in ("X", "Y", "Z"):
        paths = [prefix + p for p in PATHS[attr[:-1]]]
    elif attr in SHARES:
        paths = [*(f"{con.path_from_id()}.influence" for con in (item if kind == "object" else item[1]).constraints), f'{prefix}["{attr}"]']
    elif attr == "visibility":
        # On the flags where the node's switch alone hides it, else on a property they read.
        paths = [*(("hide_viewport", "hide_render") if kind == "object" else ()), f'{prefix}["visibility"]']
    else:
        paths = [f'{prefix}["{attr}"]']
    # A property holds the attribute's own number; a place, a turn, a share or a flag that hides says it another way.
    own = "" if attr[:-1] in PATHS else paths[-1]
    return [
        (f"{fc.data_path}[{fc.array_index}]", [k.co[0] for k in fc.keyframe_points], fc.evaluate, fc.data_path == own)
        for fc in AnimUtils.get_fcurves([obj])
        if fc.data_path in paths and len(fc.keyframe_points)
    ]


def keys_of(truth, hits):
    """The source's curves held to what landed here, each node by what :func:`measure`
    found it as (the source tells its curves by name, a namespace dropped)."""
    named = {leaf(path).rsplit(":", 1)[-1]: hit for path, hit in hits.items()}

    def arrived(name, attr):
        return channels(named[name], attr) if name in named else None

    frames = truth["frames"]
    return kf.tally(truth.get("curves") or {}, arrived, frames[0], frames[-1])


def show_all():
    """Show every object, its keyed or driven visibility muted: Blender keeps a
    hidden object's last place, so each node is measured where it is (the file is
    not saved; its keys are read off the curves, which muting leaves)."""
    from blendertk import AnimUtils

    for obj in bpy.data.objects:
        for fc in [*AnimUtils.get_fcurves([obj]), *(obj.animation_data.drivers if obj.animation_data else ())]:
            if fc.data_path in ("hide_viewport", "hide_render"):
                fc.mute = True
        obj.hide_viewport = False


#: Maya's constraint nodes: each lands as a constraint of Blender's, on what it drives.
CONSTRAINED = re.compile(r"(aim|orient|parent|point|scale|poleVector|geometry|normal|tangent)Constraint")


def held_otherwise(name, entry, lookup):
    """Whether Maya's node *name* lands as no object or bone, as the converter maps it:
    an IK handle's effector is part of Blender's IK, which has none; a constraint is a
    constraint, of its own name, or Blender's where Maya made the name (``<node>_<kind>1``
    on what it drives: each app's own default stands)."""
    kind = entry.get("type", "")
    if kind == "ikEffector":
        return True
    if kind == "ikHandle":  # an IK constraint, of the handle's name
        return name in lookup.constraints
    if CONSTRAINED.fullmatch(kind):
        driven = leaf(entry.get("parent") or "")
        return name in lookup.constraints or bool(re.fullmatch(rf"{re.escape(driven)}_{kind}\d*", name))
    return False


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
            twins.update(hit[1].name for hit in apart.values() if hit[0] == "object")
            continue
        hit = lookup.find(name) if len(paths) == 1 else ("ambiguous", len(paths))
        if hit is None:
            if name not in machinery and not held_otherwise(name, first["nodes"][paths[0]], lookup):
                missing.append(name)
        elif hit[0] == "ambiguous":
            ambiguous.append(name)
        else:
            hits[paths[0]] = hit
    known = set(named) | {n.rsplit(":", 1)[-1] for n in named}
    # A scene store holds records, not a place: the receiver makes it at its own
    # identity, so its axes say nothing.
    stores = {ptk.SceneStoreBase.name(scope) for scope in ptk.Scope}
    worst = ptk.RigVerify.worst
    show_all()
    # A group that takes nothing of its parent and holds skinned meshes alone stands still
    # in Maya and rides with its rig here: a skin alone shows where either stands.
    riding = set(truth.get("riding") or ())
    pos, turn, size, mesh, bad, start = {}, {}, {}, {}, {}, {}
    for frame in frames:
        scene.frame_set(frame)
        bpy.context.view_layer.update()
        want = truth["states"][str(frame)]
        for path, hit in hits.items():
            if path in truth["skins"] or path in riding:
                continue  # a skinned mesh's node, or a group of them alone: its points are compared
            if path in want["idle"]:
                continue  # an idle handle stands by the frames that were played, in no scene's data
            here, there = Scene.world(hit), to_blender(want["nodes"][path]["m"])
            name, node = leaf(path), Scene.node(hit)
            pos[name] = worst((pos.get(name, 0.0), stands(here, want["nodes"][path])))
            if name in stores:
                continue
            if node is None:  # its axes are not its node's: its move is compared
                first_here, first_there = start.setdefault(path, (here, there))
                turn[name] = worst((turn.get(name, 0.0), turn_error(first_here, here, first_there, there)))
                continue
            turn[name] = worst((turn.get(name, 0.0), nearness.turned(axes(node), axes(there))))
            size[name] = worst((size.get(name, 0.0), nearness.sized(axes(node), axes(there))))
        for path, points in want["meshes"].items():
            hit, name = hits.get(path), leaf(path)
            if hit is None:
                continue  # told as missing
            gap, why = mesh_error(hit, points)
            mesh[name] = worst((mesh.get(name, 0.0), gap))
            if why:
                bad[name] = why
    return {
        **({"drives": driven(truth, hits)} if rigged and truth.get("drives") else {}),
        **({"tool": tube_tool(truth["fixture"].startswith("tube_"))} if rigged else {}),
        "astray": astray(first, hits),
        **nearness.told({"pos_cm": pos, "turn": turn, "size": size, "mesh_cm": mesh}),
        "mesh_bad": bad,
        "missing": sorted(missing),
        "ambiguous": sorted(ambiguous),
        "extra": sorted(
            o.name for o in bpy.data.objects
            if o.name not in known | twins | drawing() and o.type != "CAMERA" and not o.get("rig_graph") and not RigRoot.is_root(o) and o.get("maya_node_type") != "world"
        ),
        "skins_bad": skins_bad(truth, hits),
        "parents_bad": parents_bad(first, hits),
        "long_bones": long_bones(first),
        "keys": keys_of(truth, hits),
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


def tube_tool(sent):
    """What the Tube Rig tool misreads of a tube rig that arrived: its chain, its name or
    its ends (it constrains an end to a plug on them); or that none did, where one was *sent*."""
    from blendertk.rig_utils.tube_rig._tube_rig import TubeRig

    rigs = [a for a in bpy.data.objects if a.type == "ARMATURE" and TubeRig._record(a)]
    bad = [] if rigs or not sent else ["no tube rig arrived"]
    for armature in rigs:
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
    """``[node, Maya's parent, its parent here]`` where both ends arrived and the
    node does not hang under what its Maya parent arrived as (an armature standing
    in for a joint's other parent aside). Told by what each arrived as, not by
    name: two Maya nodes of one name arrive as two of Blender's."""

    def said(held):
        return "" if held is None else held[1].name if held[0] == "object" else held[2]

    out = []
    for path, (kind, item) in hits.items():
        parent = first["nodes"][path]["parent"]
        if not parent or parent not in hits:
            continue
        above = hits[parent]
        want = ("object", above[1]) if above[0] == "object" else ("bone", above[1][0], above[1][1].name)
        if kind == "object":
            from blendertk.node_utils._node_utils import NodeUtils

            # One that takes nothing of its parent stands at the root, it named: in the file's own, or in none.
            holder, bone = (NodeUtils.maya_parent if RigRoot.is_root(item.parent) else NodeUtils.hung_on)(item)
            got = ("bone", holder, bone) if bone else ("object", holder) if holder else None
        else:
            arm, bone = item
            got = ("bone", arm, bone.parent.name) if bone.parent else ("object", arm)
        if got == want:
            continue
        if kind == "bone" and above[0] == "object" and above[1] in (item[0], item[0].parent):
            continue
        out.append([leaf(path), said(want), said(got)])
    return sorted(out)


def drawing():
    """The names of the objects that draw a bone (its custom shape): no node of their own."""
    return {p.custom_shape.name for a in bpy.data.objects if a.type == "ARMATURE" for p in a.pose.bones if p.custom_shape}


def long_bones(first):
    """Bones drawn more than half again the span to their nearest child. A bone standing
    for a transform rests where its channels count from, not at its node: it has no span."""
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
        unit = sum(map(abs, arm.matrix_world.to_scale())) / 3.0  # a mirrored one is no shorter
        for bone in arm.data.bones:
            if bone.get("maya_node_type") or bone.get("rig_graph") == "helper":
                continue
            # in the armature's own space: an uneven scale above it stretches a
            # bone that does not point at its child, which is no defect
            kids = [k for k in ((c.head_local - bone.head_local).length for c in bone.children) if k > 1e-6]
            want = min(kids) * unit if kids else (bone.parent.length * unit if bone.parent else None)
            if bone.length * unit > 1.5 * (want or longest or 1e9):
                out.append(bone.name)
    return sorted(out)


def astray(first, hits):
    """Bones that point another way than at the next joint, where one of their
    own axes runs to it: a chain drawn across itself. A bone that stands for a
    transform points no way: its axes are its node's (schema 15.24)."""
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
        if run.length <= 1e-6 or rest.get("maya_node_type"):
            continue
        along = [rest.matrix_local.to_3x3().normalized().col[i].dot(run.normalized()) for i in range(3)]
        if along[1] < max(map(abs, along)) - 0.01:
            out.append(bone.name)
    return sorted(out)


def driven(truth, hits):
    """Each control handled alone as it was in Maya, and what the meshes and the nodes do: how
    far the worst stands from Maya's (cm, and a node's axes), and the controls that move in
    Maya what they do not move here."""
    scene, first = bpy.context.scene, truth["states"][str(truth["frames"][0])]
    worst, gaps, idle = ptk.RigVerify.worst, {"gap_cm": {}, "turn": {}}, []
    for push in truth.get("drives") or ():
        hit, label = hits.get(push["node"]), f"{push['push']} {leaf(push['node'])}"
        if hit is None or hit[0] not in ("object", "bone"):
            idle.append(label)
            continue
        scene.frame_set(truth["frames"][0])
        owner, keys = _owner(hit)
        for curve in keys:
            curve.mute = True
        scene.frame_set(truth["frames"][0])
        rest = {path: mesh_points(hits[path][1]) for path in push["meshes"] if path in hits and mesh_error(hits[path], push["meshes"][path])[1] == ""}
        aside = {*truth["skins"], *(truth.get("riding") or ())}
        stood = {path: Scene.world(hits[path]) for path in push["nodes"] if path in hits and path not in aside}
        attr, before = push.get("attr"), owner.matrix_basis.copy()
        set_to = owner.get(attr) if attr else None
        if "value" in push:
            owner[attr] = push["value"]
            owner.id_data.update_tag()
        else:
            # by the move Maya made, not to its matrix: an Empty keeps the file's
            # unit in its scale
            was = first["nodes"][push["node"]]["m"]
            _place(hit, to_blender(push["m"]) @ to_blender(was).inverted() @ _placed(hit))
        bpy.context.view_layer.update()
        for path, want in push["meshes"].items():
            if path not in hits:
                continue  # told as missing
            off = mesh_error(hits[path], want)[0]
            gaps["gap_cm"][label] = worst((gaps["gap_cm"].get(label, 0.0), off))
            if path in rest and worst((a - b).length for a, b in zip(mesh_points(hits[path][1]), rest[path])) * 100.0 <= 1e-3:
                idle.append(f"{label}: {leaf(path)}")
        for path, was in stood.items():
            want, here, node = push["nodes"][path], Scene.world(hits[path]), Scene.node(hits[path])
            gaps["gap_cm"][label] = worst((gaps["gap_cm"].get(label, 0.0), stands(here, want)))
            if node is not None:
                gaps["turn"][label] = worst((gaps["turn"].get(label, 0.0), nearness.turned(axes(node), axes(to_blender(want["m"])))))
            if (here.translation - was.translation).length * 100.0 <= 1e-3 and nearness.turned(axes(here), axes(was)) <= nearness.AXIS:
                idle.append(f"{label}: {leaf(path)}")
        if attr and set_to is not None:
            owner[attr] = set_to
        elif attr:
            del owner[attr]
        owner.matrix_basis = before
        for curve in keys:
            curve.mute = False
        bpy.context.view_layer.update()
    scene.frame_set(truth["frames"][0])
    return {**nearness.told(gaps), "idle": sorted(set(idle))}


def _owner(hit):
    """``(what holds the channels, its key curves)`` of a control that arrived: an
    object, or a bone of its armature (a rig's control, RIG_GRAPH 15.24)."""
    if hit[0] == "object":
        return hit[1], list(_fcurves(hit[1]))
    arm, pose = hit[1]
    stem = f'pose.bones["{pose.name}"].'
    return pose, [c for c in _fcurves(arm) if c.data_path.startswith(stem)]


def _placed(hit):
    """Where a control that arrived stands in the world."""
    if hit[0] == "object":
        return hit[1].matrix_world.copy()
    arm, pose = hit[1]
    return arm.matrix_world @ pose.matrix


def _place(hit, world):
    """Stand a control that arrived at *world*."""
    if hit[0] == "object":
        hit[1].matrix_world = world
    else:
        arm, pose = hit[1]
        pose.matrix = arm.matrix_world.inverted() @ world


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
    """The skin shaded as a person shades it: it arrived wearing Maya's
    default (no material in Blender), so it is given one, and a value of it set."""
    skin = bpy.data.objects["skin"]
    material = bpy.data.materials.new("skin_shade")
    material.use_nodes = True
    principled = next(n for n in material.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    principled.inputs["Roughness"].default_value = 0.93
    skin.data.materials.clear()
    skin.data.materials.append(material)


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
    """Where each object and each bone stands at each of *frames*, in Maya's world (cm, Y up),
    and its axes as its joint's where it says them, by name; a name two of them share aside."""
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
            node = Scene.node(hit)
            out[name][str(frame)] = {"p": [x, z, -y], "axes": axes(Matrix.Scale(100.0, 4) @ C.inverted() @ node) if node else None}
    return out


def edit(out, case):
    name, change = case.split(".", 1)
    bpy.ops.wm.open_mainfile(filepath=os.path.join(out, f"{name}.bake.blend"))
    held = EDITS[case](bpy.context.scene) or ()
    edited = os.path.join(out, f"{name}.bake.{change}")
    bpy.ops.wm.save_as_mainfile(filepath=edited + ".blend", copy=True)
    if held:  # the edited curves, for Maya to hold what arrives to
        from blendertk.env_utils.ma_file._said import SceneSaid

        curves = SceneSaid.keys([bpy.data.objects[n] for n in held])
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
                mode = "rig" if "rig" in truth["sends"] else "bake"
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
