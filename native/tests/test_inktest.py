# SPDX-License-Identifier: LGPL-2.1-or-later
"""Tests for the ink test: the sheet with every ink setting in steps."""
import os
import sys
from collections import Counter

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
    monkeypatch.setattr(T, "_text", lambda words, *dpi: seen.append(words) or text(words, *dpi))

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
    want += ["Small text, black on white and white on black, with the settings of this medium",
             ((255, 255, 255), Ink(black=0.5, limit=5), 64)]
    assert seen == want and BLACK in T.CHECK and DARK_RED in T.CHECK


def test_the_patches_have_the_ink():
    sheet = T.make(table(), 720, "test", MEDIUM)
    assert sheet.rich_black_done and (sheet.width, sheet.height) == (
        round(T.WIDTH / 25.4 * 360), round(T.HEIGHT / 25.4 * 720))
    values = raster.planes(sheet)
    drops = sum(np.r_[0, ink.DROPS[c]][values[c]] for c in range(4))

    def patch(row, i):
        top = T.MARGIN + T.TEXT + T.GAP + row * T.ROW + T.TEXT + 1
        left = T.MARGIN + i * (T.PATCH_W + T.GAP) + 1
        return drops[round(top / 25.4 * 720):round((top + 7) / 25.4 * 720),
                     round(left / 25.4 * 360):round((left + 13) / 25.4 * 360)].mean()
    for row, i, want in ((0, 0, 8), (0, 5, 5), (0, 10, 2), (1, 0, 2), (1, 5, 1), (5, 0, 8), (5, 7, 4), (5, 10, 1),
                         (7, 0, 5), (7, 6, 5)):              # the last row: black and red at the limit of 5
        assert abs(patch(row, i) - want) < 0.05, (row, i)


def graded():
    """Like table(), but lighter colours get less ink, down to none on white, as in MainTop."""
    level = np.linspace(1, 0, 17)
    dark = (level[:, None, None] + level[None, :, None] + level[None, None, :]) / 3
    return table() * dark[..., None, None]


def drops_of(sheet):
    values = raster.planes(sheet)
    return sum(np.r_[0, ink.DROPS[c]][values[c]] for c in range(4))


def area(drops, top, left, height, width, ydpi=720):
    return drops[round(top / 25.4 * ydpi):round((top + height) / 25.4 * ydpi),
                 round(left / 25.4 * 360):round((left + width) / 25.4 * 360)]


def test_small_text_in_and_under_every_patch():
    ydpi = 720
    drops = drops_of(T.make(graded(), ydpi, "test", MEDIUM))

    def x(mm):
        return round(mm / 25.4 * 360)

    def y(mm):
        return round(mm / 25.4 * ydpi)
    first = T.MARGIN + T.TEXT + T.GAP + T.TEXT
    rows = [(first + r * T.ROW, len(steps)) for r, (*_, steps) in enumerate(T.ROWS)]
    rows.append((first + len(T.ROWS) * T.ROW, len(T.CHECK)))           # this medium
    for top, count in rows:
        for i in range(count):
            left = T.MARGIN + i * (T.PATCH_W + T.GAP)
            solid = drops[y(top):y(top) + y(T.PATCH_H - T.INSIDE), x(left):x(left) + x(T.PATCH_W)].mean()
            for start, white in ((T.PATCH_H - T.INSIDE, True), (T.PATCH_H + T.PAD, False)):
                for pt in T.SMALL:
                    cover = T._coverage(f"{pt} pt {T.SHORT}", pt, ydpi)
                    y0, x0 = y(top) + y(start), x(left) + x(T.PAD)
                    got = drops[y0:y0 + cover.shape[0], x0:x0 + cover.shape[1]]
                    if white:                       # paper white where the letters are, ink around
                        assert (got[cover > 0.998] == 0).all() and (cover > 0.998).any(), (top, i, pt)
                        assert abs(got[cover == 0].mean() - solid) < 0.15 * solid + 0.1, (top, i, pt)
                    else:                           # the patch's ink where the letters are, white around
                        assert (got[cover == 0] == 0).all(), (top, i, pt)
                        assert got[cover > 0.5].mean() > 0.3 * solid, (top, i, pt)
                    start += T.line(pt)


def test_black_small_text_at_the_bottom_on_white_and_on_black():
    drops = drops_of(T.make(graded(), 720, "test", MEDIUM))
    top, half = T.HEIGHT - T.MARGIN - T.BLOCK, (T.WIDTH - 2 * T.MARGIN - T.GAP) / 2
    on_white = area(drops, top, T.MARGIN, T.BLOCK, half)
    on_black = area(drops, top, T.MARGIN + half + T.GAP, T.BLOCK, half)
    assert 0.02 < (on_white > 0).mean() < 0.4 and 0.02 < (on_black == 0).mean() < 0.4
    for pt, line in zip(T.SIZES, np.cumsum([0, *map(T.line, T.SIZES)])):       # every size has its line
        strip = area(drops, top + T.PAD + line, T.MARGIN, T.line(pt), half)
        assert (strip > 0).mean() > 0.02, pt


def test_the_small_text_sizes(monkeypatch):
    seen, coverage = [], T._coverage
    monkeypatch.setattr(T, "_coverage", lambda text, pt, *dpi: seen.append((text, pt)) or coverage(text, pt, *dpi))
    T.make(table(), 720, "test", MEDIUM)
    patches = sum(len(steps) for *_, steps in T.ROWS) + len(T.CHECK)
    want = Counter({(f"{pt} pt Hamburgefonts", pt): 2 * patches for pt in (3, 2)})
    want.update({(f"{pt:g} pt Hamburgefonts 0123456789", pt): 2 for pt in (1.5, 2, 3, 4, 6, 8)})
    assert Counter(seen) == want


def test_the_small_text_fits_and_has_soft_edges():
    half = (T.WIDTH - 2 * T.MARGIN - T.GAP) / 2
    for size, text, room in [(pt, T.SHORT, T.PATCH_W) for pt in T.SMALL] + [(pt, T.SAMPLE, half) for pt in T.SIZES]:
        for ydpi in (720, 1080):
            cover = T._coverage(f"{size:g} pt {text}", size, ydpi)
            assert cover.shape[0] == round(T.line(size) / 25.4 * ydpi), (size, ydpi)
            assert cover.shape[1] <= round((room - 2 * T.PAD) / 25.4 * 360), (size, ydpi)
    cover = T._coverage("2 pt Hamburgefonts", 2, 1080)
    assert cover.min() == 0 and cover.max() > 0.9 and ((cover > 0.05) & (cover < 0.95)).any()


def test_the_texts_at_720_across_are_as_wide_in_mm():
    half = (T.WIDTH - 2 * T.MARGIN - T.GAP) / 2
    for size, text, room in [(pt, T.SHORT, T.PATCH_W) for pt in T.SMALL] + [(pt, T.SAMPLE, half) for pt in T.SIZES]:
        for ydpi in (360, 720, 1440):
            narrow = T._coverage(f"{size:g} pt {text}", size, ydpi)
            cover = T._coverage(f"{size:g} pt {text}", size, ydpi, xdpi=720)
            assert cover.shape[0] == narrow.shape[0] == round(T.line(size) / 25.4 * ydpi), (size, ydpi)
            assert abs(cover.shape[1] - 2 * narrow.shape[1]) <= 1, (size, ydpi)
            assert cover.shape[1] <= round((room - 2 * T.PAD) / 25.4 * 720), (size, ydpi)
    for label in (T.ROWS[1][0], T.SMALL_LABEL):
        narrow, wide = T._text(label, 720), T._text(label, 720, xdpi=720)
        assert wide.shape[0] == narrow.shape[0] and abs(wide.shape[1] - 2 * narrow.shape[1]) <= 1, label


def test_the_sheet_at_720_across_has_the_same_size_in_mm():
    ydpi, xdpi = 720, 720                       # at 360 lines, 2 pt text covers no pixel fully
    sheet = T.make(graded(), ydpi, "test", MEDIUM, xdpi=xdpi)
    assert (sheet.xdpi, sheet.ydpi, sheet.width, sheet.height) == (
        720, 720, round(T.WIDTH / 25.4 * 720), round(T.HEIGHT / 25.4 * 720))
    values = raster.planes(sheet)

    def x(mm):
        return round(mm / 25.4 * xdpi)

    def y(mm):
        return round(mm / 25.4 * ydpi)
    for top, left, _ in places()[::5]:          # every row, left to right; all patches would take long
        area = values[:, y(top):y(top) + y(T.PATCH_H + T.UNDER), x(left):x(left) + x(T.PATCH_W)]
        drops = sum(np.r_[0, ink.DROPS[c]][area[c]] for c in range(4))          # the patch and under it
        solid = drops[:y(T.PATCH_H - T.INSIDE)].mean()
        for start, white in ((T.PATCH_H - T.INSIDE, True), (T.PATCH_H + T.PAD, False)):
            for pt in T.SMALL:
                cover = T._coverage(f"{pt} pt {T.SHORT}", pt, ydpi, xdpi=xdpi)
                got = drops[y(start):y(start) + cover.shape[0], x(T.PAD):x(T.PAD) + cover.shape[1]]
                if white:                           # paper white where the letters are, ink around
                    assert (got[cover > 0.998] == 0).all() and (cover > 0.998).any(), (top, left, pt)
                    assert abs(got[cover == 0].mean() - solid) < 0.15 * solid + 0.1, (top, left, pt)
                else:                               # the patch's ink where the letters are, white around
                    assert (got[cover == 0] == 0).all(), (top, left, pt)
                    assert got[cover > 0.5].mean() > 0.3 * solid, (top, left, pt)
                start += T.line(pt)


def test_the_sheet_still_fits_on_a4():
    assert T.WIDTH < 210 and T.HEIGHT < 297 - 30         # about 30 mm of the paper lies before the origin


def places(ydpi=720):
    """Every patch as (top, left) in mm, with the name of its setting (None in the last row)."""
    first = T.MARGIN + T.TEXT + T.GAP + T.TEXT
    out = [(first + r * T.ROW, T.MARGIN + i * (T.PATCH_W + T.GAP), name)
           for r, (_, _, name, steps) in enumerate(T.ROWS) for i in range(len(steps))]
    return out + [(first + len(T.ROWS) * T.ROW, T.MARGIN + i * (T.PATCH_W + T.GAP), None)
                  for i in range(len(T.CHECK))]


def test_the_text_under_a_patch_has_only_the_inks_of_the_patch():
    values = raster.planes(T.make(graded(), 720, "test", MEDIUM))

    def x(mm):
        return round(mm / 25.4 * 360)

    def y(mm):
        return round(mm / 25.4 * 720)
    for top, left, name in places():
        if name not in ("black", "k", "c", "m", "y"):        # a limit also lets the soft edges keep C, M, Y
            continue
        solid = values[:, y(top):y(top) + y(T.PATCH_H - T.INSIDE), x(left):x(left) + x(T.PATCH_W)]
        under = values[:, y(top) + y(T.PATCH_H):y(top) + y(T.PATCH_H + T.UNDER), x(left):x(left) + x(T.PATCH_W)]
        inks = {c for c in range(4) if solid[c].any()}
        assert {c for c in range(4) if under[c].any()} <= inks, (top, left, name)


def test_the_rows_of_black_have_small_text_with_hard_edges(monkeypatch):
    # soft edges are greys, which "colour under pure black" and black ink leave alone
    colours, values = [], rip.raster_values
    monkeypatch.setattr(rip, "raster_values", lambda rgb, *a, **k: colours.append(
        len(np.unique(rgb.reshape(-1, 3), axis=0))) or values(rgb, *a, **k))
    T.make(graded(), 720, "test", MEDIUM)
    names = [name for _, _, name, steps in T.ROWS for _ in steps]
    assert [n == 2 for n in colours[:len(names)]] == [name in ("black", "k") for name in names]
    assert min(colours[len(names):]) > 2                     # this medium: soft, as a real design


def test_the_white_text_on_black_at_the_bottom_gets_no_ink():
    values = raster.planes(T.make(graded(), 720, "test", MEDIUM))

    def x(mm):
        return round(mm / 25.4 * 360)

    def y(mm):
        return round(mm / 25.4 * 720)
    half, top, start = (T.WIDTH - 2 * T.MARGIN - T.GAP) / 2, T.HEIGHT - T.MARGIN - T.BLOCK, T.PAD
    for pt in T.SIZES:
        cover = T._coverage(f"{pt:g} pt {T.SAMPLE}", pt, 720)
        y0, x0 = y(top) + y(start), x(T.MARGIN) + x(half + T.GAP + T.PAD)
        got = values[:, y0:y0 + cover.shape[0], x0:x0 + cover.shape[1]]
        assert (cover > 0.998).any() and not got[:, cover > 0.998].any(), pt       # paper white in the letters
        assert (got[:, cover == 0].sum(axis=0) > 0).mean() > 0.5, pt              # black around them
        start += T.line(pt)


def test_the_small_text_is_not_cut_off():
    for pt in sorted(set(T.SMALL + T.SIZES)):
        for ydpi in (720, 1080):
            cover = T._coverage(f"{pt:g} pt Hamburgefonts gjpqy", pt, ydpi)
            assert cover[0].max() < 0.05 and cover[-1].max() < 0.05, (pt, ydpi)
