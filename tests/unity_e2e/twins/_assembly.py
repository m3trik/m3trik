"""A sample exported from a Maya assembly: stray carriers around the scene's own.

A helper the assembly twins import (its name starts with ``_``), never a twin.
An assembly's scene holds more than its own carrier: a referenced module's
``MOD:data_export``, an imported module's ``data_export1``, a grouped module's
own-named ``Module|data_export``. A write states every record on the scene's own
and leaves the others out of the file (``ptk.FbxMedia.state_records``); a file
written before it did (mayatk 0.41 and older) holds them all, and an importer
reads past them.

:func:`export` builds a sample's scene as its recipe does, gives each stray a
stale copy of the record the sample's feature reads, and exports through the
Scene Exporter: the file must hold the scene's carrier alone, and the scene its
strays as they were. Then it puts the strays into the file as an older one holds
them, all ahead of the scene's own, the grouped module's own-named one first of
the two of that name: each has a stand-in in the scene, named :data:`STAND_IN`,
which the write takes for any node, and whose name in the file's bytes becomes the
carrier's. The scene's own is the root-level ``data_export``
(``ptk.SceneStoreBase.is_scene_carrier``), and every reader takes it and no
other's record, so the sample's tests pass on the delivery only by that rule: a
reader taking the first carrier, the last, or the first one named ``data_export``
reads a stale copy.
"""

#: The carriers the file must hold, in file order, each with the Models above it.
ORDER = ["MOD:data_export", "Module|data_export", "data_export1", "data_export"]

#: What stands in the scene for a stray of the file: as long as the carrier's name.
STAND_IN = "data_strays"


def export(recipe, out_dir: str, key: str, stale) -> list:
    """*recipe*'s scene, its strays carrying ``stale(record)`` for the
    record *key* the recipe's export wrote, exported into *out_dir*.

    Returns:
        The recipe's files (its one FBX).

    Raises:
        RuntimeError: An export failed, its file holds a module's carrier, or
            the older file does not hold the carriers in :data:`ORDER`.
    """
    import json
    import os

    import maya.cmds as cmds
    import mayatk as mtk
    import pythontk as ptk

    # The sample's scene, exported once as its recipe does: the record it reads is the real one.
    sample = os.path.join(out_dir, "_sample")
    os.makedirs(sample)
    files = recipe.build(sample)
    record = ptk.FbxMedia.record(os.path.join(sample, files[0]), key)
    if not record:
        raise RuntimeError(f"the {recipe.NAME} recipe's export carries no {key} record")
    text = json.dumps(stale(record))
    roots = [n for n in cmds.ls(assemblies=True, long=True) if not cmds.listRelatives(n, shapes=True, type="camera")]
    roots = [n for n in roots if not n.lstrip("|").startswith("data_")]

    def stray(name, parent=None):
        node = cmds.createNode("transform", name=name, parent=parent, skipSelect=True)
        cmds.addAttr(node, longName=key, dataType="string")
        cmds.setAttr(f"{node}.{key}", text, type="string")
        return cmds.ls(node, long=True)[0]

    # A scene whose records all live on the export has no carrier until the write
    # makes one at the root, after every stray; one it holds already goes after them.
    own = mtk.DataNodes.get_export_node(create=False)
    own = cmds.ls(own, long=True)[0] if own else None  # before a stray shares its name
    cmds.namespace(add="MOD")
    group = cmds.createNode("transform", name="Module", skipSelect=True)
    carrier = mtk.DataNodes.EXPORT
    strays = [stray(f"MOD:{carrier}"), stray(f"{carrier}1"), stray(carrier, parent=group)]
    module, imported = stray(f"MOD:{STAND_IN}"), stray(f"{STAND_IN}1")
    stray(STAND_IN, parent=group)
    cmds.reorder(group, front=True)
    cmds.reorder(module, front=True)
    cmds.reorder(imported, back=True)
    if own:
        cmds.reorder(own, back=True)

    exporter = mtk.SceneExporter(log_level="WARNING")
    exporter.confirm = lambda question: False
    if not exporter.perform_export(
        export_dir=out_dir,
        objects=[*roots, *strays[:2], module, imported, group],
        output_name=os.path.splitext(files[0])[0],
        tasks={"export_data_node": True},
    ):
        raise RuntimeError(f"the Scene Exporter wrote no {files[0]}; its log above says why")
    path = os.path.join(out_dir, files[0])

    def owners():
        """What holds the record in the file, a stand-in aside."""
        fbx = ptk.FbxFile.load(path)
        named = [owner for owner, _ in fbx.user_properties(key, named=True, paths=True)]
        return [owner for owner in named if STAND_IN not in owner]

    if owners() != [carrier]:
        raise RuntimeError(f"the export states its {key} record on {owners()}, not on the scene's carrier alone")
    for node in strays:
        if not cmds.objExists(node) or cmds.getAttr(f"{node}.{key}") != text:
            raise RuntimeError(f"the export wrote over or deleted a module's {node}")
    with open(path, "rb") as fh:
        older = fh.read().replace(STAND_IN.encode(), carrier.encode())
    with open(path, "wb") as fh:
        fh.write(older)
    if owners() != ORDER:
        raise RuntimeError(f"the older file's {key} carriers are {owners()}, not {ORDER} in that order")
    return files
