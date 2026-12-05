"""A sample's scene in another space -- unit or up axis -- delivered as an FBX with its GLB beside it.

A helper the same-space twins and ``test_same_space.py`` import (its name
starts with ``_``), never a twin.

- :func:`maya` builds a sample from its recipe as the recipe builds it (in
  centimeters, Y up), sets the scene's working unit to another as a person
  sets theirs before saving, and lets the recipe's own export write the file
  from that scene: the same export set, records and tasks, so the delivery
  differs from the sample's in its unit alone (and, asked for its GLB, in the
  pair's FBX, which the exporter writes without lights). The rigs keep the unit they
  were made in (``ShadowRig.rig_unit``) and the probe the unit it was
  committed in, so every record the export writes is converted to the scene's.
- :func:`maya_z_up` builds a sample's scene in a Z-up scene from its recipe's
  terms, each Y-up point turned upright (``(x, y, z)`` is ``(x, -z, y)``), as
  a person working Z up would make it: the Lightmaps scene whole (its bake
  committed, its probe at the recipe's point), and of the ShadowPlane scene
  its box, the lamp at its first key and the box's rig.

The same-space test asks each for its GLB beside the FBX (``output_format:
fbx_glb``); a twin delivers the FBX the recipe's export writes.
"""

#: The FBX writer's unit names, by meters per unit (``cmds.currentUnit``).
MAYA_UNITS = {0.01: "cm", 1.0: "m"}


def maya(recipe, out_dir: str, unit: float = 1.0, glb: bool = False) -> list:
    """*recipe*'s scene exported from a scene whose working unit is *unit*
    (meters per unit); with *glb*, its GLB beside the FBX.

    Returns:
        The recipe's files (its one FBX); with *glb*, the GLB sits beside it.

    Raises:
        RuntimeError: The export failed (the recipe's own error), or wrote no GLB.
    """
    import maya.cmds as cmds
    import mayatk as mtk

    original = mtk.SceneExporter.perform_export

    def perform_export(self, *args, **kwargs):
        cmds.currentUnit(linear=MAYA_UNITS[unit])
        tasks = dict(kwargs.pop("tasks", None) or {}, **({"output_format": "fbx_glb"} if glb else {}))
        return original(self, *args, tasks=tasks, **kwargs)

    mtk.SceneExporter.perform_export = perform_export
    try:
        files = recipe.build(out_dir)
    finally:
        mtk.SceneExporter.perform_export = original
    if glb:
        _glb_beside(out_dir, files)
    return files


def maya_z_up(recipe, out_dir: str) -> list:
    """*recipe*'s scene (``lightmaps`` or ``shadow_plane``) built in a Z-up
    Maya scene, in centimeters, and exported into *out_dir*, its GLB beside
    the FBX.

    Returns:
        ``["<MODEL>.fbx"]``.

    Raises:
        RuntimeError: The export reported a failure, or wrote no GLB.
    """
    import os

    import maya.cmds as cmds
    import mayatk as mtk

    cmds.upAxis(axis="z", rotateView=True)
    project = os.path.join(out_dir, "_project")
    mtk.EnvUtils.create_workspace(project, rules={"sourceImages": "sourceimages", "scene": "scenes"})
    mtk.EnvUtils.set_current_workspace(project)
    shader = cmds.shadingNode("standardSurface", asShader=True, name="Prop_MAT")
    build = _lightmaps if recipe.NAME == "Lightmaps" else _shadow_plane
    objects = build(recipe, project, shader)
    exporter = mtk.SceneExporter(log_level="WARNING")
    exporter.confirm = lambda question: False
    if not exporter.perform_export(
        export_dir=out_dir,
        objects=objects,
        output_name=recipe.MODEL,
        tasks={"export_data_node": True, "output_format": "fbx_glb"},
    ):
        raise RuntimeError(f"the Scene Exporter wrote no {recipe.MODEL}.fbx; its log above says why")
    files = [f"{recipe.MODEL}.fbx"]
    _glb_beside(out_dir, files)
    return files


def _upright(x: float, y: float, z: float) -> tuple:
    """A recipe's point (Y up) in a Z-up scene."""
    return (x, -z, y)


def _lightmaps(recipe, project: str, shader: str) -> list:
    """The Lightmaps scene, Z up: its floor and boxes baked, its probe
    committed at the recipe's point and its lamp over the floor. Returns the
    recipe's export set (the lamp is not in it)."""
    import os

    import maya.cmds as cmds
    import mayatk as mtk

    folder = os.path.join(project, "sourceimages", "lightmaps")
    os.makedirs(folder, exist_ok=True)
    maps = {n: recipe.write_exr(os.path.join(folder, n), p) for n, p in recipe.lightmap_pixels().items()}
    probe = recipe.write_exr(os.path.join(folder, recipe.PROBE), recipe.probe_pixels())
    floor = cmds.polyPlane(
        name="Floor", width=recipe.FLOOR, height=recipe.FLOOR, subdivisionsX=1, subdivisionsY=1, axis=(0, 0, 1)
    )[0]
    boxes = []
    for name, size, (x, z), _material in recipe.BOXES:
        box = cmds.polyCube(name=name, width=size, height=size, depth=size)[0]
        cmds.move(*_upright(x, size / 2.0, z), box)
        boxes.append(box)
    objects = [floor] + boxes
    mtk.MatUtils.assign_mat(objects, shader)
    cmds.delete(objects, constructionHistory=True)
    mtk.UvUtils.create_lightmap_uvs(objects, freeze_history=True, quiet=True)
    shape = cmds.pointLight(intensity=recipe.LAMP_INTENSITY, rgb=recipe.LAMP_COLOR)
    lamp = cmds.rename(cmds.listRelatives(shape, parent=True)[0], "Lamp")
    cmds.move(*_upright(*recipe.LAMP_AT), lamp)
    mapping = {floor: maps[recipe.FLOOR_MAP]}
    mapping.update({box: maps[recipe.BOX_ATLAS] for box in boxes})
    recorded = mtk.LightmapBaker().commit_lightmap(mapping, scale_offsets=recipe.RECTS)
    if len(recorded) != len(mapping):
        raise RuntimeError(f"the commit recorded {sorted(recorded)} of {sorted(mapping)}")
    corners = [_upright(*c) for c in recipe.PROBE_BOX]
    box = [[min(c[i] for c in corners) for i in range(3)], [max(c[i] for c in corners) for i in range(3)]]
    mtk.LightmapRecords.commit_probe(probe, _upright(*recipe.PROBE_AT), box)
    return objects


def _shadow_plane(recipe, project: str, shader: str) -> list:
    """Of the ShadowPlane scene, Z up: the ground, the box, the lamp at its
    first key and the box's rig. Returns the export set."""
    import os

    import maya.cmds as cmds
    import mayatk as mtk

    os.makedirs(os.path.join(project, "sourceimages"), exist_ok=True)
    ground = cmds.polyPlane(
        name="Ground", width=recipe.GROUND, height=recipe.GROUND, subdivisionsX=1, subdivisionsY=1, axis=(0, 0, 1)
    )[0]
    side, (bx, bz) = recipe.BOX
    box = cmds.polyCube(name="Box", width=side, height=side, depth=side)[0]
    cmds.move(*_upright(bx, side / 2.0, bz), box)
    mtk.MatUtils.assign_mat([ground, box], shader)
    cmds.delete([ground, box], constructionHistory=True)
    lamp = cmds.rename(cmds.listRelatives(cmds.pointLight(intensity=1.0), parent=True)[0], "Lamp")
    cmds.move(*_upright(*recipe.LAMP_KEYS[0][1]), lamp)
    rig = mtk.ShadowRig.create([box], source_name="Lamp", texture_res=recipe.SILHOUETTE, rig_type="projected")
    if not (rig.horizon_path and os.path.isfile(rig.horizon_path)):
        raise RuntimeError(f"no horizon map baked for {rig.shadow_plane}")
    return [ground, box, lamp, rig.group]


def _glb_beside(out_dir: str, files) -> None:
    """Raise unless each FBX of *files* has its GLB beside it in *out_dir*."""
    import os

    for name in files:
        glb = os.path.join(out_dir, os.path.splitext(name)[0] + ".glb")
        if name.lower().endswith(".fbx") and not os.path.isfile(glb):
            raise RuntimeError(f"the export wrote no {os.path.basename(glb)} beside {name}")
