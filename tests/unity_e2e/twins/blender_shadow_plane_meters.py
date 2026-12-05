"""The ShadowPlane sample made in Blender with one unit a meter: the record's lengths in meters.

The Blender twin's scene (``blender_shadow_plane.py``) at ``scale_length`` 1,
every recipe length divided by 100. The record states the same scene in
meters whatever the scene's unit (shadows version 4), and the sample's tests
read every length in meters, so passing on this delivery holds the record's
meters to the geometry Unity imports, at the import's defaults and with
Convert Units off.
"""

NAME = "BlenderShadowPlaneMeters"
SAMPLE = "ShadowPlane"
PRODUCER = "blender"


def build(out_dir: str, glb: bool = False) -> list:
    """Make the ShadowPlane scene in Blender, one unit a meter, and export it
    into *out_dir* (with *glb*, the GLB beside the FBX)."""
    import os
    import sys

    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import blender_shadow_plane

    return blender_shadow_plane.make(out_dir, 1.0, glb)
