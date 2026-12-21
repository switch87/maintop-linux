# Native Linux sender (experimental)

> **Status:** rebuilds every recorded job byte for byte offline. On
> 2026-12-07 it printed a recorded alignment pattern, and three small jobs
> converted from MainTop spool files (a test design and a photo at
> 360×720 dpi, the photo at 360×1080 dpi), which looked the same as
> MainTop's own prints of them. Its own RIP printed a photo like MainTop on
> the same day, and through the [CUPS queue](../docs/print-from-programs.md)
> it has printed posters since 2026-12-16 (one printer). Ink settings per
> material (2026-12-17) have not been tried on paper yet. Keep MainTop in
> Wine at hand.

`xhgprint` talks to the board directly through libusb, without Wine. It
sends job files, building every packet itself (sequence numbers, checksums,
flow control). A job file comes from one of two places:

- a job recorded with `ezusbwine` (see
  [Reading a capture](../docs/troubleshooting.md#reading-a-capture));
- `xhgprint convert`, which makes the print data itself from a spool file
  that MainTop wrote with **Print to File**. MainTop is then only used as the
  RIP. Printed three times (a test design of 88 × 7 mm, a photo of
  40 × 46 mm at 720 and at 1080 dpi), and checked offline against MainTop's
  own jobs for all three.

It needs only Python 3 and libusb-1.0 (Wine already depends on it). It never
touches the Wine prefix, MainTop or `ezusbwine`.

## Usage

```bash
native/xhgprint jobs ~/.local/share/wineprefixes/maintop/drive_c/ezusbwine/capture_20261206_115148.bin
```

```bash
native/xhgprint verify ~/.local/share/wineprefixes/maintop/drive_c/ezusbwine/capture_20261206_115148.bin
```

`verify` rebuilds every job in a capture and compares it byte for byte with
what the vendor software sent. Nothing is sent to the printer.

```bash
native/xhgprint extract CAPTURE.bin 0 -o pattern.xhg
```

```bash
native/xhgprint info pattern.xhg
```

With the printer connected and all Wine programs closed:

```bash
native/xhgprint status
```

```bash
native/xhgprint print pattern.xhg
```

```bash
native/xhgprint mrl SPOOL.mrl
```

`mrl` reads a MainTop spool file (the rasterised job, see
[Protocol notes](../docs/protocol.md#maintops-spool-format-mrl)): size,
resolution, colours.

```bash
native/xhgprint convert job.prn -o job.xhg
```

`convert` turns a spool file into a job file, following
[From pixels to drops](../docs/protocol.md#from-pixels-to-drops). To get the
spool file, print from MainTop DTP with **Print to File** (Print →
Properties: v360x720, v360x1080 or v360x1440, Auto-set Paper). Only 360×720,
360×1080 and 360×1440 dpi with 4 colours are supported, because those are the cases
traced on real prints (see [Higher resolutions](../docs/higher-resolutions.md)
for the other modes); the drops per pixel value are the same at every
Intensity setting. For the four traced prints (a test design and a photo at
720 dpi, the photo at 1080 and at 1440 dpi), the converted job gives the same number of
drops per colour and line as MainTop's own job, and printed, it looks the
same. Where MainTop makes a pseudo-random choice
(which pass prints a shared line, which place a single drop gets), the
converter uses a pattern of its own. `--no-rich-black` leaves out the C, M
and Y that MainTop adds under full black.

### Colour table and RIP

`rip` turns a PDF, SVG, PNG, JPEG or TIFF into a job file without MainTop,
and `go` prints it straight away; both use MainTop's colours. They need
numpy and Pillow, poppler (`pdfinfo`, `pdftoppm`) for PDF, librsvg
(`rsvg-convert`) for SVG, and a colour table per resolution and Intensity
(MainTop's Intensity changes how much ink the raster asks for: 1 is the most,
5 the least, 2 is MainTop's default). You make the tables once with MainTop;
nothing is printed and no ink is used:

1. Write the colour chart. MainTop 5.3 cannot read it as PNG, so use BMP:

   ```bash
   native/xhgprint chart -o ~/.local/share/maintop-linux/colour/chart.bmp
   ```

2. In MainTop DTP: File → New, page 170 × 175 mm with Spacing 0 on all four
   sides. File → Import Picture: the chart (through drive `Z:`), Paper
   Adjust **Designate Width** 162.56 mm. Print → Properties: **v360x720**,
   Auto-set Paper, Intensity **2**, OK. Check that the print dialog says
   100 % and 162.56 mm wide, then **Print to File**, for example
   `C:\MainTop\TEST\chart_v360x720_i2.prn`. Do the same for every
   Intensity you want (1 to 5) and with **v360x1080**. Properties → OK
   changes MainTop's printer settings, so set your own back afterwards.
3. Measure each file, with the Intensity it was made at. The tables go to
   `~/.local/share/maintop-linux/colour/` as `720-i2.npz` and so on. A chart
   made at 720 dpi across gets both resolutions in its name, such as
   `720x720-i2.npz`, so it never replaces a table for 360 across (nothing
   prints at 720 across yet):

   ```bash
   native/xhgprint measure ~/.local/share/wineprefixes/maintop/drive_c/MainTop/TEST/chart_v360x720_i2.prn --intensity 2
   ```

The tables are measured from MainTop and its curve: keep them to yourself.
`rip` and `go` take `--intensity N` (default the medium's, 2 for Standard) to pick one,
or `--table FILE`; they refuse a table measured at another resolution. On
2026-12-07 a small photo ripped at Intensity 1, 3, 4 and 5 matched
MainTop's own raster of it within 5 % per 1 mm block at each setting.

```bash
native/xhgprint go design.svg --dpi 1080
```

```bash
native/xhgprint rip picture.png --width 100 --dpi 1080 -o picture.xhg
```

```bash
native/xhgprint print picture.xhg
```

A PDF or SVG prints at its own size (the page size set in Inkscape or
VectorCraft) unless you give `--width`, the width on the media in mm; the
height always follows from the picture. Vectors and text are rasterised
directly at the printer's resolution. `--page` picks a page of a PDF. A
raster image prints at its own resolution if it has one, otherwise give
`--width`. Transparency becomes white. `--marks` puts registration marks for
a cutting plotter or crop marks around the picture (see
[Marks for a cutting plotter](../docs/print-from-programs.md#marks-for-a-cutting-plotter)).

`go` does `rip` and `print` in one go: it rasterises the picture band by
band, makes the first 24 passes before it sends anything and the rest ahead
of the printer, so a large print does not have to be rasterised completely
first and needs at most 256 MB for the passes. Like `print`, it asks first.
To print straight from Inkscape or any other program, install the CUPS
queue: see [Printing from Inkscape and other programs](../docs/print-from-programs.md).

`--deep-black` gives every pixel whose R, G and B are all at most 64 (or the
number you give) full black ink, with C, M and Y under it. MainTop only does
that for pure black (0, 0, 0): at 32 it puts a third of the black, at 64
almost none, so a "black" that is not quite 0 prints as C, M and Y. Use it
for deep black on textile; it uses more ink.

**Less ink.** `--medium NAME` prints with the ink settings of a medium
(see [Media](../docs/print-from-programs.md#media)). `--intensity`,
`--black`, `--k`, `--c`, `--m`, `--y` and `--limit` change one setting for
this job, and so does `--deep-black` (it wins over the medium's deep black);
`--no-rich-black` works as described above:

```bash
native/xhgprint go design.svg --medium Thick-paper --black 0.5
```

`media` lists the media and the file they are in; `media --ppd FILE` writes
the queue's PPD with them, as `cups/install.sh` does:

```bash
native/xhgprint media
```

`inktest` prints the [ink test](../docs/print-from-programs.md#finding-the-settings-with-the-ink-test)
for a medium at its Intensity: a row for each setting in steps and a last
row with all settings of the medium, with text of 3 and 2 points in and
under every patch, and black text on white and white text on black, from 1.5 to 8 points, at
the bottom. It
asks first; `-o FILE` writes a job
file instead. It needs Pillow 10.1 or newer:

```bash
native/xhgprint inktest --medium Thick-paper
```

`rip --mrl FILE` with ink settings writes a raster that already has the
C, M and Y under black that it should have: convert it with
`convert --no-rich-black`, or it gets MainTop's again.

How it works and why: [design](../docs/superpowers/specs/2026-12-17-ink-and-media-design.md).

The RIP spreads the dots with a
blue-noise pattern of its own instead of MainTop's FM screen, so single dots
sit elsewhere, but the amount of ink per colour follows MainTop: for a photo
of 27 × 35 mm it differed from MainTop's raster by 1 to 3 % per 1 mm block.
On 2026-12-07 the same photo, ripped at 214 × 277 mm (360×720 dpi, 78
passes, 24 s to rip and convert), printed without MainTop or Wine and looked
like MainTop's print of it.

`status` only asks the board the questions the calibration tool asks when it
connects. Right after a job, or just after switching on, the board refuses
those questions for a short while; `status` then waits up to two minutes.
`print` asks for confirmation first.

## Calibration tool (xhgcal)

`xhgcal` is a window for what the vendor's head calibration tool does with
the board ([design](../docs/superpowers/specs/2026-12-07-calibration-tool-design.md)).
So far it reads the board's parameters and shows them under the vendor
tool's labels (PRT ORIGIN, PRINT OFFSET, feather, PULSES and the COEFFICIENT
per media and pass number, BI-DIR, ink order), with the firmware and every
answer raw on the Info tab. The only parameter it changes is BI-DIR (below).
Where each value is: [Board parameters](../docs/board-parameters.md). It
needs PySide6.

- **Save backup** writes every answer of the board, raw and decoded, to
  `~/.local/share/maintop-linux/board/backup-<date>-<time>.json`.
  **Compare with backup...** shows what changed since a backup, for
  example after a calibration on the panel or in the vendor tool.
- **Save board log...** saves the board's log (the vendor tool's GET INFO,
  what the manufacturer asks for when something goes wrong) as
  `log-<date>-<time>.txt` in the same folder.
- The **Media** tab keeps the ink settings of each material, prints the
  ink test to find them and puts their names in the print dialog: see
  [Media](../docs/print-from-programs.md#media). Closing the window asks to
  save changes, and asks first while a print is going on.
- Nozzle check, cleaning, the ink station and the machine settings are on
  the printer's own panel; those tabs say where.

**Origin.** On the Print setup tab, *Print origin test...* prints an L of
100 × 50 mm whose corner is the page origin, the top left corner of every
page (asks first, black ink only), so you can see where prints land. The
origin on the printer's panel does not move prints sent over USB (tested on
2026-12-07). Native prints (`xhgprint`, CUPS) follow the PRT ORIGIN the
board reports, like MainTop's: the sender moves every pass by the
difference with 410 (57.9 mm), the origin the converter assumes. That value
is the vendor tool's PRT ORIGIN, behind its password.

**BI-DIR.** On the Alignment tab, *Print BI-DIR pattern...* prints the
vendor tool's bidirectional alignment pattern at speed HIGH (about 24 × 5 cm,
asks first). Find the number under the lines that line up best, type it in
ADJUST and press *Save*: `xhgcal` asks, saves a backup, writes the new value
(current value plus ADJUST) for SPEED HIGH or MID, and reads the board again
to check. The printer's panel must show the IDLE screen while saving. Print
the pattern again afterwards: the best lines should now be at 0. The pattern
is vendor data and is not in this repository: record it once with the vendor
tool (BI-DIR PRINT under ezusbwine, then `xhgprint extract`) and keep it as
`~/.local/share/maintop-linux/jobs/bidir-alignment.xhg`. `xhgcal` sends it
with the right-to-left pass placed for the board's value, as the vendor tool
does ([Writing](../docs/board-parameters.md#writing)). Without that file the
print button stays off.

```bash
native/xhgcal
```

```bash
desktop/install-xhgcal.sh
```

The second command adds it to the application menu. The printer is opened
only while reading or printing, so MainTop, the vendor tool and CUPS can use it the rest
of the time. On 2026-12-07 every value it showed matched the vendor tool's
screen and its parameter export. The vendor tool keeps some settings behind
a password (ADVANCED...); `xhgcal` does not try to get round it.

## Safety

- **One program at a time.** If MainTop, the Print Manager or the
  calibration tool has the printer open, `xhgprint` refuses and tells you
  which process holds it. It never stops them for you.
- **Back to MainTop:** close `xhgprint` and start MainTop as usual. If the
  calibration tool stays OFF LINE, switch the printer off and on.
- **If a job stops halfway** (Ctrl+C, an error), the board may still wait for
  passes: switch the printer off and on.
- Start with small jobs, such as a nozzle check, and stay at the printer.
- Job files contain print data that the vendor software made. Do not share
  them or put them in this repository.

## Tests

```bash
python3 -m pytest native/tests
```

```bash
XHG_CAPTURE=/path/to/capture.bin python3 -m pytest native/tests
```
