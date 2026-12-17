# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Gert Pellin
"""The ink test: a sheet with every ink setting in steps, to pick the settings of a medium.

Each row changes one setting of ink.py and leaves the rest at 1 (no limit), with the
number to fill in under each patch. The last row has the settings of the medium together, to
see how it prints now. Print it on the medium at the Intensity you want to use.

Every patch has small text in it (white, where the ink must stay out) and under it (in the
patch's ink), of 3 and 2 points, and the bottom of the sheet has black text on white and white
text on black, from 1.5 to 8 points, with the settings of the medium: with too much ink, small
text runs together and white letters fill in. The text has soft edges, as pdftoppm draws the
text of a PDF, except in the rows of black: soft edges are greys, which the colour under pure
black and black ink leave alone, so there the text would not show what the setting does.
"""
import math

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
WHITE = (255, 255, 255)
SHORT, SAMPLE = "Hamburgefonts", "Hamburgefonts 0123456789"                    # the small text
SMALL, SIZES = (3, 2), (1.5, 2, 3, 4, 6, 8)             # points: in every patch, at the bottom
SMALL_LABEL = "Small text, black on white and white on black, with the settings of this medium"
HARD = ("black", "k")               # the rows whose small text has hard edges (see above)
PT, LINE = 25.4 / 72, 1.25                                  # mm in a point, line height in ems


def line(pt):
    """The height in mm of a line of text of pt points."""
    return pt * PT * LINE


PATCH_W, PATCH_H, GAP, TEXT, MARGIN, PAD = 15, 12, 1, 4, 5, 0.4                  # mm
INSIDE = sum(map(line, SMALL)) + PAD                        # the white text in a patch
UNDER = 3                                                   # the small text under a patch
ROW = TEXT + PATCH_H + UNDER + TEXT + 2 * GAP
BLOCK = sum(map(line, SIZES)) + 2 * PAD                     # the small text at the bottom
WIDTH = 2 * MARGIN + len(STEPS) * (PATCH_W + GAP) - GAP
HEIGHT = (2 * MARGIN + TEXT + GAP + len(ROWS) * ROW + TEXT + PATCH_H + UNDER
          + GAP + TEXT + BLOCK)


def _text(text, ydpi, xdpi=360):
    """Text TEXT mm high as a (lines, width) bool array at xdpi x ydpi dpi."""
    from PIL import Image, ImageDraw, ImageFont
    size = round(TEXT / 25.4 * ydpi)
    font = ImageFont.load_default(size * 0.8)
    image = Image.new("L", (int(font.getlength(text)) + size // 4, size), 0)
    ImageDraw.Draw(image).text((0, 0), text, fill=255, font=font)
    return np.asarray(image.resize((round(image.width * xdpi / ydpi), size), Image.BOX)) > 127


def _coverage(text, pt, ydpi, xdpi=360):
    """How much of each pixel text of pt points covers, 0 to 1, as a (lines, width) array at
    xdpi x ydpi dpi, one line (line(pt)) high. Drawn at ydpi x ydpi and resized across, so the
    edges are soft, as pdftoppm draws the text of a PDF."""
    from PIL import Image, ImageDraw, ImageFont
    lines = round(line(pt) / 25.4 * ydpi)
    font = ImageFont.load_default(pt / 72 * ydpi)
    ascent, descent = font.getmetrics()
    image = Image.new("L", (math.ceil(font.getlength(text)) + 1, lines), 0)
    ImageDraw.Draw(image).text((0, round((lines - ascent - descent) / 2)), text, fill=255, font=font)
    across = image.resize((max(1, round(image.width * xdpi / ydpi)), lines), Image.BOX)
    return np.asarray(across, np.float32) / 255


def settings(name, value):
    """The Ink of a patch; k is shown without colour under it, or that would hide it."""
    return Ink(**{name: value, **({"black": 0} if name == "k" else {})})


def make(table, ydpi, title="", medium=STANDARD, xdpi=360):
    """The sheet as a Raster at xdpi x ydpi dpi, with the colours of the colour table (the one
    for the medium's Intensity)."""
    def x(mm):
        return round(mm / 25.4 * xdpi)

    def y(mm):
        return round(mm / 25.4 * ydpi)

    values = np.zeros((4, y(HEIGHT), x(WIDTH)), np.uint8)
    thresholds = bluenoise.matrix()

    def write(text, left, top):
        mask = _text(text, ydpi, xdpi)
        place = values[0, y(top):y(top) + mask.shape[0], x(left):x(left) + mask.shape[1]]
        place[mask[:place.shape[0], :place.shape[1]]] = 2               # black ink only

    def small(rgb, text, sizes, left, top, colour, hard=False):        # left, top: mm in rgb
        for pt in sizes:
            cover = _coverage(f"{pt:g} pt {text}", pt, ydpi, xdpi)
            if hard:                                            # the colour and white only
                cover = (cover >= 0.5).astype(np.float32)
            place = rgb[y(top):y(top) + cover.shape[0], x(left):x(left) + cover.shape[1]]
            share = cover[:place.shape[0], :place.shape[1], None]
            place[:] = np.round(place * (1 - share) + np.asarray(colour, np.float32) * share)
            top += line(pt)

    def put(rgb, left, top, ink, deep_black):
        y0, x0 = y(top), x(left)
        values[:, y0:y0 + rgb.shape[0], x0:x0 + rgb.shape[1]] = rip.raster_values(
            rgb, y0, table, thresholds, deep_black, ink)

    def patch(number, top, colour, ink, deep_black=None, hard=False):
        rgb = np.full((y(PATCH_H + UNDER), x(PATCH_W), 3), WHITE, np.uint8)
        rgb[:y(PATCH_H)] = colour
        small(rgb, SHORT, SMALL, PAD, PATCH_H - INSIDE, WHITE, hard)  # white letters in the patch
        small(rgb, SHORT, SMALL, PAD, PATCH_H + PAD, colour, hard)    # letters in its ink under it
        put(rgb, MARGIN + number * (PATCH_W + GAP), top, ink, deep_black)

    write(title or tr("ink test"), MARGIN, MARGIN)
    top = MARGIN + TEXT + GAP
    for label, colour, name, steps in ROWS:
        write(tr(label), MARGIN, top)
        for i, value in enumerate(steps):
            patch(i, top + TEXT, colour, settings(name, value), hard=name in HARD)
            write(tr("no limit") if name == "limit" and not value else f"{value:g}",
                  MARGIN + i * (PATCH_W + GAP), top + TEXT + PATCH_H + UNDER)
        top += ROW
    deep_black = rip.DEEP_BLACK if medium.deep_black else None
    write(f"{tr('This medium')}: {medium}", MARGIN, top)
    for i, colour in enumerate(CHECK):
        patch(i, top + TEXT, colour, medium.ink, deep_black)
    top += TEXT + PATCH_H + UNDER + GAP
    write(tr(SMALL_LABEL), MARGIN, top)
    half = (WIDTH - 2 * MARGIN - GAP) / 2
    rgb = np.full((y(BLOCK), x(WIDTH - 2 * MARGIN), 3), WHITE, np.uint8)
    rgb[:, x(half + GAP):] = 0                                          # black on the right
    small(rgb, SAMPLE, SIZES, PAD, PAD, (0, 0, 0))
    small(rgb, SAMPLE, SIZES, half + GAP + PAD, PAD, WHITE)
    put(rgb, MARGIN, top + TEXT, medium.ink, deep_black)
    return Raster(np.stack([pack(v) for v in values]), values.shape[2], ydpi, rich_black_done=True, xdpi=xdpi)
