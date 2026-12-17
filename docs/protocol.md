# Protocol notes

These are observations from USB captures of the vendor software talking to
the board (see [How it works](how-it-works.md) for the capture format). They
are not a specification, and nothing here is needed to use this project.
Statements marked *verified* hold for every packet in the captures made so far
(12 MainTop jobs and 12 calibration-tool prints, about 146,500 packets); [`native/xhgprint verify`](../native) checks them. The rest
is interpretation.

## USB

- Device `2408:0003`, manufacturer string `PRINTER`, product `aPRINTER`,
  USB 2.0 high speed, one configuration, one interface.
- Four bulk endpoints of 512 bytes: `0x02` OUT, `0x04` OUT, `0x86` IN,
  `0x88` IN. The software only uses `0x02` (pipe 0) and `0x86` (pipe 2).
- No firmware download: the board runs its own firmware and does not
  re-enumerate.

## Packet header (verified)

Every packet, in both directions, starts with 32 bytes (16-bit fields are
little-endian):

| bytes | command / answer | print data |
|---|---|---|
| 0–11 | `cd ab 38 ec 2b b9 ae 7c 99 98 f0 c2` | same |
| 12–15 | `35 dc aa 0b` | `35 dc b5 85` |
| 16–17 | `08 f0` | `01 f0` first, `04 f0` middle, `02 f0` last packet of a pass |
| 18–21 | sequence number (u32) | 18–19 sequence number, 20–21 packet index in the pass |
| 22–23 | `2f 00` (payload words − 1) | payload words − 1 |
| 24–25 | `01 00` | number of packets in the pass |
| 26–29 | `00 00 2f 00` | total payload words of the pass (u32, high word first) |
| 30–31 | checksum: sum of the 15 words in bytes 0–29 | same |

## Commands and answers

- Commands are 128-byte writes on endpoint `0x02`; the board answers each one
  with a 128-byte read on `0x86`. *Verified:* bytes 32–125 are the payload,
  bytes 126–127 are the sum of the 63 words in bytes 0–125.
- The host numbers its commands. MainTop starts at 1 for every job, the
  calibration tool keeps counting. The board numbers its answers separately.
- A command payload starts with the opcode (u16) and `31 86` (always).

| opcode | meaning |
|---|---|
| 1 | query or setting; the sub-command is the byte at payload offset 6: `0x30` hello (on connect), `0x31`, `0x32`, `0x45` queries, `0x35` job parameters (probably width, resolutions, bits per pixel, number of colours), `0x46`/`0x47` settings written by the calibration tool. `0x47` saves BI-DIR: `01, value, 00, speed` from payload offset 7 (speed 0 HIGH, 1 MID), accepted only while the panel shows IDLE; the answer to `0x31` reports it at payload offsets 20 to 22 ([Writing](board-parameters.md#writing)). What the answers to `0x30`, `0x31`, `0x32` and `0x43` hold: [Board parameters](board-parameters.md) |
| 2 | prepare; contains a value that counts seconds, probably a job id |
| 3 | start |
| 4 | pass: announces a pass and its byte count; the print data follows |
| 9 | end of job |

An answer starts with: the opcode or sub-command it answers, a status (1 =
ok), an unknown word, a state, and for passes the number of passes received
and done. While the board is busy it sends empty answers (opcode 0), which the
host reads away. An answer with status 2 to a query means "ask again".

The state word, as seen so far: `0x00` after switching on, `0x0d` after a job
until the board has been idle for a few minutes, then `0x02`. Status 0 to a
query is a refusal. The board refused the hello (`0x30`) shortly after
switching on and right after a job; asked again a little later, it answered.
The vendor software only sends the hello when it connects.

## A print job (verified)

1. Queries `0x45` and `0x35` (the calibration tool sends a few more).
2. Prepare: the host keeps reading until the answer to opcode 2 arrives.
3. Start.
4. For each pass: the pass command, then the print data (none when the byte
   count is 0), then one answer. Status 1 with the pass number: accepted.
   Status 0 means the board's buffer is full: the vendor software waits
   300 ms and sends the same pass command and data again. In a long job this
   happens for most passes, so a job of 60 MB moves 168 MB over USB.
5. End.

Besides the byte count and pass number, the pass command describes the pass:
u32 at offset 32 is the paper feed in lines of the picture (see
[From pixels to drops](#from-pixels-to-drops)), u32 at 36 the same feed in
motor steps, u16 at 46 is the carriage position where the data starts, in
1/180 inch, and byte 56 is the direction (passes alternate 0 and 1 in
bidirectional printing). Seen so far, meaning not certain: u16 at 44 and 54
(`30000`, speed?), u16 at 48 and 50 (more carriage positions; 46 equals 50
of the previous pass).

## Print data

- *Verified:* the data of a pass is cut into packets of 8192 bytes: header,
  up to 8128 bytes of data, padding. Up to 7 packets go in one USB transfer.
  The last packet of a pass is not padded unless it is the 7th of a transfer;
  the vendor software then pads with stale buffer contents.
- The data is not compressed. The data of a pass is a row of records of 180
  bytes, one per 720 dpi column, padded to a multiple of 32 bytes. Byte *n*
  of a record is nozzle *n*.
- Each byte has one bit per nozzle row: bit 5 K, bit 4 Y, bits 3 and 2 M,
  bits 1 and 0 C. The board reports its colour order as KYMMCC. Bits 6–7 are
  never used. The data holds no drop size.
- A test job of 20 MB took 11.7 s on a dry run, with a peak of 3.3 MB/s. The
  board paces the transfer with its answers, so the data rate follows the
  carriage, not the USB bus.

### From pixels to drops

*Verified on three jobs*, all MainTop jobs with 4 colours, printed on
2026-12-07 with Intensity at 2. For each, the spool file and the capture of
the same print were kept:

- a test design of 88 × 7 mm at 360×720 dpi, 9 passes, with only pixel
  value 3;
- a photo of 40 × 46 mm at 360×720 dpi, 17 passes, with pixel values 1, 2
  and 3;
- the same photo at 360×1080 dpi, 24 passes;
- the same photo at 360×1440 dpi, 33 passes (2026-12-17).

Every drop lands on an ink pixel of its spool file. MainTop shifts some
passes by 2 records (one pixel); see **Start** below.

- **Lines.** The nozzles are 1/180 inch apart: 4 lines at 720 dpi, 6 at
  1080 dpi, 8 at 1440 dpi (the *pitch*; 3 at 540 dpi in the one job recorded there). Nozzle *n* of pass *p* prints line
  *y = 107·p − pitch·(179 − n)* of the picture, where line 0 is the first
  line of the spool file. The 107 is the u32 at offset 32 of the pass
  command, so that field is the paper feed in lines. Because 107 is not a
  multiple of the pitch, successive passes fill different lines, so 4 (or 6)
  passes complete the picture between the nozzles. At 1440 dpi MainTop uses
  176 nozzles (a multiple of the pitch) and feeds 103 lines: nozzle *n*
  (0 to 175) prints line *y = 103·p − 8·(175 − n)*, and 8 passes fill the
  lines between the nozzles. In both cases the later of two passes on a line
  reaches it with nozzle 0 to 72.
- **Columns.** Each 360 dpi pixel covers two records (two 720 dpi
  columns). The rows sit side by side on the carriage. Counted in records
  from the K row, the other rows are at: Y +64, M +248 and +312, C +496 and
  +560. In a pass in direction 0, record *r* of row *b* carries pixel
  *x = (r − offset_b − c) / 2*, rounded down, where *c* depends on where the
  pass starts (−2 in this job). In direction 1 the records run the other way
  and the row offsets change sign.
- **Start.** The u16 at offset 46 of the pass command is where the data
  starts, in 1/180 inch (4 records). A pass that starts *k* units later has
  its records shifted by *4k*. MainTop starts the data of a pass at its
  first ink record but rounds this position down, so in about half of the
  passes its data sits 2 records further than the position says.
- **Two passes on one line.** The head covers 720 lines and the feed is
  107, so a line lies under one or two passes with the right nozzle
  spacing. Under two passes, every drop is still printed exactly once. Which
  pass prints a pixel shifts gradually across the 73 overlapping nozzles:
  from nozzle 107 to 179 of the earlier pass, its share goes from all to
  none, close to linearly. The choice per pixel looks pseudo-random.
- **Colours.** The four planes of the spool file are K, C, M and Y. A pixel
  has two places per row of its colour: its two records. K and Y have one
  row each, C and M two, so four places. At every Intensity setting
  (checked at 1, 2, 3, 4 and 5):

  | value | K, Y | C, M |
  |---|---|---|
  | 1 | one drop, in either place (half and half) | one drop, in any of the four places |
  | 2 | both places | two drops: one row, or the first place of one row and the second of the other (a quarter each) |
  | 3 | both places | all four places |

  Under a K pixel with value 3, C, M and Y get at least value 2 (MainTop
  takes value | 2). Which place or pattern a pixel gets looks pseudo-random.
- **Intensity.** The Intensity setting in MainTop's printer properties
  (a number with steps of 0.01, default 2, higher is lighter) changes the
  raster itself: the spool file of the same picture has fewer and lower
  values at a higher setting, and the drops per value stay as in the table
  above. Small photos printed on 2026-12-07 at Intensity 1, 3, 4 and 5 had
  9.3, 5.6, 4.5 and 3.7 drops per inked pixel (7.4 at 2); 0 gives the same
  raster as 1. The capture from 03/12 of the test design was made at a
  lighter setting: it has fewer drops on the same picture.

[`native/xhgprint convert`](../native) makes print data with these rules
([`xhg/convert.py`](../native/xhg/convert.py)). For all three jobs above
it gives the same number of drops per colour and line as MainTop's job
(for the photo at 720 dpi, also per pixel: all but 2 of 840,000 pixels and
colours). It places its data exactly at the start position. Printed on
2026-12-07, all three converted jobs looked the same as MainTop's prints.
Other details it copies from MainTop's jobs:

- Passes that would print nothing are left out. One pass without data and
  with a longer feed (a multiple of 107) takes their place; MainTop starts
  every job with such a pass when the picture does not start at the top.
- The u32 at offset 36 is the paper feed in motor steps (about 12,890 per
  inch): 1916 per 107 lines at 720 dpi, 1277 at 1080 dpi, 922 per 103 lines
  at 1440 dpi. MainTop computes it
  from the COEFFICIENT in the board's answer to `0x35` (u16 at payload offset
  8; 8070 at 720, 1080 and 1440, 5645 at 540): steps per line = 409,600 × 10,000 /
  (coefficient × ydpi × 39.37008), and the steps of a feed are feed × steps per
  line cut to a whole number, plus 1 if the fraction is 0.6 or more; a feed of
  *k* × 107 (or 103) lines gets *k* times the steps of one feed. The converter assumes this
  board's coefficients (`JOB_COEFFICIENT` in
  [`xhg/protocol.py`](../native/xhg/protocol.py)); when the board answers
  another one for the job's resolution, the sender computes the steps of every
  pass again, as it moves the passes for PRT ORIGIN. See
  [Higher resolutions](higher-resolutions.md).
- u16 at 48 is where the ink of the pass ends (rounded to 1/180 inch),
  u16 at 50 where the next pass starts.
- Byte 58 is 1 in passes with data that go in direction 0, otherwise 0.
- Pass data is padded with zeros to a multiple of 64 bytes.
- The start and end commands hold the page size in mm (u32 height at offset
  4, u32 width + 1 at offset 8). The `0x35` query holds the width in 720 dpi
  columns (rounded up to a multiple of 32), the height in lines and the
  resolution.
- Two bytes follow the vertical resolution: the last byte of the `0x35`
  query (2 at 540, 3 at 720, 4 at 1080, 5 at 1440 dpi) and the u16 at offset 24 of the
  start and end commands (3, 4, 6 and 8: the number of lines between nozzles).

## Still unknown

- The meaning of most job parameters (sub-command `0x35`) and pass fields
  (u16 at 44, 52 and 54).
- Other resolutions: 1440 dpi down and 720 dpi across were never recorded.
  The one job at 360×540 dpi follows the rules above with pitch 3; only its
  coefficient differs. See [Higher resolutions](higher-resolutions.md).
- The exact mask that shares a line between two passes.
- Colour management and halftoning: done by MainTop and its curve.

## MainTop's spool format (MRL)

MainTop DTP writes the rasterised job as an MRL spool file (in
`C:\MainTop\MON\spool\`), which the Print Manager reads line by line through
`readmrln.dll`. The Print Manager deletes it after printing. **Print to
File** in MainTop's print dialog writes the same format to a `.prn` file
without printing. The file only runs to the last line with ink.
[`native/xhgprint mrl`](../native) reads one ([`xhg/mrl.py`](../native/xhg/mrl.py)).

*Verified on three spool files* (every byte of them accounted for):

- 4 bytes, then header records `ESC S <n> <tag>` followed by *n* bytes
  (readmrln.dll takes *n* as `(b >> 6) + (b & 0x3f)`). The header ends with
  tag `40`.

  | tag | content |
  |---|---|
  | `00` | `MRL\0` |
  | `01` | resolution: u16 horizontal, u16 vertical |
  | `02` | u32 width, u32 height in pixels |
  | `03` | number of colours |
  | `04` | one byte, 4 in the file seen; probably the number of levels (2 bits per pixel), which is how readmrln.dll treats 3 and 4 |
  | `50`, `51` | unknown (`01 04 00 00`) |

- One record per raster line, `ESC T <c>`:
  - `c = 0`: an empty line;
  - `c = 0x80`: a u16 count of empty lines (from the code, not seen in a file);
  - otherwise `c & 0x7f` planes, one per colour, each a u16 byte count and the
    data. With `c & 0x80` the data is PackBits-compressed. Trailing zero bytes
    are left out, and so are planes without ink at the end of a line.
- `ESC S` with tag `41` ends the job.
- Pixels have 2 bits, the first pixel in the high bits. An imported photo
  was not mirrored (the first spool file seen, of a test design, looked
  mirrored; not checked further). The planes are K, C, M and Y
  (confirmed by tracing them to the nozzle rows, see
  [From pixels to drops](#from-pixels-to-drops)).

`xhgi.dll` checks this header before printing and refuses the job ("Please
use the correct driver version.") unless:

- the number of colours is 4 or 6,
- there are 2 bits per pixel,
- the resolution is one of 180, 360, 540, 720, 1080, 1440 dpi, or one of 300,
  600, 900, 1200, 1800, 2400 dpi.

## The curve archives (.wpk)

The `.wpk` files in a curve are archives of raw-deflate compressed entries.
Each entry starts with a name length (16-bit big-endian) and the name. Not
every entry has a `WPKF` magic. The printer plugin (`yleps4bp.wpk`) contains
`aPrinter.dll`, which loads `xhgi.dll` (`create_xhg_printer`).
