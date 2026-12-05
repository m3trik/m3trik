"""The Lightmaps sample exported from a Maya scene in meters: the record's probe and light in meters.

The Maya recipe's scene (``unity_samples/lightmaps.py``) saved with the
working unit a meter before its own export (``_same_space.py``): Maya's FBX
writer still writes centimeters, while the ``lightmaps`` record states its
probe and light in meters (``unit_scale`` 1). ``LightmapsSampleTests``
reads the probe's point and box in meters, so passing on this delivery holds
Unity's reading of ``unit_scale`` to the geometry it imports -- but for the
test that reads it with Convert Units off.
"""

NAME = "MayaLightmapsMeters"
SAMPLE = "Lightmaps"
PRODUCER = "maya"

#: The test a reader's defect fails.
KNOWN_FAILURES = {
    "With_convert_units_off_the_probe_scales_with_the_meshes": (
        "with Convert Units off Unity reads a record's lengths in the record's unit, its meshes in the "
        "file's: Maya's FBX is centimeters whatever the scene's unit, so the probe's point lands 100 "
        "times small (BACKLOG: with Convert Units off, Unity takes a record's unit_scale for the file's unit)"
    ),
}


def build(out_dir: str) -> list:
    """The Lightmaps scene in meters, exported into *out_dir*: ``["Lightmaps.fbx"]``."""
    import os
    import sys

    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import _same_space
    from unity_samples import lightmaps as recipe

    return _same_space.maya(recipe, out_dir, 1.0)
