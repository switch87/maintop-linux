# A native calibration tool

Status: design approved 2026-12-07. Built in five parts, each with its own
plan.

## Goal

A Linux program, `xhgcal`, that does everything the vendor's head
calibration tool (`CalibrationTool_1.0.17.exe`, run under Wine today) does
with the board, plus two extras: setting the origin, and an origin test
print whose measured result is typed into the tool. With `xhgprint` and the
CUPS queue it removes the last reason to start Wine.

## What the vendor tool does

Its labels (from the program's strings) show these groups:

| Group | Settings and actions |
|---|---|
| Print setup | `PRT ORIGIN`, `LEFT MARGIN`, `RIGHT MARGIN`, `PRT WIDTH`, `PRT DIR`, `PRT SPD`, feather, pass number |
| Paper | `PAPER FEED/PASS`, `FEED BEFOR PRINT`, `FEED AFTER PRINT`, paper cutting (`AUTOCUT`, `CUTTER PRESURE`) |
| Alignment | `BI-DIR`, `HEAD-VERTI`, `VERTI PRINT`, colour offsets, `ALIGNMENT...` |
| Maintenance | `PRINT NOZZLE`, `LINES CHK`, cleaning (`PUMP+WIPE+SPIT`, `STRONG`), filling ink ([tutorial](../../tutorial.md#6-copy-the-calibration-tool)), `HEAD WAVE` |
| Station | `CAP POS`, `CAP HEIGHT`, `CAP OFFSET`, `CAP SPD`, wipe start and stop, spit, pump durations and times, `CLEAN POSITION`, keep moist while idle and while printing |
| Machine | speeds (`HOME`, `LOW`, `MID`, `HIGH`, `TOP`, `MOVE`, `LIFT`), `GEAR RATIO`, `BRAKE DIST`, `COLOR ORDER` |
| Others | `PRINTED STATISTICS`, `IMPORT`, `EXPORT`, `RESET TO DEFAULTS`, `DIAGNOSIS`, `GET INFO...` |
| Not rebuilt | `ACTIVATE`, `PASSWORD`, `GET CODE`, `FILL CODE` (the board's licence), `UPGRADE` (firmware), UV-LED settings (this printer has no UV lamp) |

Which of these the board itself carries out (for example a nozzle check
pattern stored on the board: the tool says "please wait the result on LCD of
printer") is found out per function.

## What is known about the board

When it connects, the vendor tool sends the queries `0x30`, `0x31`, `0x32`,
`0x45` and `0x35`, and writes `0x46` once
([protocol notes](../../protocol.md)). In every capture (2026-12-03, 06 and
07), the answer to `0x31` starts its payload with the u16 values 2200, 80,
18, 1491, 410 at offsets 8 to 16, and the answer to `0x35` holds 1491 and
410 at offsets 20 and 22. The print data that MainTop sends puts pixel 0 of
the black row at carriage position 417.5 (in 1/180 inch), which is 410 plus
the offset of the black row in the head. So 410 is very likely `PRT ORIGIN`
in 1/180 inch, read from the board by MainTop's driver and put into the
start position of every pass. The native converter has the same value
fixed in `convert.ORIGIN`: changing `PRT ORIGIN` in the vendor tool now
moves MainTop's prints but not native ones. Part 2 confirms this.

## Design

### Parts

- **Board parameters** (`native/xhg/board.py`): reads every block the vendor
  tool reads and decodes it into named fields. A table describes each field:
  block, offset, type, unit, scale, the vendor tool's label, and whether it
  can be written. Writes are built exactly as the vendor tool builds them
  (from captures); after each write the block is read back and compared.
  Fields whose meaning is unknown are shown as raw values and cannot be
  written.
- **Backups** (`native/xhg/boardbackup.py`): before every write, all blocks
  are saved as JSON with a timestamp in
  `~/.local/share/maintop-linux/board/`. A backup can be restored from the
  tool. Export and import use the same format.
- **Test prints** (`native/xhg/patterns.py`): when the board prints a
  pattern of its own, the tool sends the command the vendor tool sends.
  Otherwise the tool draws its own pattern and prints it through the RIP and
  converter, like `xhgprint go`. Print data recorded from the vendor tool is
  never put in the repository.
- **The window** (`native/xhgcal`, package `native/xhg/gui/`): PySide6, one
  tab per group: Info, Print setup, Paper, Alignment, Maintenance, Station,
  Machine, Others, Backup. English, with a Dutch translation chosen from the
  system language. `desktop/install-xhgcal.sh` adds a desktop entry.
- **Extra: origin.** Across the paper the origin is `PRT ORIGIN`; along the
  paper it is where the paper lies under the back of the head when the job
  starts, which `FEED BEFOR PRINT` may move (part 2 finds out). The origin
  test print is a corner mark at the page origin with a ruler of known
  length. The user measures the distance from the corner mark to the
  reference they want (the paper's edge, for example) and the length of the
  ruler, and types them in; the tool works out the new value, shows old and
  new, and writes it after confirmation.
  *Found in part 2:* PRT ORIGIN is the vendor tool's setting behind its
  password; the origin on the printer's panel does not move prints sent over
  USB. The user only needs to see where prints land (Gert, 2026-12-07), so
  `xhgcal` prints the origin test and does not set the origin.
- **The native driver follows the board.** `Sender` already receives the
  answer to `0x35` at the start of every job. It takes the origin from it and
  shifts the start positions of every pass (u16 at 46, 48 and 50) by the
  difference with the origin the converter assumes, so `xhgprint` and CUPS
  print where MainTop prints. Print data is not changed.

### Safety

- Only writes seen in a capture of the vendor tool are rebuilt, byte for
  byte. Unknown fields are read only.
- Every write: automatic backup, a dialog that shows old and new values,
  confirmation, read back.
- One program at a time: if MainTop, the Print Manager or the vendor tool
  has the printer open, `xhgcal` says which one and waits; it never stops
  Wine programs.
- Printing, cleaning and filling ink always ask first. Live tests are done
  with the user at the printer.
- The settings live on the board, so MainTop under Wine and `xhgcal` see the
  same values; the Wine route keeps working.

### Way of working

For every function: run the vendor tool on a virtual screen (Xvfb) with
ezusbwine recording, read its values from screenshots, do the action
(writes and prints only with the user present), decode the capture, build
the function test first, then test it live. Tests that need a capture take
its path from an environment variable, like `XHG_CAPTURE`; captures stay out
of the repository. Unit tests use small byte strings built from the decoded
layout. The window is tested with `QT_QPA_PLATFORM=offscreen`.

### What the printer's panel does

Found while building part 3: the printer's panel prints the nozzle check,
cleans the head and holds the ink station and machine settings (the
vendor's "C7 control panel menu instructions", chapters 4 and 5), so
`xhgcal` points there instead of rebuilding them. Calibrations
(bidirectional, step, vertical, colour order, waveform, column alignment)
are done with the PC tool (chapter 3) and stay in part 4. Part 3 became:
firmware, panel notes, backups (save and compare) and the board's log.

### Part 4 so far

BI-DIR (2026-12-08, [plan](../plans/2026-12-08-calibration-tool-part4.md)):
print the vendor tool's pattern with the right-to-left pass placed for the
board's value, ADJUST and save with `0x47` after a backup, then read back.
Paper feed (VERTI PRINT) waits for a recording: its pattern needs about 60 cm
of paper. The vendor tool's help says to measure the distance between two
marks, SAVE updates the COEFFICIENT, raise it for a white gap and lower it for
overlap. Head vertical, colours and waveform are not recorded yet. Whether
our own converter's right-to-left passes must follow a new BI-DIR value
(the vendor tool moves its pattern's window with it) is checked on paper
first.

### Order

1. **Base:** the window, and reading and showing every parameter (no ink, no
   writes).
2. **Origin and margins:** confirm `PRT ORIGIN`, the driver follows the
   board, write the origin, the origin test print.
3. **Maintenance:** nozzle check, cleaning, filling ink.
4. **Alignment:** bidirectional, paper feed per pass, head vertical,
   colours: print the pattern, choose the value, write it.
5. **The rest:** station, machine, others, import and export, statistics.

After each part the README and the tutorial say what works and how it was
tested.
