# SPDX-License-Identifier: LGPL-2.1-or-later
"""Tests for reading and decoding the board's parameters."""
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

from xhg import board                        # noqa: E402
from xhg import protocol as P                # noqa: E402
from xhg.sender import Sender                # noqa: E402


class ParamBoard:
    """Answers every query with a fixed payload."""

    def __init__(self, answers):
        self.answers, self.queue, self.asked = answers, [], []

    def write(self, data):
        sub = data[38]
        self.asked.append(sub)
        self.queue.append(P.command(0x300, struct.pack("<4H", sub, 1, 0, 2) + self.answers.get(sub, b"")))

    def read(self):
        return self.queue.pop(0)


def test_read_blocks_asks_every_read():
    b = ParamBoard({0x31: struct.pack("<5H", 2200, 80, 18, 1491, 410)})
    blocks = board.read_blocks(Sender(b, sleep=lambda s: None))
    assert b.asked == [sub for sub, _ in board.READS]
    assert struct.unpack_from("<H", blocks[0x31], 16)[0] == 410


def test_field_value_and_groups():
    payload = struct.pack("<4H", 0x31, 1, 0, 2) + struct.pack("<5H", 2200, 80, 18, 1491, 410)
    fields = (board.Field("origin", "PRT ORIGIN:", "Print setup", 0x31, 16, unit="1/180 in"),
              board.Field("half", "HALF:", "Machine", 0x31, 8, scale=0.5),
              board.Field("missing", "X:", "Paper", 0x45, 8))
    groups = board.by_group({0x31: payload}, fields)
    assert list(groups) == list(board.GROUPS)
    assert groups["Print setup"] == [(fields[0], 410)]
    assert groups["Machine"] == [(fields[1], 1100.0)]
    assert groups["Paper"] == [(fields[2], None)]


def test_words_skip_the_status():
    payload = struct.pack("<4H", 0x31, 1, 0, 2) + struct.pack("<2H", 2200, 80)
    assert board.words(payload) == [(8, 2200), (10, 80)]
