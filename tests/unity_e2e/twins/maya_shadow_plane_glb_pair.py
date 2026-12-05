"""The ShadowPlane sample exported from Maya as an FBX with its GLB beside it.

The Maya recipe's scene (``unity_samples/shadow_plane.py``) exported as it is,
in centimeters, with ``output_format: fbx_glb`` (``_same_space.py``): the
Scene Exporter then writes the FBX without its lights (``FBXExportLights``
off, the GLB carrying none), so the lamp and the sun reach Unity as plain
nodes, each keeping the light's -90 degree post-rotation, and the importer
stands a Light in under each. The lamp's stand-in casts as the lamp did; the
sun's shines 90 degrees off it, so the sun's plane lands a far point away.
"""

NAME = "MayaShadowPlaneGlbPair"
SAMPLE = "ShadowPlane"
PRODUCER = "maya"

_SUN = (
    "the sun's stand-in Light shines 90 degrees off the DCC's sun (BACKLOG: a shadow's directional "
    "source: the format says its node's local -Y, Unity's stand-in and Maya's writer use -Z)"
)

#: The tests the sun's stand-in fails, each on its first sun check.
KNOWN_FAILURES = {
    "A_plane_placed_and_faded_at_a_known_light_matches_the_model_and_the_records_terms": _SUN,
    "At_the_files_own_pose_each_plane_lands_where_the_dcc_placed_it": f"{_SUN}: its plane lands about 690 km away",
    "The_demo_recipe_builds_a_scene_whose_planes_draw": f"{_SUN}: its plane draws no shadow at frame 0",
}


def build(out_dir: str) -> list:
    """The ShadowPlane scene exported into *out_dir* as an FBX and its GLB: ``["ShadowPlane.fbx"]``."""
    import os
    import sys

    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import _same_space
    from unity_samples import shadow_plane as recipe

    return _same_space.maya(recipe, out_dir, 0.01, glb=True)
