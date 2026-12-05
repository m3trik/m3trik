"""The ShadowPlane sample made in Blender with one unit a meter: the record's lengths in meters.

The Blender twin's scene (``blender_shadow_plane.py``) at ``scale_length`` 1,
every recipe length divided by 100, so the record states the same scene in
meters (``unit_scale`` 1) where the sample's states centimeters. The sample's
tests read every length in meters through the record's unit, so passing on
this delivery holds Unity's reading of ``unit_scale`` to the geometry it
imports -- but for the two tests that pin the recipe's centimeter record, and
the one that reads it with Convert Units off.
"""

_RAMP = (
    "Blender's rig ramps the source in over one unit of the record, here 1 m, where the test pins 1 cm "
    "(BACKLOG: a shadow plane's ground lift and source ramp are counts of a unit, not lengths)"
)

NAME = "BlenderShadowPlaneMeters"
SAMPLE = "ShadowPlane"
PRODUCER = "blender"

#: The tests that state the recipe's own unit, which this twin changes on
#: purpose, and those a producer's or a reader's defect fails.
KNOWN_FAILURES = {
    "Every_plane_resolves_its_target_source_and_contact_by_reference_and_binds_its_map": (
        "pins the record's unit, plane.unit == 0.01: a meter delivery states 1 (BACKLOG: "
        f"ShadowPlaneSampleTests pin the recipe's centimeter record); and {_RAMP}"
    ),
    "A_plane_placed_and_faded_at_a_known_light_matches_the_model_and_the_records_terms": (
        "pins the ground lift to a hundredth of a centimeter record (GroundOffset x 0.01); a meter "
        "record lifts a hundredth of a meter (BACKLOG: ShadowPlaneSampleTests pin the recipe's centimeter "
        f"record); and it fades with the test's ramp: {_RAMP}"
    ),
    "With_convert_units_off_the_planes_scale_with_the_meshes": (
        "with Convert Units off Unity reads a record's lengths in the record's unit, its meshes in the "
        "file's: Blender's FBX at scale_length 1 lands its meshes 100 times larger, the record's lengths "
        "not (BACKLOG: with Convert Units off, Unity takes a record's unit_scale for the file's unit)"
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
