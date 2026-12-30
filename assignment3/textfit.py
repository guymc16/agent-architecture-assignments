"""Text measurement: how much room a text needs in a given font. Used by the builder and by the checks."""

import os
from functools import lru_cache
from pathlib import Path

from PIL import ImageFont

LINE_HEIGHT = 1.2       # line height relative to font size, for Arial and Consolas
SCALE = 10              # measure with a large font to reduce rounding errors
FILES = {("Arial", False): "arial.ttf", ("Arial", True): "arialbd.ttf",
         ("Consolas", False): "consola.ttf", ("Consolas", True): "consolab.ttf"}


@lru_cache
def _font(family: str, bold: bool):
    path = Path(os.environ.get("SYSTEMROOT", "C:/Windows")) / "Fonts" / FILES[family, bold]
    return ImageFont.truetype(str(path), 100 * SCALE) if path.exists() else None


@lru_cache(maxsize=20000)
def width(text: str, family: str, size: float, bold: bool = False) -> float:
    """Width in points. Without the font file (on Linux, for example) use a conservative average width."""
    font = _font(family, bold)
    if font is None:
        return len(text) * size * (0.55 if family == "Consolas" else 0.56)
    return font.getlength(text) / (100 * SCALE) * size


def count_lines(text: str, family: str, size: float, box_width: float, bold: bool = False) -> int:
    """Number of lines after word wrapping."""
    total = 0
    for line in text.split("\n"):
        used, rows = 0.0, 1
        for word in line.split(" "):
            w = width(word + " ", family, size, bold)
            if used and used + w > box_width:
                rows, used = rows + 1, 0.0
            used += w
        total += rows
    return total
