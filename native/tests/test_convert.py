# SPDX-License-Identifier: LGPL-2.1-or-later
"""Tests for turning a spool file (MRL) into a job. Every picture here is built by the test.

The expected geometry is the one traced on 2026-12-07 (docs/protocol.md,
"From pixels to drops"); drops() below decodes a job with exactly those rules.
"""
import collections
import hashlib
import os
import random
import struct
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

from xhg import convert                  # noqa: E402
from xhg import protocol as P             # noqa: E402
from xhg.mrl import MrlFile               # noqa: E402
from test_mrl import esc_s, header, line  # noqa: E402

K, C, M, Y = range(4)                      # planes of the spool file
ROWS = {K: (5,), C: (1, 0), M: (3, 2), Y: (4,)}     # bits of the nozzle rows
OFFSET = {5: 0, 4: 64, 3: 248, 2: 312, 1: 496, 0: 560}
ORIGIN = {0: 1670, 1: 1687}


def image(width, height, pixels, value=3, page_height=None, ydpi=720):
    """An MRL file at 360 x ydpi dpi with 4 planes and `height` lines; pixels is a set of
    (plane, x, y). Like MainTop, the header may announce a taller page."""
    bpp = (width * 2 + 7) // 8
    rows = collections.defaultdict(lambda: [bytearray(bpp) for _ in range(4)])
    values = pixels if isinstance(pixels, dict) else dict.fromkeys(pixels, value)
    for (c, x, y), v in values.items():
        rows[y][c][x // 4] |= v << (6 - 2 * (x % 4))
    body = b""
    for y in range(height):
        body += line([bytes(p) for p in rows[y]], compressed=False) if y in rows else b"\x1bT\x00"
    head = header(width, page_height or height, colours=4, xdpi=360, ydpi=ydpi)
    return MrlFile(head + body + esc_s(0x41))


def u16(b, off):
    return struct.unpack_from("<H", b, off)[0]


def u32(b, off):
    return struct.unpack_from("<I", b, off)[0]


def drops_by_column(job):
    """Every drop of a job as a count per (row bit, x, y, column of the pixel)."""
    out = collections.Counter()
    pitch = u16(job.setup[1], 18) // 180           # lines between nozzles: vertical dpi / 180
    feed = P.regular_feed(pitch)                   # 107, or 103 at 8 passes (1440 dpi)
    top = 180 // pitch * pitch - 1                 # highest nozzle used: 179, or 175 at 8 passes
    q = 1                                          # pass number, counting skipped passes
    for command, data in job.passes:
        d, start = command[56], u16(command, 46)
        for r in range(len(data) // 180):
            a = 4 * start + r if d == 0 else 4 * start - r
            for n in range(180):
                v = data[r * 180 + n]
                for b in range(6):
                    if v >> b & 1:
                        x2 = a - ORIGIN[d] - OFFSET[b]
                        out[(b, x2 // 2, feed * q - pitch * (top - n), x2 % 2)] += 1
        q += u32(command, 32) // feed
    return out


def drops(job):
    """Every drop of a job as a count per (row bit, x, y)."""
    out = collections.Counter()
    for (b, x, y, _), v in drops_by_column(job).items():
        out[(b, x, y)] += v
    return out


COLOUR = {5: "K", 4: "Y", 3: "M", 2: "M", 1: "C", 0: "C"}


def per_colour(job):
    """Drops per (colour, x, y)."""
    out = collections.Counter()
    for (b, x, y), v in drops(job).items():
        out[(COLOUR[b], x, y)] += v
    return out


def expected(pixels):
    return collections.Counter({(b, x, y): 2 for c, x, y in pixels for b in ROWS[c]})


def random_pixels(width, height, seed, density=0.3, top=0):
    rnd = random.Random(seed)
    return {(c, x, y) for c in range(4) for x in range(width) for y in range(top, height)
            if rnd.random() < density}


def test_lines_and_nozzles():
    assert convert.cover(0) == [(4, 72)]
    assert convert.cover(3) == [(1, 153), (5, 46)]
    for y in range(3000):
        c = convert.cover(y)
        assert 1 <= len(c) <= 2
        assert all(107 * q - 716 + 4 * n == y and 0 <= n < 180 for q, n in c)


def test_lines_and_nozzles_at_1080_dpi():
    # at 360 x 1080 dpi the nozzles are 6 lines apart (MainTop's photo job of 07/12)
    for y in range(3000):
        c = convert.cover(y, pitch=6)
        assert 1 <= len(c) <= 2
        assert all(107 * q - 6 * (179 - n) == y and 0 <= n < 180 for q, n in c)


def test_lines_and_nozzles_at_1440_dpi():
    # at 360 x 1440 dpi the nozzles are 8 lines apart and a pass feeds 103 lines
    # (MainTop's photo job of 17/12)
    for y in range(3000):
        c = convert.cover(y, pitch=8)
        assert 1 <= len(c) <= 2
        assert all(103 * q - 8 * (175 - n) == y and 0 <= n < 176 for q, n in c)


def test_every_drop_lands_on_its_pixel_and_row_at_1440_dpi():
    pixels = random_pixels(40, 1200, seed=6)
    job = convert.convert(image(40, 1200, pixels, ydpi=1440), rich_black=False)
    assert drops(job) == expected(pixels)
    assert all(u32(c, 36) == u32(c, 32) // 103 * 922 for c, _ in job.passes)


def test_job_commands_like_maintop_at_1440_dpi():
    # MainTop's photo job of 17/12: 566 x 2579 pixels at 360 x 1440 dpi (40 x 46 mm)
    job = convert.convert(image(566, 30, {(K, 1, 29)}, page_height=2579, ydpi=1440))
    pad = lambda h: bytes.fromhex(h).ljust(94, b"\0")         # noqa: E731
    assert job.setup[1].ljust(94, b"\0") == pad(
        "01 00 31 86 48 06 35 00 80 04 00 00 13 0a 00 00 68 01 a0 05 68 01 ff ff 02 04 03 26 05")
    start = "31 86 2d 00 00 00 29 00 00 00 00 00 48 06 00 00 00 00 00 00 03 00 08 00"
    assert job.start.ljust(94, b"\0") == pad("03 00 " + start)
    assert job.end.ljust(94, b"\0") == pad("09 00 " + start)


def test_every_drop_lands_on_its_pixel_and_row_at_1080_dpi():
    pixels = random_pixels(40, 700, seed=5)
    job = convert.convert(image(40, 700, pixels, ydpi=1080), rich_black=False)
    assert drops(job) == expected(pixels)
    assert all(u32(c, 36) == u32(c, 32) // 107 * 1277 for c, _ in job.passes)


def test_job_commands_like_maintop_at_1080_dpi():
    # MainTop's photo job of 07/12: 566 x 1934 pixels at 360 x 1080 dpi (40 x 46 mm)
    job = convert.convert(image(566, 30, {(K, 1, 29)}, page_height=1934, ydpi=1080))
    pad = lambda h: bytes.fromhex(h).ljust(94, b"\0")         # noqa: E731
    assert job.setup[1].ljust(94, b"\0") == pad(
        "01 00 31 86 48 06 35 00 80 04 00 00 8e 07 00 00 68 01 38 04 68 01 ff ff 02 04 03 26 04")
    start = "31 86 2d 00 00 00 29 00 00 00 00 00 48 06 00 00 00 00 00 00 03 00 06 00"
    assert job.start.ljust(94, b"\0") == pad("03 00 " + start)
    assert job.end.ljust(94, b"\0") == pad("09 00 " + start)


def test_two_passes_share_a_line_by_nozzle():
    # line 3: nozzle 153 of pass 1 and nozzle 46 of pass 5; the later pass prints 46/72 of it
    mask = convert.later_mask(3, 46, 20000)
    assert abs(mask.count(1) / 20000 - 46 / 72) < 0.02
    assert convert.later_mask(33, 0, 1000).count(1) == 0
    assert convert.later_mask(33, 72, 1000).count(1) == 1000
    # at 1440 dpi a pass feeds 103 lines with 176 nozzles, so again nozzles 0..72 share lines
    assert convert.Resolution(1440, 5, 8).overlap == 72
    assert convert.later_mask(33, 72, 1000, overlap=76).count(1) < 1000


def test_a_black_pixel_lands_where_maintop_put_it():
    # In MainTop's job of 07/12, pixel 1 of line 33 is printed left to right by nozzle 107
    # of the third pass, in records 0 and 1 of a pass that starts at carriage position 418.
    job = convert.convert(image(40, 40, {(K, 1, 33)}), rich_black=False)
    (skip, none), (command, data) = job.passes
    assert none == b"" and u32(skip, 32) == 214 and u32(skip, 36) == 3832
    assert command[56] == 0 and u16(command, 46) == 418
    assert data[107] == data[180 + 107] == 0x20
    assert sum(1 for v in data if v) == 2


def test_the_next_pass_goes_right_to_left():
    # pixel 1 of line 140 is nozzle 107 of the fourth pass, the second pass with ink
    job = convert.convert(image(40, 200, {(K, 1, 33), (K, 1, 140)}), rich_black=False)
    command, data = job.passes[2]
    assert command[56] == 1 and u16(command, 46) == 423
    assert data[2 * 180 + 107] == data[3 * 180 + 107] == 0x20
    assert sum(1 for v in data if v) == 2


def test_every_drop_lands_on_its_pixel_and_row():
    pixels = random_pixels(60, 500, seed=1)
    assert drops(convert.convert(image(60, 500, pixels), rich_black=False)) == expected(pixels)


def test_blank_bands_become_one_skipping_pass():
    pixels = random_pixels(30, 60, seed=2) | random_pixels(30, 1800, seed=3, top=1700)
    job = convert.convert(image(30, 1800, pixels), rich_black=False)
    empty = [i for i, (_, data) in enumerate(job.passes) if not data]
    assert len(empty) == 1 and u32(job.passes[empty[0]][0], 32) > 107
    assert drops(job) == expected(pixels)


def test_value_1_is_one_drop_in_either_column():
    # K and Y have one row: value 1 fires one of the pixel's two columns, 2 and 3 fire both
    pixels = {(c, x, y): v for c in (K, Y) for v, x in ((1, 5), (2, 6), (3, 7)) for y in range(100, 300)}
    got = drops_by_column(convert.convert(image(20, 300, pixels), rich_black=False))
    for (c, x, y), v in pixels.items():
        columns = [got[(ROWS[c][0], x, y, h)] for h in (0, 1)]
        assert sorted(columns) == ([0, 1] if v == 1 else [1, 1])
    assert 60 < sum(got[(5, 5, y, 0)] for y in range(100, 300)) < 140


def test_two_row_colours_spread_their_drops_over_both_rows():
    # C and M have four places per pixel (two rows, two columns): value 1 is one drop,
    # value 2 is one row or one column in each row, value 3 is all four
    pixels = {(c, x, y): v for c in (C, M) for v, x in ((1, 5), (2, 6), (3, 7)) for y in range(100, 400)}
    got = drops_by_column(convert.convert(image(20, 400, pixels), rich_black=False))
    seen = collections.Counter()
    for (c, x, y), v in pixels.items():
        a, b = ROWS[c]
        p = tuple(got[(r, x, y, h)] for r in (a, b) for h in (0, 1))
        assert sum(p) == {1: 1, 2: 2, 3: 4}[v] and max(p) == 1
        if v == 2:
            assert p in ((1, 1, 0, 0), (0, 0, 1, 1), (1, 0, 0, 1), (0, 1, 1, 0))
        seen[(v, p)] += 1
    assert sum(1 for k in seen if k[0] == 1) == 4 and sum(1 for k in seen if k[0] == 2) == 4


def test_full_black_lifts_the_other_colours_to_at_least_2():
    # MainTop at Intensity 2: under K = 3, C, M and Y become their value | 2; under K = 2 nothing changes
    lifted = {0: 2, 1: 3, 2: 2, 3: 3}
    pixels = {}
    for x, v in enumerate(lifted):
        for y in range(100, 200):
            pixels[(K, x, y)] = 3
            pixels[(K, x + 10, y)] = 2
            for c in (C, M, Y):
                if v:
                    pixels[(c, x, y)] = pixels[(c, x + 10, y)] = v
    got = per_colour(convert.convert(image(20, 200, pixels)))
    plain = per_colour(convert.convert(image(20, 200, pixels), rich_black=False))
    drops_of = {0: 0, 1: 1, 2: 2, 3: 4}
    for x, v in enumerate(lifted):
        for y in range(100, 200):
            assert got[("C", x, y)] == got[("M", x, y)] == drops_of[lifted[v]]
            assert got[("Y", x, y)] == 2 and got[("K", x, y)] == 2
            assert got[("C", x + 10, y)] == plain[("C", x, y)] == drops_of[v]
            assert got[("Y", x + 10, y)] == plain[("Y", x, y)] == min(drops_of[v], 2)


def test_the_same_file_gives_the_same_job():
    pixels = random_pixels(20, 300, seed=4)
    a = convert.convert(image(20, 300, pixels), job_id=1)
    b = convert.convert(image(20, 300, pixels), job_id=1)
    assert a.passes == b.passes


@pytest.mark.parametrize("ydpi, want", [(720, "ed965d316de3fc54"), (1080, "54e87eb5ae468a0c")])
def test_the_print_data_of_a_picture_never_changes(ydpi, want):
    # wider than the 8191 bytes of noise, with every value in every plane, next to blank planes and lines
    rnd = random.Random(12)
    pixels = {(c, rnd.randrange(9000), y): rnd.randint(1, 3)
              for y in range(0, 400, 3) for c in rnd.sample(range(4), rnd.randint(1, 4)) for _ in range(40)}
    pixels.update({(K, x, 200): 3 for x in range(9000)})
    digest = hashlib.sha256()
    for command, data in convert.convert(image(9000, 400, pixels, ydpi=ydpi), job_id=1).passes:
        digest.update(command + data)
    assert digest.hexdigest()[:16] == want


def test_right_to_left_pass_ending_on_a_whole_position():
    # K row: pixel 100, and only the second column of pixel 0 (carriage record 1688, a multiple of 4)
    data, start, _ = convert._place({0: (0, 0, 0, 0, 0, 1 << 8 | 1 << 8 * 200)}, 1, 256)
    assert start == 472                                      # record 0 is carriage record 1888
    assert data[(4 * start - 1887) * 180] == data[(4 * start - 1688) * 180] == 0x20


def test_pass_data_is_never_a_single_packet():
    for _, data in convert.convert(image(40, 40, {(K, 1, 33)})).passes:
        assert data == b"" or (len(data) > 8128 and len(data) % 64 == 0)


def test_pass_command_like_maintop():
    # pass 2 of MainTop's job of 07/12, and the first, skipping pass of an A3 job of 06/12
    want = bytes.fromhex("04 00 31 86 00 00 00 00 c0 56 08 00" + " 00" * 16 + " 02 00 00 00"
                         " 6b 00 00 00 7c 07 00 00 00 00 00 00 30 75 99 04 a6 01 a2 01"
                         " 30 75 01 03 01 ff 00 00")
    assert convert.pass_command(2, 546496, 107, 1177, 422, 418, 1) == want.ljust(94, b"\0")
    skip = convert.pass_command(1, 0, 1498, 0, 0, 0, 0)
    assert u32(skip, 36) == 26824 and skip[56:59] == b"\x00\xff\x00"
    assert convert.pass_command(1, 545792, 107, 418, 1172, 1177, 0)[58] == 1
    # the first, skipping pass of MainTop's 1440 dpi job of 17/12: three feeds of 103 lines
    assert u32(convert.pass_command(1, 0, 309, 0, 0, 0, 0, feed_steps=922, regular=103), 36) == 2766


def test_feed_steps_come_from_the_boards_coefficient():
    # MainTop's 1916, 1277 and 922 for COEFFICIENT 8070; 3652 for 540 dpi (5645), which stays refused
    assert [convert.RESOLUTIONS[ydpi].feed_steps for ydpi in (720, 1080, 1440)] == [1916, 1277, 922]
    assert [convert.RESOLUTIONS[ydpi].feed for ydpi in (720, 1080, 1440)] == [107, 107, 103]
    assert convert.Resolution(540, 2, 3).feed_steps == 3652
    assert sorted(convert.RESOLUTIONS) == [720, 1080, 1440]


def test_job_commands_like_maintop():
    # MainTop's job of 07/12: 12472 x 1984 pixels (880 x 70 mm), job id 0x0648f5f5
    job = convert.convert(image(12472, 34, {(K, 1, 33)}, page_height=1984), job_id=0x0648F5F5)
    pad = lambda h: bytes.fromhex(h).ljust(94, b"\0")         # noqa: E731
    assert [p.ljust(94, b"\0") for p in job.setup] == [
        pad("01 00 31 86 48 06 45 00 01 00 11 00"),
        pad("01 00 31 86 48 06 35 00 80 61 00 00 c0 07 00 00 68 01 d0 02 68 01 ff ff"
            " 02 04 03 26 03")]
    assert job.prepare.ljust(94, b"\0") == pad(
        "02 00 31 86 00 00 00 00 00 00 00 00 f5 f5 48 06 00 00 00 00 00 00 03 00")
    start = "31 86 46 00 00 00 71 03 00 00 00 00 48 06 00 00 00 00 00 00 03 00 04 00"
    assert job.start.ljust(94, b"\0") == pad("03 00 " + start)
    assert job.end.ljust(94, b"\0") == pad("09 00 " + start)


@pytest.mark.skipif(not os.environ.get("XHG_PAIRS"),
                    reason="set XHG_PAIRS=SPOOL.mrl:MAINTOP.xhg[,...], spool files and MainTop's jobs of them")
def test_drops_like_maintop_jobs():
    # MainTop shifts some passes by one pixel, so compare the drops per colour and line
    from xhg.jobfile import Job
    for pair in os.environ["XHG_PAIRS"].split(","):
        spool, recorded = pair.split(":")
        ours, theirs = collections.Counter(), collections.Counter()
        for out, job in ((ours, convert.convert(MrlFile.load(spool))), (theirs, Job.load(recorded))):
            for (c, _, y), v in per_colour(job).items():
                out[(c, y)] += v
        assert ours == theirs, pair


def test_streaming_gives_the_same_passes():
    pixels = random_pixels(30, 600, seed=7)
    a = convert.convert(image(30, 600, pixels), job_id=5)
    b = convert.stream(image(30, 600, pixels), job_id=5)
    assert (b.setup, b.prepare, b.start, b.end) == (a.setup, a.prepare, a.start, a.end)
    assert list(b.passes) == a.passes


class Counting:
    """A picture with line(y) that remembers how far it has been read."""

    def __init__(self, mrl):
        self.all = mrl.lines()
        self.width, self.height = mrl.width, len(self.all)
        self.xdpi, self.ydpi, self.colours = mrl.xdpi, mrl.ydpi, mrl.colours
        self.bytes_per_plane = mrl.bytes_per_plane
        self.furthest = -1

    def line(self, y):
        self.furthest = max(self.furthest, y)
        return self.all[y]


def test_streaming_reads_the_picture_as_it_goes():
    picture = Counting(image(20, 2000, random_pixels(20, 2000, seed=8)))
    job = convert.stream(picture)
    next(job.passes)
    assert picture.furthest < 1000


def test_refuses_what_is_not_understood_yet():
    other = MrlFile(header(40, 5, colours=4, xdpi=720, ydpi=360) + esc_s(0x41))
    with pytest.raises(convert.ConvertError, match="360 x 720"):
        convert.convert(other)


def test_refuses_a_raster_at_720_across():
    import numpy as np
    from xhg.raster import Raster
    wide = Raster(np.full((4, 5, 10), 0xFF, np.uint8), 40, 720, xdpi=720)
    for make in (convert.convert, convert.stream):
        with pytest.raises(convert.ConvertError, match=r"this file: 720 x 720"):
            make(wide)
