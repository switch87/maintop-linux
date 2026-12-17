# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Gert Pellin
"""The ink test: a sheet with every ink setting in steps, to pick the settings of a medium.

Each row changes one setting of ink.py and leaves the rest at 1 (no limit), with the
number to fill in under each patch. The last row has the settings of the medium together, to
see how it prints now. Print it on the medium at the Intensity you want to use.
"""
import numpy as np

from . import bluenoise, rip
from .gui.i18n import tr
from .ink import Ink
from .media import STANDARD
from .raster import Raster, pack

STEPS = tuple(i / 10 for i in range(10, -1, -1))
LIMITS = (0, 10, 9, 8, 7, 6, 5, 4, 3, 2, 1)
RED, DARK_RED = (255, 0, 0), (85, 5, 5)
ROWS = (                                 # label, colour, setting, values
    ("Colour under pure black", (0, 0, 0), "black", STEPS),
    ("Black ink (K), without colour under it", (0, 0, 0), "k", STEPS[:-1]),
    ("Cyan ink (C)", (0, 0, 255), "c", STEPS),
    ("Magenta ink (M)", RED, "m", STEPS),
    ("Yellow ink (Y)", RED, "y", STEPS),
    ("Most drops a pixel, on black", (0, 0, 0), "limit", LIMITS),
    ("Most drops a pixel, on dark red", DARK_RED, "limit", LIMITS),
)
CHECK = ((0, 0, 0), (16, 16, 16), (64, 64, 64), (128, 128, 128), DARK_RED, (170, 10, 10), RED,
         (255, 128, 0), (255, 230, 0), (0, 128, 0), (0, 0, 255))                 # the last row
PATCH_W, PATCH_H, GAP, TEXT, MARGIN = 15, 12, 1, 4, 5                            # mm
WIDTH = 2 * MARGIN + len(STEPS) * (PATCH_W + GAP) - GAP
HEIGHT = (2 * MARGIN + TEXT + GAP + len(ROWS) * (PATCH_H + 2 * TEXT + 2 * GAP)
          + TEXT + PATCH_H)


def _text(text, ydpi):
    """Text TEXT mm high as a (lines, width) bool array at 360 x ydpi dpi."""
    from PIL import Image, ImageDraw, ImageFont
    size = round(TEXT / 25.4 * ydpi)
    font = ImageFont.load_default(size * 0.8)
    image = Image.new("L", (int(font.getlength(text)) + size // 4, size), 0)
    ImageDraw.Draw(image).text((0, 0), text, fill=255, font=font)
    return np.asarray(image.resize((round(image.width * 360 / ydpi), size), Image.BOX)) > 127


def settings(name, value):
    """The Ink of a patch; k is shown without colour under it, or that would hide it."""
    return Ink(**{name: value, **({"black": 0} if name == "k" else {})})


def make(table, ydpi, title="", medium=STANDARD):
    """The sheet as a Raster at 360 x ydpi dpi, with the colours of the colour table (the one
    for the medium's Intensity)."""
    def x(mm):
        return round(mm / 25.4 * 360)

    def y(mm):
        return round(mm / 25.4 * ydpi)

    values = np.zeros((4, y(HEIGHT), x(WIDTH)), np.uint8)
    thresholds = bluenoise.matrix()

    def write(text, left, top):
        mask = _text(text, ydpi)
        place = values[0, y(top):y(top) + mask.shape[0], x(left):x(left) + mask.shape[1]]
        place[mask[:place.shape[0], :place.shape[1]]] = 2               # black ink only

    def patch(number, top, colour, ink, deep_black=None):
        y0, x0 = y(top), x(MARGIN + number * (PATCH_W + GAP))
        rgb = np.full((y(PATCH_H), x(PATCH_W), 3), colour, np.uint8)
        values[:, y0:y0 + rgb.shape[0], x0:x0 + rgb.shape[1]] = rip.raster_values(
            rgb, y0, table, thresholds, deep_black, ink)

    write(title or tr("ink test"), MARGIN, MARGIN)
    top = MARGIN + TEXT + GAP
    for label, colour, name, steps in ROWS:
        write(tr(label), MARGIN, top)
        for i, value in enumerate(steps):
            patch(i, top + TEXT, colour, settings(name, value))
            write(tr("no limit") if name == "limit" and not value else f"{value:g}",
                  MARGIN + i * (PATCH_W + GAP), top + TEXT + PATCH_H)
        top += PATCH_H + 2 * TEXT + 2 * GAP
    write(f"{tr('This medium')}: {medium}", MARGIN, top)
    for i, colour in enumerate(CHECK):
        patch(i, top + TEXT, colour, medium.ink, rip.DEEP_BLACK if medium.deep_black else None)
    return Raster(np.stack([pack(v) for v in values]), values.shape[2], ydpi, rich_black_done=True)
