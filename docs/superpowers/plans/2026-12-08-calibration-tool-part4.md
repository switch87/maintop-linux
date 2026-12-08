# Calibration tool, part 4: BI-DIR (bidirectional alignment)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `xhgcal` prints the BI-DIR pattern and saves a new BI-DIR value, as the vendor tool's BI-DIR PRINT and SAVE do, with a backup first and a check afterwards.

**Architecture:** What the vendor tool sends was recorded on 2026-12-06 and 2026-12-07 (captures `capture_20261206_115148`, `capture_20261207_234403`):

- **SAVE** is query `0x47` with the arguments `01, value, 00, speed` (speed 0 HIGH, 1 MID; LOW was never written, so `xhgcal` does not write it). The board answers ok 1 only while its panel shows the IDLE screen; otherwise ok 0, and the vendor tool says "Please confirm the printer is on IDLE page first!". The ADJUST box is added to the current value: from 22 the vendor tool wrote 21, 23 and 21, which a factor other than 1 cannot give.
- **BI-DIR PRINT** is a two-pass job (left to right, then right to left). The pass data are the same for every value; only the right-to-left pass's window moves. At BI-DIR 21, 22 and 23 its right end was 2202, 2202, 2201 and its left end 546, 545, 545 (1/180 inch), which is `ceil((8827 - value) / 4)` and `round half up((2203 - value) / 4)`: the vendor tool moves that pass by one record (1/720 inch) per step and rounds to 1/180 inch. The first pass's "next start" (u16 at 50) is the right end. The stored job `~/.local/share/maintop-linux/jobs/bidir-alignment.xhg` (vendor data, never in the repo) was recorded at 22; it is sent with the window for the board's current value, so it matches what the vendor tool sends byte for byte apart from the job id.

Not in this part: how the board's BI-DIR value should move the right-to-left passes of our own converter (`convert.py` places them for 21, the value of the exact pair). On 2026-12-07 the stored job (window for 22) printed natively at 21 read "-4"; whether the vendor tool's own print at 21 reads 0 decides whether the window matters. That comes after the live test.

**Tech stack:** Python 3, PySide6, pytest.

---

### Task 1: a refusal is its own error

**Files:** `native/xhg/protocol.py`, `native/xhg/sender.py`, `native/tests/test_protocol.py`.

- [ ] Test: in `test_refused_query_raises_by_default`, the error is a `P.Refused` (still a `P.ProtocolError`) and carries the reply:

```python
    with pytest.raises(P.Refused) as e:
        ...
    assert e.value.reply.ok == 0
```

- [ ] Implement in `protocol.py`:

```python
class Refused(ProtocolError):
    """The board answered a query with ok 0 (or another ok than 1 or 2)."""

    def __init__(self, message, reply):
        super().__init__(message)
        self.reply = reply
```

  and in `Sender.query` raise `P.Refused(f"query {sub:#x} refused: {r}", r)` where it raised `ProtocolError(... refused ...)`.
- [ ] Commit `sender: a refused query raises Refused, with the reply`.

### Task 2: save BI-DIR (`0x47`)

**Files:** `native/xhg/board.py`, `native/tests/test_board.py`.

- [ ] Tests with `ParamBoard` (it records every written payload in `self.written`):

```python
def test_save_bidir_sends_what_the_vendor_tool_sends():
    b = ParamBoard({})
    board.save_bidir(Sender(b, sleep=lambda s: None), "MID", 22)
    assert b.written[-1][:12] == bytes.fromhex("010031864806470116000100")   # as captured 2026-12-07 23:45


def test_save_bidir_explains_the_idle_screen():
    b = ParamBoard({}, ok=0)
    with pytest.raises(board.NotIdle):
        board.save_bidir(Sender(b, sleep=lambda s: None), "HIGH", 21)


def test_save_bidir_only_writes_what_was_seen():
    with pytest.raises(ValueError):
        board.save_bidir(Sender(ParamBoard({}), sleep=lambda s: None), "LOW", 24)
    with pytest.raises(ValueError):
        board.save_bidir(Sender(ParamBoard({}), sleep=lambda s: None), "HIGH", 300)
```

  (`ParamBoard` gets `ok=1` and `written`, the written payloads.)
- [ ] Implement:

```python
BIDIR_SPEEDS = {"HIGH": 0, "MID": 1}     # 0x47's speed byte, as the vendor tool wrote it; LOW never seen
BIDIR_FIELDS = {"HIGH": "bidir_high", "MID": "bidir_mid", "LOW": "bidir_low"}
IDLE = ("The board refused the setting: put the printer's panel on the IDLE screen (press cancel until "
        "IDLE shows) and try again.")


class NotIdle(Exception):
    pass


def save_bidir(sender, speed, value, timeout=30):
    """Write BI-DIR for a speed, as the vendor tool's SAVE does (query 0x47)."""
    if speed not in BIDIR_SPEEDS or not 0 <= value <= 255:
        raise ValueError(f"BI-DIR {speed} {value} cannot be written")
    payload = P.query_payload(0x47)[:7] + bytes([1, value, 0, BIDIR_SPEEDS[speed]])   # from offset 7
    try:
        sender.query(payload, timeout=timeout)
    except P.Refused as e:
        raise NotIdle(IDLE) from e


def field(key):
    return next(f for f in FIELDS if f.key == key)
```

- [ ] Commit `xhgcal: save BI-DIR with 0x47`.

### Task 3: the BI-DIR pattern for the board's value

**Files:** create `native/xhg/bidir.py`, `native/tests/test_bidir.py`.

- [ ] Tests:

```python
def test_window_matches_the_vendor_tool():
    assert [bidir.window(v) for v in (21, 22, 23)] == [(2202, 546), (2202, 545), (2201, 545)]


def test_pattern_moves_only_the_return_pass_window():
    forward = convert.pass_command(1, 64, 0, 541, 2198, 2202, 0)
    back = convert.pass_command(2, 64, 0, 2202, 545, 0, 1)
    job = Job([b"s"], b"p", b"t", [(forward, b"a"), (back, b"b")], b"e", "x")
    out = bidir.pattern(job, 23)
    (f, fd), (r, rd) = out.passes
    assert struct.unpack_from("<3H", f, 46) == (541, 2198, 2201) and fd == b"a"
    assert struct.unpack_from("<3H", r, 46) == (2201, 545, 0) and rd == b"b"
    assert job.passes[1][0] == back                   # the stored job is not changed
```

- [ ] Implement:

```python
"""The vendor tool's BI-DIR pattern (BI-DIR PRINT), placed for the board's BI-DIR value.

The job itself is vendor data: record it with the vendor tool and keep it in pattern_path().
In captures at BI-DIR 21, 22 and 23 the right-to-left pass had the same data and the window
right end ceil((8827 - value) / 4), left end round((2203 - value) / 4) in 1/180 inch."""
import os
import struct
from pathlib import Path

from .jobfile import Job

RIGHT, LEFT = 8827, 2203          # in records of 1/720 inch, at BI-DIR 0


def pattern_path():
    base = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    return Path(base) / "maintop-linux" / "jobs" / "bidir-alignment.xhg"


def window(value):
    """(right end, left end) of the right-to-left pass in 1/180 inch."""
    return -(-(RIGHT - value) // 4), (LEFT - value + 2) // 4


def pattern(job, value):
    right, left = window(value)
    passes = []
    for command, data in job.passes:
        c = bytearray(command)
        if c[56] == 1:
            struct.pack_into("<HH", c, 46, right, left)
        else:
            struct.pack_into("<H", c, 50, right)
        passes.append((bytes(c), data))
    return Job(job.setup, job.prepare, job.start, passes, job.end, job.source)
```

- [ ] Commit `xhgcal: the BI-DIR pattern, placed for the board's value`.

### Task 4: the BI-DIR box in the window

**Files:** `native/xhg/gui/window.py`, `native/xhg/gui/i18n.py`, `native/tests/test_gui.py`.

- [ ] Tests (`run=now`, injected callables):
  - The Alignment tab has `w.bidir_speed` (HIGH, MID), `w.bidir_adjust` (spin box, -20..20), `w.bidir_save`, `w.bidir_print`; `w.bidir_current.text()` shows the value for the chosen speed.
  - Save with adjust -4 on HIGH 21: `confirm` gets a text with "21" and "17"; a backup file appears in `backup_folder`; `save_bidir` is called with `("HIGH", 17)`; it returns blocks with 17 at 0x31 offset 20, and the status says "BI-DIR HIGH saved: 17.".
  - If the returned blocks still show 21: the status says "The board still reports 21.".
  - No reading yet: "Read the printer first."; adjust 0: "Nothing to change." and nothing is written; no `yes`: nothing is written.
  - Print: `confirm`, then `print_bidir` is called; status "BI-DIR pattern printed."; without `print_bidir` the button is disabled.
  - Every new text has a Dutch translation.
- [ ] Implement `MainWindow(..., save_bidir=None, print_bidir=None)`; `_bidir_box()` added to the Alignment tab like `_origin_box()` on Print setup; the help text: "Print the pattern, find the column where the two passes line up best and type its number in ADJUST, then Save. Print the pattern again: the best column should now be 0. The panel must show IDLE while saving."
- [ ] Commit `xhgcal: BI-DIR box (print the pattern, adjust and save)`.

### Task 5: `xhgcal` and docs

- [ ] `native/xhgcal`: `save_bidir(speed, value)` opens the printer, `board.save_bidir`, then `board.read_blocks` and returns them; `print_bidir()` opens the printer, reads `0x31`, and runs `bidir.pattern(Job.load(bidir.pattern_path()), HIGH value)` with `Sender.run`; `print_bidir` is passed only when `bidir.pattern_path()` exists.
- [ ] `docs/board-parameters.md`: the `0x47` write, the IDLE condition and the pattern window; `native/README.md` (xhgcal); `docs/protocol.md` (`0x47` arguments); memory.
- [ ] Full test run, commit, push.

### Task 6: live (Gert present, paper ready, a little cyan ink)

- [ ] Print the pattern from `xhgcal` at the current value (21): Gert reads the best column. This job is byte for byte the vendor tool's print of 2026-12-07 23:45 apart from the job id.
- [ ] Only if Gert wants a change: ADJUST and Save (backup first), print again, check the best column moved to 0. The sign of ADJUST is checked here.
