#!/usr/bin/python
# coding=utf-8
"""The odd cases' Blender side, run in a Blender ``test_odd_cases.py`` starts.

    blender --background --factory-startup --python odd_blender.py -- <job.json>

The mirror of ``odd_maya.py``: the job's ``step`` is ``make`` (the Blender
scene of odd cases), ``write`` (carried out by the real ``MayaBridge``: saved
as a ``.ma``, and as a transfer file) or ``land`` (each file brought in, and
what arrived read). It writes the job's ``results`` and prints
``===STEP OK===`` last.
"""
import json
import os
import sys
import traceback
from collections import Counter

import bpy

JOB = json.load(open(sys.argv[sys.argv.index("--") + 1], encoding="utf-8"))
for _root in reversed(JOB["roots"]):
    if _root not in sys.path:
        sys.path.insert(0, _root)
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import section_watch  # noqa: E402

section_watch.watch()

OUT = JOB["out"]
FRAMES = (1, 10, 20)


def key(owner, path, values):
    for frame, value in zip(FRAMES, values):
        setattr(owner, path, value)
        owner.keyframe_insert(path, frame=frame)


def link(name, data, parent=None, collection=None, **attrs):
    obj = bpy.data.objects.new(name, data)
    (collection or bpy.context.scene.collection).objects.link(obj)
    obj.parent = parent
    for attr, value in attrs.items():
        setattr(obj, attr, value)
    return obj


def cube(name, x, parent=None, collection=None):
    bpy.ops.mesh.primitive_cube_add(size=1)
    made = bpy.context.object
    data = made.data
    bpy.data.objects.remove(made)
    data.name = name
    return link(name, data, parent, collection, location=(x, 0, 0))


def scene():
    """One object per case a scene meets and the rigs' fixtures hold none of."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    context = bpy.context
    context.scene.frame_start, context.scene.frame_end = FRAMES[0], FRAMES[-1]
    # Names Maya cannot hold, two of them one once they are folded.
    for x, name in enumerate(("1st cube", "Cube.001", "na\u00efve", "a-b", "a b"), start=1):
        cube(name, x)
    # Hidden each way a screen hides.
    cube("by_monitor", 6).hide_viewport = True
    cube("by_eye", 7).hide_set(True)
    cube("by_render", 8).hide_render = True
    for index, name in enumerate(("off", "left_out")):
        collection = bpy.data.collections.new(name)
        context.scene.collection.children.link(collection)
        cube(f"in_{name}", 9 + index, collection=collection)
    bpy.data.collections["off"].hide_viewport = True
    context.view_layer.layer_collection.children["left_out"].exclude = True
    blink = cube("blink", 11)
    key(blink, "hide_viewport", (False, True, False))
    key(blink, "hide_render", (False, True, False))
    # Empties: holding one, holding none, drawn another way.
    cube("held", 12, link("holds_one", None))
    link("holds_none", None)
    link("arrows", None, empty_display_type="ARROWS")
    cube("ringed", 12.5, link("ring", None, empty_display_type="CIRCLE", empty_display_size=0.3))
    # One mesh, three places; one mesh, a modifier on one of its two.
    shared = cube("shared_a", 13)
    link("shared_b", shared.data, location=(14, 0, 0))
    link("shared_c", shared.data, location=(15, 0, 0))
    rounded_one = cube("rounded", 16)
    rounded_one.modifiers.new("bevel", "BEVEL")
    link("square", rounded_one.data, location=(17, 0, 0))
    # Hair, holding a mesh; a curve.
    hair = bpy.data.hair_curves.new("hair")
    hair.add_curves([3, 4])
    for index, point in enumerate(hair.points):
        point.position = (index % 3 * 0.2, index * 0.1, index * 0.3)
    hair.attributes.new("radius", "FLOAT", "POINT").data.foreach_set("value", [0.02] * 3 + [0.04, 0.03, 0.02, 0.01])
    strand = link("strand", hair)
    key(strand, "location", ((0, 0, 0), (0, 5, 0), (0, 0, 0)))
    cube("under_strand", 18, strand)
    path = bpy.data.curves.new("path", "CURVE")
    path.dimensions = "3D"
    spline = path.splines.new("POLY")
    spline.points.add(2)
    for index, point in enumerate(spline.points):
        point.co = (index, index * 2, 0, 1)
    link("path", path).color = (0.8, 0.1, 0.05, 1.0)
    # A modifier in time, which no carrier states.
    bpy.ops.mesh.primitive_cylinder_add(location=(19, 0, 0))
    context.object.name = "bent"
    twist = context.object.modifiers.new("twist", "SIMPLE_DEFORM")
    twist.deform_method = "TWIST"
    for frame, angle in zip(FRAMES, (0, 1.5, 0)):
        twist.angle = angle
        twist.keyframe_insert("angle", frame=frame)
    # A squash over a turn, a channel keyed still, a person's own properties.
    turned = cube("turned", 20, link("squash", None, scale=(1, 3, 1)))
    key(turned, "rotation_euler", ((0, 0, 0.5), (1, 0, 0.5), (0, 0, 0.5)))
    key(cube("still", 21), "location", ((21, 3, 0), (23, 3, 0), (21, 3, 0)))
    noted = cube("noted", 22)
    noted["glow"], noted["note"] = 0.5, "hi"
    # What only Blender sets: how an object, a camera and a curve are drawn; creases.
    noted.show_in_front, noted.display_type, noted.color, noted.pass_index = True, "WIRE", (0.1, 0.2, 0.3, 0.5), 7
    noted.data.attributes.new("crease_edge", "FLOAT", "EDGE").data[3].value = 0.5
    noted.data.attributes.new("crease_vert", "FLOAT", "POINT").data[5].value = 0.25
    path.resolution_u = 5
    link("view1", bpy.data.cameras.new("view1"))
    bpy.data.cameras["view1"].display_size, bpy.data.cameras["view1"].dof.aperture_blades = 0.4, 6
    link("area1", bpy.data.lights.new("area1", "AREA"))
    # A texture that is there.
    material = bpy.data.materials.new("FOUND")
    material.use_nodes = True
    nodes = material.node_tree.nodes
    image = nodes.new("ShaderNodeTexImage")
    image.image = bpy.data.images.load(os.path.join(OUT, "tex.png"))
    surface = next(n for n in nodes if n.type == "BSDF_PRINCIPLED")
    material.node_tree.links.new(image.outputs["Color"], surface.inputs["Base Color"])
    cube("found", 23).data.materials.append(material)
    # Two materials, a face at a time, on a mesh that is reshaped as it plays.
    striped = cube("striped", 24)
    for name, color, drawn_in in (("UPPER", (0.7, 0.2, 0.1, 1.0), None), ("LOWER", (0.1, 0.2, 0.7, 1.0), (0.1, 0.2, 0.7, 1.0))):
        striped.data.materials.append(bpy.data.materials.new(name))
        striped.data.materials[-1].use_nodes = True
        next(n for n in striped.data.materials[-1].node_tree.nodes if n.type == "BSDF_PRINCIPLED").inputs["Base Color"].default_value = color
        striped.data.materials[-1].diffuse_color = drawn_in or striped.data.materials[-1].diffuse_color  # one left at Blender's gray
    for index, face in enumerate(striped.data.polygons):
        face.material_index = index % 3 == 0
    striped.shape_key_add(name="rest")
    tall = striped.shape_key_add(name="tall")
    for point in tall.data:
        point.co.z *= 2
    for frame, value in zip(FRAMES, (0, 1, 0)):
        tall.value = value
        tall.keyframe_insert("value", frame=frame)


    # A lattice that bends what is turned in it; a world that brightens.
    cage = link("cage", bpy.data.lattices.new("cage"), location=(25, 0, 0), scale=(1.5, 1.5, 1.5))
    cage.data.points_w = 3
    for index, point in enumerate(cage.data.points):
        point.co_deform.x += 0.4 * (index // 4 == 1)
    bpy.ops.mesh.primitive_cylinder_add(location=(25, 0, 0), depth=1, radius=0.4)
    caged = context.object
    caged.name = "caged"
    caged.modifiers.new("Lattice", "LATTICE").object = cage
    key(caged, "rotation_euler", ((0, 0, 0), (1, 0, 0), (0, 0, 0)))
    context.scene.world = bpy.data.worlds.new("Dusk")
    context.scene.world.use_nodes = True
    sky = next(n for n in context.scene.world.node_tree.nodes if n.type == "BACKGROUND")
    sky.inputs["Color"].default_value = (0.2, 0.3, 0.5, 1.0)
    key(sky.inputs["Strength"], "default_value", (0.5, 2.0, 0.5))


def write():
    """The Blender scene of odd cases, carried out both ways."""
    from blendertk import MayaBridge

    bpy.ops.wm.open_mainfile(filepath=os.path.join(OUT, "b.blend"))
    bridge = MayaBridge()
    sent = bridge.save_as(os.path.join(OUT, "b.sent.ma"))
    written = bridge.write_transfer(os.path.join(OUT, "file", "b.ma"))
    return {"sent": bool(sent), "written": bool(written)}


def land(how, path):
    """The scene *path* becomes: ``open``, ``pull`` (the real
    ``MayaSceneImport``) or ``read`` (a transfer file, with no Maya to be
    found)."""
    from blendertk import MayaSceneImport

    if how == "open":
        bpy.ops.wm.open_mainfile(filepath=path)
        return
    bpy.ops.wm.read_factory_settings(use_empty=True)
    importer = MayaSceneImport(log_level="WARNING")
    if how == "pull":
        importer.import_scene(path, use_cache=False)
        return
    found = type(importer).mayapy_path
    type(importer).mayapy_path = property(lambda self: None)
    try:
        importer.import_payload(path, scene_settings=True)
    finally:
        type(importer).mayapy_path = found


def rounded(values):
    return [round(float(v), 6) + 0.0 for v in values]


def plain(path):
    """*path* as it reads wherever the run's folder is."""
    return bpy.path.abspath(path).replace("\\", "/").replace(OUT.replace("\\", "/"), "<out>")


def worn(obj):
    """``{each material of *obj*: how many faces of it wear it}``."""
    held = [slot.material.name if slot.material else None for slot in obj.material_slots]
    faces = Counter(held[face.material_index] for face in obj.data.polygons if held) if obj.type == "MESH" else {}
    return {name: count for name, count in faces.items() if name}


def drawn(data):
    """``[(the kind of each curve *data* draws, its points, how thick it is)]``."""
    if hasattr(data, "splines"):
        return [[line.type, len(line.bezier_points) or len(line.points)] for line in data.splines]
    kinds, thick = data.attributes.get("curve_type"), data.attributes.get("radius")
    return [
        [kinds.data[i].value if kinds else 0, strand.points_length, round(thick.data[strand.first_point_index].value, 6) if thick else None]
        for i, strand in enumerate(data.curves)
    ]


def looks(material):
    """What *material*'s surface is set to: each number of it, and the kind of what is wired in."""
    surface = next((n for n in material.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None) if material.node_tree else None
    out = {"a solid view": rounded(material.diffuse_color)}
    for socket in surface.inputs if surface else ():
        value = getattr(socket, "default_value", None)
        out[socket.identifier] = socket.links[0].from_node.type if socket.is_linked else rounded(value) if hasattr(value, "__len__") else round(float(value), 6) if isinstance(value, (int, float)) else None
    return out


def lit(scene):
    """The World *scene* is lit by: its name, and its color and level in each frame."""
    world, out = scene.world, []
    node = next((n for n in world.node_tree.nodes if n.type == "BACKGROUND"), None) if world and world.node_tree else None
    for frame in FRAMES if node else ():
        scene.frame_set(frame)
        out.append(rounded([*node.inputs["Color"].default_value[:3], node.inputs["Strength"].default_value]))
    return [world.name if world else None, out]


def told(held, but=()):
    """``{setting: its value}`` of each of *held*'s own that Blender itself declares another
    default of: whatever a trip loses of it shows here, listed by no one."""
    out = {}
    for prop in held.bl_rna.properties:
        name = prop.identifier
        if prop.is_readonly or name in STANDS or name in but or prop.type not in ("BOOLEAN", "INT", "FLOAT", "STRING", "ENUM"):
            continue
        value = getattr(held, name)
        listed = getattr(prop, "is_array", False)
        value = rounded(value) if listed else round(value, 6) if isinstance(value, float) else value
        made = rounded(prop.default_array) if listed else round(prop.default, 6) if isinstance(prop.default, float) else prop.default
        if value != made and isinstance(value, (bool, int, float, str, list)):
            out[name] = value
    return out


#: What :func:`told` leaves to the rows beside it: names, where a thing stands, what a session is at.
STANDS = frozenset(
    "name name_full location rotation_euler rotation_quaternion rotation_axis_angle scale dimensions matrix_world matrix_local matrix_basis "
    "matrix_parent_inverse parent_bone hide_viewport hide_render hide_select empty_display_type empty_display_size active_material_index "
    "active_shape_key_index tag use_fake_user filepath uv_layer_clone_index uv_layer_stencil_index texspace_location texspace_size".split()
)


def look():
    """``{object: what a person sees of it}`` of the open scene."""
    from blendertk.anim_utils._anim_utils import AnimUtils

    scene = bpy.context.scene
    objects = list(bpy.data.objects)
    rows = {o.name: {"at": {}, "box": {}, "shown": {}} for o in objects}
    for frame in FRAMES:
        scene.frame_set(frame)
        for obj in objects:
            rows[obj.name]["shown"][str(frame)] = [obj.visible_get(), not obj.hide_render]
    # Blender places no object it does not show, or that such a collection holds. What keys or drives a
    # switch is muted before it is lifted: 5.1 crashes, now and then, on one lifted against its own keys
    # where the mesh of the object is keyed too.
    muted = [
        curve
        for obj in objects
        for curve in [*AnimUtils.get_fcurves([obj]), *(obj.animation_data.drivers if obj.animation_data else ())]
        if curve.data_path == "hide_viewport" and not curve.mute
    ]
    for curve in muted:
        curve.mute = True
    hidden = [held for held in [*objects, *bpy.data.collections] if held.hide_viewport]
    left = [entry for entry in bpy.context.view_layer.layer_collection.children if entry.exclude]
    for held in hidden:
        held.hide_viewport = False
    for entry in left:
        entry.exclude = False
    for frame in FRAMES:
        scene.frame_set(frame)
        graph = bpy.context.evaluated_depsgraph_get()
        for obj in objects:
            row, seen = rows[obj.name], obj.evaluated_get(graph)
            row["at"][str(frame)] = rounded(v for line in obj.matrix_world for v in line)
            if obj.type == "MESH":
                mesh = seen.to_mesh()
                points = [obj.matrix_world @ v.co for v in mesh.vertices]
                row["box"][str(frame)] = rounded([min(c) for c in zip(*points)] + [max(c) for c in zip(*points)])
                seen.to_mesh_clear()
    for held in hidden:
        held.hide_viewport = True
    for entry in left:
        entry.exclude = True
    for curve in muted:
        curve.mute = False
    for obj in objects:
        row = rows[obj.name]
        row["kind"] = obj.type
        row["parent"] = obj.parent.name if obj.parent else None
        if obj.type == "EMPTY":
            row["draws"] = [obj.empty_display_type, round(obj.empty_display_size, 6)]
        row["shares"] = sorted(o.name for o in objects if obj.data and o.data == obj.data)
        row["notes"] = {k: (getattr(obj[k], "name", None) or str(obj[k]))[:60] for k in obj.keys()}  # an object held by its name
        row["keys"] = {
            f"{c.data_path}[{c.array_index}]": {f"{k.co[0]:.6g}": round(k.co[1], 6) + 0.0 for k in c.keyframe_points}
            for c in AnimUtils.get_fcurves([obj])
        }
        row["materials"] = worn(obj)
        row["set"] = {f"{at}{name}": value for at, held in (("", obj), ("data.", obj.data)) if held for name, value in told(held).items()}
        if obj.type == "MESH":
            row["creases"] = [[name, sorted(round(v.value, 6) for v in held.data if v.value)] for name in ("crease_edge", "crease_vert") for held in (obj.data.attributes.get(name),) if held]
        if obj.type in ("CURVE", "CURVES"):
            row["draws"] = drawn(obj.data)
    rows["(scene)"] = {
        "rate": scene.render.fps,
        "range": [scene.frame_start, scene.frame_end],
        "textures": sorted(plain(i.filepath) for i in bpy.data.images if i.filepath),
        "world": lit(scene),
        "looks": {name: looks(bpy.data.materials[name]) for name in sorted({name for row in rows.values() for name in row["materials"]})},
    }
    return rows


def main():
    if JOB["step"] == "make":
        scene()
        bpy.ops.wm.save_as_mainfile(filepath=os.path.join(OUT, "b.blend"))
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
                    bpy.ops.wm.save_as_mainfile(filepath=keep)
            except Exception:  # noqa: BLE001 - the row says it
                results[name] = {"error": traceback.format_exc()[-2000:]}
    with open(JOB["results"], "w", encoding="utf-8") as fh:
        json.dump(results, fh, indent=1, sort_keys=True)
    print("===STEP OK===", flush=True)


main()
