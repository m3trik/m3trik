"""The Materials sample delivered through USD, with no DCC after it.

The Maya recipe's scene (``unity_samples/materials.py``) exported by the Scene
Exporter as USD (one ``.usdz`` package: its ``materials`` record written into
the layer by ``ptk.UsdMaterials``, its maps inside), that USD written as a GLB
(``ptk.MeshConvert.usd_to_glb``, the materials read back out of the layer, the
maps out of the package) and the GLB as the FBX an engine
reads (``gltf_to_fbx(records=True)``: the record on a root carrier, its maps
embedded under their own names). ``MaterialsSampleTests`` passing on this
delivery proves every material the record states -- the packed metal /
roughness image, the normal map, the emission strength, unlit, the texture
transform -- survives USD and both converters.
"""

NAME = "MayaUsdMaterials"
SAMPLE = "Materials"
PRODUCER = "maya"


def build(out_dir: str) -> list:
    """Make the Materials scene, export it as USD and convert it into *out_dir*.

    Returns:
        ``["Materials.fbx"]``.

    Raises:
        RuntimeError: mayaUsd cannot load, or an export wrote nothing.
    """
    import os

    import maya.cmds as cmds
    import mayatk as mtk
    import pythontk as ptk

    from unity_samples import materials as recipe

    cmds.loadPlugin("mayaUsdPlugin", quiet=True)
    if not cmds.pluginInfo("mayaUsdPlugin", query=True, loaded=True):
        raise RuntimeError("mayaUsd did not load: this twin needs Maya's USD")
    work = os.path.join(out_dir, "_usd")
    recipe.build(work)  # the scene (its own FBX is not delivered)
    exporter = mtk.SceneExporter(log_level="WARNING")
    exporter.confirm = lambda question: False
    if not exporter.perform_export(
        export_dir=work,
        objects=["Metal", "Glow", "Flat", "Tiled"],
        output_name=recipe.MODEL,
        tasks={"output_format": "usd", "export_data_node": True},
    ):
        raise RuntimeError(f"the Scene Exporter wrote no {recipe.MODEL}.usdz; its log above says why")
    glb = ptk.MeshConvert.usd_to_glb(exporter.export_path, os.path.join(work, recipe.MODEL + ".glb"))
    ptk.MeshConvert.gltf_to_fbx(
        glb, os.path.join(out_dir, recipe.MODEL + ".fbx"), records=True, manifest=False, overwrite=True
    )
    return [f"{recipe.MODEL}.fbx"]
