# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Gert Pellin
"""The RIP's output: four planes (K C M Y) of 2-bit pixels at xdpi x ydpi dpi (360 across
unless given).

A Raster has the interface of xhg.mrl.MrlFile (width, height, xdpi, ydpi, colours,
bytes_per_plane, lines()), so xhg.convert.convert() takes it as it is, and save()
writes it as an MRL file that MainTop's tools and `xhgprint mrl` can read.
"""
import struct

import numpy as np


def pack(values):
    """(lines, width) values 0..3 -> (lines, bytes) uint8, 4 pixels per byte, first in the high bits."""
    lines, width = values.shape
    padded = np.zeros((lines, -(-width // 4) * 4), np.uint8)
    padded[:, :width] = values
    q = padded.reshape(lines, -1, 4)
    return (q[..., 0] << 6) | (q[..., 1] << 4) | (q[..., 2] << 2) | q[..., 3]


def planes(mrl):
    """Any spool file or Raster as an array (colours, lines, width) of values 0..3."""
    lines = mrl.lines()
    out = np.zeros((mrl.colours, len(lines), mrl.width), np.uint8)
    for y, line in enumerate(lines):
        if line is None:
            continue
        for c, plane in enumerate(line):
            b = np.frombuffer(plane, np.uint8)
            px = np.stack([b >> 6, (b >> 4) & 3, (b >> 2) & 3, b & 3], 1).reshape(-1)
            out[c, y] = px[:mrl.width]
    return out


def _record(tag, data=b""):
    return b"\x1bS" + bytes([len(data), tag]) + data


class Raster:
    colours = 4

    def __init__(self, data, width, ydpi, rich_black_done=False, xdpi=360):
        """data: (4, lines, bytes_per_plane) uint8, packed with pack(). rich_black_done says
        that C, M and Y under full black are in it already, so convert() must not add them."""
        self.rich_black_done = rich_black_done
        self.data = data
        self.width = width
        self.xdpi, self.ydpi = xdpi, ydpi
        self.height = data.shape[1]
        self.bytes_per_plane = data.shape[2]

    def lines(self):
        out = []
        for y in range(self.height):
            line = [self.data[c, y].tobytes() for c in range(self.colours)]
            out.append(line if any(p.strip(b"\0") for p in line) else None)
        return out

    def to_bytes(self):
        out = bytearray(4)
        out += _record(0x00, b"MRL\0") + _record(0x01, struct.pack("<HH", self.xdpi, self.ydpi))
        out += _record(0x02, struct.pack("<II", self.width, self.height))
        out += _record(0x03, bytes([self.colours])) + _record(0x04, bytes([4]))
        out += _record(0x50, bytes([1, 4, 0, 0])) + _record(0x51, bytes([1, 4, 0, 0])) + _record(0x40)
        for line in self.lines():
            if line is None:
                out += b"\x1bT\x00"
                continue
            out += b"\x1bT" + bytes([self.colours])
            for plane in line:
                out += struct.pack("<H", len(plane)) + plane
        return bytes(out + _record(0x41))

    def save(self, path):
        with open(path, "wb") as f:
            f.write(self.to_bytes())
