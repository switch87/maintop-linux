# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Gert Pellin
"""Marks around a design: registration marks for a cutting plotter (print and cut), or crop
marks to trim by hand.

wrap() puts a white border around a source (sources.py) and draws the marks in it, so the
page grows by the border on every side and the design keeps its own size. The marks are
black. The cutting software must know the same marks: their kind, their size and how far
they are from the design (describe() says it in words). The styles:

- Corners: an L at each corner of the design, its arms along the edges (Graphtec ARMS,
  Mimaki, and most cutters with an optical sensor or camera).
- Silhouette: a filled square top left and an L top right and bottom left (Silhouette's
  Type 1 marks; Silhouette Studio's own default sizes may differ, so set them alike).
- Summa: small filled squares at the corners and, on long prints, along both long sides
  at most SUMMA_SPACING apart (Summa OPOS: 3 mm squares).
- Crop: thin lines on the extensions of the edges, to trim by hand.

None of these is copied from a vendor's file: each cutter can be set to the sizes used here.
"""
import math

import numpy as np

STYLES = {
    "None": "No marks",
    "Corners": "Cutter - 4 corner marks (Graphtec, Mimaki, ...)",
    "Silhouette": "Cutter - Silhouette (square + 2 corners)",
    "Summa": "Cutter - Summa OPOS (squares)",
    "Crop": "Crop marks (trim by hand)",
}
SIZE = {"Corners": 10, "Silhouette": 20, "Summa": 3, "Crop": 5}     # mm: arm, arm, square, line
GAP = 5                         # mm between the design and the marks
LINE = {"Corners": 0.5, "Silhouette": 0.5, "Crop": 0.25}           # mm line width
SQUARE = 5                      # mm, Silhouette's square
SUMMA_SPACING = 350             # mm, at most between two Summa marks along a side


class MarkError(ValueError):
    pass


def check(style, size_mm, gap_mm):
    if style not in STYLES:
        raise MarkError(f"there are no marks {style}; there are: {', '.join(STYLES)}")
    if size_mm is not None and not 0 < size_mm <= 100:
        raise MarkError("the mark size must be more than 0 and at most 100 mm")
    if gap_mm is not None and not 0 <= gap_mm <= 100:
        raise MarkError("the distance to the design must be from 0 to 100 mm")


def _rects(style, w, h, size, gap):
    """The marks as (x0, y0, x1, y1) in mm, relative to the design's top left corner."""
    out = []
    t = LINE.get(style, 0)
    if style == "Corners" or style == "Silhouette":
        corners = [(-gap, -gap, 1, 1), (w + gap, -gap, -1, 1), (-gap, h + gap, 1, -1), (w + gap, h + gap, -1, -1)]
        if style == "Silhouette":
            corners = corners[1:3]
            out.append((-gap - SQUARE, -gap - SQUARE, -gap, -gap))
        for cx, cy, dx, dy in corners:
            out.append((cx, cy, cx + dx * size, cy + dy * t))        # along the top or bottom edge
            out.append((cx, cy, cx + dx * t, cy + dy * size))        # along the left or right edge
    elif style == "Summa":
        top, bottom = -gap - size, h + gap                           # top edges of the first and last square
        steps = max(1, math.ceil((bottom - top) / SUMMA_SPACING))
        for i in range(steps + 1):
            y = top + (bottom - top) * i / steps
            out.append((-gap - size, y, -gap, y + size))
            out.append((w + gap, y, w + gap + size, y + size))
    elif style == "Crop":
        for x in (0, w):
            out.append((x - t / 2, -gap - size, x + t / 2, -gap))
            out.append((x - t / 2, h + gap, x + t / 2, h + gap + size))
        for y in (0, h):
            out.append((-gap - size, y - t / 2, -gap, y + t / 2))
            out.append((w + gap, y - t / 2, w + gap + size, y + t / 2))
    return [(min(a, c), min(b, d), max(a, c), max(b, d)) for a, b, c, d in out]


def margin(style, size_mm):
    """mm of white border on each side of the design."""
    if style == "Silhouette":
        return max(size_mm, SQUARE)
    return size_mm


class MarkedSource:
    """A source with a white border and marks around it (see wrap())."""

    def __init__(self, source, style, xdpi, ydpi, size_mm, gap_mm):
        self.source, self.xdpi, self.ydpi = source, xdpi, ydpi
        m = gap_mm + margin(style, size_mm)
        self.mx, self.my = round(m / 25.4 * xdpi), round(m / 25.4 * ydpi)
        self.width, self.height = source.width + 2 * self.mx, source.height + 2 * self.my
        w_mm, h_mm = source.width * 25.4 / xdpi, source.height * 25.4 / ydpi
        self.rects = []
        for x0, y0, x1, y1 in _rects(style, w_mm, h_mm, size_mm, gap_mm):
            a, b = self.mx + round(x0 / 25.4 * xdpi), self.my + round(y0 / 25.4 * ydpi)
            c, d = self.mx + round(x1 / 25.4 * xdpi), self.my + round(y1 / 25.4 * ydpi)
            self.rects.append((a, b, max(c, a + 1), max(d, b + 1)))     # at least a pixel

    def strip(self, y0, lines):
        lines = min(lines, self.height - y0)
        out = np.full((lines, self.width, 3), 255, np.uint8)
        a, b = max(y0, self.my), min(y0 + lines, self.my + self.source.height)
        if a < b:
            out[a - y0:b - y0, self.mx:self.mx + self.source.width] = self.source.strip(a - self.my, b - a)
        for x0, r0, x1, r1 in self.rects:
            r0, r1 = max(r0, y0), min(r1, y0 + lines)
            if r0 < r1:
                out[r0 - y0:r1 - y0, max(x0, 0):x1] = 0
        return out

    def close(self):
        self.source.close()


def wrap(source, style, xdpi, ydpi, size_mm=None, gap_mm=None):
    """The source with `style` marks around it, or the source itself for "None"."""
    check(style, size_mm, gap_mm)
    if style == "None":
        return source
    size = SIZE[style] if size_mm is None else size_mm
    gap = GAP if gap_mm is None else gap_mm
    return MarkedSource(source, style, xdpi, ydpi, size, gap)


def describe(style, width_mm, height_mm, size_mm=None, gap_mm=None):
    """What to set in the cutting software, in one line; "" without marks."""
    check(style, size_mm, gap_mm)
    if style == "None":
        return ""
    size = SIZE[style] if size_mm is None else size_mm
    gap = GAP if gap_mm is None else gap_mm
    border = gap + margin(style, size)
    what = {"Corners": f"corner marks with {size:g} mm arms, {LINE['Corners']:g} mm thick",
            "Silhouette": f"Silhouette marks: a {SQUARE:g} mm square and corners with {size:g} mm arms",
            "Summa": f"Summa squares of {size:g} mm",
            "Crop": f"crop marks of {size:g} mm"}[style]
    if style == "Summa":
        apart = f"outer edges of the squares {width_mm + 2 * (gap + size):.1f} mm apart across"
    else:
        apart = f"marks {width_mm + 2 * gap:.1f} x {height_mm + 2 * gap:.1f} mm apart (outer corners)"
    return (f"{what}, {gap:g} mm from the design; {apart}; "
            f"the design starts {border:.1f} mm from the left and the top of the page")
