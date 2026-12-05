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

#: The tests a producer's or a reader's defect fails.
KNOWN_FAILURES = {
    "Every_plane_resolves_its_target_source_and_contact_by_reference_and_binds_its_map": (
        "compares each plane's canvas exactly to the Maya sample's six places: Blender's fit at one unit a "
        "meter lands a last place off (Box_Lamp_shadow's w0 -0.582002 for -0.582001, Awning_Lamp_shadow's "
        "u1 0.70927 for 0.709269), the record's rounding of the same float32 fit (BACKLOG: "
        "ShadowPlaneSampleTests compare a plane's canvas past the record's resolution)"
    ),
}


def build(out_dir: str, glb: bool = False) -> list:
    """Make the ShadowPlane scene in Blender, one unit a meter, and export it
    into *out_dir* (with *glb*, the GLB beside the FBX)."""
    import os
    import sys

    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import blender_shadow_plane

    return blender_shadow_plane.make(out_dir, 1.0, glb)
