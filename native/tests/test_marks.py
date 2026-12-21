# SPDX-License-Identifier: LGPL-2.1-or-later
"""Tests for the marks around a design: registration marks for a cutting plotter, or crop
marks to trim by hand. Nothing is printed."""
import os
import sys

import numpy as np
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from xhg import marks                      # noqa: E402
from xhg.sources import ArraySource        # noqa: E402

XDPI, YDPI = 360, 720


def design(width_mm=40, height_mm=30, colour=(200, 0, 0)):
    w, h = round(width_mm / 25.4 * XDPI), round(height_mm / 25.4 * YDPI)
    return ArraySource(np.full((h, w, 3), colour, np.uint8))


def px(x_mm, y_mm):
    return round(y_mm / 25.4 * YDPI), round(x_mm / 25.4 * XDPI)


def page(src):
    return src.strip(0, src.height)


def black(img, x_mm, y_mm):
    y, x = px(x_mm, y_mm)
    return bool((img[y, x] == 0).all())


def test_no_marks_leaves_the_design_alone():
    src = design()
    assert marks.wrap(src, "None", XDPI, YDPI) is src


def test_every_style_has_a_choice_and_a_label():
    assert list(marks.STYLES)[0] == "None"
    assert set(marks.STYLES) == {"None", "Corners", "Silhouette", "Summa", "Crop"}
    assert all(label for label in marks.STYLES.values())


def test_corner_marks_sit_around_the_design():
    # four L-shaped marks, 10 mm arms, 5 mm from the design; the design moves 15 mm in
    inner = design()
    src = marks.wrap(inner, "Corners", XDPI, YDPI, size_mm=10, gap_mm=5)
    assert (src.width, src.height) == (inner.width + 2 * px(15, 0)[1], inner.height + 2 * px(0, 15)[0])
    img = page(src)
    y, x = px(15, 15)
    assert (img[y, x] == (200, 0, 0)).all() and (img[y - 2, x - 2] == 255).all()
    # the outer corner of each L lies 5 mm off the design's corner, its arms run along the edges
    for cx, cy, dx, dy in ((10, 10, 1, 1), (60, 10, -1, 1), (10, 50, 1, -1), (60, 50, -1, -1)):
        assert black(img, cx + dx * 0.2, cy + dy * 0.2)
        assert black(img, cx + dx * 9.5, cy + dy * 0.2) and black(img, cx + dx * 0.2, cy + dy * 9.5)
        assert not black(img, cx + dx * 10.5, cy + dy * 0.2)
        assert not black(img, cx + dx * 3, cy + dy * 3)            # an L, not a square


def test_silhouette_has_a_square_and_two_corners():
    inner = design()
    src = marks.wrap(inner, "Silhouette", XDPI, YDPI, size_mm=20, gap_mm=5)
    img = page(src)
    m = 25                                          # gap + arm
    assert (src.width, src.height) == (inner.width + 2 * px(m, 0)[1], inner.height + 2 * px(0, m)[0])
    assert black(img, m - 5 - 2.5, m - 5 - 2.5)                      # the 5 mm square, top left
    assert black(img, m + 40 + 5 - 10, m - 5 + 0.2)                  # top right: an L
    assert black(img, m - 5 + 0.2, m + 30 + 5 - 10)                  # bottom left: an L
    assert not (img[px(0, m + 30 + 1)[0]:, px(m + 40 + 1, 0)[1]:] == 0).any()    # bottom right: none


def test_summa_squares_at_the_corners_and_along_long_sides():
    src = marks.wrap(design(40, 800), "Summa", XDPI, YDPI, size_mm=3, gap_mm=5)
    img = page(src)
    m = 8
    for cx in (m - 5 - 1.5, m + 40 + 5 + 1.5):
        ys = [y for y in np.arange(0, 800 + 2 * m, 0.5) if black(img, cx, y)]
        runs = [ys[0]] + [b for a, b in zip(ys, ys[1:]) if b - a > 1]     # where each square starts
        assert len(runs) == 4 and runs[0] == pytest.approx(m - 5 - 3, abs=0.6)
        steps = np.diff(runs)
        assert steps.max() <= marks.SUMMA_SPACING and steps.max() - steps.min() < 1


def test_crop_marks_stay_off_the_design():
    src = marks.wrap(design(), "Crop", XDPI, YDPI, size_mm=5, gap_mm=3)
    img = page(src)
    y0, x0 = px(8, 8)
    y1, x1 = px(48, 38)
    assert not (img[y0:y1, x0:x1] == 0).all(axis=-1).any()
    assert black(img, 8, 2) and black(img, 2, 8)        # lines on the edges' extensions


def test_bands_give_the_same_page():
    src = marks.wrap(design(), "Corners", XDPI, YDPI)
    whole = page(src)
    bands = np.concatenate([src.strip(y, 97) for y in range(0, src.height, 97)])
    assert (bands == whole).all()


def test_it_says_what_to_set_in_the_cutting_software():
    text = marks.describe("Corners", 40, 30, size_mm=10, gap_mm=5)
    assert "50.0 x 40.0 mm" in text and "15.0 mm" in text
    assert marks.describe("None", 40, 30) == ""


def test_unknown_style_or_size_is_refused():
    with pytest.raises(marks.MarkError):
        marks.wrap(design(), "Roland", XDPI, YDPI)
    with pytest.raises(marks.MarkError):
        marks.wrap(design(), "Corners", XDPI, YDPI, size_mm=0)


def test_thin_lines_keep_at_least_a_pixel():
    rgb = np.full((40, 60, 3), 200, np.uint8)
    src = marks.wrap(ArraySource(rgb), "Crop", 72, 72)          # 0.25 mm is less than a pixel here
    assert (src.strip(0, src.height) == 0).all(axis=-1).sum() > 0
