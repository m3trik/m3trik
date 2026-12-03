"""Run in a headless mayapy: build each corpus case in Maya's own nodes and run
every reader of Maya's shading networks over it.

Started by ``test_readers.py`` (``mayapy maya_driver.py <job.json>``). The
job names the workspace's package roots, the folder to write images in and
the file to write the results to: ``{"cases": {case: {reader: {"slots":
{channel: file}, "files": [file]}}}, "node_tables": {}}``.

A case is built on a ``standardSurface``. Maya has no channel-split node for
a file texture: a ``separate`` is the file node's own component output
(``outColorG``), which is how a packed map is wired there. A color output
driving a scalar input is taken from its red (``outColorR``).
"""

import ast
import json
import os
import sys
import traceback

job = json.load(open(sys.argv[1], encoding="utf-8"))
for root in reversed(job["roots"]):
    if root not in sys.path:
        sys.path.insert(0, root)

import maya.standalone  # noqa: E402

maya.standalone.initialize(name="python")

import maya.cmds as cmds  # noqa: E402

import pythontk as ptk  # noqa: E402

#: A logical channel's attribute on a standardSurface, and whether it is a scalar.
SURFACE = {
    "baseColor": ("baseColor", False),
    "roughness": ("specularRoughness", True),
    "metallic": ("metalness", True),
    "opacity": ("opacity", False),
    "emission": ("emissionColor", False),
    "coat": ("coat", True),
}
COMPONENT = {"r": "outColorR", "g": "outColorG", "b": "outColorB", "a": "outAlpha"}


def file_node(node, files):
    """A file texture for a case's image node."""
    made = cmds.shadingNode("file", asTexture=True, isColorManaged=True)
    name = node["file"]
    tiles = node.get("tiles") or ()
    if tiles:
        cmds.setAttr(made + ".uvTilingMode", 3)  # UDIM (Mari)
        name = name.replace(ptk.MaterialCorpus.TILE_TOKEN, str(tiles[0]))
    cmds.setAttr(made + ".fileTextureName", files[name], type="string")
    return made


def build(case, files):
    """*case* as a standardSurface network; returns the shader."""
    shader = cmds.shadingNode("standardSurface", asShader=True, name=case["name"] + "_MAT")
    made, split_source = {}, {}
    for node in case["nodes"]:
        kind = node["kind"]
        if kind == "shader":
            made[node["id"]] = (kind, shader)
        elif kind == "image":
            made[node["id"]] = (kind, file_node(node, files))
        elif kind == "separate":
            made[node["id"]] = (kind, None)
        elif kind == "invert":
            made[node["id"]] = (kind, cmds.shadingNode("reverse", asUtility=True))
        elif kind in ("normal_map", "bump"):
            bump = cmds.shadingNode("bump2d", asUtility=True)
            cmds.setAttr(bump + ".bumpInterp", 1 if kind == "normal_map" else 0)
            made[node["id"]] = (kind, bump)
        elif kind == "mix":
            made[node["id"]] = (kind, cmds.shadingNode("blendColors", asUtility=True))
        elif kind == "pass":
            made[node["id"]] = (kind, cmds.shadingNode("gammaCorrect", asUtility=True))
        else:
            raise ValueError(f"Maya has no node for a {kind}")
    for src, output, dst, slot in case["links"]:
        src_kind, src_node = made[src]
        dst_kind, dst_node = made[dst]
        if dst_kind == "separate":
            split_source[dst] = src_node
            continue
        if src_kind == "separate":
            src_node, src_kind = split_source[src], "image"
        scalar = dst_kind == "shader" and SURFACE.get(slot, ("", False))[1]
        if src_kind == "image":
            plug = COMPONENT.get(output) or ("outColorR" if scalar else "outColor")
        elif src_kind == "invert":
            plug = "outputX" if scalar else "output"
        elif src_kind in ("normal_map", "bump"):
            plug = "outNormal"
        elif src_kind == "pass":
            plug = "outValueX" if scalar else "outValue"
        else:  # mix
            plug = "outputR" if scalar else "output"
        source = f"{src_node}.{plug}"
        if dst_kind == "shader":
            if slot == "normal":
                cmds.connectAttr(source, shader + ".normalCamera", force=True)
            elif slot == "opacity" and plug in COMPONENT.values():
                for axis in "RGB":
                    cmds.connectAttr(source, f"{shader}.opacity{axis}", force=True)
            else:
                cmds.connectAttr(source, f"{shader}.{SURFACE[slot][0]}", force=True)
        elif dst_kind == "invert":
            cmds.connectAttr(source, dst_node + ".input", force=True)
        elif dst_kind in ("normal_map", "bump"):
            cmds.connectAttr(f"{src_node}.outAlpha", dst_node + ".bumpValue", force=True)
        elif dst_kind == "mix":
            cmds.connectAttr(source, f"{dst_node}.color{1 if slot == 'a' else 2}", force=True)
        elif dst_kind == "pass":
            cmds.connectAttr(source, dst_node + ".value", force=True)
    return shader


def script_readers(path):
    """The functions and literal constants of a conversion script, compiled on
    their own: its readers, without running the script."""
    tree = ast.parse(open(path, encoding="utf-8").read())
    namespace = {"__name__": "corpus_script"}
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


from mayatk.env_utils.material_records import MaterialRecords  # noqa: E402
from mayatk.mat_utils.mat_manifest import MatManifest  # noqa: E402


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
results = {}
for name in ptk.MaterialCorpus.names(features=("tiles",)):
    case = ptk.MaterialCorpus.case(name)
    cmds.file(new=True, force=True)
    files = ptk.MaterialCorpus.write_images(case, os.path.join(job["images"], name))
    try:
        shader = build(case, files)
    except Exception as error:  # noqa: BLE001 -- a case this app cannot build is said
        results[name] = {"build": f"{type(error).__name__}: {error}", "trace": traceback.format_exc()[-800:]}
        continue
    kind = cmds.nodeType(shader)
    worn = cmds.polyCube(name=name + "_object")[0]
    group = cmds.sets(renderable=True, noSurfaceShader=True, empty=True, name=shader + "SG")
    cmds.connectAttr(shader + ".outColor", group + ".surfaceShader")
    cmds.sets(worn, edit=True, forceElement=group)
    found = {
        "delivery statement": run(
            lambda: (statement_maps(MaterialRecords.entries([worn]), shader), ()), reading=True
        ),
        "mayatk MatManifest (delivery, push)": run(lambda: (MatManifest._process_material(shader), ())),
    }
    for route, namespace in scripts.items():
        found[f"blendertk pull script ({route})"] = run(
            lambda ns=namespace: (ns["_material_slots"](cmds, shader, kind), ns["_material_files"](cmds, shader, kind))
        )
    results[name] = found

with open(job["out"], "w", encoding="utf-8") as fh:
    json.dump({"cases": results, "node_tables": {}}, fh, indent=1)
sys.stdout.flush()
os._exit(0)  # the result is the file; Maya's own teardown can crash a headless exit
