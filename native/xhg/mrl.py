# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Gert Pellin
"""Read MainTop's MRL spool files: the rasterised job, before it goes to the board.

Layout (from a spool file and from what readmrln.dll accepts):

- Header records ESC 'S' <n> <tag> <n bytes>, up to tag 0x40. Spool files
  have 4 bytes before them; "Print to File" leaves those out.
  0x00 "MRL\\0", 0x01 resolution (u16 x, u16 y), 0x02 size (u32 width,
  u32 height), 0x03 number of colours, 0x04 one byte (4 in every file seen),
  0x50/0x51 unknown.
- One record per raster line: ESC 'T' <c>.
  c == 0: an empty line. c == 0x80: u16 number of empty lines (not seen yet).
  Otherwise c & 0x7f planes (one per colour), each a u16 byte count and the
  data, PackBits-compressed when c & 0x80. Trailing zero bytes are left out.
- ESC 'S' with tag 0x41 ends the job.

Pixels have 2 bits (MainTop only sends 2-bit jobs to these boards), the
first pixel in the high bits. The planes are K, C, M, Y. Both were confirmed
by tracing a spool file to the print data of the same job
(docs/protocol.md, "From pixels to drops").
"""
import struct

BITS = 2


class MrlError(ValueError):
    pass


def unpackbits(data: bytes) -> bytes:
    out = bytearray()
    p = 0
    while p < len(data):
        n = data[p]
        if n < 128:
            out += data[p + 1:p + 2 + n]
            p += n + 2
        elif n > 128:
            out += data[p + 1:p + 2] * (257 - n)
            p += 2
        else:
            p += 1
    return bytes(out)


def pixels(plane: bytes, width: int):
    """The 2-bit values of a plane, first pixel in the high bits."""
    for x in range(width):
        yield (plane[x * BITS // 8] >> (6 - (x * BITS) % 8)) & 3


class MrlFile:
    def __init__(self, data: bytes):
        self.data = data
        self.records = {}
        p = 0 if data.startswith(b"\x1bS") else 4      # spool files have 4 extra bytes
        while True:
            if data[p:p + 2] != b"\x1bS":
                raise MrlError(f"no header record at offset {p}")
            n = (data[p + 2] >> 6) + (data[p + 2] & 0x3F)     # as readmrln.dll reads it
            tag = data[p + 3]
            self.records[tag] = data[p + 4:p + 4 + n]
            p += 4 + n
            if tag == 0x40:
                break
        if self.records.get(0x00) != b"MRL\0":
            raise MrlError("not an MRL file")
        self.body = p
        self.xdpi, self.ydpi = struct.unpack("<HH", self.records[0x01])
        self.width, self.height = struct.unpack("<II", self.records[0x02])
        self.colours = self.records[0x03][0]
        self.depth = self.records[0x04][0]
        self.bytes_per_plane = (self.width * BITS + 7) // 8

    @classmethod
    def load(cls, path):
        with open(path, "rb") as f:
            return cls(f.read())

    def lines(self):
        """Every raster line: a list of planes (bytes, full width), or None when empty."""
        d, p, out = self.data, self.body, []
        while p < len(d):
            kind = d[p:p + 2]
            if kind == b"\x1bS":
                n = (d[p + 2] >> 6) + (d[p + 2] & 0x3F)
                if d[p + 3] == 0x41:
                    break
                p += 4 + n
                continue
            if kind != b"\x1bT":
                raise MrlError(f"unexpected bytes at offset {p}: {d[p:p + 4].hex(' ')}")
            c = d[p + 2]
            p += 3
            if c == 0:
                out.append(None)
                continue
            if c == 0x80:
                count, = struct.unpack_from("<H", d, p)
                p += 2
                out += [None] * count
                continue
            planes = []
            for _ in range(c & 0x7F):
                size, = struct.unpack_from("<H", d, p)
                raw = d[p + 2:p + 2 + size]
                p += 2 + size
                plane = unpackbits(raw) if c & 0x80 else raw
                planes.append(plane[:self.bytes_per_plane].ljust(self.bytes_per_plane, b"\0"))
            planes += [bytes(self.bytes_per_plane)] * (self.colours - len(planes))
            out.append(planes)
        return out
