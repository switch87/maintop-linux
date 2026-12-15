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
size up to 1800 mm wide); the picture is printed from the top left corner
(see [Where the page lands on the media](#where-the-page-lands-on-the-media)),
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
tries again later. If a job stops halfway, switch the printer off and on
(see [Troubleshooting](troubleshooting.md#the-print-stops-with-a-usb-error-error-008-printing-from-a-program)).

The printer starts after about half a minute: the first 24 passes are made
before anything is sent, and the rest is made ahead while it prints, so a
busy computer does not keep the printer waiting.

## Where the page lands on the media

The page is printed at its own size: a ruler of 100 × 50 mm printed at
360 × 1080 dpi measured 100 × 50 mm (2026-12-07). Its top left corner is the
printer's origin, and that is not the edge of the paper:

- **Along the paper**, the top of the page is the paper that lies under the
  back end of the print head when the job starts. On our printer that is
  about 30 mm behind the line on the bed used to line up the edge of the
  paper: with the paper's edge on that line, the page starts about 30 mm
  below the edge (measured 2026-12-07).
- **Across the paper**, the left edge of the page is a fixed position of the
  carriage (the board's PRT ORIGIN), wherever the paper lies. On our
  printer that is about 68 mm from the outer edge of the paper path, and
  about 95 mm from the side of the bed where the line below starts
  (measured 2026-12-07). The origin on the printer's panel does not move it.
  The origin test in `xhgcal` (Print setup tab) prints an L whose corner is
  the page origin, so you can see where prints land.

To see both on your own printer, print a line of 100 × 0.5 mm from the
origin without paper; the ink lands on the bed, so wipe it off afterwards
with cleaning fluid:

```bash
native/xhgprint go native/pages/origin-line.svg --intensity 4 --no-rich-black
```

Because nothing moves under the head, the ten passes of the line land next
to each other over about 2 cm instead of on top of each other. The left
end of the streaks is the left edge of the page; the streak furthest back
is the top of the page (the head prints the top lines of a page with its
back nozzles first).

## Removing

```bash
sudo cups/install.sh --uninstall
```

This removes the queue, the filter, the backend, the MIME type and
`/usr/local/lib/maintop-linux`, and keeps the colour tables in
`/etc/maintop-linux`.
