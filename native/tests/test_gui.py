# SPDX-License-Identifier: LGPL-2.1-or-later
"""Tests for the calibration tool's window (offscreen)."""
import os
import struct
import sys

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from xhg.gui import i18n                     # noqa: E402


def test_dutch_when_the_system_speaks_dutch():
    assert i18n.tr("Read from printer", "nl") == "Uitlezen"
    assert i18n.tr("Read from printer", "en") == "Read from printer"
    assert i18n.tr("unknown text", "nl") == "unknown text"
    assert i18n.language({"LANGUAGE": "nl_BE:nl", "LANG": "en_US.UTF-8"}) == "nl"
    assert i18n.language({"LANG": "nl_BE.UTF-8"}) == "nl"
    assert i18n.language({}) == "en"


QtWidgets = pytest.importorskip("PySide6.QtWidgets")
from xhg import board                        # noqa: E402
from xhg.gui.window import MainWindow        # noqa: E402

APP = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
PAYLOAD = struct.pack("<4H", 0x31, 1, 0, 2) + struct.pack("<5H", 2200, 80, 18, 1491, 410)
FIELDS = (board.Field("origin", "PRT ORIGIN:", "Print setup", 0x31, 16, unit="1/180 in"),)


def now(fn, done):
    try:
        done(fn(), None)
    except Exception as e:
        done(None, e)


def texts(widget):
    """The shown values (read-only fields; not the line edit inside a spin box)."""
    return [w.text() for w in widget.findChildren(QtWidgets.QLineEdit) if w.isReadOnly()]


def test_window_shows_fields_by_tab(monkeypatch):
    monkeypatch.setenv("LANGUAGE", "en")
    w = MainWindow(lambda: {0x31: PAYLOAD}, run=now, fields=FIELDS)
    w.refresh()
    tabs = [w.tabs.tabText(i) for i in range(w.tabs.count())]
    assert tabs == ["Info"] + list(board.GROUPS)
    assert texts(w.tabs.widget(1)) == ["410 1/180 in"]
    assert w.status.text() == "Read from the printer."
    table = w.tabs.widget(0).findChild(QtWidgets.QTableWidget) or w.tabs.widget(0)
    assert table.item(4, 3).text() == "410"          # 0x31, offset 16 is the fifth word


def test_window_reports_errors(monkeypatch):
    monkeypatch.setenv("LANGUAGE", "en")

    def busy():
        raise RuntimeError("the printer is in use by MainTop")
    w = MainWindow(busy, run=now, fields=FIELDS)
    w.refresh()
    assert w.status.text() == "the printer is in use by MainTop"
    assert w.button.isEnabled()


def test_window_shows_named_values(monkeypatch):
    monkeypatch.setenv("LANGUAGE", "en")
    media = board.Field("media", "PRINT MEDIA:", "Paper", 0x31, 16, "<B", choices=("DYE", "ECO", "Photo"))
    payload = bytearray(PAYLOAD)
    payload[16] = 2
    w = MainWindow(lambda: {0x31: bytes(payload)}, run=now, fields=(media,))
    w.refresh()
    assert texts(w.tabs.widget(2)) == ["Photo"]


def test_window_shows_decimals_once(monkeypatch):
    monkeypatch.setenv("LANGUAGE", "en")
    origin = board.Field("origin", "PRT ORIGIN:", "Print setup", 0x31, 16, unit="mm", scale=25.4 / 180)
    w = MainWindow(lambda: {0x31: PAYLOAD}, run=now, fields=(origin,))
    w.refresh()
    assert texts(w.tabs.widget(1))[0] == "57.9 mm"


def test_origin_box_prints_the_test(monkeypatch):
    monkeypatch.setenv("LANGUAGE", "en")
    printed, asked = [], []
    w = MainWindow(lambda: {0x31: PAYLOAD}, run=now, fields=FIELDS,
                   print_origin_test=lambda: printed.append(1), confirm=lambda text: asked.append(text) or True)
    w.refresh()
    assert not hasattr(w, "origin_left")             # the panel's origin moves nothing (2026-12-07)
    assert "corner" in w.origin_help.text()
    w.origin_print.click()
    assert printed == [1] and len(asked) == 1
    assert w.status.text() == "Origin test printed."


def test_origin_test_is_not_printed_without_yes(monkeypatch):
    monkeypatch.setenv("LANGUAGE", "en")
    printed = []
    w = MainWindow(lambda: {0x31: PAYLOAD}, run=now, fields=FIELDS,
                   print_origin_test=lambda: printed.append(1), confirm=lambda text: False)
    w.origin_print.click()
    assert printed == []


def test_info_shows_the_firmware_and_tabs_point_to_the_panel(monkeypatch):
    monkeypatch.setenv("LANGUAGE", "en")
    payload = bytearray(94)
    payload[:8] = struct.pack("<4H", 0x31, 1, 0, 2)
    payload[74:82] = bytes([1, 1, 8, ord("a"), 1, 1, 1, ord("a")])
    w = MainWindow(lambda: {0x31: bytes(payload)}, run=now, fields=FIELDS)
    w.refresh()
    assert "M:1.1.8a" in w.firmware.text()
    maintenance = w.tabs.widget(1 + list(board.GROUPS).index("Maintenance"))
    labels = [l.text() for l in maintenance.findChildren(QtWidgets.QLabel)] or [maintenance.text()]
    assert any("panel" in t for t in labels)


def test_every_panel_note_has_a_dutch_text():
    assert all(text in i18n.NL for text in board.PANEL.values())


def test_backup_buttons(monkeypatch, tmp_path):
    monkeypatch.setenv("LANGUAGE", "en")
    shown = []
    w = MainWindow(lambda: {0x31: PAYLOAD}, run=now, fields=FIELDS, backup_folder=tmp_path,
                   choose_file=lambda: str(next(tmp_path.glob("backup-*.json"))),
                   show_text=lambda title, text: shown.append(text))
    w.save_backup.click()
    assert w.status.text() == "Read the printer first."
    w.refresh()
    w.save_backup.click()
    assert len(list(tmp_path.glob("backup-*.json"))) == 1 and "backup-" in w.status.text()
    w.compare_backup.click()
    assert shown == ["No differences."]
    w.blocks = {0x31: PAYLOAD[:16] + bytes([0x9b, 0x01])}      # PRT ORIGIN 411 instead of 410
    w.compare_backup.click()
    assert "410 -> 411" in shown[-1] or "PRT ORIGIN" in shown[-1]


def test_save_board_log(monkeypatch, tmp_path):
    monkeypatch.setenv("LANGUAGE", "en")
    w = MainWindow(lambda: {0x31: PAYLOAD}, run=now, fields=FIELDS, backup_folder=tmp_path,
                   read_log=lambda: "Swath ready\n")
    w.save_log.click()
    logs = list(tmp_path.glob("log-*.txt"))
    assert len(logs) == 1 and logs[0].read_text() == "Swath ready\n"
    assert "log-" in w.status.text()
    w2 = MainWindow(lambda: {}, run=now, fields=FIELDS)
    assert not w2.save_log.isEnabled()
