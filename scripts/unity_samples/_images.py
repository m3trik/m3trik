"""The samples' images: one PNG writer every recipe shares (``write_png``), over
pythontk's (``ImgUtils.encode_png``, the standard library alone), so a sample's
textures are byte for byte the same on every run. A helper module (its name starts
with ``_``), never a recipe.
"""


def write_png(path: str, pixel, size: int = 16) -> str:
    """An 8-bit RGBA PNG of *size* x *size* texels, ``pixel(x, y) -> (r, g, b,
    a)`` with ``y`` 0 the top row.

    Returns:
        *path*.
    """
    import pythontk as ptk

    pixels = bytes(v for y in range(size) for x in range(size) for v in pixel(x, y))
    with open(path, "wb") as fh:
        fh.write(ptk.ImgUtils.encode_png(pixels, size, size, compress_level=9))
    return path
