"""A screen size said with its ratio first: "4:3 (800×600)"."""

# (wide, high) of the screens people know; upright ones are the same turned.
_KNOWN = ((1, 1), (5, 4), (4, 3), (3, 2), (16, 10), (16, 9), (18, 9), (19.5, 9), (20, 9), (21, 9))
_SHAPES = _KNOWN + tuple((high, wide) for wide, high in _KNOWN[1:])


def label(width: int, height: int) -> str:
    """The nearest known ratio; "≈" when the size is not exactly it, "N:1" for a strip no screen is named after."""
    shape = width / height
    wide, high = min(_SHAPES, key=lambda s: abs(shape / (s[0] / s[1]) - 1))
    off = abs(shape / (wide / high) - 1)
    size = f"({width}×{height})"
    if off > 0.15:
        return f"≈{shape:.0f}:1 {size}" if shape > 1 else f"≈1:{1 / shape:.0f} {size}"
    return f"{'≈' if off > 0.005 else ''}{wide:g}:{high:g} {size}"
