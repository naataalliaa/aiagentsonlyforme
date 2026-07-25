"""Shared color-contrast utility for every file renderer (agents/pdf_rendering.py,
agents/file_rendering.py). A design plan's color palette is chosen for a *thumbnail
image*, not for text/background legibility — its first entry can easily be a pale
near-white tone meant as a background wash. Used naively as PDF title-text color, or as
an Excel header fill behind white text, that reads as invisible. Bug found by actually
rendering and looking at a real generated page, not by inspection.

The fix applies to both cases (dark text on a white page, and white text on a colored
fill) because both need the same thing: a color dark enough to contrast against white.
"""


def _hex_to_rgb01(hex_str: str) -> tuple[float, float, float]:
    hex_str = hex_str.lstrip("#")
    if len(hex_str) != 6:
        raise ValueError(f"not a 6-digit hex color: {hex_str}")
    r = int(hex_str[0:2], 16) / 255
    g = int(hex_str[2:4], 16) / 255
    b = int(hex_str[4:6], 16) / 255
    return r, g, b


def relative_luminance(hex_str: str) -> float:
    r, g, b = _hex_to_rgb01(hex_str)
    return 0.299 * r + 0.587 * g + 0.114 * b


def pick_readable_accent(palette: list[str] | None, fallback_hex: str = "2A5C8A") -> str:
    """Returns a 6-digit hex string (no '#') — the darkest color in the palette with
    luminance below 0.5 (readable as dark-text-on-white or a fill behind white text), or
    `fallback_hex` if nothing in the palette is dark enough to qualify.
    """
    fallback = fallback_hex.lstrip("#")
    if not palette:
        return fallback

    scored = []
    for hex_str in palette:
        try:
            scored.append((relative_luminance(hex_str), hex_str.lstrip("#")))
        except Exception:
            continue

    readable = [(lum, h) for lum, h in scored if lum < 0.5]
    if readable:
        return min(readable, key=lambda pair: pair[0])[1]
    return fallback
