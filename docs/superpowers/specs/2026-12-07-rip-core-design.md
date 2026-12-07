# Native RIP, part 1: the core

Status: design approved 2026-12-07. Part 1 of 3.

## Goal

Print an image without MainTop. Today MainTop DTP rasterises the job (the
spool file, MRL) and `xhgprint convert` turns that into print data. The RIP
replaces the rasterising: it turns an RGB image into the same kind of
raster, which `convert` then handles unchanged.

The RIP should give the same colours as MainTop. It learns them from MainTop
once, from a colour chart rasterised with **Print to File**, without ink.
After that, MainTop is not needed to print.

The three parts:

1. **The core (this document):** RGB image to raster, the colour table, and
   `xhgprint rip` for PNG, JPEG and TIFF.
2. **Input:** PDF and SVG (Inkscape, VectorCraft), through Ghostscript or
   rsvg-convert to an RGB image.
3. **CUPS:** a print queue, so Inkscape and other programs print directly.
   This installs system files and is only done with the owner's approval.

Not in part 1: PDF and SVG, CUPS, error diffusion, a calibration of our own,
resolutions other than 360×720 and 360×1080 dpi.

## Background

See [Protocol notes](../../protocol.md): the MRL format (2 bits per pixel,
planes K C M Y) and "From pixels to drops". `xhg/convert.py` reads any
object with the interface of `xhg.mrl.MrlFile`: `width`, `height`, `xdpi`,
`ydpi`, `colours`, `bytes_per_plane` and `lines()`.

MainTop's raster does not depend on the Intensity setting: that is applied
after rasterising, by the driver, and `convert` already does it. So the
colour table depends only on MainTop's colour handling and the vertical
resolution. *(Corrected later the same day: Intensity does change the
raster, so there is a colour table per Intensity; see docs/protocol.md.)*

## Design

### 1. Colour chart and colour table (`xhg/chart.py`)

**Chart.** An RGB image with 17 × 17 × 17 = 4913 patches: every combination
of the levels 0, 16, 32, …, 240, 255 for R, G and B. Patches of 32 × 32
pixels in a grid of 70 columns, with a white border of 32 pixels around the
grid. At 360 dpi that is about 16 × 16 cm. Patch *i* (R slowest, B fastest)
sits at column *i* mod 70, row *i* // 70. The chart is made by
`chart.make()`; `xhgprint chart -o chart.bmp` writes it (MainTop 5.3 could
not read the chart as PNG).

**Rasterising it in MainTop**, once per vertical resolution (720 and 1080),
by hand or headless: new page, File → Import Picture with Paper Adjust
"Designate Width" set to the chart's width at 360 dpi (so one image pixel is
one raster pixel horizontally), Print → Properties: the resolution and
Auto-set Paper, then **Print to File**. No ink is used. The steps go in
`native/README.md`.

**Measuring.** `chart.measure(mrl, ydpi)` finds the grid in the raster from
its known layout (the first patch is black, so the first ink line and
column give the origin; a patch is 32 pixels wide and 32 × ydpi / 360 lines
high) and, per patch, counts in the inner part (leaving 6 pixels and 6 × ydpi
/ 360 lines on every side) how often each plane has value 1, 2 and 3. The result is a colour table: an array of
shape (17, 17, 17, 4, 3) with fractions, saved as a `.npz` file with the
resolution and the source file name. `xhgprint measure CHART.prn -o
TABLE.npz` does this; the default place is
`~/.local/share/maintop-linux/colour/<ydpi>.npz`.

The table is measured from MainTop and its curve, which are the vendor's.
It stays on the user's machine and is never put in the repository.

### 2. The RIP (`xhg/rip.py`)

`rip(image, table, width_mm, ydpi) -> Raster`

- **Image to pixels.** Pillow opens the file. Transparency is laid on white,
  everything is converted to 8-bit RGB (embedded colour profiles are
  ignored, as far as known MainTop does the same). The image is resized
  with Lanczos to `round(width_mm / 25.4 * 360)` columns and to the number
  of lines that keeps its aspect ratio at `ydpi`.
- **Colour.** Per pixel, the fractions of values 1, 2 and 3 for each plane
  come from the table by trilinear interpolation between the 8 surrounding
  grid points.
- **Screening.** A blue-noise threshold matrix of 128 × 128 (void and
  cluster, generated deterministically and cached in
  `~/.cache/maintop-linux/`) gives every pixel a threshold *t* in (0, 1).
  With the fractions *f3*, *f2*, *f1*: value 3 if *t* < *f3*, else 2 if
  *t* < *f3* + *f2*, else 1 if *t* < *f3* + *f2* + *f1*, else 0. Each plane
  uses the matrix with its own offset, so the planes do not print dot on
  dot.
- **Raster.** The values are packed 2 bits per pixel, the first pixel in
  the high bits, in the image's own orientation (MainTop does not mirror
  an imported image in its spool file: checked on the polo of 2026-12-07).
  `Raster` has the interface of `MrlFile` (xdpi 360, 4 colours), so
  `convert.convert(raster)` makes the job. `Raster.save(path)`
  writes it as an MRL file, for checking with `xhgprint mrl` or comparing
  with MainTop.
- The image is processed in strips of 256 lines, so an A3 page at 1080 dpi
  fits in memory.

### 3. Command

```
xhgprint rip IMAGE --width MM [--dpi 720|1080] [--table TABLE.npz] -o JOB.xhg [--mrl RASTER.mrl]
```

It prints the size in mm and pixels, then writes the job. Errors stop with a
clear message: no colour table for this resolution (and how to make one),
a resolution other than 720 or 1080, an image that cannot be read.

`xhgprint` keeps working with the Python standard library only; `rip`,
`chart` and `measure` import numpy and Pillow when they run.

### 4. Testing

Unit tests, with pictures and tables made in the test:

- interpolation returns the table's values at grid points and blends
  between them;
- a uniform patch is screened with the requested fractions (within 1 %);
- white gives no ink, and the same input gives the same raster;
- the chart has the documented layout, and measuring a raster made from
  known values returns those values;
- `rip` followed by `convert` gives a job (end to end).

Against MainTop (skipped unless the files are given): the polo image of
2026-12-07 at 40 mm, compared with MainTop's spool file of that print: per
plane, the ink in blocks of 1 × 1 mm must be within 5 % of coverage on
average.

On paper: one print of the RIP's polo next to MainTop's, after approval.

## Later

- Part 2: PDF and SVG input. Part 3: CUPS.
- Error diffusion as an option, if blue noise looks worse than MainTop's FM
  screen on some pictures.
- A colour table of our own, measured from a printed chart.
