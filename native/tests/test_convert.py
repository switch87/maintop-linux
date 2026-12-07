# SPDX-License-Identifier: LGPL-2.1-or-later
"""Tests for turning a spool file (MRL) into a job. Every picture here is built by the test.

The expected geometry is the one traced on 2026-12-07 (docs/protocol.md,
"From pixels to drops"); drops() below decodes a job with exactly those rules.
"""
import collections
import os
import random
import struct
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

from xhg import convert                  # noqa: E402
from xhg.mrl import MrlFile               # noqa: E402
from test_mrl import esc_s, header, line  # noqa: E402

K, C, M, Y = range(4)                      # planes of the spool file
ROWS = {K: (5,), C: (1, 0), M: (3, 2), Y: (4,)}     # bits of the nozzle rows
OFFSET = {5: 0, 4: 64, 3: 248, 2: 312, 1: 496, 0: 560}
ORIGIN = {0: 1670, 1: 1687}


def image(width, height, pixels, value=3, page_height=None):
    """An MRL file at 360x720 dpi with 4 planes and `height` lines; pixels is a set of
    (plane, x, y). Like MainTop, the header may announce a taller page."""
    bpp = (width * 2 + 7) // 8
    rows = collections.defaultdict(lambda: [bytearray(bpp) for _ in range(4)])
    for c, x, y in pixels:
        rows[y][c][x // 4] |= value << (6 - 2 * (x % 4))
    body = b""
    for y in range(height):
        body += line([bytes(p) for p in rows[y]], compressed=False) if y in rows else b"\x1bT\x00"
    head = header(width, page_height or height, colours=4, xdpi=360, ydpi=720)
    return MrlFile(head + body + esc_s(0x41))


def u16(b, off):
    return struct.unpack_from("<H", b, off)[0]


def u32(b, off):
    return struct.unpack_from("<I", b, off)[0]


def drops(job):
    """Every drop of a job as a count per (row bit, x, y)."""
    out = collections.Counter()
    q = 1                                          # pass number, counting skipped passes
    for command, data in job.passes:
        d, start = command[56], u16(command, 46)
        for r in range(len(data) // 180):
            a = 4 * start + r if d == 0 else 4 * start - r
            for n in range(180):
                v = data[r * 180 + n]
                for b in range(6):
                    if v >> b & 1:
                        out[(b, (a - ORIGIN[d] - OFFSET[b]) // 2, 107 * q - 716 + 4 * n)] += 1
        q += u32(command, 32) // 107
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


def test_two_passes_share_a_line_by_nozzle():
    # line 3: nozzle 153 of pass 1 and nozzle 46 of pass 5; the later pass prints 46/72 of it
    mask = convert.later_mask(3, 46, 20000)
    assert abs(mask.count(1) / 20000 - 46 / 72) < 0.02
    assert convert.later_mask(33, 0, 1000).count(1) == 0
    assert convert.later_mask(33, 72, 1000).count(1) == 1000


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


def test_rich_black_adds_yellow_and_one_magenta_and_one_cyan_row():
    pixels = {(K, x, y) for x in range(50) for y in range(100, 140)}
    got = drops(convert.convert(image(50, 140, pixels)))
    for _, x, y in pixels:
        assert got[(5, x, y)] == got[(4, x, y)] == 2
        assert sorted([got[(3, x, y)], got[(2, x, y)]]) == [0, 2]
        assert sorted([got[(1, x, y)], got[(0, x, y)]]) == [0, 2]
    assert len(got) == 4 * len(pixels)


def test_the_same_file_gives_the_same_job():
    pixels = random_pixels(20, 300, seed=4)
    a = convert.convert(image(20, 300, pixels), job_id=1)
    b = convert.convert(image(20, 300, pixels), job_id=1)
    assert a.passes == b.passes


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


@pytest.mark.skipif(not os.environ.get("XHG_PAIR"),
                    reason="set XHG_PAIR=SPOOL.mrl:MAINTOP.xhg, a spool file and MainTop's job of it")
def test_drops_like_a_maintop_job():
    from xhg.jobfile import Job
    spool, recorded = os.environ["XHG_PAIR"].split(":")
    colour = {5: "K", 4: "Y", 3: "M", 2: "M", 1: "C", 0: "C"}

    def per_colour(job):
        out = collections.Counter()
        for (b, x, y), v in drops(job).items():
            out[(colour[b], x, y)] += v
        return out
    ours = per_colour(convert.convert(MrlFile.load(spool)))
    theirs = per_colour(Job.load(recorded))
    pixels = ours.keys() | theirs.keys()
    assert sum(1 for k in pixels if ours[k] == theirs[k]) / len(pixels) > 0.995


def test_refuses_what_is_not_understood_yet():
    other = MrlFile(header(40, 5, colours=4, xdpi=720, ydpi=360) + esc_s(0x41))
    with pytest.raises(convert.ConvertError, match="360 x 720"):
        convert.convert(other)
    with pytest.raises(convert.ConvertError, match="values 1 and 2"):
        convert.convert(image(40, 40, {(K, 1, 33)}, value=1))
