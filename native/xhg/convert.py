# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Gert Pellin
"""Turn a MainTop spool file (MRL) into a job for the board - EXPERIMENTAL.

Everything here follows what was traced on real prints on 2026-12-07
(docs/protocol.md, "From pixels to drops"), so only that case is supported:
360 x 720 dpi, four planes K C M Y, the XP600 head of the recorded printer
(rows K Y M M C C, 180 nozzles 4 lines apart), and what MainTop does with its
Intensity setting at 2.

- Nozzle n of pass q prints line 107*q - 716 + 4*n of the picture. Passes that
  would print nothing are left out; a pass without data and a longer paper
  feed takes their place, as MainTop does.
- A line under two passes is shared between them: the later pass prints a
  share of nozzle/72 of its pixels, chosen by a fixed pseudo-random pattern
  (MainTop's own pattern is not known; this one only has the same ramp).
- Each pixel has two places per row (two records, 720 dpi columns). K and Y
  have one row: value 1 fires one of the two places, 2 and 3 both. C and M
  have two rows, so four places: value 1 fires one, value 2 two (one row, or
  one column in each row), value 3 all four. Where a choice is made, it is
  pseudo-random. Passes alternate left to right and right to left.
- rich_black=True does what MainTop does: under K = 3, C, M and Y become at
  least 2 (value | 2), unless the raster says that it did so itself
  (rich_black_done, see ink.py).
"""
import functools
import random
import struct
import time

from . import protocol as P
from .jobfile import Job, StreamJob

NOZZLES = 180
FEED = 107                      # paper feed per pass in lines (pass command u32 at 32), 103 at 1440 dpi
OVERLAP = NOZZLES - 1 - FEED    # 72: the later pass's nozzles 0..72 share lines with the earlier one


def used_nozzles(pitch):
    """The nozzles MainTop uses: a multiple of the pitch, so 176 of the 180 at 8 passes
    (MainTop's 1440 dpi job of 17/12 has nozzle n of pass q on line 103*q - 8*(175 - n))."""
    return NOZZLES // pitch * pitch


class Resolution:
    """What changes with the vertical resolution (horizontal is always 360 dpi)."""

    def __init__(self, ydpi, setup_byte, start_byte):
        self.ydpi = ydpi
        self.pitch = ydpi // 180            # lines between two nozzles
        self.nozzles = used_nozzles(self.pitch)   # 180, or 176 at 8 passes
        self.reach = self.pitch * (self.nozzles - 1)  # nozzle n of pass q prints line feed*q - reach + pitch*n
        self.feed = P.regular_feed(self.pitch)    # lines per pass: 107, or 103 at 8 passes
        self.overlap = self.nozzles - 1 - self.feed   # the later pass's nozzles 0..overlap share lines
        # u32 at 36 of the pass command for a regular feed, for the COEFFICIENT assumed here;
        # Sender recomputes it when the board reports another one
        self.feed_steps = P.feed_steps(self.feed, ydpi, P.JOB_COEFFICIENT[ydpi], self.feed)
        self.setup_byte = setup_byte        # last byte of the 0x35 query
        self.start_byte = start_byte        # u16 at 24 of the start and end commands


RESOLUTIONS = {720: Resolution(720, 3, 4), 1080: Resolution(1080, 4, 6), 1440: Resolution(1440, 5, 8)}
ROWS = ((5,), (1, 0), (3, 2), (4,))                       # bits of the rows of K, C, M, Y
OFFSET = {5: 0, 4: 64, 3: 248, 2: 312, 1: 496, 0: 560}   # row positions in records, from K
ORIGIN = (1670, 1687)           # carriage record of the first record of pixel 0 (K row), per direction,
                                # for a board whose PRT ORIGIN is sender.JOB_ORIGIN (410); Sender moves
                                # the passes when the board reports another one
MIN_RECORDS = 48                # MainTop never sent a pass that fits in one packet
SPEED = 30000                   # u16 at 44 and 52 of every pass command seen
KEY = 0x0648                    # in every job seen (queries, start, end, high word of the job id)

NOISE_LEN = 8191
NOISE = random.Random(0x58484721).randbytes(NOISE_LEN)
NOISE2 = bytes(NOISE[i // 2] for i in range(2 * NOISE_LEN))    # the same, per 720 dpi column


class ConvertError(ValueError):
    pass


# For value 1, 2 and 3: per pixel of an MRL byte, MRL byte -> 1 if that pixel has that value
LEVELS = [[bytes(1 if (v >> s) & 3 == level else 0 for v in range(256)) for s in (6, 4, 2, 0)]
          for level in (1, 2, 3)]
PICK = [bytes(1 if v & 3 == k else 0 for v in range(256)) for k in range(4)]
SALT = (11, 14, 13, 12)           # per plane K C M Y, for the choices of value 1 and 2
_below = {}


def _below_table(t):
    if t not in _below:
        _below[t] = bytes(1 if v < t else 0 for v in range(256))
    return _below[t]


def _cyclic(noise, start, length):
    return (noise * ((start + length) // len(noise) + 1))[start:start + length]


def cover(y, pitch=4, feed=None):
    """The passes that can print line y, as (pass, nozzle), earliest first; pitch is the
    number of lines between two nozzles (4 at 720 dpi, 6 at 1080, 8 at 1440), feed the lines
    of a regular feed (by default MainTop's for that pitch)."""
    feed = feed or P.regular_feed(pitch)
    reach = pitch * (used_nozzles(pitch) - 1)
    out = []
    for q in range(max(1, -(-y // feed)), (y + reach) // feed + 1):
        n = y + reach - feed * q
        if n % pitch == 0:
            out.append((q, n // pitch))
    return out


def _share(nozzle, overlap=OVERLAP):
    return (min(max(nozzle, 0), overlap) * 256 + overlap // 2) // overlap


def later_mask(y, nozzle, width, overlap=OVERLAP):
    """Which pixels of line y the later of its two passes prints (1) when that pass
    reaches it with `nozzle`; overlap is the last shared nozzle (Resolution.overlap)."""
    return _cyclic(NOISE, (y * 7919) % NOISE_LEN, width).translate(
        _below_table(_share(nozzle, overlap)))


@functools.lru_cache(maxsize=256)
def _noise_mask(table, length):
    """NOISE2 through a table as one int, long enough to take `length` columns from any start:
    shifting it is many times faster than translating the noise for every line."""
    return int.from_bytes(_cyclic(NOISE2, 0, len(NOISE2) + length).translate(table), "little")


def _from(mask, start, length):
    """`length` columns of a _noise_mask, from pixel `start` of the noise on."""
    return mask >> 16 * start & (1 << 8 * length) - 1


def _later720(y, nozzle, length, overlap=OVERLAP):
    return _from(_noise_mask(_below_table(_share(nozzle, overlap)), length),
                 (y * 7919) % NOISE_LEN, length)


def _picks(y, salt, length):
    """Four masks that split the pixels of line y pseudo-randomly into four groups."""
    start = (y * 7919 + salt * 4099) % NOISE_LEN
    return [_from(_noise_mask(t, length), start, length) for t in PICK]


def _columns(plane, pixels):
    """One plane of a line as an int with a byte of 0/1 per 720 dpi column: 1 at both columns
    of the pixels that have the value of `pixels` (one of LEVELS)."""
    out = bytearray(8 * len(plane))
    for i, table in enumerate(pixels):
        out[2 * i::8] = out[2 * i + 1::8] = plane.translate(table)
    return int.from_bytes(out, "little")


def pass_command(number, size, feed, start, ink_end, next_start, direction,
                 feed_steps=RESOLUTIONS[720].feed_steps, regular=FEED):
    """OP_PASS payload. start, ink_end and next_start are carriage positions in 1/180 inch;
    feed_steps is the u32 at 36 for a regular feed of `regular` lines (see Resolution)."""
    return (struct.pack("<HH", P.OP_PASS, P.CONST) + bytes(4) + struct.pack("<I", size) + bytes(16)
            + struct.pack("<HHII", number, 0, feed, feed * feed_steps // regular) + bytes(4)
            + struct.pack("<6H", SPEED, start, ink_end, next_start, SPEED, 0x0301)
            + bytes([direction, 0xFF, 1 if size and direction == 0 else 0])).ljust(P.CMD_PAYLOAD, b"\0")


def _job_commands(mrl, job_id, res):
    width_records = -(-2 * mrl.width // 32) * 32
    setup = [P.query_payload(0x45, bytes.fromhex("01001100")),
             P.query_payload(0x35, struct.pack("<IIHHH", width_records, mrl.height, mrl.xdpi,
                                               mrl.ydpi, mrl.xdpi)
                             + bytes.fromhex("ffff02040326") + bytes([res.setup_byte]))]
    prepare = struct.pack("<HH", P.OP_PREPARE, P.CONST) + bytes(8) + struct.pack("<I", job_id) \
        + bytes(6) + struct.pack("<H", 3)
    height_mm = round(mrl.height * 25.4 / mrl.ydpi)
    width_mm = round(mrl.width * 25.4 / mrl.xdpi) + 1
    page = struct.pack("<IIHH", height_mm, width_mm, 0, KEY) + bytes(6) \
        + struct.pack("<HH", 3, res.start_byte)
    return (setup, prepare, struct.pack("<HH", P.OP_START, P.CONST) + page,
            struct.pack("<HH", P.OP_END, P.CONST) + page)


class _Lines:
    """The picture line by line: per plane (K C M Y) three ints, the pixels with value 1, 2
    and 3, as one byte of 0/1 per 720 dpi column."""

    def __init__(self, mrl):
        if hasattr(mrl, "line"):                  # a picture made while it is read
            self.count, self.get = mrl.height, mrl.line
        else:
            lines = mrl.lines()
            self.count, self.get = len(lines), lines.__getitem__
        self.length = 8 * mrl.bytes_per_plane
        self.first = int.from_bytes(b"\x01\x00" * (self.length // 2), "little")   # first column of each pixel
        self.second = self.first << 8
        self.cache = {}

    def __len__(self):
        return self.count

    def ink(self, y):
        if y not in self.cache:
            planes, out = self.get(y), None
            if planes is not None and any(p.strip(b"\0") for p in planes):
                out = tuple(tuple(_columns(p, pixels) for pixels in LEVELS) if p.strip(b"\0") else (0, 0, 0)
                            for p in planes)
            self.cache[y] = out
        return self.cache[y]

    def fire(self, levels, y, salt, rows):
        """The row ints of one plane: one for K and Y, two (first row, second row) for C and M."""
        l1, l2, l3 = levels
        s0, s1, s2, s3 = _picks(y, salt, self.length) if l1 or l2 else (0, 0, 0, 0)
        a, b = self.first, self.second
        if rows == 1:
            return (l2 | l3 | (l1 & (((s0 | s2) & a) | ((s1 | s3) & b))),)
        return (l3 | (l1 & ((s0 & a) | (s1 & b))) | (l2 & (s0 | (s2 & a) | (s3 & b))),
                l3 | (l1 & ((s2 & a) | (s3 & b))) | (l2 & (s1 | (s2 & b) | (s3 & a))))

    def forget_before(self, y):
        for k in [k for k in self.cache if k < y]:
            del self.cache[k]


def _rows(lines, q, rich_black, res):
    """{nozzle: (row ints for bits 0..5)} of pass q, before placing them on the carriage."""
    out = {}
    for n in range(res.nozzles):
        y = res.feed * q - res.reach + res.pitch * n
        if not 0 <= y < len(lines):
            continue
        ink = lines.ink(y)
        if ink is None:
            continue
        both = cover(y, res.pitch, res.feed)
        if len(both) == 2:
            mask = _later720(y, both[1][1], lines.length, res.overlap)
            if q == both[0][0]:
                mask = ~mask
            ink = tuple(tuple(v & mask for v in plane) for plane in ink)
        if not any(v for plane in ink for v in plane):
            continue
        full_black = ink[0][2]
        if rich_black and full_black:
            lifted = [ink[0]]
            for l1, l2, l3 in ink[1:]:            # value | 2 under K = 3
                l3 |= l1 & full_black
                lifted.append((l1 & ~full_black, (l2 | full_black) & ~l3, l3))
            ink = lifted
        (k,), (c1, c0), (m1, m0), (yy,) = (lines.fire(levels, y, SALT[p], len(ROWS[p]))
                                           for p, levels in enumerate(ink))
        out[n] = (c0, c1, m0, m1, yy, k)
    return out


def _place(rows, direction, length):
    """Pass data and carriage positions (start, ink end) for one pass."""
    lo = hi = None
    for row in rows.values():
        for b, v in enumerate(row):
            if v:
                base = ORIGIN[direction] + OFFSET[b]
                a0, a1 = base + ((v & -v).bit_length() - 1) // 8, base + (v.bit_length() - 1) // 8
                lo = a0 if lo is None else min(lo, a0)
                hi = a1 if hi is None else max(hi, a1)
    if direction == 0:
        start, ink_end = lo // 4, (hi + 2) // 4
        records = 4 * (-(-(hi + 1) // 4)) - 4 * start
    else:
        start, ink_end = -(-hi // 4), (lo + 2) // 4
        records = 4 * (-(-(4 * start - lo + 1) // 4))       # record 4*start - lo must fit
    records = max(records, MIN_RECORDS)
    data = bytearray(records * NOZZLES)
    for n, row in rows.items():
        col = 0
        for b, v in enumerate(row):
            if not v:
                continue
            if direction == 0:
                s = ORIGIN[0] + OFFSET[b] - 4 * start
            else:
                v = int.from_bytes(v.to_bytes(length, "little")[::-1], "little")
                s = 4 * start - ORIGIN[1] - OFFSET[b] - length + 1
            col |= (v << 8 * s if s >= 0 else v >> -8 * s) << b
        data[n::NOZZLES] = col.to_bytes(records, "little")
    return bytes(data) + bytes(-len(data) % 64), start, ink_end


def _check(mrl):
    if mrl.xdpi != 360 or mrl.ydpi not in RESOLUTIONS:
        raise ConvertError(f"only 360 x 720, 360 x 1080 and 360 x 1440 dpi are understood yet "
                           f"(this file: {mrl.xdpi} x {mrl.ydpi})")
    if mrl.colours != 4:
        raise ConvertError(f"only 4 colours are understood yet (this file: {mrl.colours})")
    return RESOLUTIONS[mrl.ydpi]


def _passes(mrl, rich_black, res):
    """The passes as (OP_PASS payload, data), made one at a time. A data pass is held
    back until the next one is made, because its command names where that one starts."""
    rich_black = rich_black and not getattr(mrl, "rich_black_done", False)
    lines = _Lines(mrl)
    pending, skipped, number, made = None, 0, 0, 0
    for q in range(1, (len(lines) - 1 + res.reach) // res.feed + 1):
        rows = _rows(lines, q, rich_black, res)
        lines.forget_before(res.feed * (q + 1) - res.reach)
        if not rows:
            skipped += 1
            continue
        direction = made % 2
        made += 1
        data, start, ink_end = _place(rows, direction, lines.length)
        if pending is not None:
            number += 1
            pdata, pstart, pend, pdir = pending
            yield (pass_command(number, len(pdata), res.feed, pstart, pend, start, pdir,
                                res.feed_steps, res.feed), pdata)
        if skipped:
            number += 1
            yield pass_command(number, 0, res.feed * skipped, 0, 0, 0, 0, res.feed_steps, res.feed), b""
            skipped = 0
        pending = (data, start, ink_end, direction)
    if pending is None:
        raise ConvertError("there is nothing to print in this file")
    data, start, ink_end, direction = pending
    yield (pass_command(number + 1, len(data), res.feed, start, ink_end, ink_end, direction,
                        res.feed_steps, res.feed), data)


def _job_id(job_id):
    return (KEY << 16) | (int(time.time()) & 0xFFFF) if job_id is None else job_id


def convert(mrl, job_id=None, rich_black=True, source=""):
    """A Job (see jobfile.py) that prints the spool file or raster `mrl`."""
    res = _check(mrl)
    passes = list(_passes(mrl, rich_black, res))
    setup, prepare, start, end = _job_commands(mrl, _job_id(job_id), res)
    return Job(setup, prepare, start, passes, end, source)


def stream(mrl, job_id=None, rich_black=True, source=""):
    """Like convert(), but the passes are made one at a time while they are sent."""
    res = _check(mrl)
    setup, prepare, start, end = _job_commands(mrl, _job_id(job_id), res)
    return StreamJob(setup, prepare, start, _passes(mrl, rich_black, res), end, source)
