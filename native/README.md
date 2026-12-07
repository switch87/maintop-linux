# Native Linux sender (experimental)

> **Status:** rebuilds every recorded job byte for byte offline. On
> 2026-12-07 it printed a recorded alignment pattern, and a small test job
> converted from a MainTop spool file, which looked the same as MainTop's
> own print of it (two tests, one printer, 360×720 dpi only). Keep using
> MainTop in Wine for real work.

`xhgprint` talks to the board directly through libusb, without Wine. It
sends job files, building every packet itself (sequence numbers, checksums,
flow control). A job file comes from one of two places:

- a job recorded with `ezusbwine` (see
  [Reading a capture](../docs/troubleshooting.md#reading-a-capture));
- `xhgprint convert`, which makes the print data itself from a spool file
  that MainTop wrote with **Print to File**. MainTop is then only used as the
  RIP. Tested with one small job (88 × 7 mm).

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
Properties: v360x720, Auto-set Paper). Only 360×720 dpi with 4 colours is
supported, because that is the only case traced on a real print. For that
print, the converted job places the same number of drops on the same pixels
as MainTop's own job, apart from a few pixels that MainTop moved by one
column. Lines that lie under two passes are shared with a pattern of its
own. `--black-only` prints black pixels with K ink only; by default they
also get Y and some C and M, as MainTop did.

`status` only asks the board the questions the calibration tool asks when it
connects. Right after a job, or just after switching on, the board refuses
those questions for a short while; `status` then waits up to two minutes.
`print` asks for confirmation first.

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
