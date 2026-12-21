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
poppler, librsvg, numpy and Pillow (10.1 or newer for the ink test), and
PySide6 for `xhgcal`.

```bash
sudo cups/install.sh
```

This copies the RIP to `/usr/local/lib/maintop-linux`, the filter and the
backend into CUPS, your colour tables to `/etc/maintop-linux/colour/`, adds
the MIME type `application/vnd.xhg-stream`, takes over your
[media](#media) (`/etc/maintop-linux/media/media.json`), restarts CUPS and
creates the queue **XP600** (device `xhg://XP600`) with your media in its
list. Run it again after every update of this repository, but not during a
print, because it restarts CUPS. Your media and the queue's defaults stay. CUPS warns that printer drivers are
deprecated; they still work in CUPS 2.4.

## Printing

Choose **XP600 eco-solvent (maintop-linux)** in the print dialog. Set the
paper size to your design (A4 to A0, rolls of 1600 or 1800 mm, or a custom
size up to 1800 mm wide); the picture is printed from the top left corner
(see [Where the page lands on the media](#where-the-page-lands-on-the-media)),
and white space at the top is fed through without printing. Options:

- **Resolution:** 360 × 720, 360 × 1080 (default) or 360 × 1440 dpi. For `lp -o`:
  `Resolution=720dpi`, `1080dpi` or `1440dpi` (also written `360x720dpi`,
  `360x1080dpi`, `360x1440dpi`). 360 × 1440 is the sharpest down the paper and
  takes about 1.4 times as long as 1080; it also puts a third more ink on an
  area than 1080 (twice as much as 720), so it usually needs a lighter
  Intensity or a lower limit in the medium.
  Any other value prints at the queue's default resolution, with a warning
  in the job's log.
- **Medium:** the material you print on, with its own ink settings (see
  [Media](#media)). **Standard** prints as MainTop does at Intensity 2.
- **Print Test Page** in the printer settings prints the
  [ink test](#the-ink-test-from-the-printer-settings) for the default
  medium.
- **Ink amount**, **Colour under pure black**, **Black / Cyan / Magenta /
  Yellow ink**, **Most ink in one place** and **Deep black** say *As the
  medium says*. Change one to override the medium for this job only (see
  [What each setting does](#what-each-setting-does)).
- **Marks around the page:** registration marks for a cutting plotter, or
  crop marks to trim by hand. See
  [Marks for a cutting plotter](#marks-for-a-cutting-plotter).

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

## Media

Paper, vinyl and cloth do not take the same amount of ink. A **medium** is a
set of ink settings with a name, such as *Paper* or *Vinyl*, so you only have
to pick the name when you print. **Standard** is always there and prints as
MainTop does at Intensity 2; you cannot change it. A medium only changes the
ink: not the paper feed, and not the board's PRINT MEDIA and COEFFICIENT
values that the Paper tab of `xhgcal` shows. You make and change your own
media on the **Media** tab of
[`xhgcal`](../native/README.md#calibration-tool-xhgcal):

![The Media tab of xhgcal](images/xhgcal-media.png)

On the right, *Drops a pixel* shows how much ink some colours get with the
settings on the left. Where that is different from what MainTop gives at the
same Intensity, MainTop's number follows in brackets. The tab opens on
*Standard*, whose settings are grey because it cannot be changed.

### Finding the settings with the ink test

1. Choose **New...** and give the medium a name. It starts with the settings
   you see at that moment. Set the **Ink amount (Intensity)**: 2 as MainTop,
   4 or 5 for paper that cannot take much ink. Press **Save**.
   Each Intensity needs its own colour table, made once from MainTop (see
   [Colour table and RIP](../native/README.md#colour-table-and-rip));
   without one, *Drops a pixel* says so and the ink test does not print.
   After making one, run `sudo cups/install.sh` again so that CUPS has it
   too.
2. Put the material in the printer and choose **Print ink test...**. It asks
   first, then prints a sheet of about 19 × 23 cm at that Intensity and
   360 × 1080 dpi:

   ![The ink test (colours as simulated on screen)](images/ink-test.png)

   Each row changes one setting in steps, with the number to fill in under
   each patch. The other settings are as MainTop has them at that Intensity,
   except that the black ink row has no colour under it. The last row has
   black, greys and colours with all settings of the medium together. (The
   picture is simulated: on the printer the colours depend on the ink and
   the material.)

   Every patch has very small text in it, white where the ink must stay
   out, and under it in the patch's own ink, of 3 and 2 points. The bottom
   of the sheet has black text on white and white text on black, from 1.5
   to 8 points, with all settings of the medium. In the rows *Colour under
   pure black* and *Black ink (K)* the small text has hard edges, so it
   shows what that setting does; elsewhere it has the soft edges of a real
   design:

   ![The small text of the ink test, enlarged (simulated)](images/ink-test-small-text.png)
3. Let it dry and look for the patches that are dark enough, but without ink
   that bleeds, shines or makes the material wavy, and where the small text
   stays sharp: letters that run together, or white letters that fill in,
   mean too much ink. Use a magnifying glass for 2 points. What you fill in adds up,
   so do not fill in every row: first *Colour under pure black*, then
   *Most drops a pixel* (the lower number of its two rows). Change one ink
   only if a colour is still wrong.
4. Fill in the numbers, press **Save** and print the test again to check the
   last row and the small text at the bottom: they print with all settings
   of the medium together, and with the soft edges of a real design, which
   only *Most drops a pixel* lowers.

The numbers may have a point or a comma (0.5 or 0,5).

The ink test and *Drops a pixel* are for 360 × 1080 dpi. At 360 × 720 dpi a
pixel is 1.5 times as high but gets the same drops, so the same settings put
about a third less ink on the same area, as in MainTop. To test a medium at
720 dpi:

```bash
native/xhgprint inktest --medium Thick-paper --dpi 720
```

### The ink test from the printer settings

This needs the filter and queue of this version: after updating this
repository, run `sudo cups/install.sh` again (not during a print).
The test page of this printer is the ink test. *Print Test Page* in the
printer settings of your desktop (in KDE: System Settings, Printers, the
printer) or on CUPS's own web page (<http://localhost:631/printers/XP600>,
*Maintenance*) prints the ink test with the printer's default medium and
resolution. Choose the default medium first, as
administrator: in KDE with *Configure…*, *Media Settings*, **Medium**; on
CUPS's web page with *Administration*, *Set Default Options*. A medium
chosen in a program's print dialog or with `lpoptions` does not count. This prints what is saved: a
medium you changed in `xhgcal` but did not save yet prints with its old
settings, and a new medium must be in the print dialog
(**Update print dialog**). It does not ask first, so have the material in
the printer.

### What each setting does

| On the Media tab | In the print dialog | Option for `lp -o` and key in the file | Values | What it does |
|---|---|---|---|---|
| Ink amount (Intensity) | Ink amount (MainTop Intensity) | `XHGIntensity`, `intensity` | 1 (most ink) to 5 (least) | Picks MainTop's colour table for that Intensity; needs that table. |
| Colour under pure black | Colour under pure black | `XHGBlack`, `black` | 0 to 1 | The C, M and Y that MainTop puts under pure black. 0 leaves black ink only. |
| Black, Cyan, Magenta, Yellow ink | Black, Cyan, Magenta, Yellow ink | `XHGFlowK` `XHGFlowC` `XHGFlowM` `XHGFlowY`, `k` `c` `m` `y` | 0 to 1 | All of that ink (1) or less, in every colour. |
| Most drops a pixel | Most ink in one place | `XHGLimit`, `limit` | 0 (no limit) to 12 | Colours that get more drops a pixel are lowered to it; C, M and Y go down together, black ink last. |
| Deep black | Deep black | `XHGDeepBlack`, `deep_black` | On or Off (`True` or `False` with `lp -o`, `true` or `false` in the file) | Full black ink for colours whose R, G and B are all at most 64 (for textile; more ink). |

One drop is one dot of one ink. A pixel of the raster is 1/360 inch wide and
1/1080 inch high (1/720 at 360 × 720 dpi). It gets up to 2 drops of black or yellow and up to 4 of cyan or magenta, so at
most 12.

In the print dialog every setting says **As the medium says**. Change one
there to override the medium for one job only.

### When a colour gets too much ink

- **Black:** lower *Colour under pure black*. MainTop puts C, M and Y under
  pure black at every Intensity, so black gets about 9 drops a pixel where
  red gets 3 (at Intensity 4). This works on pure black, and only partly on colours very close to it.
  Almost black, as in photos, and the black of a CMYK PDF, which arrives as
  dark grey, are colours to the printer: use *Most drops a pixel* for those,
  or *Deep black*, which turns them into full black first.
- **Red and other mixed colours:** lower *Most drops a pixel*. Red is
  magenta and yellow ink together. The limit lowers them together, so the
  colour stays red, and it leaves light colours alone. Less magenta or
  yellow ink also works, but changes the hue, and every other colour with
  that ink.
- **Small white text on black:** the edges of letters are soft, so they are
  dark grey, not pure black. *Colour under pure black* does not lower them,
  and on black with less colour under it they can get more ink than the
  black around them, so the letters fill in. *Most drops a pixel* lowers
  them too.
- **Everything:** a higher Intensity (4 or 5) gives every colour less ink,
  black too, but pure black still gets about 9 drops a pixel at 4 (12 at 2),
  three times as much as red. (At Intensity 1, MainTop gives pure black less
  than at 2.)

Starting points to try with the ink test (not yet checked on paper):

| Material | Intensity | Colour under pure black | Most drops a pixel |
|---|---|---|---|
| Paper | 4 | 0.25 | 3 |
| Thick paper | 3 | 0.3 | 4 |
| Brown paper | 4 | 0.25 | 4 |
| Vinyl | 2 | 0.4 | 6 |
| Cloth (wool) | 2 | 1, with deep black | no limit |

### Printing with a medium

In the print dialog, choose the medium under **Medium**. From the command
line, give the word that `lpoptions -p XP600 -l` shows after `XHGMedium`: the
name without accents, with a dash for each space or other sign, and at most
40 characters (*Crème paper* becomes `Creme-paper`). Upper or lower case does
not matter. *Thick-paper* here is a medium you made yourself:

```bash
lp -d XP600 -o XHGMedium=Thick-paper design.pdf
```

```bash
lp -d XP600 -o XHGMedium=Thick-paper -o XHGBlack=0.5 design.pdf
```

`native/xhgprint go` and `rip` take `--medium` too (see
[native/README.md](../native/README.md#colour-table-and-rip)). A job with a
medium that does not exist does not print: CUPS shows why (see
[Troubleshooting](troubleshooting.md#printing-from-a-program-the-ink-or-the-medium-is-wrong)).

### The media file

The media are in one file, as a list with the settings that differ from
Standard:

```json
[
  {"name": "Thick paper", "intensity": 3, "black": 0.3, "limit": 4},
  {"name": "Wool", "deep_black": true}
]
```

It is `/etc/maintop-linux/media/media.json` once the queue is installed (the
folder belongs to the user who installed it, so `xhgcal` saves without a
password), and `~/.local/share/maintop-linux/media.json` before that;
`cups/install.sh` takes that one over the first time. `native/xhgprint media`
lists the media and where the file is. A name has at most 60 characters and needs a letter
from A to Z (with or without an accent) or a digit. It cannot be *Custom* or
*Standard*, and two names cannot differ only in upper or lower case, accents
or signs, or only after their first 40 characters.

A changed value works from the next job. The print dialog takes the list of
names from the print queue, so a new, renamed or deleted medium changes the
queue: `xhgcal` does that when you choose **New...** or **Delete...**, and
asks for the administrator's password. If you cancelled that, or edited the
file by hand, press **Update print dialog**; it only asks for the password
when the names in the queue are different. A program that was open already
may only show the new names after you start it again.

## Marks for a cutting plotter

**Marks around the page** puts black marks in a white border around the
design, so a cutting plotter with an optical sensor or camera can find the
print and cut its contour (print and cut). The page grows by that border on
every side; the design keeps its own size.

| Choice | Marks | Standard size | For |
|---|---|---|---|
| Cutter - 4 corner marks | an L at each corner, 0.5 mm lines | 10 mm arms | Graphtec (ARMS), Mimaki and most cutters with a sensor or camera |
| Cutter - Silhouette | a 5 mm square top left, an L top right and bottom left | 20 mm arms | Silhouette (Type 1) |
| Cutter - Summa OPOS | filled squares at the corners, and along both long sides at most 350 mm apart | 3 mm squares | Summa |
| Crop marks | thin lines on the extensions of the edges | 5 mm lines | trimming by hand |

**Mark size** changes the arms, squares or lines (*Standard* uses the size
above), and **Marks distance to the design** the white space between the
design and the marks (5 mm unless you choose another).

The cutting software must expect the same marks. These are not copied from a
vendor's template, so set them alike in the cutter's software: the kind of
mark, its size and line width, and the distance to the design. The job's log
(`lpstat -l`, or the CUPS web page of the job) says it in one line, for
example for an A4 design:

```
corner marks with 10 mm arms, 0.5 mm thick, 5 mm from the design; marks 220.0 x 307.0 mm apart (outer corners); the design starts 15.0 mm from the left and the top of the page
```

Make the cut contour in the cutting software from the same design file, with
the same size. Alternatively, let the cutting software export the design
with its own marks as a PDF and print that with **No marks**; then nothing
has to be matched by hand.

From the command line:

```bash
lp -d XP600 -o XHGMarks=Corners -o XHGMarkSize=10 -o XHGMarkGap=5 sticker.pdf
```

`xhgprint rip` and `go` take `--marks Corners|Silhouette|Summa|Crop`,
`--mark-size MM` and `--mark-gap MM`.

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
`/usr/local/lib/maintop-linux`, and keeps the colour tables and the media
in `/etc/maintop-linux`.
