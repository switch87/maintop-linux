# SPDX-License-Identifier: LGPL-2.1-or-later
"""Tests for the RIP: image -> raster with the colours of a colour table."""
import os
import sys

import numpy as np
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from xhg import chart, raster, rip        # noqa: E402
from xhg.convert import convert           # noqa: E402

THRESHOLDS = np.random.default_rng(9).permutation(64 * 64).reshape(64, 64).astype(np.float32)
THRESHOLDS = (THRESHOLDS + 0.5) / (64 * 64)


def random_table(seed=4):
    t = np.random.default_rng(seed).random((17, 17, 17, 4, 3)).astype(np.float32)
    t /= t.sum(axis=-1, keepdims=True) * 1.25          # shares of 1, 2 and 3 add up to 0.8
    t[-1, -1, -1] = 0                                   # white: no ink
    return t


def test_lookup_returns_the_table_at_grid_points():
    table = random_table()
    rgb = np.array([[[0, 0, 0], [16, 240, 255], [255, 255, 255]]], np.uint8)
    got = rip.lookup(rgb, table)
    assert np.allclose(got[0, 0], table[0, 0, 0])
    assert np.allclose(got[0, 1], table[1, 15, 16])
    assert np.allclose(got[0, 2], 0)


def test_lookup_blends_between_grid_points():
    table = random_table()
    got = rip.lookup(np.array([[[8, 0, 232]]], np.uint8), table)     # halfway in R and in B
    want = (table[0, 0, 14] + table[0, 0, 15] + table[1, 0, 14] + table[1, 0, 15]) / 4
    assert np.allclose(got[0, 0], want, atol=1e-6)


def test_screen_gives_the_requested_shares():
    shares = np.zeros((256, 256, 4, 3), np.float32)
    shares[..., :, 0], shares[..., :, 1], shares[..., :, 2] = 0.2, 0.1, 0.3
    shares[..., 2, :] = (0.05, 0.6, 0.0)
    values = rip.screen(shares, 0, THRESHOLDS)
    for c in range(4):
        for level in (1, 2, 3):
            assert abs((values[c] == level).mean() - shares[0, 0, c, level - 1]) < 0.01


def test_white_gives_no_ink():
    r = rip.rip(np.full((40, 30, 3), 255, np.uint8), random_table(), 720, THRESHOLDS)
    assert all(line is None for line in r.lines())


def test_same_image_same_raster():
    rgb = np.random.default_rng(5).integers(0, 256, (50, 33, 3), dtype=np.uint8)
    a = rip.rip(rgb, random_table(), 1080, THRESHOLDS)
    b = rip.rip(rgb, random_table(), 1080, THRESHOLDS)
    assert (a.width, a.height, a.ydpi) == (33, 50, 1080)
    assert (a.data == b.data).all()


def test_load_image_lays_transparency_on_white_and_resizes(tmp_path):
    from PIL import Image
    img = Image.new("RGBA", (100, 50), (255, 0, 0, 255))
    img.paste((0, 0, 0, 0), (0, 0, 50, 50))             # left half transparent black
    img.save(tmp_path / "a.png")
    rgb = rip.load_image(tmp_path / "a.png", 25.4, 720)
    assert rgb.shape == (360, 360, 3)                   # 1 inch wide; 0.5 inch at 720 lines per inch
    assert rgb[180, 20].tolist() == [255, 255, 255] and rgb[180, 340].tolist() == [255, 0, 0]


def test_rip_then_convert_gives_a_job():
    rgb = np.full((200, 60, 3), 255, np.uint8)
    rgb[50:150, 10:50] = (40, 40, 40)
    table = random_table()
    job = convert(rip.rip(rgb, table, 720, THRESHOLDS))
    assert job.passes and sum(len(d) for _, d in job.passes) > 0


@pytest.mark.skipif(not os.environ.get("XHG_RIP_CHECK"),
                    reason="set XHG_RIP_CHECK=IMAGE:WIDTH_MM:SPOOL.mrl:TABLE.npz (MainTop's raster of IMAGE)")
def test_ink_like_maintop():
    image, width_mm, spool, table_path = os.environ["XHG_RIP_CHECK"].split(":")
    from xhg.mrl import MrlFile
    table, ydpi = chart.load_table(table_path)
    theirs = raster.planes(MrlFile.load(spool)).astype(np.float32)
    ours = raster.planes(rip.rip(rip.load_image(image, float(width_mm), ydpi), table, ydpi)).astype(np.float32)

    def crop(v):
        ys, xs = np.nonzero(v.any(axis=0))
        return v[:, ys.min():ys.max() + 1, xs.min():xs.max() + 1]

    theirs, ours = crop(theirs), crop(ours)
    h, w = min(theirs.shape[1], ours.shape[1]), min(theirs.shape[2], ours.shape[2])
    by, bx = round(ydpi / 25.4), round(360 / 25.4)          # blocks of 1 x 1 mm

    def blocks(v):
        v = v[:, :h // by * by, :w // bx * bx]
        return v.reshape(4, h // by, by, w // bx, bx).mean(axis=(2, 4)) / 3

    assert np.abs(blocks(theirs) - blocks(ours)).mean() < 0.05
