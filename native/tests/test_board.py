# SPDX-License-Identifier: LGPL-2.1-or-later
"""Tests for reading and decoding the board's parameters."""
import os
import struct
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

from xhg import board                        # noqa: E402
from xhg import protocol as P                # noqa: E402
from xhg.sender import Sender                # noqa: E402


class ParamBoard:
    """Answers every query with a fixed payload (ok 0: refuses every query)."""

    def __init__(self, answers, ok=1):
        self.answers, self.ok, self.queue, self.asked, self.written = answers, ok, [], [], []

    def write(self, data):
        sub = data[38]
        self.asked.append(sub)
        self.written.append(data[P.HEADER_SIZE:P.HEADER_SIZE + P.CMD_PAYLOAD])
        self.queue.append(P.command(0x300, struct.pack("<4H", sub, self.ok, 0, 2) + self.answers.get(sub, b"")))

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


def test_choices_name_the_value():
    f = board.Field("media", "PRINT MEDIA:", "Paper", 0x30, 8, "<B", choices=("DYE", "ECO", "Photo"))
    assert f.value({0x30: bytes(8) + b"\x02"}) == "Photo"
    assert f.value({0x30: bytes(8) + b"\x07"}) == 7          # outside the list: the number


def test_fields_are_consistent():
    keys = [f.key for f in board.FIELDS]
    assert len(set(keys)) == len(keys) and "prt_origin" in keys
    for f in board.FIELDS:
        assert f.group in board.GROUPS and f.label.endswith(":")
        assert f.value({f.sub: bytes(94)}) is not None      # fits in an answer


MAPPED = [
    # key, sub, offset, raw value on 2026-12-07, value as the vendor tool shows it
    ("prt_origin", 0x31, 16, 410, pytest.approx(57.856, abs=0.001)),
    ("print_offset", 0x30, 80, 50, 50),
    ("feather_mode", 0x30, 84, 0, "MODE1"),
    ("feather_depth", 0x30, 85, 60, 60),
    ("bar_margin", 0x30, 90, 2, 2),
    ("bar_width", 0x30, 91, 4, 4),
    ("config1", 0x30, 82, 48, 48),
    ("config2", 0x31, 12, 18, 18),
    ("step_pulse", 0x30, 8, 409600, 409600),
    ("print_media", 0x30, 86, 2, "Photo"),
    ("step_1pass", 0x30, 18, 5642, 5642),
    ("step_dye_2pass", 0x30, 20, 5645, 5645),
    ("step_photo_4pass", 0x30, 44, 8070, 8070),
    ("step_others_8pass", 0x30, 78, 5645, 5645),
    ("bidir_high", 0x31, 20, 21, 21),
    ("bidir_mid", 0x31, 21, 22, 22),
    ("bidir_low", 0x31, 22, 24, 24),
    ("ink_k1", 0x31, 34, 5, 5),
    ("ink_c1", 0x31, 39, 0, 0),
    ("config", 0x31, 72, 10049, 10049),
]


def test_each_mapped_field_decodes_as_the_vendor_tool_shows_it():
    fields = {f.key: f for f in board.FIELDS}
    for key, sub, offset, raw, shown in MAPPED:
        payload = bytearray(94)
        struct.pack_into(fields[key].fmt, payload, offset, raw)
        assert fields[key].sub == sub and fields[key].offset == offset, key
        assert fields[key].value({sub: bytes(payload)}) == shown, key



def test_firmware_from_the_answer_to_0x31():
    payload = bytearray(94)
    payload[74:82] = bytes([1, 1, 8, ord("a"), 1, 1, 1, ord("a")])
    assert board.firmware({0x31: bytes(payload)}) == "M:1.1.8a C:1.1.1a"
    assert board.firmware({}) == ""


def test_the_panel_does_maintenance_station_and_machine():
    assert set(board.PANEL) == {"Maintenance", "Station", "Machine"}
    assert all("panel" in text for text in board.PANEL.values())


class LogBoard(ParamBoard):
    """Answers 0x4b with the next 80 bytes of a log."""

    def __init__(self, text):
        super().__init__({})
        self.text = text

    def write(self, data):
        sub = data[38]
        self.asked.append(sub)
        chunk, self.text = self.text[:80].ljust(80, b"\0"), self.text[80:]
        self.queue.append(P.command(0x300, struct.pack("<4H", sub, 1, 0, 0) + chunk))


def test_read_log_joins_the_answers():
    log = "".join(f"Swath ready/4h55m{4459 + i}\r\n正在打印作业.../4h55m\r\n" for i in range(6)).encode("gbk")
    b = LogBoard(log)
    text = board.read_log(Sender(b, sleep=lambda s: None), answers=3)
    assert b.asked == [0x4b] * 3
    assert text.startswith("Swath ready/4h55m4459\n正在打印作业")
    assert "\r" not in text and "\0" not in text


class RingLogBoard(ParamBoard):
    """Answers 0x4b with the next 80 bytes of a short log that it reads round and round."""

    def __init__(self, log):
        super().__init__({})
        self.log, self.pos = log, 0

    def write(self, data):
        self.asked.append(data[38])
        chunk = bytes(self.log[(self.pos + i) % len(self.log)] for i in range(80))
        self.pos = (self.pos + 80) % len(self.log)
        self.queue.append(P.command(0x300, struct.pack("<4H", 0x4b, 1, 0, 0) + chunk))


def test_read_log_stops_where_a_short_log_starts_again():
    log = b"ResetMinutesCnt!/0h0m1\r\nTotalM2=1.0,M:3/0h0m1\r\nHeadNum:1,PrtMode,RegCfg:114/0h0m1\r\n"
    b = RingLogBoard(log)
    text = board.read_log(Sender(b, sleep=lambda s: None))
    assert text == log.decode().replace("\r\n", "\n")
    assert len(b.asked) < 10


def test_save_bidir_sends_what_the_vendor_tool_sends():
    b = ParamBoard({})
    board.save_bidir(Sender(b, sleep=lambda s: None), "MID", 22)
    assert b.written[-1][:12] == bytes.fromhex("010031864806470116000100")   # as captured 2026-12-07 23:45
    board.save_bidir(Sender(b, sleep=lambda s: None), "HIGH", 21)
    assert b.written[-1][:12] == bytes.fromhex("010031864806470115000000")


def test_save_bidir_explains_the_idle_screen():
    b = ParamBoard({}, ok=0)
    with pytest.raises(board.NotIdle) as e:
        board.save_bidir(Sender(b, sleep=lambda s: None), "HIGH", 21)
    assert "IDLE" in str(e.value)


def test_save_bidir_only_writes_what_was_seen():
    b = ParamBoard({})
    for speed, value in (("LOW", 24), ("HIGH", 300), ("HIGH", -1)):
        with pytest.raises(ValueError):
            board.save_bidir(Sender(b, sleep=lambda s: None), speed, value)
    assert b.written == []


def test_bidir_fields_by_speed():
    payload = bytearray(94)
    payload[20:23] = bytes([21, 22, 24])
    blocks = {0x31: bytes(payload)}
    assert [board.field(board.BIDIR_FIELDS[s]).value(blocks) for s in ("HIGH", "MID", "LOW")] == [21, 22, 24]
