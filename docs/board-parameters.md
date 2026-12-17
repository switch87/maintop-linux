# Board parameters

What the vendor's head calibration tool (`CalibrationTool_1.0.17.exe`) reads
from the board, and where each value is in the answers. Found on 2026-12-07
by opening the tool on a virtual screen with ezusbwine recording, comparing
its screens and its own parameter export (MORE... → EXPORT, an ini file)
with the answers. Writes were recorded later (see [Writing](#writing)). Offsets are in the
answer's payload (the 94 bytes after the 32-byte header); the first 8 bytes
are the status words (op, ok, f4, state). Values are those of one printer
on 2026-12-07.

## Which queries the tool sends

| When | Queries |
|---|---|
| Connecting (ON LINE) | `0x30` (arguments `01 00 11 00`), `0x31`, `0x32` |
| ADVANCED... | `0x31`, then it asks for a password; not opened |
| MORE... | `0x43` |
| MORE... → EXPORT | `0x32`, `0x43`; the rest comes from what it read on connecting |
| MORE... → GET INFO... | `0x4b` 600 times, then `0x4c` (no answer; the tool then says "get data failed"). Each answer to `0x4b` holds the next 80 bytes of the board's log from offset 8: text lines in GBK with CRLF, each ending in the time since power-on (`/4h55m4459`). The log is a ring buffer of 48,000 bytes; a shorter log (just after power-on) is read round and round. |
| Earlier sessions also | `0x45`, `0x35` (job setup) and a write `0x46` when it starts a pattern |
| BI-DIR SAVE | `0x47`, see [Writing](#writing) |
| MORE... → IMPORT | `0x36`, `0x37`, `0x38`, `0x44`, then `0x3b` and three `0x3c`, see [Writing](#writing) |

## Answer to `0x30`

| Offset | Type | Value | Tool label | Export key |
|---|---|---|---|---|
| 8 | u32 | 409600 | VERTI-AXIS PULSES | `[STEP] StepPulse` |
| 18 | u16 | 5642 | COEFFICIENT, 1 pass | `Step_1Pass` |
| 20–28 | 5 × u16 | 5645 5645 8070 8070 5645 | COEFFICIENT, DYE 2, 3, 4, 6, 8 pass | `StepDYE_<n>Pass` |
| 30–38 | 5 × u16 | 5645 5645 8070 8070 8070 | ECO | `StepECO_<n>Pass` |
| 40–48 | 5 × u16 | 5645 5645 8070 8070 8070 | Photo | `StepPhoto_<n>Pass` |
| 50–58 | 5 × u16 | 5645 × 5 | Film | `StepFilm_<n>Pass` |
| 60–68 | 5 × u16 | 5645 × 5 | PVC | `StepPVC_<n>Pass` |
| 70–78 | 5 × u16 | 5645 × 5 | Others | `StepOthers_<n>Pass` |
| 80 | u16 | 50 | PRINT OFFSET (mm) | `[PRINT] StartOffset` |
| 82 | u16 | 48 | (not shown) | `[PRINT] Config1` |
| 84 | u8 | 0 | FEATHER MODE (0 = MODE1) | `[PRINT] ThitherMode` |
| 85 | u8 | 60 | FEATHER DEPTH (%) | `[PRINT] ThitherDepth` |
| 86 | u8 | 2 | PRINT MEDIA (0 DYE, 1 ECO, 2 Photo, 3 Film, 4 PVC, 5 Others), probably | `[STEP] StepMedia` |
| 90 | u8 | 2 | colour bar MARGIN (mm), probably | `[PRINT] BarMargin` |
| 91 | u8 | 4 | colour bar WIDTH (mm) | `[PRINT] BarWidth` |

The status line of the tool shows `ST:5642-5645-5645-8070-8070-8070`: the
first six coefficients. The board answers a job's query `0x35` with the
coefficient for the job's pass count, and MainTop and the native sender turn
the paper feed of every pass into motor steps with it (see
[From pixels to drops](protocol.md#from-pixels-to-drops)).

## Answer to `0x31`

| Offset | Type | Value | Tool label | Export key |
|---|---|---|---|---|
| 8 | u16 | 2200 | unknown (ADVANCED, behind the password?) | – |
| 10 | u16 | 80 | unknown | – |
| 12 | u16 | 18 | (not shown) | `[PRINT] Config2` |
| 14 | u16 | 1491 | unknown; the board's log writes swath positions as `Pos(+1491)` | – |
| 16 | u16 | 410 | PRT ORIGIN in 1/180 inch (57.9 mm): MainTop's print data puts pixel 0 at 417.5 = 410 + the black row's offset. The vendor tool shows it under ADVANCED... (password); see [the panel](#the-origin-and-the-printers-panel) | – |
| 20, 21, 22 | u8 | 21 22 24 | BI-DIR at SPEED HIGH, MID, LOW (status line `BD:21-22-24`) | `[BIDIR1] High`, `Mid`, `Low` |
| 23–31 | 3 × 3 u8 | 20 22 24 | three more sets, unknown | – |
| 34–39 | u8 | 5 4 3 2 1 0 | ink order K1 Y1 M2 M1 C2 C1 (status line `KYMMCC`) | `[INKORDER]` |
| 72 | u16 | 10049 | (not shown) | `[CONFIG] Value` |
| 74–77 | 4 u8 | 1 1 8 `a` | firmware of the main board, `M:1.1.8a` | – |
| 78–81 | 4 u8 | 1 1 1 `a` | firmware of the carriage board, `C:1.1.1a` | – |

Not yet known: bytes 32–33 (4 5), 40–47 (4 3 5 2 6 1 7 0), 48–50 (100 76
60), 52–59 (8 9 54 0, twice), 60 (u16 4000), 64–71, 82–85 (`MC`, 8, 8).

## Answers to `0x32` and `0x43`

`0x32` was all zero. `0x43`: zero at 8–15, u16 4000 at 16, u16 276 at 24,
bytes 1 1 1 25 25 25 2 28 at 28–35. The export's zero values come from these
two: the colour alignment (`[ALIGN1_L<-R]` and `[ALIGN1_L->R]`, five values
each), FEED BEFOR PRINT and FEED AFTER PRINT (`[PrintFeed]`, in mm), and
`[WAVE] TYPE`, `VOL`. Which offset holds which is found when a value is
changed (part 2 onwards).

## Main window values on 2026-12-07

BI-DIR SPEED HIGH 21; PRINT MEDIA Photo, PASS NUM 4PASS, PULSES 409600,
COEFFICIENT 8070; PRT DIR BI-DIR, PRT SPD HIGH, FEATHER MODE MODE1, FEATHER
DEPTH 60 %, COLOR OFF, WIDTH 4 mm, MARGIN 2 mm, HORI SKIP BLANK ON, VERTI
SKIP BLANK ON, PRINT OFFSET 50 mm; FEED BEFOR PRINT 0 mm, FEED AFTER PRINT
0 mm. PRT DIR, PRT SPD, COLOR and the two SKIP BLANK settings are probably
bits of `Config1` or `Config2`.

## The origin and the printer's panel

The printer's panel shows a print origin too (the vendor's "C7 control
panel menu instructions", chapter 2: in standby the left and right keys
move the carriage and show `PRT. ORIGIN POS.` / `CURR.POS.` in mm, the
confirm key saves it). It showed about 58 mm, close to PRT ORIGIN (57.9 mm).
But on 2026-12-07, after setting it to 68 mm and confirming, the answers to
`0x30`, `0x31`, `0x32`, `0x43`, `0x45` and `0x35` were byte for byte the
same, and a native origin test printed at exactly the same place as before
(about 68 mm from the outer edge of the paper path). So the panel setting
does not move prints sent over USB. PRT ORIGIN here is very likely the
vendor tool's own setting, which is behind its password.

## Writing

Recorded on 2026-12-06 and 2026-12-07 (vendor tool on a virtual screen, ezusbwine recording; a
backup of every answer first, values written back unchanged).

**BI-DIR SAVE** sends query `0x47` with the bytes `01, value, 00, speed` from payload offset 7
(`01 15 00 00` for HIGH 21, `01 16 00 01` for MID 22; LOW, probably speed 2, was never written).
The value is the current one plus the ADJUST box: from 22 the tool wrote 21, 23 and 21. The board
answers ok 1 only while its panel shows the IDLE screen; otherwise ok 0, and the tool says
"Please confirm the printer is on IDLE page first!" and "Parameters saved failed!". The answer to
`0x31` shows the new value at offsets 20 (HIGH) and 21 (MID). `xhgcal` saves BI-DIR the same way,
after a backup, and reads the board again to check.

**BI-DIR PRINT** sends a job of two passes, left to right and right to left, with the same pass
data at every BI-DIR value (recorded at 21, 22 and 23). Only the window of the right-to-left pass
moves, by one record (1/720 inch) per step, rounded to 1/180 inch:

| BI-DIR | right end | left end |
|---|---|---|
| 21 | 2202 | 546 |
| 22 | 2202 | 545 |
| 23 | 2201 | 545 |

That is right end `ceil((8827 - value) / 4)` and left end `(2203 - value) / 4` rounded half up;
the first pass names the right end as where the next pass starts. The job is vendor data and stays
out of this repository; `xhgcal` sends a recorded copy
(`~/.local/share/maintop-linux/jobs/bidir-alignment.xhg`) with the window for the board's value.
At 21 that is byte for byte the vendor tool's print of 2026-12-07 23:45, apart from the job id.
A copy recorded at 22, sent unchanged at 21 on 2026-12-07, read "-4".

**MORE... → IMPORT** of the tool's own export writes the blocks back: `0x36` the answer to `0x30`
from offset 8, `0x37` bytes 8–50 of the answer to `0x31`, `0x38` the answer to `0x32` (zero),
`0x44` zeros. Then it sends `0x3b` (`01 55 40 d8`) and three `0x3c` with data that looks
encrypted, probably the board's licence or configuration; `xhgcal` does not send those. After the
import the board refused every setting until the printer was switched off and on.
