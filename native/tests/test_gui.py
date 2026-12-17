# SPDX-License-Identifier: LGPL-2.1-or-later
"""Tests for the calibration tool's window (offscreen)."""
import os
import struct
import sys

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["XHG_MEDIA"] = "/nonexistent/media.json"       # not the media of this computer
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
    assert tabs == ["Info"] + list(board.GROUPS) + ["Media"]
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


BIDIR = bytearray(94)
BIDIR[:8] = struct.pack("<4H", 0x31, 1, 0, 2)
BIDIR[20:23] = bytes([21, 22, 24])


def bidir_board(saved, change=True):
    def save(speed, value):
        saved.append((speed, value))
        after = bytearray(BIDIR)
        if change:
            after[20 + board.BIDIR_SPEEDS[speed]] = value
        return {0x31: bytes(after)}
    return save


def test_bidir_box_saves_after_a_backup(monkeypatch, tmp_path):
    monkeypatch.setenv("LANGUAGE", "en")
    asked, saved = [], []
    w = MainWindow(lambda: {0x31: bytes(BIDIR)}, run=now, fields=FIELDS, backup_folder=tmp_path,
                   confirm=lambda text: asked.append(text) or True, save_bidir=bidir_board(saved))
    w.bidir_save.click()
    assert w.status.text() == "Read the printer first." and saved == []
    w.refresh()
    assert [w.bidir_speed.itemText(i) for i in range(w.bidir_speed.count())] == ["HIGH", "MID"]
    assert "21" in w.bidir_current.text()
    w.bidir_save.click()
    assert w.status.text() == "Nothing to change." and saved == []
    w.bidir_adjust.setValue(-4)
    w.bidir_save.click()
    assert "21" in asked[-1] and "17" in asked[-1]
    assert saved == [("HIGH", 17)]
    assert len(list(tmp_path.glob("backup-*.json"))) == 1
    assert w.status.text() == "BI-DIR HIGH saved: 17."
    assert "17" in w.bidir_current.text() and w.bidir_adjust.value() == 0


def test_bidir_mid_and_a_board_that_kept_its_value(monkeypatch, tmp_path):
    monkeypatch.setenv("LANGUAGE", "en")
    saved = []
    w = MainWindow(lambda: {0x31: bytes(BIDIR)}, run=now, fields=FIELDS, backup_folder=tmp_path,
                   confirm=lambda text: True, save_bidir=bidir_board(saved, change=False))
    w.refresh()
    w.bidir_speed.setCurrentText("MID")
    assert "22" in w.bidir_current.text()
    w.bidir_adjust.setValue(1)
    w.bidir_save.click()
    assert saved == [("MID", 23)]
    assert w.status.text() == "The board still reports 22."
    assert w.bidir_speed.currentText() == "MID"


def test_bidir_not_saved_without_yes_or_when_refused(monkeypatch, tmp_path):
    monkeypatch.setenv("LANGUAGE", "en")
    saved = []
    w = MainWindow(lambda: {0x31: bytes(BIDIR)}, run=now, fields=FIELDS, backup_folder=tmp_path,
                   confirm=lambda text: False, save_bidir=bidir_board(saved))
    w.refresh()
    w.bidir_adjust.setValue(2)
    w.bidir_save.click()
    assert saved == [] and not list(tmp_path.glob("backup-*.json"))

    def refuse(speed, value):
        raise board.NotIdle(board.IDLE)
    w = MainWindow(lambda: {0x31: bytes(BIDIR)}, run=now, fields=FIELDS, backup_folder=tmp_path,
                   confirm=lambda text: True, save_bidir=refuse)
    w.refresh()
    w.bidir_adjust.setValue(2)
    w.bidir_save.click()
    assert "IDLE" in w.status.text() and w.bidir_save.isEnabled()


def test_bidir_pattern_print(monkeypatch):
    monkeypatch.setenv("LANGUAGE", "en")
    printed, asked = [], []
    w = MainWindow(lambda: {0x31: bytes(BIDIR)}, run=now, fields=FIELDS,
                   confirm=lambda text: asked.append(text) or True, print_bidir=lambda: printed.append(1))
    w.bidir_print.click()
    assert printed == [1] and "paper" in asked[-1]
    assert w.status.text() == "BI-DIR pattern printed."
    w2 = MainWindow(lambda: {}, run=now, fields=FIELDS)
    assert not w2.bidir_print.isEnabled() and not w2.bidir_save.isEnabled()


def test_bidir_box_in_dutch(monkeypatch):
    monkeypatch.setenv("LANGUAGE", "nl")
    w = MainWindow(lambda: {0x31: bytes(BIDIR)}, run=now, fields=FIELDS)
    assert w.bidir_print.text() == "BI-DIR-patroon printen..."
    assert w.bidir_help.text() in i18n.NL.values()
    assert i18n.tr(board.IDLE, "nl") != board.IDLE


# -- media --------------------------------------------------------------------
from xhg import media                        # noqa: E402
from xhg.gui.media import MediaPage, drops_per_pixel          # noqa: E402

PAPER, WOOL = media.Medium("Paper", 4, black=0.25), media.Medium("Wool", deep_black=True)


def media_page(tmp_path, monkeypatch, known=(PAPER, WOOL), answer=True, **kw):
    """A MediaPage on a file with these media, and what it said, asked and sent to the queue."""
    monkeypatch.setenv("LANGUAGE", "en")
    file = tmp_path / "media.json"
    media.save(known, file)
    said, asked, queued = [], [], []
    names = {m.name for m in known}

    def update_queue(new):                                   # like cupsqueue.update
        if {m.name for m in new} == names:
            return False
        names.clear()
        names.update(m.name for m in new)
        queued.append(new)
        return True
    page = MediaPage(said.append, now, lambda text: asked.append(text) or answer, update_queue, file=file, **kw)
    return page, file, said, asked, queued


def test_media_page_shows_and_saves_a_medium(tmp_path, monkeypatch):
    page, file, said, _, queued = media_page(tmp_path, monkeypatch)
    assert [page.pick.itemText(i) for i in range(page.pick.count())] == ["Standard", "Paper", "Wool"]
    assert not page.settings.isEnabled() and not page.delete.isEnabled()      # Standard stays as it is
    page.pick.setCurrentIndex(1)
    assert page.settings.isEnabled() and page.intensity.currentData() == 4
    assert page.spins["black"].value() == 0.25 and not page.save.isEnabled()
    page.spins["m"].setValue(0.8)
    page.deep_black.setChecked(True)
    assert page.save.isEnabled()
    page.save.click()
    changed = media.Medium("Paper", 4, black=0.25, m=0.8, deep_black=True)
    assert media.load(file) == [changed, WOOL] and said == ["Paper saved."] and not page.save.isEnabled()
    assert page.pick.currentText() == "Paper" and queued == []                # the names did not change


def test_media_page_keeps_a_value_with_more_decimals(tmp_path, monkeypatch):
    fine = media.Medium("Fine", 2.5, black=0.333)
    page, file, *_ = media_page(tmp_path, monkeypatch, [fine])
    page.pick.setCurrentIndex(1)
    assert page.edited() == fine and not page.save.isEnabled()


def test_media_page_asks_before_it_drops_changes(tmp_path, monkeypatch):
    for answer, black in ((True, 0.5), (False, 0.25)):
        page, file, _, asked, _ = media_page(tmp_path, monkeypatch, answer=answer)
        page.pick.setCurrentIndex(1)
        page.spins["black"].setValue(0.5)
        page.pick.setCurrentIndex(2)
        assert asked == ["Save the changes to Paper?"] and page.pick.currentText() == "Wool"
        assert media.load(file)[0].black == black and page.deep_black.isChecked()


def test_media_page_adds_and_deletes_a_medium(tmp_path, monkeypatch):
    page, file, said, asked, queued = media_page(tmp_path, monkeypatch, ask_name=lambda: "Vinyl")
    page.pick.setCurrentIndex(1)
    page.new.click()                                         # starts as the one that is shown
    vinyl = media.Medium("Vinyl", 4, black=0.25)
    assert media.load(file) == [PAPER, WOOL, vinyl] and queued == [[PAPER, WOOL, vinyl]]
    assert page.pick.currentText() == "Vinyl" and said[-1] == "The media are in the print dialog."
    page.new.click()                                         # the name is there already
    assert len(media.load(file)) == 3 and said[-1] == "there is already a medium Vinyl"
    page.delete.click()
    assert asked == ["Delete the medium Vinyl?"] and media.load(file) == [PAPER, WOOL]
    assert queued[-1] == [PAPER, WOOL] and page.pick.currentText() == "Standard"


def test_media_page_keeps_the_edits_when_saving_fails(tmp_path, monkeypatch):
    page, file, said, *_ = media_page(tmp_path, monkeypatch)
    page.pick.setCurrentIndex(1)
    page.spins["black"].setValue(0.6)

    def full(*a):
        raise OSError("disk full")
    monkeypatch.setattr(media, "save", full)
    page.pick.setCurrentIndex(2)                             # asks, "yes", and then it fails
    assert page.pick.currentText() == "Paper" and page.spins["black"].value() == 0.6
    assert said[-1] == "disk full" and page.save.isEnabled()


def test_media_page_keeps_a_medium_that_another_program_added(tmp_path, monkeypatch):
    page, file, *_ = media_page(tmp_path, monkeypatch, ask_name=lambda: "Vinyl")
    canvas, card = media.Medium("Canvas"), media.Medium("Card", 3)
    page.pick.setCurrentIndex(1)
    page.spins["black"].setValue(0.5)
    media.save([PAPER, WOOL, canvas], file)
    page.save.click()
    changed = media.Medium("Paper", 4, black=0.5)
    assert media.load(file) == [changed, WOOL, canvas] and page.pick.count() == 4
    media.save([changed, WOOL, canvas, card], file)
    page.delete.click()
    assert media.load(file) == [WOOL, canvas, card]
    media.save([WOOL], file)
    page.new.click()
    assert [m.name for m in media.load(file)] == ["Wool", "Vinyl"]


def test_media_page_can_update_the_queue_again(tmp_path, monkeypatch):
    page, file, said, _, queued = media_page(tmp_path, monkeypatch)
    media.save([PAPER], file)                                # changed outside this window
    page.queue.click()
    assert queued == [[PAPER]] and said[-1] == "The media are in the print dialog."
    page.queue.click()
    assert len(queued) == 1 and said[-1] == "The media are in the print dialog."


@pytest.mark.parametrize("locale", ["nl_BE", "C", "en_US"])
def test_numbers_may_have_a_point_or_a_comma(tmp_path, monkeypatch, locale):
    # the test sheet says 0.5; Qt made that 0 with a Dutch locale, so no ink at all
    from PySide6.QtCore import QLocale
    from PySide6.QtTest import QTest
    page, *_ = media_page(tmp_path, monkeypatch)
    page.pick.setCurrentIndex(1)
    for name, text, want in (("m", "0.8", 0.8), ("m", "0,25", 0.25), ("c", ".5", 0.5), ("limit", "4,5", 4.5),
                             ("limit", "4.5", 4.5), ("limit", "0", 0)):
        spin = page.spins[name]
        spin.setLocale(QLocale(locale))
        spin.selectAll()
        QTest.keyClicks(spin, text)
        spin.interpretText()
        assert spin.value() == want, (name, text)
    assert page.edited().c == 0.5


def test_media_page_does_nothing_after_no(tmp_path, monkeypatch):
    printed = []
    page, file, _, asked, queued = media_page(tmp_path, monkeypatch, answer=False, print_test=printed.append)
    page.pick.setCurrentIndex(1)
    page.delete.click()
    page.test.click()
    assert len(asked) == 2 and printed == queued == [] and media.load(file) == [PAPER, WOOL]


def test_media_page_says_how_big_the_ink_test_is(tmp_path, monkeypatch):
    page, *_, asked, _ = media_page(tmp_path, monkeypatch, print_test=lambda medium: None)
    page.pick.setCurrentIndex(1)
    page.test.click()
    assert asked == ["This prints the ink test at Intensity 4: about 19 x 23 cm. Is the material ready?"]


def test_media_page_says_why_the_ink_test_failed(tmp_path, monkeypatch):
    def broken(medium):
        raise RuntimeError("no printer")
    page, _, said, *_ = media_page(tmp_path, monkeypatch, print_test=broken)
    page.test.click()
    assert said[-1] == "no printer" and page.test.isEnabled()


def test_window_asks_before_it_closes_during_a_print(tmp_path, monkeypatch):
    monkeypatch.setenv("LANGUAGE", "en")
    waiting, asked, answers = [], [], [True, False, True]
    w = MainWindow(lambda: {}, run=lambda fn, done: waiting.append(done), fields=FIELDS,
                   print_ink_test=lambda medium: None, media_file=tmp_path / "media.json",
                   confirm=lambda text: asked.append(text) or answers.pop(0))
    w.show()
    w.media.test.click()
    assert not w.close() and "A print is still going on" in asked[1]
    waiting[0](None, None)
    assert w.close() and len(asked) == 2


def test_media_page_waits_for_the_queue_before_the_next_name(tmp_path, monkeypatch):
    page, *_ = media_page(tmp_path, monkeypatch, ask_name=lambda: "Vinyl")
    waiting = []
    page.run = lambda fn, done: waiting.append((fn, done))                    # the password is being typed
    page.new.click()
    assert not page.new.isEnabled() and not page.delete.isEnabled() and not page.save.isEnabled()
    waiting[0][1](True, None)
    assert page.new.isEnabled() and page.delete.isEnabled()


def test_window_asks_before_it_closes_with_edits(tmp_path, monkeypatch):
    monkeypatch.setenv("LANGUAGE", "en")
    for answer, black in ((True, 0.5), (False, 0.25)):
        file, asked = media.save([PAPER], tmp_path / "media.json"), []
        w = MainWindow(lambda: {}, run=now, fields=FIELDS, media_file=file,
                       confirm=lambda text: asked.append(text) or answer)
        w.show()
        w.media.pick.setCurrentIndex(1)
        w.media.spins["black"].setValue(0.5)
        assert w.close() and asked == ["Save the changes to Paper?"] and media.load(file)[0].black == black
    w = MainWindow(lambda: {}, run=now, fields=FIELDS, media_file=file, confirm=lambda text: True)
    w.show()
    w.media.pick.setCurrentIndex(1)
    w.media.spins["black"].setValue(0.75)

    def full(*a):
        raise OSError("disk full")
    monkeypatch.setattr(media, "save", full)
    assert not w.close() and w.isVisible()                   # still there, with the edits


def test_media_page_says_when_the_queue_did_not_change(tmp_path, monkeypatch):
    page, file, said, *_ = media_page(tmp_path, monkeypatch, ask_name=lambda: "Vinyl")

    def refuse(known):
        raise RuntimeError("no permission to change the print queue")
    page.update_queue = refuse
    page.new.click()
    assert len(media.load(file)) == 3
    assert said[-1] == "Saved, but not in the print dialog yet: no permission to change the print queue"


def test_media_page_leaves_a_broken_file_alone(tmp_path, monkeypatch):
    monkeypatch.setenv("LANGUAGE", "en")
    file = tmp_path / "media.json"
    file.write_text("{")
    said = []
    page = MediaPage(said.append, now, lambda text: True, file=file)
    assert not page.isEnabled() and "cannot read" in page.help.text() and file.read_text() == "{"


def test_media_page_prints_the_ink_test(tmp_path, monkeypatch):
    printed = []
    page, _, said, asked, _ = media_page(tmp_path, monkeypatch, print_test=printed.append)
    page.pick.setCurrentIndex(1)
    page.intensity.setCurrentIndex(2)                        # not saved: the sheet has it anyway
    page.test.click()
    assert printed[0].intensity == 3 and "Intensity 3" in asked[0] and said[-1] == "Ink test printed."


def test_drops_per_pixel_follow_the_settings(tmp_path, monkeypatch):
    import numpy as np
    from xhg import chart
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    assert drops_per_pixel(PAPER) == []                      # no colour table
    table = np.zeros((17, 17, 17, 4, 3), np.float32)
    table[0, 0, 0, 0, 2] = 1
    chart.save_table(chart.default_table(1080, 4), table, 1080, "test")
    name, before, after = drops_per_pixel(PAPER)[0]
    assert (name, round(before, 2), round(after, 2)) == ("Black", 8, 3.5)
    grey = drops_per_pixel(media.Medium("Wool", 4, deep_black=True))[2]
    assert grey == ("Dark grey", 0, 8)                       # deep black: full black ink, colour under it


def test_window_keeps_the_edits_of_the_media_tab(tmp_path, monkeypatch):
    monkeypatch.setenv("LANGUAGE", "en")
    file = media.save([PAPER], tmp_path / "media.json")
    w = MainWindow(lambda: {0x31: PAYLOAD}, run=now, fields=FIELDS, media_file=file)
    w.media.pick.setCurrentIndex(1)
    w.media.spins["y"].setValue(0.5)
    w.refresh()
    assert w.tabs.widget(w.tabs.count() - 1) is w.media and w.media.spins["y"].value() == 0.5


def test_dutch_for_every_text_of_the_media_tab():
    import re
    from xhg import inktest
    folder = os.path.join(os.path.dirname(HERE), "xhg", "gui", "media.py")
    with open(folder) as f:
        source = re.sub(r'"\s*\n\s*"', "", f.read())          # strings over several lines
    texts = re.findall(r'tr\(\s*"([^"]+)"', source) + [row[0] for row in inktest.ROWS] + ["ink test", "no limit", "This medium",
                                                                                     inktest.SMALL_LABEL]
    from xhg.gui.media import COLOURS, SPINS
    texts += [label for _, label in SPINS] + [name for name, _ in COLOURS]
    assert len(texts) > 40 and [t for t in texts if t not in i18n.NL] == []
