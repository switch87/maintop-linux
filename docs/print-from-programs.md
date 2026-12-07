# Printing from Inkscape and other programs (experimental)

With the CUPS queue of maintop-linux, the printer shows up in the print
dialog of every program (Inkscape, VectorCraft, a PDF viewer, ...) as
**XP600 eco-solvent (maintop-linux)**. The job goes through the native RIP
and sender: no MainTop and no Wine.

How it works: the program sends a PDF to CUPS; CUPS prepares it (page size,
page ranges, copies); the filter `xhgrip` rasterises every page with
MainTop's colours and the backend `xhg` sends each pass to the printer as
soon as it is ready. See [native/README.md](../native/README.md) for the
RIP itself.

## Installing

You need the colour tables first (made once from MainTop, see
[Colour table and RIP](../native/README.md#colour-table-and-rip)), and
poppler, librsvg, numpy and Pillow.

```bash
sudo cups/install.sh
```

This copies the RIP to `/usr/local/lib/maintop-linux`, the filter and the
backend into CUPS, your colour tables to `/etc/maintop-linux/colour/`, adds
the MIME type `application/vnd.xhg-stream`, restarts CUPS and creates the
queue **XP600** (device `xhg://XP600`). CUPS warns that printer drivers are
deprecated; they still work in CUPS 2.4.

## Printing

Choose **XP600 eco-solvent (maintop-linux)** in the print dialog. Set the
paper size to your design (A4 to A0, rolls of 1600 or 1800 mm, or a custom
size up to 1800 mm wide); the picture is printed from the top left corner,
and white space at the top is fed through without printing. Options:

- **Resolution:** 360 × 720 or 360 × 1080 dpi (default).
- **Ink amount (MainTop Intensity):** 1 (most ink) to 5 (least ink), 2 as
  in MainTop. Choose 4 or 5 for paper that cannot take much ink.
- **Deep black:** full black ink for very dark colours (textile; more ink).
- **C, M and Y under full black:** as MainTop does (on by default).

From the command line:

```bash
lp -d XP600 -o Resolution=1080dpi design.pdf
```

The printer can only be used by one program at a time. If MainTop, the
Print Manager or the calibration tool has it open, the job waits and CUPS
tries again later. If a job stops halfway, switch the printer off and on.

## Removing

```bash
sudo cups/install.sh --uninstall
```

This removes the queue, the filter, the backend, the MIME type and
`/usr/local/lib/maintop-linux`, and keeps the colour tables in
`/etc/maintop-linux`.
