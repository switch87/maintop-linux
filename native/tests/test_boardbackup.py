# SPDX-License-Identifier: LGPL-2.1-or-later
"""Tests for backups of the board's parameters."""
import os
import sys
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from xhg import board, boardbackup           # noqa: E402


def test_backup_round_trip_and_differences(tmp_path):
    a = {0x31: bytes(range(94)), 0x30: bytes(94)}
    path = boardbackup.save(a, tmp_path / "board", when=datetime(2026, 12, 7, 20, 15, 0))
    assert path.name == "backup-20261207-201500.json"
    assert boardbackup.load(path) == a
    b = dict(a)
    changed = bytearray(a[0x31])
    changed[20] = 99
    b[0x31] = bytes(changed)
    field = board.Field("bidir_high", "BI-DIR HIGH:", "Alignment", 0x31, 20, "<B")
    assert boardbackup.differences(a, b, (field,)) == [("BI-DIR HIGH:", 20, 99)]
    assert boardbackup.differences(a, b, ()) == [("0x31 offset 20", 20, 99)]
    assert boardbackup.differences(a, a) == []


def test_backups_go_to_the_data_folder(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    assert boardbackup.folder() == tmp_path / "maintop-linux" / "board"
