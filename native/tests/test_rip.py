# SPDX-License-Identifier: LGPL-2.1-or-later
"""Tests for the RIP: image -> raster with the colours of a colour table."""
import os
import sys
import threading

import numpy as np
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from xhg import chart, raster, rip, sources   # noqa: E402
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
    shares = np.zeros((1, 4, 3), np.float32)
    shares[..., :, 0], shares[..., :, 1], shares[..., :, 2] = 0.2, 0.1, 0.3
    shares[..., 2, :] = (0.05, 0.6, 0.0)
    values = rip.screen(np.zeros((256, 256), int), 0, THRESHOLDS, shares)
    for c in range(4):
        for level in (1, 2, 3):
            assert abs((values[c] == level).mean() - shares[0, c, level - 1]) < 0.01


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


def test_load_image_at_720_across_has_twice_the_columns(tmp_path):
    from PIL import Image
    img = Image.new("RGB", (100, 50), (255, 0, 0))
    img.paste((255, 255, 255), (0, 0, 50, 50))          # left half white
    img.save(tmp_path / "a.png")
    rgb = rip.load_image(tmp_path / "a.png", 25.4, 720, xdpi=720)
    assert rgb.shape == (360, 720, 3)                   # 1 inch at 720 dpi across, 0.5 inch at 720 down
    assert rgb[180, 300].tolist() == [255, 255, 255] and rgb[180, 420].tolist() == [255, 0, 0]


def test_rip_and_stream_raster_at_720_across():
    rgb = np.random.default_rng(8).integers(0, 256, (600, 50, 3), dtype=np.uint8)
    table = random_table()
    whole = rip.rip(rgb, table, 1080, THRESHOLDS, xdpi=720)
    s = rip.StreamRaster(sources.ArraySource(rgb), table, 1080, THRESHOLDS, xdpi=720)
    made = s.to_raster()
    assert (whole.xdpi, s.xdpi, made.xdpi) == (720, 720, 720)
    assert (whole.width, s.width, whole.ydpi, s.ydpi) == (50, 50, 1080, 1080)
    assert s.lines() == whole.lines() == rip.rip(rgb, table, 1080, THRESHOLDS).lines()   # the same pixels
    s.close()
    from xhg.mrl import MrlFile
    assert (MrlFile(whole.to_bytes()).xdpi, MrlFile(made.to_bytes()).xdpi) == (720, 720)


def test_rip_then_convert_gives_a_job():
    rgb = np.full((200, 60, 3), 255, np.uint8)
    rgb[50:150, 10:50] = (40, 40, 40)
    table = random_table()
    job = convert(rip.rip(rgb, table, 720, THRESHOLDS))
    assert job.passes and sum(len(d) for _, d in job.passes) > 0


def test_deep_black_gives_full_black_ink():
    table = random_table()
    rgb = np.full((20, 3, 3), 255, np.uint8)
    rgb[:, 0] = (10, 20, 64)                            # all at most 64
    rgb[:, 1] = (10, 20, 65)                            # one channel above
    deep = raster.planes(rip.rip(rgb, table, 720, THRESHOLDS, deep_black=64))
    plain = raster.planes(rip.rip(rgb, table, 720, THRESHOLDS))
    assert (deep[0, :, 0] == 3).all()
    assert (deep[1:] == plain[1:]).all()                # C, M and Y as the table says
    assert (deep[:, :, 1:] == plain[:, :, 1:]).all()    # above the threshold: untouched


def test_stream_raster_gives_the_same_lines():
    rgb = np.random.default_rng(6).integers(0, 256, (700, 40, 3), dtype=np.uint8)
    table = random_table()
    whole = rip.rip(rgb, table, 720, THRESHOLDS)
    s = rip.StreamRaster(sources.ArraySource(rgb), table, 720, THRESHOLDS)
    assert (s.width, s.height, s.bytes_per_plane) == (40, 700, 10)
    assert s.lines() == whole.lines()
    assert (s.to_raster().data == whole.data).all()


class CountingSource(sources.ArraySource):
    """An array source that counts which bands are asked of it."""

    def __init__(self, rgb):
        super().__init__(rgb)
        self.asked = []

    def strip(self, y0, lines):
        self.asked.append(y0)
        return super().strip(y0, lines)


def test_stream_raster_makes_each_band_once():
    # convert reads every pass's lines over a window of about 720 (or 1080) lines, and each
    # pass a different set of lines in that window: no band may be made twice
    from xhg.convert import stream
    for ydpi in (720, 1080):
        rgb = np.full((3000, 20, 3), 255, np.uint8)
        rgb[::7, 5] = 0
        source = CountingSource(rgb)
        list(stream(rip.StreamRaster(source, random_table(), ydpi, THRESHOLDS)).passes)
        assert sorted(source.asked) == list(range(0, 3000, rip.BAND))


def test_raster_block_looks_each_colour_up_once_per_strip(monkeypatch):
    # looking every pixel up took 9/10 of the time, and the printer had to wait for it
    colours = np.array([(255, 255, 255), (230, 0, 30), (0, 200, 100), (3, 2, 1)], np.uint8)
    rgb = colours[np.random.default_rng(5).integers(0, 4, (2 * rip.STRIP, 40))]
    table, asked, lookup = random_table(), [], rip.lookup
    every = np.arange(rgb.shape[0] * rgb.shape[1]).reshape(rgb.shape[:2])          # a colour a pixel
    want = np.stack([rip.pack(v) for v in rip.screen(every, 0, THRESHOLDS, lookup(rgb.reshape(-1, 3), table))])
    monkeypatch.setattr(rip, "lookup", lambda c, t: asked.append(len(c)) or lookup(c, t))
    assert np.array_equal(rip.raster_block(rgb, 0, table, THRESHOLDS), want)
    assert asked == [4, 4]


class SlowSource(CountingSource):
    """A source whose strips wait for `go`; `busy` tells when `at_once` strips wait together."""

    def __init__(self, rgb, at_once):
        super().__init__(rgb)
        self.together = threading.Barrier(at_once)

    def strip(self, y0, lines):
        self.together.wait(10)          # breaks (and fails the test) unless at_once strips overlap
        return super().strip(y0, lines)


def test_stream_raster_makes_the_next_bands_at_the_same_time():
    rgb = np.random.default_rng(7).integers(0, 256, (4 * rip.BAND, 12, 3), dtype=np.uint8)
    table = random_table()
    s = rip.StreamRaster(SlowSource(rgb, 2), table, 1080, THRESHOLDS, workers=2)
    assert s.lines() == rip.rip(rgb, table, 1080, THRESHOLDS).lines()


def test_stream_raster_makes_only_a_few_bands_ahead():
    source = CountingSource(np.zeros((20 * rip.BAND, 8, 3), np.uint8))
    s = rip.StreamRaster(source, random_table(), 1080, THRESHOLDS, workers=2)
    s.line(0)
    s.close()                            # waits for the bands that are being made
    assert 0 in source.asked and len(source.asked) <= 1 + s.ahead
    assert s.ahead < 19


def test_stream_raster_passes_the_error_of_a_band_on():
    class Broken(sources.ArraySource):
        def strip(self, y0, lines):
            if y0:
                raise sources.SourceError("broken page")
            return super().strip(y0, lines)
    s = rip.StreamRaster(Broken(np.zeros((3 * rip.BAND, 8, 3), np.uint8)), random_table(), 1080, THRESHOLDS)
    assert s.line(0) is not None
    with pytest.raises(sources.SourceError, match="broken page"):
        s.line(rip.BAND)
    s.close()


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
