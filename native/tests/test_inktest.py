# SPDX-License-Identifier: LGPL-2.1-or-later
"""Tests for the ink test: the sheet with every ink setting in steps."""
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from xhg import ink, inktest, raster, rip      # noqa: E402
from xhg.ink import Ink                        # noqa: E402
from xhg.media import Medium                   # noqa: E402

T = inktest
STEPS = [1, 0.9, 0.8, 0.7, 0.6, 0.5, 0.4, 0.3, 0.2, 0.1, 0]
LIMITS = [0, 10, 9, 8, 7, 6, 5, 4, 3, 2, 1]
BLACK, BLUE, RED, DARK_RED = (0, 0, 0), (0, 0, 255), (255, 0, 0), (85, 5, 5)
MEDIUM = Medium("Wool", 2, black=0.5, limit=5, deep_black=True)


def table():
    out = np.zeros((17, 17, 17, 4, 3), np.float32)
    out[:] = (0, 0, 0), (0.2, 0.1, 0.4), (0, 0.5, 0.5), (0, 1, 0)             # every colour the same C, M, Y
    out[0, 0, 0] = (0, 0, 1), (0, 0, 0), (0, 0, 0), (0, 0, 0)                 # black
    return out


def test_the_number_under_a_patch_is_its_setting(monkeypatch):
    monkeypatch.setenv("LANGUAGE", "en")
    seen, text, values = [], T._text, rip.raster_values
    monkeypatch.setattr(T, "_text", lambda words, ydpi: seen.append(words) or text(words, ydpi))

    def record(rgb, y0, table, thresholds, deep_black=None, ink=None, rich_black=True):
        seen.append((tuple(int(v) for v in rgb[0, 0]), ink, deep_black))
        return values(rgb, y0, table, thresholds, deep_black, ink, rich_black)
    monkeypatch.setattr(rip, "raster_values", record)
    T.make(table(), 720, "title", MEDIUM)
    want = ["title"]
    for label, colour, steps, setting in (
            ("Colour under pure black", BLACK, STEPS, lambda n: Ink(black=n)),
            ("Black ink (K), without colour under it", BLACK, STEPS[:-1], lambda n: Ink(k=n, black=0)),
            ("Cyan ink (C)", BLUE, STEPS, lambda n: Ink(c=n)),
            ("Magenta ink (M)", RED, STEPS, lambda n: Ink(m=n)),
            ("Yellow ink (Y)", RED, STEPS, lambda n: Ink(y=n)),
            ("Most drops a pixel, on black", BLACK, LIMITS, lambda n: Ink(limit=n)),
            ("Most drops a pixel, on dark red", DARK_RED, LIMITS, lambda n: Ink(limit=n))):
        want.append(label)
        for n in steps:
            want += [(colour, setting(n), None), "no limit" if steps is LIMITS and n == 0 else f"{n:g}"]
    want.append("This medium: Intensity 2, black 0.5, limit 5, deep black")
    want += [(colour, Ink(black=0.5, limit=5), 64) for colour in T.CHECK]
    assert seen == want and BLACK in T.CHECK and DARK_RED in T.CHECK


def test_the_patches_have_the_ink():
    sheet = T.make(table(), 720, "test", MEDIUM)
    assert sheet.rich_black_done and (sheet.width, sheet.height) == (
        round(T.WIDTH / 25.4 * 360), round(T.HEIGHT / 25.4 * 720))
    values = raster.planes(sheet)
    drops = sum(np.r_[0, ink.DROPS[c]][values[c]] for c in range(4))

    def patch(row, i):
        top = T.MARGIN + T.TEXT + T.GAP + row * (T.PATCH_H + 2 * T.TEXT + 2 * T.GAP) + T.TEXT + 1
        left = T.MARGIN + i * (T.PATCH_W + T.GAP) + 1
        return drops[round(top / 25.4 * 720):round((top + 10) / 25.4 * 720),
                     round(left / 25.4 * 360):round((left + 13) / 25.4 * 360)].mean()
    for row, i, want in ((0, 0, 8), (0, 5, 5), (0, 10, 2), (1, 0, 2), (1, 5, 1), (5, 0, 8), (5, 7, 4), (5, 10, 1),
                         (7, 0, 5), (7, 6, 5)):              # the last row: black and red at the limit of 5
        assert abs(patch(row, i) - want) < 0.05, (row, i)
