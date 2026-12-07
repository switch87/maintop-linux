# Calibration tool, part 2: the origin

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** native prints follow the board's PRT ORIGIN like MainTop's, and `xhgcal` prints an origin test and works out the PRT ORIGIN to set on the printer's panel from what the user measures.

**Architecture:** PRT ORIGIN (0x31 offset 16, 0x35 offset 22, 1/180 inch) was confirmed on 2026-12-07 (410 = 57.9 mm, the panel showed about 58 mm). It is set on the printer's panel, not over USB (the vendor tool's own setting is behind a password), so `xhgcal` tells the user which value to set instead of writing it. `Sender` reads the origin from the answer to `0x35`, which it already gets at the start of every job, and moves every pass by the difference with 410, the origin the converter and the recorded jobs were made for. Print data is not changed.

**Tech stack:** Python 3, PySide6, pytest. Spec: `docs/superpowers/specs/2026-12-07-calibration-tool-design.md`. Facts: `docs/board-parameters.md`.

---

### Task 1: PRT ORIGIN in mm

**Files:** `native/xhg/board.py`, `native/xhg/gui/window.py`, `native/tests/test_board.py`, `native/tests/test_gui.py`

- [ ] **Step 1: failing tests.** In `MAPPED` of `test_board.py` the row of `prt_origin` becomes `("prt_origin", 0x31, 16, 410, pytest.approx(57.856, abs=0.001))` (add `import pytest`). In `test_gui.py`:

```python
def test_window_shows_decimals_once(monkeypatch):
    monkeypatch.setenv("LANGUAGE", "en")
    origin = board.Field("origin", "PRT ORIGIN:", "Print setup", 0x31, 16, unit="mm", scale=25.4 / 180)
    w = MainWindow(lambda: {0x31: PAYLOAD}, run=now, fields=(origin,))
    w.refresh()
    assert texts(w.tabs.widget(1))[0] == "57.9 mm"
```

- [ ] **Step 2:** run → both FAIL.
- [ ] **Step 3:** `board.py`: `Field("prt_origin", "PRT ORIGIN:", "Print setup", 0x31, 16, unit="mm", scale=25.4 / 180)` and the comment above `FIELDS` says PRT ORIGIN was confirmed on the panel. `window.py`, in `_group_tab`: `text = "" if value is None else value if isinstance(value, str) else f"{value:.1f}" if isinstance(value, float) else str(value)`.
- [ ] **Step 4:** all tests pass; commit `xhgcal: PRT ORIGIN in mm`.

### Task 2: the sender follows the board's origin

**Files:** `native/xhg/sender.py`, `native/xhg/convert.py` (comment), `native/tests/test_protocol.py`

- [ ] **Step 1: failing tests** (append to `test_protocol.py`):

```python
from xhg import sender as S                  # noqa: E402


class OriginBoard(FakeBoard):
    """FakeBoard whose answer to 0x35 reports PRT ORIGIN."""

    def __init__(self, origin):
        super().__init__()
        self.origin = origin
        self.busy_once = False

    def write(self, data):
        if data.startswith(P.MAGIC + P.TAG_CMD) and struct.unpack_from("<H", data, 32)[0] == P.OP_QUERY \
                and data[38] == 0x35:
            self.writes.append(data)
            payload = bytearray(struct.pack("<6H", 0x35, 1, 0, 2, 0, 0).ljust(30, b"\0"))
            struct.pack_into("<H", payload, 22, self.origin)
            self.queue.append(bytes(P.command(0x300, bytes(payload))))
            return
        super().write(data)


def pass_positions(board):
    return [struct.unpack_from("<3H", w, 32 + 46) for w in board.writes
            if w.startswith(P.MAGIC + P.TAG_CMD) and struct.unpack_from("<H", w, 32)[0] == P.OP_PASS]


def test_passes_move_with_the_boards_origin():
    job = small_job()
    same, moved = OriginBoard(S.JOB_ORIGIN), OriginBoard(S.JOB_ORIGIN + 71)
    Sender(same, sleep=lambda s: None).run(job)
    Sender(moved, sleep=lambda s: None).run(job)
    for a, b in zip(pass_positions(same), pass_positions(moved)):
        assert [y - x if x else y for x, y in zip(a, b)] == [71 if x else 0 for x in a]


def test_no_origin_in_the_answer_moves_nothing():
    assert S.board_origin(bytes(20)) is None
    assert S.board_origin(bytes(30)) is None                    # 0 is not an origin
    command = bytes(46) + struct.pack("<3H", 417, 1265, 422) + bytes(10)
    assert S.shift_pass(command, 0) == command
    assert struct.unpack_from("<3H", S.shift_pass(command, -7), 46) == (410, 1258, 415)
```

`small_job()` must have pass commands whose u16 at 46, 48 and 50 are not all zero; if they are, build the job in the test with `convert.pass_command` values (start 417, ink end 1265, next start 422).

- [ ] **Step 2:** run → FAIL (`JOB_ORIGIN` missing).
- [ ] **Step 3: implement** in `sender.py`:

```python
import struct

JOB_ORIGIN = 410    # PRT ORIGIN (1/180 inch) the converter's positions and the recorded jobs were made for


def board_origin(payload):
    """PRT ORIGIN from the board's answer to query 0x35, or None."""
    if len(payload) < 24:
        return None
    origin = struct.unpack_from("<H", payload, 22)[0]
    return origin or None


def shift_pass(command, shift):
    """The OP_PASS payload with its carriage positions (u16 at 46, 48, 50) moved by shift."""
    if not shift:
        return command
    out = bytearray(command)
    for offset in (46, 48, 50):
        value = struct.unpack_from("<H", out, offset)[0]
        if value:
            value += shift
            if not 0 < value <= 0xFFFF:
                raise P.ProtocolError(f"PRT ORIGIN moves the print off the carriage's range ({value})")
            struct.pack_into("<H", out, offset, value)
    return bytes(out)
```

In `Sender.run`: the setup loop becomes

```python
        shift = 0
        for payload in job.setup:
            r = self.query(payload)
            if payload[6] == 0x35 and board_origin(r.payload):
                shift = board_origin(r.payload) - JOB_ORIGIN
        self.shift = shift
```

and the pass loop sends `command = shift_pass(command, shift)` before `number, _ = P.pass_fields(command)`. In `convert.py` the comment of `ORIGIN` adds "for a board whose PRT ORIGIN is sender.JOB_ORIGIN; Sender moves the passes when it differs".

- [ ] **Step 4:** `python3 -m pytest native/tests -q` all pass; `native/xhgprint verify` on `capture_20261206_115148.bin` still says identical for every job. Commit `Native prints follow the board's PRT ORIGIN`.

### Task 3: the origin test page and the panel value

**Files:** create `native/pages/origin-test.svg`; `native/xhg/board.py`; `native/tests/test_board.py`

- [ ] **Step 1: failing test**

```python
def test_panel_origin_moves_left_with_a_higher_value():
    assert board.panel_origin(57.9, 10) == 68           # 10 mm to the left
    assert board.panel_origin(57.9, -7.4) == 50          # 7.4 mm to the right
    assert board.panel_origin(5, -10) == 0               # not below 0
```

- [ ] **Step 2:** run → FAIL.
- [ ] **Step 3:** in `board.py`:

```python
def panel_origin(current_mm, left_mm):
    """The PRT. ORIGIN POS. to set on the printer's panel (whole mm) to move the print left_mm to
    the left (negative: to the right). A higher value starts the print further left (C7 panel
    manual, chapter 2)."""
    return max(0, round(current_mm + left_mm))
```

`native/pages/origin-test.svg`: a page of 120 × 70 mm whose corner (0, 0) is the corner of an L: a 0.3 mm line along the top edge from x 0 to 100 and along the left edge from y 0 to 50, ticks every 5 mm (6 mm long at 10 mm), labels 10 to 100 and 10 to 50, and the text "origin test: the corner is the page origin" in the middle. All lines start exactly at the page edge (x = 0.15 / y = 0.15 centre lines, so the ink starts at 0).

- [ ] **Step 4:** tests pass; `native/xhgprint rip native/pages/origin-test.svg --dpi 1080 --intensity 4 -o /tmp/x.xhg` reports 120.0 × 70.0 mm (remove the file). Commit `Origin test page; PRT ORIGIN for the panel`.

### Task 4: origin in xhgcal

**Files:** `native/xhg/gui/window.py`, `native/xhgcal`, `native/xhg/gui/i18n.py`, `native/tests/test_gui.py`

- [ ] **Step 1: failing test**

```python
def test_origin_box_works_out_the_panel_value(monkeypatch):
    monkeypatch.setenv("LANGUAGE", "en")
    printed = []
    w = MainWindow(lambda: {0x31: PAYLOAD}, run=now, fields=FIELDS,
                   print_origin_test=lambda: printed.append(1), confirm=lambda text: True)
    w.refresh()
    w.origin_left.setValue(10)
    assert "68 mm" in w.origin_advice.text()
    w.origin_print.click()
    assert printed == [1]
```

- [ ] **Step 2:** run → FAIL.
- [ ] **Step 3:** `MainWindow(read, run=run_in_thread, fields=None, print_origin_test=None, confirm=None)`. The Print setup tab gets, under the fields, a group "Origin" with: the button `origin_print` "Print origin test..." (disabled without `print_origin_test`; asks `confirm(...)` first, which defaults to a `QMessageBox.question`; runs `print_origin_test` with `run`, status shows errors); a `QDoubleSpinBox` `origin_left` (-500 .. 500 mm, step 0.5) "Move the print to the left by (mm, negative = right)"; a label `origin_advice` updated on every change and after reading: "Set PRT. ORIGIN POS. on the printer's panel to N mm: in standby press ◄ or ►, then the confirm key. Then read the printer again." with N = `board.panel_origin(current mm, value)`; without a reading it says to read first. Dutch texts in `i18n.NL`. In `native/xhgcal`, `print_origin_test` runs `xhgprint go native/pages/origin-test.svg --dpi 1080 --intensity 4 --no-rich-black --yes` with `subprocess.run(check=True)` and raises with its stderr on failure.
- [ ] **Step 4:** tests pass. Offscreen: start `xhgcal`, read, look at the Print setup tab (screenshot). Commit `xhgcal: origin test print and panel value`.

### Task 5: docs and live check

- [ ] **Step 1:** `docs/print-from-programs.md` ("Where the page lands"): the left edge follows PRT ORIGIN on the panel; `native/README.md` (xhgcal): part 2. Spec: PRT ORIGIN is set on the panel; `xhgcal` works out the value instead of writing it. Commit and push.
- [ ] **Step 2 (with the user, uses a little ink and paper):** CUPS uses an installed copy: `sudo cups/install.sh` (ask first). Print the origin test with the panel at 58 mm, set the panel 10 mm higher, print again next to it on the same sheet, and check that the second one starts 10 mm further left; set the panel back. Update the memory file.
