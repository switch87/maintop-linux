# SPDX-License-Identifier: LGPL-2.1-or-later
"""Tests for Raster: the RIP's output, read like a MainTop spool file."""
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from xhg import raster                     # noqa: E402
from xhg.mrl import MrlFile                # noqa: E402


def test_pack_first_pixel_in_the_high_bits():
    assert raster.pack(np.array([[0, 1, 2, 3, 3]], np.uint8)).tolist() == [[0x1B, 0xC0]]


def test_planes_unpacks_what_pack_packed():
    values = np.random.default_rng(1).integers(0, 4, (4, 3, 9), dtype=np.uint8)
    r = raster.Raster(np.stack([raster.pack(v) for v in values]), 9, 720)
    assert (raster.planes(r) == values).all()


def test_raster_reads_like_a_spool_file():
    values = np.zeros((4, 3, 9), np.uint8)
    values[2, 1, 4] = 3
    r = raster.Raster(np.stack([raster.pack(v) for v in values]), 9, 1080)
    assert (r.xdpi, r.ydpi, r.colours, r.width, r.height, r.bytes_per_plane) == (360, 1080, 4, 9, 3, 3)
    lines = r.lines()
    assert lines[0] is None and lines[2] is None
    assert lines[1][2] == bytes([0, 0xC0, 0])


def test_saved_raster_is_a_valid_spool_file(tmp_path):
    values = np.random.default_rng(2).integers(0, 4, (4, 5, 11), dtype=np.uint8)
    values[:, 3] = 0
    r = raster.Raster(np.stack([raster.pack(v) for v in values]), 11, 720)
    path = tmp_path / "r.mrl"
    r.save(path)
    f = MrlFile.load(path)
    assert (f.width, f.height, f.xdpi, f.ydpi, f.colours) == (11, 5, 360, 720, 4)
    assert f.lines() == r.lines()


def test_raster_at_720_across_says_so_in_its_header():
    values = np.random.default_rng(3).integers(0, 4, (4, 5, 22), dtype=np.uint8)
    r = raster.Raster(np.stack([raster.pack(v) for v in values]), 22, 1080, xdpi=720)
    assert (r.xdpi, r.ydpi, r.width, r.bytes_per_plane) == (720, 1080, 22, 6)
    f = MrlFile(r.to_bytes())
    assert (f.width, f.height, f.xdpi, f.ydpi) == (22, 5, 720, 1080)
    assert f.lines() == r.lines()
