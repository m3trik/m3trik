"""Run inside a background Blender: build each corpus case in Blender's own
nodes and run every reader of Blender's node graphs over it.

Started by ``test_readers.py`` (``blender --background --factory-startup
--python blender_driver.py -- <job.json>``). The job names the workspace's
package roots, the pull scripts and the texts they share, the folder to write
images in and the file to write the results to::

    {"cases": {case: {reader: {"slots": {channel: file}, "files": [file]}}},
     "node_tables": {script: [node type the script's table and the toolkit's state differently]}}

A row that is a reading holds ``maps`` (each map with its path) in place of
``slots``; a bridge's ``slots`` are what its manifest entry states today.
"""

import ast
import json
import os
import sys
import traceback

job = json.load(open(sys.argv[sys.argv.index("--") + 1], encoding="utf-8"))
for root in reversed(job["roots"]):
    if root not in sys.path:
        sys.path.insert(0, root)

import bpy  # noqa: E402

import pythontk as ptk  # noqa: E402

#: A logical channel's input on the Principled BSDF.
PRINCIPLED = {
    "baseColor": "Base Color",
    "roughness": "Roughness",
    "metallic": "Metallic",
    "normal": "Normal",
    "opacity": "Alpha",
    "emission": "Emission Color",
    "coat": "Coat Weight",
}
NODE_TYPES = {
    "separate": "ShaderNodeSeparateColor",
    "invert": "ShaderNodeInvert",
    "normal_map": "ShaderNodeNormalMap",
    "bump": "ShaderNodeBump",
    "mix": "ShaderNodeMix",
    "pass": "NodeReroute",
}
OUTPUTS = {"rgb": "Color", "a": "Alpha", "r": "Red", "g": "Green", "b": "Blue"}
INPUTS = {"separate": "Color", "invert": "Color", "normal_map": "Color", "bump": "Height", "pass": "Input"}


def load_image(node, files):
    """The image a case's node names: loaded, tiled or stored in the file."""
    name = node["file"]
    tiles = node.get("tiles") or ()
    if tiles:
        first = files[name.replace(ptk.MaterialCorpus.TILE_TOKEN, str(tiles[0]))]
        image = bpy.data.images.load(first)
        image.source = "TILED"
        for number in tiles[1:]:
            image.tiles.new(tile_number=number)
        image.filepath = first.replace(str(tiles[0]), ptk.MaterialCorpus.TILE_TOKEN)
        return image
    image = bpy.data.images.load(files[name])
    if node.get("packed"):
        image.pack()
        os.remove(files[name])  # stored in the scene alone: no file of its own on disk
    return image


def build(case, files):
    """*case* as a Blender material; returns it."""
    material = bpy.data.materials.new(case["name"])
    material.use_nodes = True
    tree = material.node_tree
    surface = next(n for n in tree.nodes if n.bl_idname == "ShaderNodeBsdfPrincipled")
    made = {}
    for node in case["nodes"]:
        kind = node["kind"]
        if kind == "shader":
            made[node["id"]] = (kind, surface)
        elif kind == "image":
            made_node = tree.nodes.new("ShaderNodeTexImage")
            made_node.image = load_image(node, files)
            made[node["id"]] = (kind, made_node)
        elif kind == "group":
            group = bpy.data.node_groups.new(case["name"] + "_group", "ShaderNodeTree")
            inner = group.nodes.new("ShaderNodeTexImage")
            inner.image = load_image(node, files)
            out = group.nodes.new("NodeGroupOutput")
            group.interface.new_socket(name="Color", in_out="OUTPUT", socket_type="NodeSocketColor")
            group.links.new(inner.outputs["Color"], out.inputs[0])
            made_node = tree.nodes.new("ShaderNodeGroup")
            made_node.node_tree = group
            made[node["id"]] = (kind, made_node)
        else:
            made_node = tree.nodes.new(NODE_TYPES[kind])
            if kind == "mix":
                made_node.data_type = "RGBA"
            made[node["id"]] = (kind, made_node)
    for src, output, dst, slot in case["links"]:
        src_kind, src_node = made[src]
        dst_kind, dst_node = made[dst]
        if src_kind in ("image", "separate"):
            out_socket = src_node.outputs[OUTPUTS[output]]
        elif src_kind in ("normal_map", "bump"):
            out_socket = src_node.outputs["Normal"]
        else:  # invert, mix, pass, group: the one enabled output
            out_socket = next(o for o in src_node.outputs if o.enabled)
        if dst_kind == "shader":
            in_socket = dst_node.inputs[PRINCIPLED[slot]]
        elif dst_kind == "mix":
            in_socket = next(i for i in dst_node.inputs if i.enabled and i.name == slot.upper())
        elif dst_kind == "bump" and slot == "normal":  # the normal it perturbs
            in_socket = dst_node.inputs["Normal"]
        else:
            in_socket = dst_node.inputs[INPUTS[dst_kind]]
        tree.links.new(out_socket, in_socket)
    return material


def script_readers(path):
    """The functions and literal constants of a conversion script, compiled on
    their own: its readers, without running the script. Each text the scripts
    share is placed where the script names it, as its renderer does."""
    text = open(path, encoding="utf-8").read()
    for placeholder, shared in job["shared"].items():
        text = text.replace(f"__{placeholder}__", open(shared, encoding="utf-8").read())
    tree = ast.parse(text)
    namespace = {"__name__": "corpus_script", "EXTRA_SYS_PATH": [], "TEX_DIR": job["images"]}
    defs = [n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.Import, ast.ImportFrom))]
    exec(compile(ast.Module(defs, []), path, "exec"), namespace)
    for node in tree.body:  # each constant on its own: one built from a template placeholder is skipped
        if isinstance(node, ast.Assign):
            try:
                exec(compile(ast.Module([node], []), path, "exec"), namespace)
            except Exception:  # noqa: BLE001
                continue
    return namespace


def run(reader, reading=False):
    """What a reader stated, or what it raised: ``{"slots", "files"}`` of its
    ``({channel: file}, files)``; with *reading*, ``{"maps", "files"}`` of its
    ``(reading, files)``."""
    try:
        stated, files = reader()
        if reading:
            maps = [dict(m) for m in (stated or {}).get("maps") or ()]
            found, named = {"maps": maps}, {m["channel"]: str(m["file"]) for m in maps}
        else:
            named = {str(k): str(v) for k, v in (stated or {}).items()}
            found = {"slots": named}
        token = ptk.MaterialCorpus.TILE_TOKEN
        found["files"] = [str(f) for f in files or ()]
        # A named file that is not there is no map (a tiled one: its first tile).
        found["absent"] = sorted(c for c, f in named.items() if not os.path.isfile(f.replace(token, "1001")))
        return found
    except Exception as error:  # noqa: BLE001 -- a reader that raises is a result
        return {"error": f"{type(error).__name__}: {error}", "trace": traceback.format_exc()[-800:]}


from blendertk.env_utils.material_records import MaterialRecords  # noqa: E402
from blendertk.env_utils.maya_bridge._maya_bridge import MayaBridge  # noqa: E402
from blendertk.mat_utils.mat_manifest import MatManifest  # noqa: E402


#: A statement's texture keys, by the logical channel each states.
STATEMENT_SLOTS = {
    "baseColorTexture": "baseColor",
    "metallicTexture": "metallic",
    "roughnessTexture": "roughness",
    "normalTexture": "normal",
    "occlusionTexture": "ambientOcclusion",
    "emissiveTexture": "emission",
}


def statement_maps(statements, name):
    """What the delivery's statement of material *name* holds, as a reading's
    ``maps``: each texture by its channel, its file's path and how the
    statement says it is read (``reads``)."""
    for statement in statements or ():
        if statement.get("name") == name:
            sources, reads = statement.get("sources") or {}, statement.get("reads") or {}
            return {
                "maps": [
                    dict(reads.get(channel) or {}, channel=channel, file=sources.get(statement[key], statement[key]))
                    for key, channel in STATEMENT_SLOTS.items()
                    if statement.get(key)
                ]
            }
    return {"maps": []}

scripts = {route: script_readers(path) for route, path in job["scripts"].items()}
# A script carries its own copy of the toolkit's node table (the toolkit may be
# absent where the script runs): the node types the two state differently.
node_tables = {
    route: sorted(
        kind
        for kind in set(namespace.get("_NODE_TABLE") or {}) | set(MatManifest.NODE_TABLE)
        if (namespace.get("_NODE_TABLE") or {}).get(kind) != MatManifest.NODE_TABLE.get(kind)
    )
    for route, namespace in scripts.items()
}
results = {}
for name in ptk.MaterialCorpus.names(features=("group", "packed", "tiles", "split")):
    case = ptk.MaterialCorpus.case(name)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    files = ptk.MaterialCorpus.write_images(case, os.path.join(job["images"], name))
    try:
        material = build(case, files)
    except Exception as error:  # noqa: BLE001 -- a case this app cannot build is said
        results[name] = {"build": f"{type(error).__name__}: {error}", "trace": traceback.format_exc()[-800:]}
        continue
    mesh = bpy.data.meshes.new(name + "_mesh")
    mesh.from_pydata([(0, 0, 0), (1, 0, 0), (0, 1, 0)], [], [(0, 1, 2)])
    worn = bpy.data.objects.new(name + "_object", mesh)
    bpy.context.scene.collection.objects.link(worn)
    mesh.materials.append(material)
    found = {
        "delivery statement": run(
            lambda: (statement_maps(MaterialRecords.entries([worn]), material.name), ()), reading=True
        ),
        "blendertk MatManifest (delivery, push)": run(lambda: (MatManifest.reading(material), ()), reading=True),
        "blendertk MayaBridge (push)": run(
            lambda: (MayaBridge._material_slots(material), MayaBridge._material_files(material)[0])
        ),
    }
    for route, namespace in scripts.items():
        found[f"mayatk pull script ({route})"] = run(
            lambda ns=namespace: (ns["_material_slots"](bpy, material), ns["_material_files"](bpy, material)[0])
        )
        found[f"mayatk pull script ({route}), its reading"] = run(
            lambda ns=namespace: (ns["_material_reading"](bpy, material), ()), reading=True
        )
    results[name] = found

with open(job["out"], "w", encoding="utf-8") as fh:
    json.dump({"cases": results, "node_tables": node_tables}, fh, indent=1)
