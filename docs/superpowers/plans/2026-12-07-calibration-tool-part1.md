# Calibration tool, part 1: read and show the board's parameters

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `native/xhgcal`, a PySide6 window that reads every parameter the vendor's calibration tool reads and shows it under the vendor tool's labels, without ink and without writing to the board.

**Architecture:** `xhg/capture.py` gets `commands()` to list queries and replies in a capture, exposed as `xhgprint queries`; with it, the vendor tool's reads are mapped (task 2) into `docs/board-parameters.md`. `xhg/board.py` reads those blocks through `Sender.query` and decodes them with a field table. `xhg/gui/` shows them in tabs; the printer is opened only while reading, so CUPS and MainTop can use it otherwise.

**Tech stack:** Python 3, PySide6 6.11 (installed on terra), pytest, the existing `Sender`, `Printer` and protocol code. Spec: `docs/superpowers/specs/2026-12-07-calibration-tool-design.md`.

---

## File structure

| File | Responsibility |
|---|---|
| `native/xhg/capture.py` (modify) | `commands(path)`: every command with its reply |
| `native/xhgprint` (modify) | `xhgprint queries CAPTURE` |
| `docs/board-parameters.md` (new) | what each reply byte means, found from the vendor tool |
| `native/xhg/board.py` (new) | `READS`, `GROUPS`, `Field`, `FIELDS`, `read_blocks`, `by_group`, `words` |
| `native/xhg/gui/__init__.py`, `i18n.py`, `window.py` (new) | Dutch translation; the window |
| `native/xhgcal` (new) | starts the window, opens the printer per read |
| `desktop/install-xhgcal.sh` (new) | menu entry |
| `native/tests/test_capture_commands.py`, `test_board.py`, `test_gui.py` (new) | tests |
| `native/README.md`, `docs/protocol.md`, spec (modify) | docs |

---

### Task 1: list the commands in a capture

**Files:** modify `native/xhg/capture.py`, `native/xhgprint`; create `native/tests/test_capture_commands.py`

- [ ] **Step 1: failing test**

```python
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
```

- [ ] **Step 2:** `python3 -m pytest native/tests/test_capture_commands.py -v` → FAIL, `module 'xhg.capture' has no attribute 'commands'`.

- [ ] **Step 3: implement** (append to `native/xhg/capture.py`)

```python
def commands(path):
    """Yield (time, payload, reply payload or None) for every command in a capture (not print
    data). Empty replies (op 0, the board is busy) are skipped."""
    pending = None
    for kind, when, data in records(path):
        if len(data) != P.CMD_SIZE or not data.startswith(P.MAGIC + P.TAG_CMD):
            continue
        payload = data[P.HEADER_SIZE:P.HEADER_SIZE + P.CMD_PAYLOAD]
        if kind == "W":
            if pending:
                yield pending + (None,)
            pending = (when, payload)
        elif kind == "R" and pending and struct.unpack_from("<H", payload, 0)[0] != 0:
            yield pending + (payload,)
            pending = None
    if pending:
        yield pending + (None,)
```

- [ ] **Step 4:** run the test → PASS.

- [ ] **Step 5: `xhgprint queries`.** In `native/xhgprint` add to the docstring `xhgprint queries CAPTURE.bin [--all]   list the queries and settings in a capture, with the answers`, and:

```python
def cmd_queries(a):
    from xhg import capture
    for when, payload, reply in capture.commands(a.capture):
        op = payload[0] | payload[1] << 8
        if op != P.OP_QUERY and not a.all:
            continue
        what = f"query {payload[6]:#04x} {payload[8:24].hex(' ')}" if op == P.OP_QUERY else \
            f"op {op} {payload[4:24].hex(' ')}"
        answer = reply.rstrip(b"\0").hex(" ") if reply else "(no answer)"
        print(f"{when:%H:%M:%S.%f}  {what}\n    -> {answer}")
```

with the parser `p = sub.add_parser("queries"); p.add_argument("capture"); p.add_argument("--all", action="store_true", help="also list job commands"); p.set_defaults(fn=cmd_queries)`. Check: `native/xhgprint queries ~/.local/share/wineprefixes/maintop/drive_c/ezusbwine/capture_20261206_114244.bin | head` shows queries 0x30, 0x31 with `98 08 50 00 12 00 d3 05 9a 01` in the answer.

- [ ] **Step 6:** `python3 -m pytest native/tests -q` all pass; commit `xhgprint queries: list the queries in a capture`.

### Task 2: map the vendor tool's parameters (no code)

Read-only: nothing is printed and no value is changed. The vendor tool itself writes `0x46` when it connects, as it does every time it is opened.

- [ ] **Step 1:** check that no Wine program runs (`pgrep -af "wine|\.exe"` empty) and the printer is connected (`lsusb | grep 2408`). Never stop a Wine program of the user.
- [ ] **Step 2:** start a virtual screen if `:5` is free: `Xvfb :5 -screen 0 1600x1000x24` (in the background), then `DISPLAY=:5 WINEPREFIX=~/.local/share/wineprefixes/maintop wine 'C:\MainTop\CURVE\CalibrationTool_1.0.17.exe'` (in the background). Note the newest `capture_*.bin` in `drive_c/ezusbwine/`.
- [ ] **Step 3:** screenshot with `import -display :5 -window root shot.png` (scratchpad), view it, and wait for ON LINE. For each button that opens a settings dialog (`PRINT SET UP`, `MACHINE PARAMETERS`, `STATION PARAMETERS`, `CALIBRATION PARAMETERS`, `ADVANCED SETTING`, `MORE...`, `GET INFO...` and the like): note the time, click it (`xdotool mousemove X Y click 1` with `DISPLAY=:5`), screenshot, then close it with CANCEL or the window's close button, never OK, SET, WRITE or APPLY.
- [ ] **Step 4:** close the tool with EXIT. Only if it hangs and no other Wine program runs: `wineserver -k` for that prefix.
- [ ] **Step 5:** `native/xhgprint queries CAPTURE` and match: for every dialog, the queries sent when it opened, and for every value on the screenshot, where it is in the answer (offset, u8/u16/u32, unit, scale).
- [ ] **Step 6:** write `docs/board-parameters.md`: per query, a table *offset | type | vendor label | tab | value on 2026-12-07 | unit*, plus the queries each dialog sends and anything unclear. No vendor data beyond these parameter values. Commit `Map the board parameters the calibration tool reads`.
- [ ] **Step 7:** delete the screenshots; stop Xvfb if it was started here.

### Task 3: `board.py`

**Files:** create `native/xhg/board.py`, `native/tests/test_board.py`

- [ ] **Step 1: failing tests**

```python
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
```

- [ ] **Step 2:** `python3 -m pytest native/tests/test_board.py -v` → FAIL (no module `xhg.board`).

- [ ] **Step 3: implement `native/xhg/board.py`**

```python
# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Gert Pellin
"""The board's parameters: what the vendor's calibration tool reads, decoded.

See docs/board-parameters.md for where each value is and how it was found.
"""
import struct
from dataclasses import dataclass

from . import protocol as P

# (sub-command, arguments) of the read-only queries the calibration tool sends
READS = ((0x30, bytes.fromhex("01001100")), (0x31, b""), (0x32, b""), (0x45, b""))
# the tabs of the window, in the vendor tool's order
GROUPS = ("Print setup", "Paper", "Alignment", "Maintenance", "Station", "Machine", "Others")


@dataclass(frozen=True)
class Field:
    key: str            # our name
    label: str          # the vendor tool's label
    group: str          # one of GROUPS
    sub: int            # the query whose answer holds it
    offset: int         # in the answer's payload
    fmt: str = "<H"
    unit: str = ""
    scale: float = 1.0  # shown value = raw value * scale

    def value(self, blocks):
        payload = blocks.get(self.sub)
        if payload is None or self.offset + struct.calcsize(self.fmt) > len(payload):
            return None
        raw = struct.unpack_from(self.fmt, payload, self.offset)[0]
        return raw * self.scale if self.scale != 1 else raw


FIELDS = ()             # filled in task 7 from docs/board-parameters.md


def read_blocks(sender, reads=READS, wait_busy=None, timeout=120):
    """{sub-command: answer payload} for every read."""
    return {sub: sender.query(P.query_payload(sub, args), timeout=timeout, wait_busy=wait_busy).payload
            for sub, args in reads}


def by_group(blocks, fields=None):
    """{group: [(field, value or None)]} for every group, in GROUPS order."""
    out = {g: [] for g in GROUPS}
    for f in (FIELDS if fields is None else fields):
        out[f.group].append((f, f.value(blocks)))
    return out


def words(payload, start=8):
    """(offset, value) of every u16 after the answer's status words."""
    return [(o, struct.unpack_from("<H", payload, o)[0]) for o in range(start, len(payload) - 1, 2)]
```

- [ ] **Step 4:** run the tests → PASS. Note: `words` of a real 94-byte payload gives offsets 8 to 92.
- [ ] **Step 5:** commit `board.py: read and decode the board's parameters`.

### Task 4: Dutch translation

**Files:** create `native/xhg/gui/__init__.py` (licence header and one-line docstring only), `native/xhg/gui/i18n.py`; tests in `native/tests/test_gui.py`

- [ ] **Step 1: failing test** (start of `native/tests/test_gui.py`)

```python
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
```

- [ ] **Step 2:** run → FAIL (no module).
- [ ] **Step 3: implement `native/xhg/gui/i18n.py`**

```python
# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Gert Pellin
"""The window's texts in Dutch, chosen from the system language. Labels of the vendor tool
(PRT ORIGIN: and so on) stay as they are, so they can be found in its manual."""
import os

NL = {
    "XP600 calibration (maintop-linux)": "XP600-kalibratie (maintop-linux)",
    "Read from printer": "Uitlezen",
    "Reading...": "Bezig met uitlezen...",
    "Read from the printer.": "Uitgelezen.",
    "Not read yet.": "Nog niet uitgelezen.",
    "Nothing here yet.": "Hier staat nog niets.",
    "Info": "Info",
    "Print setup": "Printinstellingen",
    "Paper": "Papier",
    "Alignment": "Uitlijning",
    "Maintenance": "Onderhoud",
    "Station": "Station",
    "Machine": "Machine",
    "Others": "Overige",
    "Query": "Vraag",
    "Offset": "Plaats",
    "Value": "Waarde",
}


def language(environ=os.environ):
    for var in ("LANGUAGE", "LC_ALL", "LC_MESSAGES", "LANG"):
        value = environ.get(var)
        if value:
            return value.split(":")[0][:2]
    return "en"


def tr(text, lang=None):
    return NL.get(text, text) if (lang or language()) == "nl" else text
```

- [ ] **Step 4:** run → PASS. Commit `xhgcal: Dutch texts`.

### Task 5: the window

**Files:** create `native/xhg/gui/window.py`; add tests to `native/tests/test_gui.py`

- [ ] **Step 1: failing tests** (append)

```python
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
    return [w.text() for w in widget.findChildren(QtWidgets.QLineEdit)]


def test_window_shows_fields_by_tab(monkeypatch):
    monkeypatch.setenv("LANGUAGE", "en")
    w = MainWindow(lambda: {0x31: PAYLOAD}, run=now, fields=FIELDS)
    w.refresh()
    tabs = [w.tabs.tabText(i) for i in range(w.tabs.count())]
    assert tabs == ["Info"] + list(board.GROUPS)
    assert texts(w.tabs.widget(1)) == ["410 1/180 in"]
    assert w.status.text() == "Read from the printer."
    table = w.tabs.widget(0).findChild(QtWidgets.QTableWidget)
    assert table.item(4, 3).text() == "410"          # 0x31, offset 16 is the fifth word


def test_window_reports_errors(monkeypatch):
    monkeypatch.setenv("LANGUAGE", "en")

    def busy():
        raise RuntimeError("the printer is in use by MainTop")
    w = MainWindow(busy, run=now, fields=FIELDS)
    w.refresh()
    assert w.status.text() == "the printer is in use by MainTop"
    assert w.button.isEnabled()
```

- [ ] **Step 2:** run → FAIL (no module `xhg.gui.window`).
- [ ] **Step 3: implement `native/xhg/gui/window.py`**

```python
# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Gert Pellin
"""The calibration tool's window: the board's parameters by tab, and every answer raw."""
import threading

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import (QFormLayout, QHBoxLayout, QLabel, QLineEdit, QMainWindow, QPushButton,
                               QTableWidget, QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget)

from .. import board
from .i18n import tr


class _Relay(QObject):
    done = Signal(object, object)       # result, error


def run_in_thread(fn, done):
    """Run fn in a thread; done(result, error) is called in the window's thread."""
    relay = _Relay()
    relay.done.connect(done)

    def work():
        try:
            result = fn()
        except Exception as e:          # shown in the window, not lost in the thread
            relay.done.emit(None, e)
        else:
            relay.done.emit(result, None)
    threading.Thread(target=work, daemon=True).start()
    return relay


class MainWindow(QMainWindow):
    def __init__(self, read, run=run_in_thread, fields=None):
        super().__init__()
        self.read, self.run = read, run
        self.fields = board.FIELDS if fields is None else fields
        self.setWindowTitle(tr("XP600 calibration (maintop-linux)"))
        self.button = QPushButton(tr("Read from printer"))
        self.button.clicked.connect(self.refresh)
        self.status = QLabel(tr("Not read yet."))
        self.tabs = QTabWidget()
        top = QHBoxLayout()
        top.addWidget(self.button)
        top.addWidget(self.status, 1)
        body = QWidget()
        layout = QVBoxLayout(body)
        layout.addLayout(top)
        layout.addWidget(self.tabs)
        self.setCentralWidget(body)
        self._relay = None
        self.show_blocks({})

    def refresh(self):
        self.button.setEnabled(False)
        self.status.setText(tr("Reading..."))
        self._relay = self.run(self.read, self._read_done)

    def _read_done(self, blocks, error):
        self.button.setEnabled(True)
        if error is not None:
            self.status.setText(str(error))
            return
        self.status.setText(tr("Read from the printer."))
        self.show_blocks(blocks)

    def show_blocks(self, blocks):
        current = self.tabs.currentIndex()
        self.tabs.clear()
        self.tabs.addTab(self._info_tab(blocks), tr("Info"))
        for group, rows in board.by_group(blocks, self.fields).items():
            self.tabs.addTab(self._group_tab(rows), tr(group))
        self.tabs.setCurrentIndex(max(current, 0))

    def _group_tab(self, rows):
        if not rows:
            return QLabel(tr("Nothing here yet."))
        page = QWidget()
        form = QFormLayout(page)
        for field, value in rows:
            edit = QLineEdit("" if value is None else f"{value:g} {field.unit}".strip())
            edit.setReadOnly(True)
            form.addRow(field.label, edit)
        return page

    def _info_tab(self, blocks):
        rows = [(sub, offset, value) for sub, payload in sorted(blocks.items())
                for offset, value in board.words(payload)]
        table = QTableWidget(len(rows), 4)
        table.setHorizontalHeaderLabels([tr("Query"), tr("Offset"), "hex", tr("Value")])
        for i, (sub, offset, value) in enumerate(rows):
            for j, text in enumerate((f"{sub:#04x}", str(offset), f"{value:04x}", str(value))):
                table.setItem(i, j, QTableWidgetItem(text))
        table.verticalHeader().setVisible(False)
        return table
```

- [ ] **Step 4:** run the tests → PASS (`QT_QPA_PLATFORM=offscreen`, set in the test file).
- [ ] **Step 5:** commit `xhgcal: the window`.

### Task 6: start it, and the menu entry

**Files:** create `native/xhgcal`, `desktop/install-xhgcal.sh`

- [ ] **Step 1: `native/xhgcal`** (executable)

```python
#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Gert Pellin
"""xhgcal: the calibration tool of maintop-linux, without Wine - EXPERIMENTAL.

Part 1 reads and shows the board's parameters; it prints nothing and changes nothing. The
printer is opened only while reading, so MainTop, the calibration tool and CUPS can use it
the rest of the time (one program at a time).
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def read():
    from xhg import board
    from xhg.sender import Sender
    from xhg.usb import Printer
    with Printer() as printer:
        return board.read_blocks(Sender(printer))


def main():
    from PySide6.QtWidgets import QApplication
    from xhg.gui.window import MainWindow
    app = QApplication(sys.argv)
    window = MainWindow(read)
    window.resize(900, 640)
    window.show()
    window.refresh()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
```

- [ ] **Step 2: `desktop/install-xhgcal.sh`** (executable)

```bash
#!/bin/bash
# Adds the native calibration tool (native/xhgcal) to your application menu.
#
#   ./install-xhgcal.sh            add it
#   ./install-xhgcal.sh --remove   remove it again
set -euo pipefail

DATA=${XDG_DATA_HOME:-$HOME/.local/share}
FILE=$DATA/applications/maintop-linux-xhgcal.desktop

refresh_menu() {
    command -v update-desktop-database >/dev/null && update-desktop-database "$DATA/applications" 2>/dev/null || true
    for k in kbuildsycoca6 kbuildsycoca5; do
        command -v $k >/dev/null && { $k >/dev/null 2>&1 || true; break; }
    done
}

if [[ ${1:-} == --remove ]]; then
    rm -f "$FILE"
    refresh_menu
    echo "Menu entry removed."
    exit 0
fi

EXE=$(cd "$(dirname "$0")/../native" && pwd)/xhgcal
install -d "$DATA/applications"
cat > "$FILE" <<EOF
[Desktop Entry]
Type=Application
Name=XP600 calibration (maintop-linux)
Name[nl]=XP600-kalibratie (maintop-linux)
Comment=The printer's settings, without Wine
Comment[nl]=De instellingen van de printer, zonder Wine
Exec="$EXE"
Icon=printer
Categories=Graphics;Settings;
Terminal=false
EOF
refresh_menu
echo "Added $FILE"
```

- [ ] **Step 3:** check offline: `QT_QPA_PLATFORM=offscreen timeout 5 native/xhgcal; echo $?` ends by the timeout (124) without a traceback, with or without a printer. Run `bash -n desktop/install-xhgcal.sh`.
- [ ] **Step 4:** in the spec, replace "A desktop entry is added by `desktop/install-desktop-entries.sh`" with "`desktop/install-xhgcal.sh` adds a desktop entry". Commit `xhgcal: start script and menu entry`.

### Task 7: the fields found in task 2

**Files:** modify `native/xhg/board.py`, `native/tests/test_board.py`, `docs/protocol.md`

- [ ] **Step 1: failing test**: for every row of `docs/board-parameters.md`, the value seen on 2026-12-07 decodes from a payload built from that table. Append to `test_board.py`:

```python
def test_fields_are_consistent():
    keys = [f.key for f in board.FIELDS]
    assert len(set(keys)) == len(keys) and "prt_origin" in keys
    for f in board.FIELDS:
        assert f.group in board.GROUPS and f.label.endswith(":")
        assert f.value({f.sub: bytes(94)}) is not None      # fits in an answer
```

and, for `PRT ORIGIN` and every other mapped field, one line in a table-driven test:

```python
MAPPED = [
    # key, sub, offset, raw value on 2026-12-07, value as the vendor tool shows it
    ("prt_origin", 0x31, 16, 410, 410),
]


def test_each_mapped_field_decodes_as_the_vendor_tool_shows_it():
    fields = {f.key: f for f in board.FIELDS}
    for key, sub, offset, raw, shown in MAPPED:
        payload = bytearray(94)
        struct.pack_into(fields[key].fmt, payload, offset, raw)
        assert fields[key].sub == sub and fields[key].offset == offset
        assert fields[key].value({sub: bytes(payload)}) == shown
```

Extend `MAPPED` with one row per row of `docs/board-parameters.md` (if task 2 shows PRT ORIGIN elsewhere or in other units, correct its row to what task 2 found).

- [ ] **Step 2:** run → FAIL (`FIELDS` is empty).
- [ ] **Step 3:** fill `FIELDS` in `board.py` with one `Field(key, label, group, sub, offset, fmt, unit, scale)` per row of `docs/board-parameters.md`, the label exactly as the vendor tool writes it (with the colon).
- [ ] **Step 4:** run all tests → PASS.
- [ ] **Step 5:** in `docs/protocol.md`, the row of op 1 links to `board-parameters.md` for what the answers to `0x31` and the others hold. Commit `board.py: the parameters the calibration tool shows`.

### Task 8: live check and docs

- [ ] **Step 1:** no Wine program running, printer on: `native/xhgcal` (on the real screen, or `QT_QPA_PLATFORM=offscreen` with a screenshot of the window via `window.grab().save(...)` from a short script). Read, and compare every shown value with the vendor tool's screenshots of task 2. No ink, no writes.
- [ ] **Step 2:** `native/README.md`: a section "Calibration tool (xhgcal)" with what part 1 does, `desktop/install-xhgcal.sh`, that it needs PySide6, and what was checked on 2026-12-07. `README.md` table of tools: add `xhgcal`.
- [ ] **Step 3:** `python3 -m pytest native/tests -q` all pass; commit and push `xhgcal part 1: read and show the board's parameters`.
- [ ] **Step 4:** clean up scratch files; update the memory file.
