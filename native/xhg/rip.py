# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Gert Pellin
"""The RIP: an RGB image -> a Raster with the colours of a colour table (see chart.py).

Per pixel, the shares of values 1, 2 and 3 for each plane come from the table by
trilinear interpolation; a blue-noise threshold t then picks the value: 3 if t < f3,
2 if t < f3 + f2, 1 if t < f3 + f2 + f1, else 0. Each plane reads the threshold
matrix at its own offset, so the planes do not print dot on dot.
"""
import numpy as np

from . import bluenoise
from .chart import LEVELS, N
from .raster import Raster, pack

STRIP = 128
OFFSETS = ((0, 0), (64, 32), (32, 96), (96, 64))      # per plane (K C M Y): lines, columns


def load_image(path, width_mm, ydpi):
    """The image as (lines, width, 3) uint8 RGB at 360 x ydpi dpi, width_mm wide, on white."""
    from PIL import Image
    with Image.open(path) as im:
        im.load()
        if im.mode in ("RGBA", "LA", "PA", "P") or "transparency" in im.info:
            im = im.convert("RGBA")
            white = Image.new("RGBA", im.size, (255, 255, 255, 255))
            im = Image.alpha_composite(white, im)
        im = im.convert("RGB")
        width = round(width_mm / 25.4 * 360)
        lines = round(width_mm / 25.4 * ydpi * im.height / im.width)
        return np.asarray(im.resize((width, lines), Image.LANCZOS))


def lookup(rgb, table):
    """(..., 3) uint8 RGB -> (..., 4, 3) shares of values 1, 2 and 3 per plane."""
    pos = np.interp(rgb.astype(np.float32), LEVELS, np.arange(N)).astype(np.float32)
    i0 = np.minimum(pos.astype(np.int64), N - 2)
    t = pos - i0
    out = np.zeros(rgb.shape[:-1] + table.shape[3:], np.float32)
    for dr in (0, 1):
        wr = t[..., 0] if dr else 1 - t[..., 0]
        for dg in (0, 1):
            wg = t[..., 1] if dg else 1 - t[..., 1]
            for db in (0, 1):
                wb = t[..., 2] if db else 1 - t[..., 2]
                w = (wr * wg * wb)[..., None, None]
                out += w * table[i0[..., 0] + dr, i0[..., 1] + dg, i0[..., 2] + db]
    return out


def screen(shares, y0, thresholds):
    """(lines, width, 4, 3) shares for lines y0.. -> (4, lines, width) values 0..3."""
    lines, width = shares.shape[:2]
    size = thresholds.shape[0]
    ys = np.arange(y0, y0 + lines)[:, None]
    xs = np.arange(width)[None, :]
    out = np.zeros((4, lines, width), np.uint8)
    for c, (oy, ox) in enumerate(OFFSETS):
        t = thresholds[(ys + oy) % size, (xs + ox) % size]
        f3 = shares[..., c, 2]
        f2 = f3 + shares[..., c, 1]
        f1 = f2 + shares[..., c, 0]
        out[c] = np.where(t < f3, 3, np.where(t < f2, 2, np.where(t < f1, 1, 0)))
    return out


def rip(rgb, table, ydpi, thresholds=None):
    """(lines, width, 3) uint8 RGB at 360 x ydpi dpi -> Raster."""
    if thresholds is None:
        thresholds = bluenoise.matrix()
    lines, width = rgb.shape[:2]
    data = np.zeros((4, lines, (width * 2 + 7) // 8), np.uint8)
    for y in range(0, lines, STRIP):
        values = screen(lookup(rgb[y:y + STRIP], table), y, thresholds)
        for c in range(4):
            data[c, y:y + STRIP] = pack(values[c])
    return Raster(data, width, ydpi)
