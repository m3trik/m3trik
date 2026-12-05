"""The Lightmaps sample exported from a Maya scene in meters: the same record as the centimeter scene's.

The Maya recipe's scene (``unity_samples/lightmaps.py``) saved with the
working unit a meter before its own export (``_same_space.py``): Maya's FBX
writer still writes centimeters, and the ``lightmaps`` record (version 4)
states its probe in meters whatever the scene's unit. ``LightmapsSampleTests``
reads the probe's point and box in meters, so passing on this delivery holds
the record to the geometry Unity imports, Convert Units on or off.
"""

NAME = "MayaLightmapsMeters"
SAMPLE = "Lightmaps"
PRODUCER = "maya"


def build(out_dir: str) -> list:
    """The Lightmaps scene in meters, exported into *out_dir*: ``["Lightmaps.fbx"]``."""
    import os
    import sys

    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import _same_space
    from unity_samples import lightmaps as recipe

    return _same_space.maya(recipe, out_dir, 1.0)
