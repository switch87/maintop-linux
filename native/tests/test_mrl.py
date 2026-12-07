# SPDX-License-Identifier: LGPL-2.1-or-later
"""Tests for the MRL reader. Every file here is built by the test itself."""
import os
import struct
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from xhg import mrl                     # noqa: E402


def esc_s(tag, data=b""):
    assert len(data) < 64
    return b"\x1bS" + bytes([len(data), tag]) + data


def header(width=40, height=5, colours=2, depth=4, xdpi=720, ydpi=360):
    return (b"\0\0\0\0" + esc_s(0x00, b"MRL\0") + esc_s(0x01, struct.pack("<HH", xdpi, ydpi))
            + esc_s(0x02, struct.pack("<II", width, height)) + esc_s(0x03, bytes([colours]))
            + esc_s(0x04, bytes([depth])) + esc_s(0x40))


def packbits(data):
    """A simple encoder: runs of 3 or more become repeats, the rest literals."""
    out, i = bytearray(), 0
    while i < len(data):
        j = i
        while j < len(data) and j - i < 128 and data[j] == data[i]:
            j += 1
        if j - i >= 3:
            out += bytes([257 - (j - i), data[i]])
            i = j
            continue
        j = i
        while j < len(data) and j - i < 128 and not (j + 2 < len(data) and data[j] == data[j + 1] == data[j + 2]):
            j += 1
        out += bytes([j - i - 1]) + data[i:j]
        i = j
    return bytes(out)


def line(planes, compressed=True):
    body = b""
    for p in planes:
        d = packbits(p) if compressed else p
        body += struct.pack("<H", len(d)) + d
    return b"\x1bT" + bytes([len(planes) | (0x80 if compressed else 0)]) + body


def test_packbits_decoder():
    # literal 2 bytes, no-op, run of 128 zeros, run of 3 x 0xAB
    assert mrl.unpackbits(bytes([1, 0x03, 0x80, 0x80, 0x81, 0x00, 0xFE, 0xAB])) == \
        b"\x03\x80" + b"\0" * 128 + b"\xab" * 3


def test_header():
    f = mrl.MrlFile(header() + esc_s(0x41))
    assert (f.width, f.height, f.colours, f.depth, f.xdpi, f.ydpi) == (40, 5, 2, 4, 720, 360)
    assert f.bytes_per_plane == 10          # 2 bits per pixel
    assert f.lines() == []


def test_lines_of_every_kind():
    a, b = bytes(range(1, 11)), b"\x55" * 4         # b is cut short: trailing zeros left out
    data = (header() + line([a, b]) + line([a, a], compressed=False)
            + b"\x1bT\x00" + b"\x1bT\x80" + struct.pack("<H", 2) + esc_s(0x41))
    got = mrl.MrlFile(data).lines()
    assert got[0] == [a, b + b"\0" * 6]
    assert got[1] == [a, a]
    assert got[2:] == [None, None, None]


def test_planes_left_out_at_the_end_are_empty():
    # MainTop leaves out trailing planes without ink (seen in a photo job of 07/12)
    got = mrl.MrlFile(header() + line([b"\x05"]) + esc_s(0x41)).lines()
    assert got == [[b"\x05" + b"\0" * 9, b"\0" * 10]]


def test_print_to_file_has_no_prefix():
    # MainTop's "Print to File" writes the same format without the 4 bytes of the spool file
    f = mrl.MrlFile(header()[4:] + line([b"\x01"]) + esc_s(0x41))
    assert f.width == 40 and len(f.lines()) == 1


def test_rejects_other_files():
    with pytest.raises(mrl.MrlError):
        mrl.MrlFile(b"\0\0\0\0PK\x03\x04")


def test_pixels_msb_first():
    assert list(mrl.pixels(b"\x1b\xc0", 6)) == [0, 1, 2, 3, 3, 0]
