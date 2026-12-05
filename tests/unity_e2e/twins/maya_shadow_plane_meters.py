"""The ShadowPlane sample exported from a Maya scene in meters: the same record as the centimeter scene's.

The Maya recipe's scene (``unity_samples/shadow_plane.py``) saved with the
working unit a meter before its own export (``_same_space.py``): the rigs,
made in centimeters, keep their unit, Maya's FBX writer still writes
centimeters, and the ``shadows`` record (version 4) states every length in
meters whatever the scene's unit. The sample's tests read every length in
meters, so passing on this delivery holds the record to the geometry Unity
imports, Convert Units on or off.
"""

NAME = "MayaShadowPlaneMeters"
SAMPLE = "ShadowPlane"
PRODUCER = "maya"


def build(out_dir: str) -> list:
    """The ShadowPlane scene in meters, exported into *out_dir*: ``["ShadowPlane.fbx"]``."""
    import os
    import sys

    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import _same_space
    from unity_samples import shadow_plane as recipe

    return _same_space.maya(recipe, out_dir, 1.0)
