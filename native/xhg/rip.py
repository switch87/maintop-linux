# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Gert Pellin
"""The RIP: an RGB image -> a Raster with the colours of a colour table (see chart.py).

Per pixel, the shares of values 1, 2 and 3 for each plane come from the table by
trilinear interpolation; a blue-noise threshold t then picks the value: 3 if t < f3,
2 if t < f3 + f2, 1 if t < f3 + f2 + f1, else 0. Each plane reads the threshold
matrix at its own offset, so the planes do not print dot on dot.

Ink settings (see ink.py) change the shares. They also say how much C, M and Y goes under
full black, so then the raster itself has the rich black that convert.py adds otherwise.
"""
import os
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from . import bluenoise, sources
from . import ink as inks
from .chart import LEVELS, N
from .raster import Raster, pack

STRIP = 128
DEEP_BLACK = 64        # deep black: R, G and B at most this
OFFSETS = ((0, 0), (64, 32), (32, 96), (96, 64))      # per plane (K C M Y): lines, columns


BAND = 512             # lines a StreamRaster asks of its source at a time


def load_image(path, width_mm, ydpi, xdpi=360):
    """The image as (lines, width, 3) uint8 RGB at xdpi x ydpi dpi, width_mm wide, on white."""
    return sources.image_source(path, ydpi, width_mm, xdpi).rgb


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


def deepen(shares, colours, deep_black):
    """Full black ink (K: value 3) in the shares of (n, 3) colours that are dark enough."""
    shares[colours.max(axis=-1) <= deep_black, 0] = (0, 0, 1)


def distinct(rgb):
    """The different colours of (lines, width, 3) uint8 RGB as (n, 3), and the index of each
    pixel's colour. A table over all 2^24 colours is many times faster than sorting the
    pixels, and only the entries of the colours that are there get used."""
    key = (rgb[..., 0].astype(np.uint32) << 16) | (rgb[..., 1].astype(np.uint32) << 8) | rgb[..., 2]
    there = np.zeros(1 << 24, bool)
    there[key] = True
    keys = np.flatnonzero(there)
    index = np.empty(1 << 24, np.uint32)
    index[keys] = np.arange(len(keys))
    return np.stack([keys >> 16, keys >> 8 & 255, keys & 255], axis=-1).astype(np.uint8), index[key]


def screen(index, y0, thresholds, shares, under=None, full=None):
    """(lines, width) colour numbers for lines y0.. and the (n, 4, 3) shares of the colours
    -> (4, lines, width) values 0..3.

    With `full` (n,), the share of full black pixels of each colour, C, M and Y of those
    pixels come from the shares `under` (see ink.apply)."""
    size = thresholds.shape[0]
    ys = np.arange(y0, y0 + index.shape[0])[:, None]
    xs = np.arange(index.shape[1])[None, :]
    out = np.zeros((4, *index.shape), np.uint8)

    def values(shares, c, t, index):
        f3 = shares[:, c, 2]
        f2 = f3 + shares[:, c, 1]
        return sum((t < f[index]).view(np.uint8) for f in (f3, f2, f2 + shares[:, c, 0]))
    for c, (oy, ox) in enumerate(OFFSETS):
        t = thresholds[(ys + oy) % size, (xs + ox) % size]
        out[c] = values(shares, c, t, index)
        if full is not None:
            if c == 0:
                black = t < full[index]
                black_index = index[black]
            else:
                out[c][black] = values(under, c, t[black], black_index)
    return out


def raster_values(rgb, y0, table, thresholds, deep_black=None, ink=None, rich_black=True):
    """(lines, width, 3) RGB starting at picture line y0 -> (4, lines, width) values 0..3.

    With ink settings (even ink.ALL) the values have the rich black in them."""
    colours, index = distinct(rgb)                          # a drawing has only a few
    shares = lookup(colours, table)
    if deep_black is not None:
        deepen(shares, colours, deep_black)
    if ink is None:
        return screen(index, y0, thresholds, shares)
    normal, under, full = inks.apply(shares, ink, rich_black)
    if not full.any():
        return screen(index, y0, thresholds, normal)
    return screen(index, y0, thresholds, normal, under, full)


def raster_block(rgb, y0, table, thresholds, deep_black=None, ink=inks.ALL, rich_black=True):
    """(lines, width, 3) RGB starting at picture line y0 -> (4, lines, bytes) packed values."""
    lines, width = rgb.shape[:2]
    data = np.zeros((4, lines, (width * 2 + 7) // 8), np.uint8)
    white_is_blank = not table[-1, -1, -1].any()
    if ink == inks.ALL:
        ink = None                                      # convert.py adds the rich black
    for y in range(0, lines, STRIP):
        part = rgb[y:y + STRIP]
        if white_is_blank and (part == 255).all():
            continue                                    # white paper: nothing to compute
        values = raster_values(part, y0 + y, table, thresholds, deep_black, ink, rich_black)
        for c in range(4):
            data[c, y:y + STRIP] = pack(values[c])
    return data


def rip(rgb, table, ydpi, thresholds=None, deep_black=None, ink=inks.ALL, rich_black=True, xdpi=360):
    """(lines, width, 3) uint8 RGB at xdpi x ydpi dpi -> Raster."""
    if thresholds is None:
        thresholds = bluenoise.matrix()
    return Raster(raster_block(rgb, 0, table, thresholds, deep_black, ink, rich_black), rgb.shape[1], ydpi,
                  rich_black_done=ink != inks.ALL, xdpi=xdpi)


class StreamRaster:
    """A raster made band by band from a source while convert() reads its lines.

    convert() reads each pass's lines over a window of up to 1400 lines and goes back for
    the next pass, so the last KEEP bands stay; older bands are never asked again. The next
    `ahead` bands are made at the same time in `workers` threads (pdftoppm is a process of
    its own and numpy releases the interpreter lock), so the printer rarely waits for one.
    An error in a band is raised when its first line is read. Close it before its source.
    xdpi and ydpi say the resolution the source was made at."""
    colours = 4
    KEEP = 4

    def __init__(self, source, table, ydpi, thresholds=None, deep_black=None, workers=None, ink=inks.ALL,
                 rich_black=True, xdpi=360):
        self.source, self.table, self.deep_black = source, table, deep_black
        self.xdpi, self.ydpi = xdpi, ydpi
        self.ink, self.rich_black, self.rich_black_done = ink, rich_black, ink != inks.ALL
        self.thresholds = bluenoise.matrix() if thresholds is None else thresholds
        self.width, self.height = source.width, source.height
        self.bytes_per_plane = (self.width * 2 + 7) // 8
        workers = workers or min(4, max(1, (os.cpu_count() or 1) // 2))
        self.ahead = workers + 1
        self._pool = ThreadPoolExecutor(workers)
        self._bands = {}                          # first line -> the band, or its future
        self._next = 0                            # first line of the next band to make

    def close(self):
        """Stop making bands ahead; waits for the ones being made, which use the source."""
        self._pool.shutdown(wait=True, cancel_futures=True)

    def _block(self, y0):
        rgb = self.source.strip(y0, min(BAND, self.height - y0))
        return raster_block(rgb, y0, self.table, self.thresholds, self.deep_black, self.ink, self.rich_black)

    def _band(self, y0):
        while self._next < min(self.height, y0 + (self.ahead + 1) * BAND):
            self._bands[self._next] = self._pool.submit(self._block, self._next)
            self._next += BAND
        for old in [k for k in self._bands if k <= y0 - self.KEEP * BAND]:
            del self._bands[old]
        if y0 not in self._bands:
            self._bands[y0] = self._pool.submit(self._block, y0)
        return self._bands[y0].result()

    def line(self, y):
        y0 = y // BAND * BAND
        data = self._band(y0)[:, y - y0]
        planes = [data[c].tobytes() for c in range(self.colours)]
        return planes if any(p.strip(b"\0") for p in planes) else None

    def lines(self):
        return [self.line(y) for y in range(self.height)]

    def to_raster(self):
        data = np.zeros((4, self.height, self.bytes_per_plane), np.uint8)
        for y0 in range(0, self.height, BAND):
            block = self._block(y0)
            data[:, y0:y0 + block.shape[1]] = block
        return Raster(data, self.width, self.ydpi, self.rich_black_done, self.xdpi)
