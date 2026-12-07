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
  least 2 (value | 2).
"""
import random
import struct
import time

from . import protocol as P
from .jobfile import Job

NOZZLES = 180
FEED = 107                      # paper feed per pass in 720 dpi lines (pass command u32 at 32)
FEED_STEPS = 1916               # u32 at 36 for a feed of 107 lines; scales with the feed
REACH = 4 * (NOZZLES - 1)       # nozzle 0 of pass q prints line FEED*q - REACH
OVERLAP = NOZZLES - 1 - FEED    # 72: the later pass's nozzles 0..72 share lines with the earlier one
ROWS = ((5,), (1, 0), (3, 2), (4,))                       # bits of the rows of K, C, M, Y
OFFSET = {5: 0, 4: 64, 3: 248, 2: 312, 1: 496, 0: 560}   # row positions in records, from K
ORIGIN = (1670, 1687)           # carriage record of the first record of pixel 0 (K row), per direction
MIN_RECORDS = 48                # MainTop never sent a pass that fits in one packet
SPEED = 30000                   # u16 at 44 and 52 of every pass command seen
KEY = 0x0648                    # in every job seen (queries, start, end, high word of the job id)

NOISE_LEN = 8191
NOISE = random.Random(0x58484721).randbytes(NOISE_LEN)
NOISE2 = bytes(NOISE[i // 2] for i in range(2 * NOISE_LEN))    # the same, per 720 dpi column


class ConvertError(ValueError):
    pass


def _level_tables():
    """For value 1, 2 and 3: MRL byte -> 8 bytes, 1 at both columns of each pixel with that value."""
    out = []
    for level in (1, 2, 3):
        out.append([bytes(1 if (v >> s) & 3 == level else 0 for s in (6, 4, 2, 0) for _ in (0, 1))
                    for v in range(256)])
    return out


LEVELS = _level_tables()
PICK = [bytes(1 if v & 3 == k else 0 for v in range(256)) for k in range(4)]
SALT = (11, 14, 13, 12)           # per plane K C M Y, for the choices of value 1 and 2
_below = {}


def _below_table(t):
    if t not in _below:
        _below[t] = bytes(1 if v < t else 0 for v in range(256))
    return _below[t]


def _cyclic(noise, start, length):
    return (noise * ((start + length) // len(noise) + 1))[start:start + length]


def cover(y):
    """The passes that can print line y, as (pass, nozzle), earliest first."""
    out = []
    for q in range(max(1, -(-y // FEED)), (y + REACH) // FEED + 1):
        n4 = y + REACH - FEED * q
        if n4 % 4 == 0:
            out.append((q, n4 // 4))
    return out


def _share(nozzle):
    return (min(max(nozzle, 0), OVERLAP) * 256 + OVERLAP // 2) // OVERLAP


def later_mask(y, nozzle, width):
    """Which pixels of line y the later of its two passes prints (1) when that pass
    reaches it with `nozzle`."""
    return _cyclic(NOISE, (y * 7919) % NOISE_LEN, width).translate(_below_table(_share(nozzle)))


def _later720(y, nozzle, length):
    seq = _cyclic(NOISE2, 2 * ((y * 7919) % NOISE_LEN), length)
    return int.from_bytes(seq.translate(_below_table(_share(nozzle))), "little")


def _picks(y, salt, length):
    """Four masks that split the pixels of line y pseudo-randomly into four groups."""
    seq = _cyclic(NOISE2, 2 * ((y * 7919 + salt * 4099) % NOISE_LEN), length)
    return [int.from_bytes(seq.translate(t), "little") for t in PICK]


def pass_command(number, size, feed, start, ink_end, next_start, direction):
    """OP_PASS payload. start, ink_end and next_start are carriage positions in 1/180 inch."""
    return (struct.pack("<HH", P.OP_PASS, P.CONST) + bytes(4) + struct.pack("<I", size) + bytes(16)
            + struct.pack("<HHII", number, 0, feed, feed * FEED_STEPS // FEED) + bytes(4)
            + struct.pack("<6H", SPEED, start, ink_end, next_start, SPEED, 0x0301)
            + bytes([direction, 0xFF, 1 if size and direction == 0 else 0])).ljust(P.CMD_PAYLOAD, b"\0")


def _job_commands(mrl, job_id):
    width_records = -(-2 * mrl.width // 32) * 32
    setup = [P.query_payload(0x45, bytes.fromhex("01001100")),
             P.query_payload(0x35, struct.pack("<IIHHH", width_records, mrl.height, mrl.xdpi,
                                               mrl.ydpi, mrl.xdpi) + bytes.fromhex("ffff0204032603"))]
    prepare = struct.pack("<HH", P.OP_PREPARE, P.CONST) + bytes(8) + struct.pack("<I", job_id) \
        + bytes(6) + struct.pack("<H", 3)
    height_mm = round(mrl.height * 25.4 / mrl.ydpi)
    width_mm = round(mrl.width * 25.4 / mrl.xdpi) + 1
    page = struct.pack("<IIHH", height_mm, width_mm, 0, KEY) + bytes(6) + struct.pack("<HH", 3, 4)
    return (setup, prepare, struct.pack("<HH", P.OP_START, P.CONST) + page,
            struct.pack("<HH", P.OP_END, P.CONST) + page)


class _Lines:
    """The picture line by line: per plane (K C M Y) three ints, the pixels with value 1, 2
    and 3, as one byte of 0/1 per 720 dpi column."""

    def __init__(self, mrl):
        self.lines = mrl.lines()
        self.length = 8 * mrl.bytes_per_plane
        self.first = int.from_bytes(b"\x01\x00" * (self.length // 2), "little")   # first column of each pixel
        self.second = self.first << 8
        self.cache = {}

    def __len__(self):
        return len(self.lines)

    def ink(self, y):
        if y not in self.cache:
            planes, out = self.lines[y], None
            if planes is not None and any(p.strip(b"\0") for p in planes):
                out = tuple(tuple(int.from_bytes(b"".join(map(table.__getitem__, p)), "little")
                                  for table in LEVELS) for p in planes)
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


def _rows(lines, q, rich_black):
    """{nozzle: (row ints for bits 0..5)} of pass q, before placing them on the carriage."""
    out = {}
    for n in range(NOZZLES):
        y = FEED * q - REACH + 4 * n
        if not 0 <= y < len(lines):
            continue
        ink = lines.ink(y)
        if ink is None:
            continue
        both = cover(y)
        if len(both) == 2:
            mask = _later720(y, both[1][1], lines.length)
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


def convert(mrl, job_id=None, rich_black=True, source=""):
    """A Job (see jobfile.py) that prints the spool file `mrl` (an MrlFile)."""
    if (mrl.xdpi, mrl.ydpi) != (360, 720):
        raise ConvertError(f"only 360 x 720 dpi is understood yet (this file: {mrl.xdpi} x {mrl.ydpi})")
    if mrl.colours != 4:
        raise ConvertError(f"only 4 colours are understood yet (this file: {mrl.colours})")
    if job_id is None:
        job_id = (KEY << 16) | (int(time.time()) & 0xFFFF)
    lines = _Lines(mrl)
    plan, skipped = [], 0              # plan: ("skip", passes) or ("data", data, start, ink_end, dir)
    for q in range(1, (len(lines) - 1 + REACH) // FEED + 1):
        rows = _rows(lines, q, rich_black)
        lines.forget_before(FEED * (q + 1) - REACH)
        if not rows:
            skipped += 1
            continue
        if skipped:
            plan.append(("skip", skipped))
            skipped = 0
        direction = sum(1 for p in plan if p[0] == "data") % 2
        plan.append(("data", *_place(rows, direction, lines.length), direction))
    if not any(p[0] == "data" for p in plan):
        raise ConvertError("there is nothing to print in this file")
    passes = []
    for i, p in enumerate(plan):
        if p[0] == "skip":
            passes.append((pass_command(i + 1, 0, FEED * p[1], 0, 0, 0, 0), b""))
            continue
        _, data, start, ink_end, direction = p
        following = [s for s in plan[i + 1:] if s[0] == "data"]
        next_start = following[0][2] if following else ink_end
        passes.append((pass_command(i + 1, len(data), FEED, start, ink_end, next_start, direction), data))
    setup, prepare, start, end = _job_commands(mrl, job_id)
    return Job(setup, prepare, start, passes, end, source)
