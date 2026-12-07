# Native Linux sender (experimental)

> **Status:** rebuilds every recorded job byte for byte offline, and on
> 2026-12-07 printed a recorded alignment pattern on a real printer (one
> test, one printer). Keep using MainTop in Wine for real work.

`xhgprint` talks to the board directly through libusb, without Wine. This
first step does not make print data itself: it sends jobs that were recorded
with `ezusbwine` (see [Reading a capture](../docs/troubleshooting.md#reading-a-capture)),
building every packet itself (sequence numbers, checksums, flow control). The
goal is to find out whether the protocol is understood well enough; making
print data from an image is the next step (see
[Protocol notes](../docs/protocol.md#still-unknown)).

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
resolution, colours. Turning such a file into print data is the next step.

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
