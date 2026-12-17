# Ink settings and media: design

Date: 2026-12-17. Status: built; the numbers for each material still have to come from
printed ink tests.

## Why

On paper, black and dark red got too much ink, also at Intensity 4. The colour tables show
why (drops a pixel at 360 x 1080 dpi, from `ink.per_pixel`):

| Colour | Int. 1 | Int. 2 | Int. 3 | Int. 4 | Int. 5 |
|---|---|---|---|---|---|
| black (0, 0, 0) | 8.4 | 11.6 | 9.8 | 9.0 | 8.7 |
| red (255, 0, 0) | 5.4 | 4.0 | 3.4 | 3.0 | 2.7 |
| dark red (85, 5, 5) | 8.6 | 6.4 | 5.1 | 4.4 | 4.1 |

Under full black MainTop raises C, M and Y to at least value 2, whatever the Intensity. So
Intensity lowers red but hardly lowers black.

## The settings

All are applied to the shares of the colour table, before the dots are placed
(`native/xhg/ink.py`). At their defaults the data for the printer is byte for byte what it
was without them.

| Setting | Values | Does |
|---|---|---|
| `black` | 0 .. 1 | C, M and Y under full black; 0 leaves black ink only |
| `k`, `c`, `m`, `y` | 0 .. 1 | the flow of one ink, in every colour |
| `limit` | 0 (off) .. 12 | the most drops a pixel; only colours above it change |

- Red is not an ink but M + Y. Less `m` makes red more orange, less `y` makes it pinker,
  and both change every other colour too. `limit` lowers C, M and Y together, so the hue
  stays; black ink goes down last. It is the setting for "red gets too much".
- `black` works where the table asks K value 3: pure black, and part of the pixels just
  above it. Widening it to K value 2 would also catch almost black, but (40, 0, 0) has K 2
  on two thirds of its pixels and would turn from dark red into black. `limit` and deep black
  cover almost black.
- Drops come off the pixels with the most ink first (value 3, then 2, then 1), so the ink
  stays spread.
- The rich black is now part of the raster when a setting is used
  (`Raster.rich_black_done`), because the converter could only add all of it or none.

## Media

A medium is a name with an Intensity, the settings above and deep black
(`native/xhg/media.py`). `Standard` is fixed: as MainTop at Intensity 2. The others are in
one JSON file: `/etc/maintop-linux/media/media.json` once the CUPS queue is installed (the filter
runs as another user, the file belongs to the user who installed), before that
`~/.local/share/maintop-linux/media.json`. Saving writes a new file and puts it in the place
of the old one, so a full disk or a crash cannot leave half a file; that is why the folder
in `/etc` belongs to the user too.

- The filter reads the file for every job, so a changed value works at once, without a
  password.
- The print dialog takes the list of names from the queue's PPD. A new, renamed or deleted
  medium therefore changes the queue; `xhgcal` does that through `pkexec lpadmin`
  (`native/xhg/cupsqueue.py`), and keeps the queue's own defaults. After a cancelled
  password, *Update print dialog* tries again.
- Every setting is also in the print dialog, as "As the medium says" or a value for this job.
- A medium that is not in the file stops the job with a message; printing with other ink
  than asked would waste the material.

## Finding the numbers

The ink test (`native/xhg/inktest.py`) is a sheet of 185 x 226 mm with a row for each
setting and the number to fill in under each patch, and a last row with the settings of the
medium together, because the settings add up. Print it on the material at the Intensity you
want, choose `black` first, then `limit`, type the numbers on the Media tab of `xhgcal` and
print it again to check the last row.

Every patch has text of 3 and 2 points in it (white) and under it (in its ink), and the bottom
has black text on white and white text on black from 1.5 to 8 points, because small text
shows too much ink first: letters run together and white letters fill in. The text is drawn
with soft edges, as pdftoppm draws a PDF, so it prints as the text of a real design would;
only the rows of `black` and `k` have hard edges, because soft edges are greys, which those
settings leave alone.

Print Test Page in the printer settings (KDE, CUPS's web page) also prints the ink test:
CUPS sends its test page as a banner (`#PDF-BANNER` with the template `default-testpage.pdf`,
or `#CUPS-BANNER` with the header "Printer Test Page"), the PPD gives that type to `xhgrip`
itself, and `xhgrip` makes the ink test with the medium and resolution of the job, the
queue's defaults. cups-filters turns a banner into a PDF at cost 0 (`universal`), so the PDF
filter of the PPD costs 10: then the banner's own way (cost 0) is the cheapest. Other banner
pages (job sheets) print nothing.
