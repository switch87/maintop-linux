# Native RIP: PDF and SVG, streaming, deep black

Status: design approved 2026-12-07. Follows [part 1](2026-12-07-rip-core-design.md).
CUPS (part 3) and the Intensity tables get their own documents.

## Goal

- `xhgprint rip` and a new `xhgprint go` take PDF and SVG as well as PNG,
  JPEG and TIFF, at the document's own size unless `--width` is given.
- Large prints start after seconds and use little memory: the picture is
  rasterised band by band and each pass goes to the printer as soon as it
  is ready.
- `--deep-black` gives very dark colours full black ink, for textile.

## Design

### Sources (`xhg/sources.py`)

A source has `width` and `height` in pixels at 360 × ydpi dpi and
`strip(y0, lines)`, which returns that band as a (lines, width, 3) uint8 RGB
array; `close()` removes temporary files.

- **PDF:** `pdfinfo` gives the page size (and rotation); the size in pixels
  is the page size at 360 × ydpi, scaled to `--width` if given. Each band
  comes from `pdftoppm -rx -ry -x -y -W -H` (a crop of the page at the
  printer's resolution, written to stdout as PPM). `--page` picks the page.
- **SVG:** `rsvg-convert -f pdf` turns it into a PDF in a temporary folder,
  which keeps vectors and text sharp and the size exact; then as PDF.
- **Images:** Pillow, as in part 1. Without `--width`, the image's own
  resolution gives its size; an image without one needs `--width`.
- A missing tool, an unreadable file or a page that does not exist stops
  with a clear message.

### Streaming

- `rip.StreamRaster(source, table, ydpi, deep_black=None)` has the
  interface of a spool file plus `line(y)`. It rasterises one band of 512
  lines at a time (screening in steps of 128 lines), and keeps only the
  current band: `convert` asks for lines in increasing order.
- `convert.passes(raster)` makes the passes one at a time (a generator),
  holding back one data pass until the start of the next one is known.
  `convert.convert()` keeps returning a whole Job, built from `passes()`,
  so its output does not change. `convert.stream()` returns the job with
  `passes` as the generator.
- `convert` reads lines through `line(y)` when the raster has it.
- `stream.prefetch(items, depth)` computes the next passes in a thread
  while the current one is sent; the USB calls release the interpreter
  lock, so computing and sending overlap.
- `Sender.run` accepts passes of unknown number.
- `xhgprint go FILE [--width MM] [--dpi 720|1080] [--page N]
  [--deep-black [N]] [--no-rich-black] [--yes]` rasterises, converts and
  prints in one go, with the same confirmation and error handling as
  `print`. `xhgprint rip` takes the same input options and still writes a
  job file.

### Deep black

`--deep-black [N]` (N = 64 if not given): every pixel whose R, G and B are
all at most N gets value 3 in the K plane, on top of the C, M and Y that the
colour table gives. `convert` then raises C, M and Y under it to at least 2,
as MainTop does under full black. MainTop itself only puts full K under
(0, 0, 0); at 32 it is already a third.

## Testing

- Sources: an SVG made in the test (black and white halves, sizes in mm)
  gives the right size in pixels at 720 and 1080 dpi, with and without
  `--width`, and the right colours; bands of a PDF join up to the whole
  page; an image without resolution and without width is refused. These
  tests are skipped when rsvg-convert or pdftoppm is missing.
- Streaming: `convert.stream()` gives exactly the passes of `convert()`;
  after the first pass only the first part of the picture has been
  read; `StreamRaster` gives the same lines as `rip.rip()` on the same
  picture; `prefetch` keeps the order and passes errors on.
- Deep black: a dark pixel gets K = 3 with and without colour table ink,
  white stays empty, and a pixel just above the threshold is untouched.
- On paper, after approval: an SVG from Inkscape with `xhgprint go`.
