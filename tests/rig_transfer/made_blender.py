#!/usr/bin/python
# coding=utf-8
"""Rigs made in Blender, the Blender side, run in a Blender ``test_made_in_blender.py`` starts.

    blender --background --factory-startup --python made_blender.py -- <job.json>

The job's ``step`` is ``make`` (each fixture built, saved as ``<name>.blend`` and
looked at: the truth a return is held to) or ``land`` (each ``<name>.there.ma``,
the scene Maya made of it, pulled with its rig into an empty scene by the real
``MayaSceneImport``, looked at, and kept as ``<name>.back.blend``). It writes the
job's ``results`` and prints ``===STEP OK===`` last.
"""
import json
import math
import os
import sys
import traceback

import bpy
from mathutils import Matrix, Vector

JOB = json.load(open(sys.argv[sys.argv.index("--") + 1], encoding="utf-8"))
for _root in reversed(JOB["roots"]):
    if _root not in sys.path:
        sys.path.insert(0, _root)
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import section_watch  # noqa: E402

section_watch.watch()

OUT = JOB["out"]
FRAMES = (1, 10, 20)

#: What a constraint says of itself that is no setting of its rig: how its panel is drawn.
UNSAID = ("rna_type", "name", "type", "show_expanded", "active", "is_override_data")


# ------------------------------------------------------------------ making
def empty_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.frame_start, scene.frame_end = FRAMES[0], FRAMES[-1]
    return scene


def link(name, data=None, parent=None, **attrs):
    obj = bpy.data.objects.new(name, data)
    bpy.context.scene.collection.objects.link(obj)
    obj.parent = parent
    for attr, value in attrs.items():
        setattr(obj, attr, value)
    return obj


def cube(name, **attrs):
    mesh = bpy.data.meshes.new(name)
    corners = [(x, y, z) for x in (-0.1, 0.1) for y in (-0.1, 0.1) for z in (-0.1, 0.1)]
    mesh.from_pydata(corners, [], [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)])
    return link(name, mesh, **attrs)


def key(owner, path, values):
    for frame, value in zip(FRAMES, values):
        setattr(owner, path, value)
        owner.keyframe_insert(path, frame=frame)


def armature(name, bones, at=(0.0, 0.0, 0.0)):
    """An armature *name* at *at* of *bones*: ``(name, head, tail, parent)`` in its own
    space; a bone whose head is its parent's tail is connected."""
    rig = link(name, bpy.data.armatures.new(name), location=at)
    bpy.context.view_layer.objects.active = rig
    bpy.ops.object.mode_set(mode="EDIT")
    for bone_name, head, tail, parent in bones:
        bone = rig.data.edit_bones.new(bone_name)
        bone.head, bone.tail = head, tail
        if parent:
            bone.parent = rig.data.edit_bones[parent]
            bone.use_connect = (Vector(head) - bone.parent.tail).length < 1e-6
    bpy.ops.object.mode_set(mode="OBJECT")
    return rig


def ik_pole():
    """An arm of three bones, the IK on its forearm, with a pole: the hand is where it ends."""
    rig = armature(
        "arm_rig",
        [("upper", (0, 0, 0), (0, 1, 0.2), None), ("fore", (0, 1, 0.2), (0, 2, 0), "upper"), ("hand", (0, 2, 0), (0, 2.4, 0), "fore")],
        at=(0, 0, 1),
    )
    goal = link("arm_goal", location=(0, 2, 1))
    pole = link("arm_pole", location=(0, 1, 3))
    made = rig.pose.bones["fore"].constraints.new("IK")
    made.target, made.pole_target, made.chain_count, made.pole_angle = goal, pole, 2, math.radians(90)
    key(goal, "location", ((0, 2, 1), (0.5, 1.6, 1.4), (-0.3, 1.8, 0.7)))


def ik_tip():
    """A leg of two bones, the IK on its shin: no bone stands where it ends."""
    rig = armature("leg_rig", [("thigh", (0, 0, 0), (0, 0.2, -1), None), ("shin", (0, 0.2, -1), (0, 0, -2), "thigh")], at=(0, 0, 2))
    goal = link("leg_goal", location=(0, 0, 0))
    made = rig.pose.bones["shin"].constraints.new("IK")
    made.target, made.chain_count = goal, 2
    key(goal, "location", ((0, 0, 0), (0.4, 0.5, 0.3), (-0.2, 0.3, 0.1)))


def ik_long():
    """Chains Blender's solver bends its own way: a tail of four bones off any one plane, with
    IK limits, stretch and a pole angle that turns, and a limb of two that fades between its IK
    and its pose."""
    places = [(0, 0, 0), (0.1, -0.5, 1), (0.35, 0.1, 2), (-0.1, -0.2, 2.8), (0, 0, 3.4)]
    tail = armature("tail_rig", [(f"tail{i}", at, to, f"tail{i - 1}" if i else None) for i, (at, to) in enumerate(zip(places, places[1:]))])
    limb = armature("limb_rig", [("upper", (0, 0, 0), (0, -0.4, 1), None), ("lower", (0, -0.4, 1), (0, 0, 2), "upper")], at=(3, 0, 0))
    for rig, last, at, size in ((tail, "tail3", (0, 0, 0), 1.0), (limb, "lower", (3, 0, 0), 0.6)):
        name = rig.name.split("_")[0]
        goal, pole = link(f"{name}_goal"), link(f"{name}_pole", location=(at[0], -2.5, 1))
        made = rig.pose.bones[last].constraints.new("IK")
        made.target, made.pole_target, made.chain_count, made.pole_angle = goal, pole, len(rig.pose.bones), -math.pi / 2
        key(goal, "location", [(at[0] + x * size, y * size, z * size) for x, y, z in ((0, -0.2, 3.2), (0.6, 0.4, 2.2), (-0.5, -0.3, 1.4))])
        for i, bone in enumerate(rig.pose.bones):
            bone.rotation_mode = "XYZ"
            bone.rotation_euler = (0.15 * (i + 1), 0.05 * i, -0.08)
    bones = tail.pose.bones
    bones["tail1"].use_ik_limit_x, bones["tail1"].ik_min_x, bones["tail1"].ik_max_x = True, -0.3, 1.2
    bones["tail2"].ik_stretch, bones["tail3"].ik_stiffness_x = 0.1, 0.5
    key(bones["tail3"].constraints[0], "pole_angle", (-1.5, -0.5, 0.5))
    key(limb.pose.bones["lower"].constraints[0], "influence", (0.0, 1.0, 0.4))


def spline():
    """A spine of five bones a curve leads."""
    rig = armature("spine_rig", [(f"spine{i}", (0, i * 0.5, 0), (0, i * 0.5 + 0.5, 0), f"spine{i - 1}" if i else None) for i in range(5)], at=(0, 0, 1))
    line = bpy.data.curves.new("lead", "CURVE")
    line.dimensions = "3D"
    run = line.splines.new("NURBS")
    run.points.add(3)
    run.use_endpoint_u = True
    for point, co in zip(run.points, ((0, 0, 1), (0, 0.8, 1), (0, 1.7, 1), (0, 2.5, 1))):
        point.co = (*co, 1.0)
    lead = link("lead", line)
    made = rig.pose.bones["spine4"].constraints.new("SPLINE_IK")
    made.target, made.chain_count = lead, 5
    key(lead, "location", ((0, 0, 0), (0.3, 0, 0.4), (0, 0.2, -0.2)))
    key(lead, "rotation_euler", ((0, 0, 0), (0, 0, 0.5), (0.3, 0, 0)))


def held():
    """Objects and a bone other nodes hold: a place, a turn, a look, a parent."""
    leader = link("leader", location=(1, 0, 1))
    key(leader, "location", ((1, 0, 1), (2, 1, 1.5), (1, 2, 0.5)))
    key(leader, "rotation_euler", ((0, 0, 0), (0.4, 0, 0.8), (0, 0.6, 0)))
    for name, kind, at in (("follower", "COPY_LOCATION", (0, 0, 0)), ("turner", "COPY_ROTATION", (0, -2, 0)), ("watcher", "DAMPED_TRACK", (-2, 0, 0))):
        cube(name, location=at).constraints.new(kind).target = leader
    kid = cube("kid", location=(0, 2, 0))
    child = kid.constraints.new("CHILD_OF")
    child.target = leader
    bpy.context.view_layer.update()
    child.inverse_matrix = leader.matrix_world.inverted()
    rig = armature("neck_rig", [("neck", (0, 0, 0), (0, 0, 0.5), None), ("head", (0, 0, 0.5), (0, 0, 0.9), "neck")], at=(3, 0, 0))
    look_at = link("look_ctl", location=(3, -1, 1))
    rig.pose.bones["head"].constraints.new("COPY_ROTATION").target = look_at
    key(look_at, "rotation_euler", ((0, 0, 0), (0.3, 0.2, 0.5), (-0.2, 0, 0.1)))


def driven():
    """Channels other channels drive: a product, a sum, a property a person made."""
    dial = link("dial")
    dial["power"] = 1.0
    key(dial, "location", ((0, 0, 0), (1, 0, 0), (0.25, 0, 0)))
    for frame, value in zip(FRAMES, (1.0, 2.0, 0.5)):
        dial["power"] = value
        dial.keyframe_insert('["power"]', frame=frame)
    for name, path, index, text, var, read, at in (
        ("gear", "rotation_euler", 1, "spin * -2.5", "spin", "location[0]", (0, 1, 0)),
        ("lift", "location", 2, "0.5 * spin + 1", "spin", "location[0]", (0, 2, 0)),
        ("lamp", "scale", 0, "power", "power", '["power"]', (0, 3, 0)),
    ):
        curve = cube(name, location=at).driver_add(path, index)
        curve.driver.type, curve.driver.expression = "SCRIPTED", text
        made = curve.driver.variables.new()
        made.name, made.type = var, "SINGLE_PROP"
        made.targets[0].id, made.targets[0].data_path = dial, read


FIXTURES = {"ik_pole": ik_pole, "ik_tip": ik_tip, "ik_long": ik_long, "spline": spline, "held": held, "driven": driven}


# ----------------------------------------------------------------- looking
def rounded(values):
    return [round(float(v), 6) + 0.0 for v in values]


#: Maya's world, Y up, from Blender's.
UPRIGHT = Matrix(((1, 0, 0, 0), (0, 0, 1, 0), (0, -1, 0, 0), (0, 0, 0, 1)))


def axes(world):
    """The three axes of a node's *world*, as Maya's world has them."""
    return [rounded(tuple((UPRIGHT @ world).col[i])[:3]) for i in range(3)]


def said(value):
    if hasattr(value, "name"):
        return value.name
    if isinstance(value, float):
        return round(value, 6) + 0.0
    if isinstance(value, (bool, int, str)) or value is None:
        return value
    try:
        return [said(v) for v in value]  # a vector, a row of flags
    except TypeError:
        return str(value)


def settings(con):
    """Every setting *con* holds that a person can set: whatever its kind has, by Blender's
    own description of it, so a setting a later Blender adds is measured too."""
    words = [prop.identifier for prop in con.bl_rna.properties if not prop.is_readonly and prop.identifier not in UNSAID]
    return {word: said(getattr(con, word)) for word in sorted(words)}


def constraints(owner):
    return [{"type": c.type, "name": c.name, **settings(c)} for c in owner.constraints]


#: A transform channel a driver's variable reads, as the property that channel is.
CHANNELS = {"LOC": "location", "ROT": "rotation_euler", "SCALE": "scale"}


def reads(variable):
    """What a driver's variable reads, ``[whose, what]`` to each target, however it is
    spelled: a node's own transform channel is one read as a single property and as a
    transform channel in the node's own space (Maya has the one plug for both)."""
    out = []
    for target in variable.targets:
        whose, what = (target.id.name if target.id else None), target.data_path
        if variable.type == "TRANSFORMS":
            kind, _, axis = target.transform_type.partition("_")
            what = f"{CHANNELS[kind]}[{'XYZ'.index(axis)}]" if axis in tuple("XYZ") else target.transform_type
            if target.bone_target:
                what = f'pose.bones["{target.bone_target}"].{what}'
            if target.transform_space == "WORLD_SPACE":
                what += " (world)"
        elif variable.type != "SINGLE_PROP":
            what = f"{variable.type} {target.bone_target} {what}".strip()
        out.append([whose, what])
    return out


def drivers(obj):
    """``{driven channel: what it reads, and (filled by ``look``) what it plays}``. A
    variable's name and kind and the expression's spelling have no place in Maya, whose
    form is a network of nodes: a driver is held by its channel, its reads and its values."""
    rows = {}
    for curve in obj.animation_data.drivers if obj.animation_data else ():
        read = sorted(pair for v in curve.driver.variables for pair in reads(v))
        rows[f"{curve.data_path}[{curve.array_index}]"] = {"reads": json.loads(json.dumps(read)), "plays": {}}
    return rows


def played(obj, channel):
    """The value *obj*'s driven *channel* (``path[index]``) holds now, evaluated."""
    path, _, index = channel.rpartition("[")
    value = obj.evaluated_get(bpy.context.evaluated_depsgraph_get()).path_resolve(path)
    try:
        return round(float(value[int(index[:-1])]), 6) + 0.0
    except TypeError:  # one number, no array
        return round(float(value), 6) + 0.0


def look():
    """``{object, or armature:bone: what a person sees of it and what its rig is}``."""
    from blendertk.anim_utils._anim_utils import AnimUtils
    from blendertk.node_utils._node_utils import NodeUtils

    scene = bpy.context.scene
    objects = list(bpy.data.objects)
    rows = {}
    for obj in objects:
        rows[obj.name] = {
            "kind": obj.type,
            "parent": [obj.parent.name, obj.parent_type, obj.parent_bone] if obj.parent else None,
            "at": {},
            "axes": {},
            "constraints": constraints(obj),
            "drivers": drivers(obj),
            "keys": {f"{c.data_path}[{c.array_index}]": len(c.keyframe_points) for c in AnimUtils.get_fcurves([obj])},
            "notes": sorted(obj.keys()),
        }
        for bone in obj.pose.bones if obj.type == "ARMATURE" else ():
            rows[f"{obj.name}:{bone.name}"] = {
                "kind": "BONE",
                "parent": bone.parent.name if bone.parent else None,
                "leaf": not bone.children,
                "at": {},
                "axes": {},
                "side": {},
                "constraints": constraints(bone),
                "mode": bone.rotation_mode,
                "notes": sorted(set(bone.keys()) | set(bone.bone.keys())),
            }
    for frame in FRAMES:
        scene.frame_set(frame)
        bpy.context.view_layer.update()
        for obj in objects:
            rows[obj.name]["at"][str(frame)] = rounded(v for line in obj.matrix_world for v in line)
            rows[obj.name]["axes"][str(frame)] = axes(obj.matrix_world)
            for channel, row in rows[obj.name]["drivers"].items():
                row["plays"][str(frame)] = played(obj, channel)
            for bone in obj.pose.bones if obj.type == "ARMATURE" else ():
                row, world = rows[f"{obj.name}:{bone.name}"], obj.matrix_world
                row["at"][str(frame)] = rounded([*(world @ bone.head), *(world @ bone.tail)])
                row["side"][str(frame)] = rounded((world.to_3x3() @ bone.matrix.to_3x3().col[0]).normalized())
                row["axes"][str(frame)] = axes(world @ bone.matrix @ NodeUtils.joint_frame(bone.bone).inverted())  # its joint's
    return rows


def main():
    results = {}
    for name in JOB["fixtures"]:
        try:
            if JOB["step"] == "make":
                empty_scene()
                FIXTURES[name]()
                bpy.ops.wm.save_as_mainfile(filepath=os.path.join(OUT, f"{name}.blend"))
            else:
                from blendertk import MayaSceneImport

                # The first lap lands the scene Maya saved of Blender's; the second, of the one that returned.
                source, made = ("there2.ma", "back2.blend") if JOB.get("lap") == 2 else ("there.ma", "back.blend")
                bpy.ops.wm.read_factory_settings(use_empty=True)
                MayaSceneImport(log_level="WARNING").import_scene(os.path.join(OUT, f"{name}.{source}"), rig_mode="rig", use_cache=False)
                bpy.ops.wm.save_as_mainfile(filepath=os.path.join(OUT, f"{name}.{made}"))
            results[name] = look()
        except Exception:  # noqa: BLE001 - the row says it
            results[name] = {"error": traceback.format_exc()[-3000:]}
    with open(JOB["results"], "w", encoding="utf-8") as fh:
        json.dump(results, fh, indent=1, sort_keys=True)
    print("===STEP OK===", flush=True)


main()
