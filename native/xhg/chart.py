# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Gert Pellin
"""The colour chart that MainTop rasterises once, and the colour table measured from it.

The chart has 17 x 17 x 17 patches of 32 x 32 pixels (meant for 360 dpi), every
combination of LEVELS for R, G and B, patch i = (r * 17 + g) * 17 + b at column
i % COLUMNS and row i // COLUMNS, in a white border of 32 pixels. The colour table
holds, per patch and plane (K C M Y), the share of the pixels with value 1, 2 and 3.
It is measured from MainTop's raster of the chart and stays on the user's machine.
"""
import os

import numpy as np

from .raster import planes

LEVELS = np.array([0, 16, 32, 48, 64, 80, 96, 112, 128, 144, 160, 176, 192, 208, 224, 240, 255])
N = len(LEVELS)
COLUMNS = 70
PATCH = 32
BORDER = 32
INNER = 6           # pixels (and the same distance in lines) left out on every side of a patch


def patch_colours():
    r, g, b = np.meshgrid(LEVELS, LEVELS, LEVELS, indexing="ij")
    return np.stack([r.ravel(), g.ravel(), b.ravel()], 1).astype(np.uint8)


def make():
    """The chart as an (height, width, 3) uint8 RGB array."""
    colours = patch_colours()
    rows = -(-len(colours) // COLUMNS)
    img = np.full((rows * PATCH + 2 * BORDER, COLUMNS * PATCH + 2 * BORDER, 3), 255, np.uint8)
    for i, colour in enumerate(colours):
        y, x = BORDER + (i // COLUMNS) * PATCH, BORDER + (i % COLUMNS) * PATCH
        img[y:y + PATCH, x:x + PATCH] = colour
    return img


def measure(mrl):
    """The colour table (17, 17, 17, colours, 3) from MainTop's raster of the chart."""
    values = planes(mrl)
    ink = values.any(axis=0)
    ys, xs = np.nonzero(ink)
    y0, x0 = int(ys.min()), int(xs.min())          # top left of the first patch, which is black
    aspect = mrl.ydpi / mrl.xdpi
    band = ink[y0:y0 + int(PATCH * aspect)]
    scale = (int(np.nonzero(band.any(axis=0))[0].max()) + 1 - x0) / (COLUMNS * PATCH)
    pw, ph = PATCH * scale, PATCH * scale * aspect
    iw, ih = round(INNER * scale), round(INNER * scale * aspect)
    colours = patch_colours()
    rows = -(-len(colours) // COLUMNS)
    need = y0 + int(np.ceil(rows * ph)) + 1
    if values.shape[1] < need:                     # the spool file stops at the last line with ink
        values = np.concatenate([values, np.zeros((values.shape[0], need - values.shape[1],
                                                   values.shape[2]), np.uint8)], axis=1)
    table = np.zeros((len(colours), mrl.colours, 3), np.float32)
    for i in range(len(colours)):
        y = y0 + round((i // COLUMNS) * ph)
        x = x0 + round((i % COLUMNS) * pw)
        block = values[:, y + ih:y + round(ph) - ih, x + iw:x + round(pw) - iw]
        for level in (1, 2, 3):
            table[i, :, level - 1] = (block == level).mean(axis=(1, 2))
    return table.reshape(N, N, N, mrl.colours, 3)


INTENSITY = 2       # MainTop's default Intensity (Print -> Properties); higher is lighter


def table_name(ydpi, intensity=INTENSITY, xdpi=360):
    """File name of the colour table for a resolution and MainTop Intensity: MainTop's
    Intensity changes the raster (not the drops), so each setting has its own table.
    At 360 across the name has only the vertical resolution, as before 720 across."""
    size = ydpi if xdpi == 360 else f"{xdpi}x{ydpi}"
    return f"{size}-i{intensity:g}.npz"


def default_table(ydpi, intensity=INTENSITY, xdpi=360):
    base = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    return os.path.join(base, "maintop-linux", "colour", table_name(ydpi, intensity, xdpi))


SAME_PER_PIXEL = (720, 1080)    # tables that also serve the other vertical resolutions at 360 across


def find_table(folder, ydpi, intensity=INTENSITY, xdpi=360):
    """The colour table in `folder` for a resolution and Intensity, or None. At 360 dpi across
    a table measured at another vertical resolution serves as well: MainTop's raster has the
    same values per pixel at 720, 1080 and 1440 dpi down (measured within 0.001, 17/12/2026)."""
    names = [table_name(ydpi, intensity, xdpi)]
    if xdpi == 360:
        names += [table_name(y, intensity) for y in SAME_PER_PIXEL if y != ydpi]
    for name in names:
        path = os.path.join(folder, name)
        if os.path.exists(path):
            return path
    return None


def save_table(path, table, ydpi, source, xdpi=360):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "wb") as f:
        np.savez(f, table=table.astype(np.float32), ydpi=ydpi, source=source, xdpi=xdpi)


def load_table(path):
    """(table, ydpi); table_xdpi() gives the resolution across."""
    with np.load(path) as f:
        table, ydpi = f["table"], int(f["ydpi"])
    if table.shape[:3] != (N, N, N) or table.shape[4] != 3:
        raise ValueError(f"{path} is not a colour table")
    return table, ydpi


def table_xdpi(path):
    """The horizontal resolution a colour table was measured at. Tables saved before it was
    stored are all for 360 across."""
    with np.load(path) as f:
        return int(f["xdpi"]) if "xdpi" in f.files else 360
