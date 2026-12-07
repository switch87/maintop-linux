# SPDX-License-Identifier: LGPL-2.1-or-later
"""Tests for listing the commands and replies in a capture."""
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from xhg import capture                      # noqa: E402
from xhg import protocol as P                # noqa: E402


def write_record(f, kind, data, ticks):
    ioctl = 0x222051 if kind == "W" else 0x22204E
    f.write(capture.RECORD.pack(b"EZC1", 0, ticks, ioctl, 0, 0, len(data), len(data), 0) + data)


def test_commands_pairs_each_command_with_its_reply(tmp_path):
    path = tmp_path / "c.bin"
    q31 = P.query_payload(0x31)
    answer = struct.pack("<4H", 0x31, 1, 0, 2) + struct.pack("<5H", 2200, 80, 18, 1491, 410)
    with open(path, "wb") as f:
        t = 134_000_000_000_000_000
        write_record(f, "W", P.command(1, q31), t)
        write_record(f, "R", P.command(0x300, bytes(12)), t + 1)        # empty reply while busy
        write_record(f, "R", P.command(0x300, answer), t + 2)
        write_record(f, "W", P.command(2, P.query_payload(0x46, b"\x01")), t + 3)   # no reply recorded
    got = list(capture.commands(path))
    assert [(c[:8], r[:18] if r else r) for _, c, r in got] == [
        (q31[:8], answer[:18]), (P.query_payload(0x46, b"\x01")[:8], None)]
