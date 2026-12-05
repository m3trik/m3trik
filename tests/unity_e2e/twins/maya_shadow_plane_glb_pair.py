"""The ShadowPlane sample exported from Maya as an FBX with its GLB beside it.

The Maya recipe's scene (``unity_samples/shadow_plane.py``) exported as it is,
in centimeters, with ``output_format: fbx_glb`` (``_same_space.py``): one FBX
write serves both files, and the FBX keeps its native lights (the GLB build
strips them from the GLB alone), so the lamp and the sun reach Unity as the
Lights the importer builds, and every plane casts from its own.
"""

NAME = "MayaShadowPlaneGlbPair"
SAMPLE = "ShadowPlane"
PRODUCER = "maya"


def build(out_dir: str) -> list:
    """The ShadowPlane scene exported into *out_dir* as an FBX and its GLB: ``["ShadowPlane.fbx"]``."""
    import os
    import sys

    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import _same_space
    from unity_samples import shadow_plane as recipe

    return _same_space.maya(recipe, out_dir, 0.01, glb=True)
