# SPDX-License-Identifier: LGPL-2.1-or-later
"""Tests for the ink test: the sheet with every ink setting in steps."""
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from xhg import ink, inktest, raster           # noqa: E402

T = inktest


def test_each_patch_has_the_ink_of_its_number():
    table = np.zeros((17, 17, 17, 4, 3), np.float32)
    table[:] = (0, 0, 0), (0.2, 0.1, 0.4), (0, 0.5, 0.5), (0, 1, 0)           # every colour the same C, M, Y
    table[0, 0, 0] = (0, 0, 1), (0, 0, 0), (0, 0, 0), (0, 0, 0)               # black
    sheet = T.make(table, 720, "test")
    assert sheet.rich_black_done and (sheet.width, sheet.height) == (
        round(T.WIDTH / 25.4 * 360), round(T.HEIGHT / 25.4 * 720))
    values = raster.planes(sheet)
    drops = sum(np.r_[0, ink.DROPS[c]][values[c]] for c in range(4))
    top = T.MARGIN + T.TEXT + T.GAP
    for label, colour, name, steps in T.ROWS:
        shares = table[0, 0, 0] if colour == (0, 0, 0) else table[-1, 0, 0]
        for i, value in enumerate(steps):
            left = T.MARGIN + i * (T.PATCH_W + T.GAP)
            y0, x0 = (top + T.TEXT + 1) / 25.4 * 720, (left + 1) / 25.4 * 360
            block = drops[round(y0):round(y0 + 10 / 25.4 * 720), round(x0):round(x0 + 13 / 25.4 * 360)]
            want = ink.per_pixel(shares[None], T.settings(name, value)).sum()
            assert abs(block.mean() - want) < 0.05, (label, value)
        top += T.PATCH_H + 2 * T.TEXT + 2 * T.GAP
