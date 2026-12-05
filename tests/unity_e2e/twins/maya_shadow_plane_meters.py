"""The ShadowPlane sample exported from a Maya scene in meters: the record's lengths in meters.

The Maya recipe's scene (``unity_samples/shadow_plane.py``) saved with the
working unit a meter before its own export (``_same_space.py``): the rigs,
made in centimeters, are converted to the scene's unit, so the ``shadows``
record states every length in meters (``unit_scale`` 1) while Maya's FBX
writer still writes centimeters. The sample's tests read every length in
meters through the record's unit, so passing on this delivery holds Unity's
reading of ``unit_scale`` to the geometry it imports -- but for the two tests
that pin the recipe's centimeter record, and the one that reads it with
Convert Units off.
"""

_CONVERT = (
    "with Convert Units off Unity reads a record's lengths in the record's unit, its meshes in the "
    "file's: Maya's FBX is centimeters whatever the scene's unit, so a meter record lands 100 times "
    "small (BACKLOG: with Convert Units off, Unity takes a record's unit_scale for the file's unit)"
)

NAME = "MayaShadowPlaneMeters"
SAMPLE = "ShadowPlane"
PRODUCER = "maya"

#: The tests that state the recipe's own unit, which this twin changes on
#: purpose, and the one a reader's defect fails.
KNOWN_FAILURES = {
    "With_convert_units_off_the_planes_scale_with_the_meshes": _CONVERT,
    "Every_plane_resolves_its_target_source_and_contact_by_reference_and_binds_its_map": (
        "pins the record's unit, plane.unit == 0.01: a meter delivery states 1 (BACKLOG: "
        "ShadowPlaneSampleTests pin the recipe's centimeter record)"
    ),
    "A_plane_placed_and_faded_at_a_known_light_matches_the_model_and_the_records_terms": (
        "pins the ground lift to a hundredth of a centimeter record (GroundOffset x 0.01); a meter "
        "record lifts a hundredth of a meter (BACKLOG: ShadowPlaneSampleTests pin the recipe's centimeter record)"
    ),
}


def build(out_dir: str) -> list:
    """The ShadowPlane scene in meters, exported into *out_dir*: ``["ShadowPlane.fbx"]``."""
    import os
    import sys

    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import _same_space
    from unity_samples import shadow_plane as recipe

    return _same_space.maya(recipe, out_dir, 1.0)
