# Calibration tool, part 3: firmware, panel hints, backups and the board's log

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** finish what `xhgcal` can do without ink and without writing to the board: show the firmware, point to the printer's panel for what it does itself, save and compare parameter backups, and save the board's log.

**Architecture:** The printer's panel prints the nozzle check and cleans (C7 panel manual, chapter 5), and holds the ink station and machine settings (chapter 4), so those tabs say where to find them instead of rebuilding them. Calibrations (bidirectional, step, vertical, colour order, waveform) are done with the PC tool (chapter 3) and come in part 4, with writes. Backups are JSON files with every raw answer, so nothing is lost even where the meaning is unknown. The board's log is a ring buffer of 48,000 bytes of text, read with 600 queries `0x4b` of 80 bytes each (as the vendor tool's GET INFO does; the vendor tool then sends `0x4c`, which got no answer, so it is left out).

**Tech stack:** Python 3, PySide6, pytest.

---

### Task 1: firmware on the Info tab

**Files:** `native/xhg/board.py`, `native/xhg/gui/window.py`, tests.

- [ ] Test (`test_board.py`):

```python
def test_firmware_from_the_answer_to_0x31():
    payload = bytearray(94)
    payload[74:82] = bytes([1, 1, 8, ord("a"), 1, 1, 1, ord("a")])
    assert board.firmware({0x31: bytes(payload)}) == "M:1.1.8a C:1.1.1a"
    assert board.firmware({}) == ""
```

- [ ] Implement `firmware(blocks)`: from `0x31`, bytes 74–77 and 78–81 as `"{a}.{b}.{c}{chr(d)}"`, "M:… C:…"; "" without `0x31`. The Info tab shows it in a label above the table (`self.firmware`), test in `test_gui.py`: after reading a payload with those bytes, `w.firmware.text()` contains `M:1.1.8a`.
- [ ] Commit `xhgcal: firmware on the Info tab`.

### Task 2: the panel's part

**Files:** `native/xhg/board.py`, `native/xhg/gui/window.py`, `native/xhg/gui/i18n.py`, tests.

- [ ] Test: `board.PANEL` has a text for "Maintenance", "Station" and "Machine"; in the window those tabs show their text (a `QLabel` with "panel" in it).
- [ ] Implement `PANEL = {"Maintenance": "Nozzle check and cleaning are on the printer's panel: OPERATION → PRINT NOZZLE and CLEANING (automatic, or pump, wipe and nozzle clean by hand).", "Station": "Cap, wipe and spit settings are on the printer's panel: SETUP → STATION SETUP.", "Machine": "Machine settings are on the printer's panel: SETUP → SYSTEM SETUP (MACHINE SET: hold the right key and press confirm; factory settings)."}`; `_group_tab` shows the panel text under any fields; Dutch translations in `i18n.NL`.
- [ ] Commit `xhgcal: point to the printer's panel for maintenance, station and machine`.

### Task 3: backups

**Files:** create `native/xhg/boardbackup.py`, `native/tests/test_boardbackup.py`; `window.py`, `native/xhgcal`, `i18n.py`, `test_gui.py`.

- [ ] Tests:

```python
def test_backup_round_trip_and_differences(tmp_path):
    a = {0x31: bytes(range(94)), 0x30: bytes(94)}
    path = boardbackup.save(a, tmp_path, when=datetime(2026, 12, 7, 20, 15, 0))
    assert path.name == "backup-20261207-201500.json"
    assert boardbackup.load(path) == a
    b = dict(a)
    changed = bytearray(a[0x31]); changed[20] = 99; b[0x31] = bytes(changed)
    field = board.Field("bidir_high", "BI-DIR HIGH:", "Alignment", 0x31, 20, "<B")
    assert boardbackup.differences(a, b, (field,)) == [("BI-DIR HIGH:", 20, 99)]
    raw = boardbackup.differences(a, b, ())
    assert raw == [("0x31 offset 20", 20, 99)]
```

- [ ] Implement: `save(blocks, folder, when=None)` writes `{"saved": iso time, "firmware": board.firmware(blocks), "blocks": {"0x31": hex, ...}, "fields": {key: value}}` to `folder/backup-YYYYmmdd-HHMMSS.json` (folder created) and returns the path; `load(path)` returns the blocks; `differences(old, new, fields=board.FIELDS)` lists `(label, old value, new value)` for fields that differ, then `("0xNN offset O", old byte, new byte)` for raw bytes that no field covers. `BACKUPS = ~/.local/share/maintop-linux/board` (XDG_DATA_HOME respected).
- [ ] Window: buttons "Save backup" (saves the last reading; status shows the path) and "Compare with backup..." (file dialog in `BACKUPS`, injectable `choose_file` for tests; shows the differences in a dialog, or "No differences."). Both need a reading first.
- [ ] Commit `xhgcal: save and compare backups of the board's parameters`.

### Task 4: the board's log

**Files:** `native/xhg/board.py`, `window.py`, `native/xhgcal`, tests.

- [ ] Test with `ParamBoard` answering `0x4b` with `struct.pack("<4H", 0x4b, 1, 0, 0) + chunk` (80 bytes of text per answer): `board.read_log(sender, answers=3)` returns the text of the three chunks, decoded as GBK with replacement; the queries were three times `0x4b`.
- [ ] Implement `LOG_ANSWERS = 600`, `read_log(sender, answers=LOG_ANSWERS)`: `b"".join(answer.payload[8:88])`, NUL bytes dropped, decoded `gbk` with `errors="replace"`, CRLF to LF.
- [ ] Window: button "Save board log..." (injectable `read_log` callable, run with `run`); saves to `BACKUPS/log-YYYYmmdd-HHMMSS.txt` and shows the path. `native/xhgcal` passes a `read_log` that opens the printer like `read`.
- [ ] Commit `xhgcal: save the board's log`.

### Task 5: docs and live check

- [ ] Live (no ink, no writes): read, save a backup, compare it with itself ("No differences."), save the log; check the log reads as text.
- [ ] `native/README.md` (xhgcal), spec (parts 3 to 5 after what the panel does), memory; commit and push.
