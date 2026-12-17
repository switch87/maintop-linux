# Higher resolutions

The native driver prints at 360 × 720, 360 × 1080 and 360 × 1440 dpi, the three modes
that were traced against MainTop's output. MainTop's curve for this printer
(XP1H_ECO) describes eight modes: 360 or 720 dpi across, by 540, 720, 1080 or 1440 dpi
down. MainTop's own Properties offer only the four at 360 across (see
[What MainTop offers](#what-maintop-offers)). This page collects what is known about
the other modes (researched on 2026-12-17) and what is still needed to print them
natively.

Status: 360 × 1440 is supported since 2026-12-17: a photo printed through MainTop at
that mode was recorded, the converter makes the same job (same feeds, motor steps and
drops per colour and line), and the print on 200 g paper was the sharpest so far. The
720-across modes cannot be traced, because MainTop does not offer them here.

## The modes

The head has 180 nozzles, 1/180 inch apart, in six rows (K Y M M C C). Down the paper,
a mode fills the lines between the nozzles with passes that are fed a little less than
a head length each. Across, the carriage fires a drop wherever the data says.

| Mode (across × down) | Passes per band | Feed per pass | Passes per 100 mm | Status |
|---|---|---|---|---|
| 360 × 540 | 3 | 107 lines, 5.03 mm | 20 | one MainTop job recorded, not supported |
| 360 × 720 | 4 | 107 lines, 3.78 mm | 26 | supported |
| 360 × 1080 | 6 | 107 lines, 2.52 mm | 40 | supported |
| 360 × 1440 | 8 | 103 lines, 1.82 mm | 55 | supported |
| 720 × 540 to 720 × 1440 | as above | as above | as above, or more | not offered by MainTop here |

The passes per 100 mm give the print time: 360 × 1440 takes about 1.4 times as long
as 360 × 1080, twice as long as 360 × 720. The 720-across modes take at least as long;
whether the carriage also moves slower is not known.

What a mode gives:

- **More lines down** (1440 instead of 1080) put the drops closer together down the
  paper. MainTop's raster has the same values per pixel at every vertical resolution
  (the colour tables measured at 720, 1080 and 1440 differ by less than 0.001 on
  average),
  so more lines also means more ink per area: 1.5 times at 1080 and 2 times at 1440,
  compared with 720. A 1440 mode needs a lighter Intensity or a lower limit on most
  materials. MainTop's curve has its own ink limits for 720 × 1440 (0.81 to 0.9).
- **More columns across** (720 instead of 360) halve the pixel width. That is what
  sharpens small text, thin lines and edges across the paper. A 360 dpi pixel already
  has two drop places per row (two 720 dpi columns); whether 720 across also gives
  finer drop places is one of the open points below.

## What MainTop offers

On this installation (MainTop DTP 5.3, printer `MT5.3_xp_240530_0228_w0_compat`, checked
on 2026-12-17), Print → Properties offers the resolutions v360x540, v360x720, v360x1080
and v360x1440 dpi, and the PrintMedia Plain, `Vinyl_v360x720dpi_CMYK` and
`Vinyl_v360x1080dpi_CMYK`. The 720-across modes of the curve cannot be chosen, so
MainTop cannot make a reference raster or job for them here, and 720 × 1440 cannot be
traced the way the other modes were.

## What is known

These rules come from MainTop's driver (`xhgi.dll`, read statically), checked against
the recorded MainTop jobs at 540, 720, 1080 and 1440 dpi. `xhgprint verify` rebuilds every
recorded job, including the one at 360 × 540, byte for byte.

- **Passes.** The number of passes per band (the *pitch*, lines between nozzles) is
  the vertical resolution divided by 180: 3, 4, 6, 8. The horizontal resolution plays
  no part in it.
- **Feed.** The board reports a FEATHER DEPTH of 60 %, which the driver turns into
  72 nozzles of overlap. Of the remaining 108 nozzles it uses a multiple of the pitch,
  and feeds one line less: 107 lines at 3, 4 and 6 passes, but 103 at 8 passes
  (104 nozzles), as the recorded 1440 job shows.
- **Nozzles at 8 passes.** MainTop uses 176 of the 180 nozzles at 1440 dpi, a multiple
  of the pitch: nozzle *n* (0 to 175) of pass *q* prints line 103·*q* − 8·(175 − *n*).
  The later of two passes on a line reaches it with nozzle 0 to 72, as at 720 and
  1080.
- **Motor steps.** The board answers the job query (`0x35`) with a COEFFICIENT for the
  pass count (u16 at payload offset 8): the paper advance in 0.1 mm per 409,600
  motor pulses (VERTI-AXIS PULSES). The driver computes the steps per line once per
  job, as 409,600 × 10,000 / (coefficient × ydpi × 39.37008), and the steps of a regular
  feed as feed × steps per line, cut to a whole number, plus 1 if the fraction is 0.6
  or more. A longer feed of several regular feeds gets that many times those steps.
  This gives the recorded 1916 (720 dpi, coefficient 8070), 1277 (1080, 8070)
  and 3652 (540, 5645), and 922 at 1440 (8070), which the board indeed answers at 8
  passes. The native driver uses the
  same rule (`feed_steps` in [`protocol.py`](../native/xhg/protocol.py)).
- **The coefficient per pass count.** The board's table (see
  [board parameters](board-parameters.md#answer-to-0x30)) has 5645 for 3 passes and
  8070 for 4, 6 and 8 passes on ECO and Photo media; DYE media have 5645 at 8 passes.
  540 therefore feeds 43 % more paper per line than 720 and 1080 would. Whether 5645
  is calibrated on this printer is not known.
- **Lines at 540.** Nozzle *n* of a pass prints line *Q − 3·(179 − n)*, with *Q* the
  feed so far, and a line under two passes is shared with the same gradual split as
  at 720 and 1080 (see [From pixels to drops](protocol.md#from-pixels-to-drops)).
  With a 540 entry for its feed steps and setup bytes, the converter makes the same
  job commands as MainTop.
- **Setup bytes.** The last byte of the `0x35` query is a class of the vertical
  resolution: 0 at 180, 1 at 360, 2 at 540, 3 at 720, 4 at 1080, 5 at 1440 (the last
  two from the driver only). The u16 at offset 24 of the start and end commands is the
  pitch.
- **Across.** The driver accepts 360 and 720 dpi across, nothing else, and always
  turns a 2-bit pixel into two records. Its position arithmetic suggests that a record
  is 1/1440 inch at 720 dpi across, but it uses the same row offsets (64, 248, 312,
  496 and 560 records from K) as at 360, which only fit 1/720 inch. One recorded job
  settles this.
- **No ink-free way to get the board's data.** The driver opens the USB device before
  it reads the job, and stops when there is no printer. The Print Manager's export
  gives the spool file, not the board's data. So every new family of modes needs one
  small real print, recorded with ezusbwine.
- **Print to File** writes the same raster as a real print (the spool file of a print
  is the same file with 4 extra bytes in front), so a Print to File made just before a
  print pairs with that print's recording.

## What is needed

### 1. Colour tables (done for 360 × 1440)

*Done on 2026-12-17:* the colour chart printed to a file at **v360x1440**, Intensity 2
(as in [Colour table and RIP](../native/README.md#colour-table-and-rip)), measures the
same as the 360 × 720 and 360 × 1080 tables at Intensity 2 (mean difference 0.0006,
largest 0.015; Intensity 2 and 3 differ by 0.11). So 360 × 1440 can use the existing
tables and needs no charts of its own.

### 2. A real print at 360 × 1440 (done)

*Done on 2026-12-17:* the 40 × 46 mm photo of the earlier traces, printed to a file and
then printed for real through MainTop at **v360x1440**, Intensity 4, twice (on cloth
and on 200 g paper), recorded with ezusbwine and with the driver's own log
(`C:\PrinterLog`). Both jobs: 33 passes, a first pass without data that feeds
3 × 103 lines, then feeds of 103 lines and 922 steps, class byte 5 and pitch 8. The
board answered COEFFICIENT 8070. `xhgprint verify` rebuilds both byte for byte, and the
converter gives the same drops per colour and line as MainTop's job (the reference
test `XHG_PAIRS`). The 720-across modes would need the same, but MainTop does not offer
them here (see [What MainTop offers](#what-maintop-offers)).

### 3. Code

Without new recordings:

- *Done:* feed steps from the coefficient in the board's answer to `0x35`, instead of
  the built-in 1916 and 1277. The converter assumes the coefficients of this board's
  Photo table (`JOB_COEFFICIENT`: 5645 at 540, 8070 at 720, 1080 and 1440); when the
  board answers another one for the job's resolution, the sender computes the steps of
  every pass again. Every recorded job still replays byte for byte;
- *Done:* the horizontal resolution as a parameter (`xdpi`, default 360) in the RIP,
  the raster, the sources and the ink test. A picture made at 720 across has twice the
  pixels across for the same width and says 720 in its MRL header. Nothing asks for it
  yet (no CLI or CUPS option), and the converter still refuses it;
- *Done:* colour table names with both resolutions (for example `720x720-i2.npz`),
  with today's names for 360 across, so the existing tables keep working. A table
  stores its `xdpi`; one without it counts as 360 across. `measure` names the table
  after the chart's resolution, `rip`, `go` and `inktest` refuse a table made for
  another resolution, and the CUPS filter looks for the 360-across table;
- *Done:* CUPS: an explicit list of Resolution choices (`RESOLUTIONS` in
  [`cupsfilter.py`](../native/xhg/cupsfilter.py)), each with its resolution across and
  down, which the filter carries to the colour table, the picture and the test page.
  It also takes `360x720dpi`, `360x1080dpi` and `360x1440dpi`; any other value prints at the queue's
  default with a warning, so a `720x1440dpi` no longer prints at 360 × 720. A test keeps
  the PPD's choices and the list the same. The names `720dpi` and `1080dpi` must stay,
  or the queue loses its saved default; a new mode needs an entry in both;
- media limits per mode, or a limit that means the same ink per area in every mode:
  *Most drops a pixel* counts drops per 360 dpi pixel, so the same number lets
  through 1.33 times the ink per area at 1440 that it does at 1080.

After the recordings:

- *Done:* 360 × 1440: a resolution entry with 8 passes, 176 nozzles and its own feed
  (103 by `regular_feed`) in [`convert.py`](../native/xhg/convert.py), `--dpi 1440` in
  `xhgprint rip` and `go`, and the choice `1440dpi` in CUPS. At 360 across a colour
  table for another vertical resolution serves as well (`chart.find_table`).
- 720 across: how a pixel maps to records and drops, rich black, and the width in the
  job query.
- *Done for 360 × 1440:* a reference test from the recorded pair.

### 4. Ink test

Print the ink test at each new mode on each material and set the media for it.

## Open questions

- Is the 3-pass coefficient 5645 right for this printer? The 360 × 540 A3 print of
  2026-12-06 (about 22:45) would show it: if 5645 is wrong, that print came out about
  43 % taller than the design, with white bands.
- Does the carriage move slower, or only in one direction, at 720 across or at 1440?
- What do the 0x35 bytes 22 to 27 and the spool header tags 0x50 and 0x51 (1 at 720,
  2 at 1080) mean, and do they change in the new modes?
