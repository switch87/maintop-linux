# Native RIP, part 3: a CUPS print queue

Status: design approved 2026-12-07 (as part of the overview of parts 2 to 5).

## Goal

The printer appears in the print dialog of Inkscape, VectorCraft and any
other program as "XP600 eco-solvent (maintop-linux)", and prints without
MainTop or Wine.

## Design

CUPS hands the job to a filter as PDF; the filter's output goes to a
backend, which talks to the printer. Filter and backend run at the same
time, so the job streams from the program to the printer.

- **Print stream** (`xhg/jobfile.py`): `write_stream(job, f)` writes a job
  as `XHGSTRM1`, a JSON header (setup, prepare, start, end, source), then
  each pass as u32 command length, u32 data length, command, data, and an
  end marker (u32 0xFFFFFFFF, u32 0). Several jobs (pages) may follow each
  other. `read_stream(f)` yields jobs whose passes are read as they arrive.
- **Filter `xhgrip`** (`xhg/cupsfilter.py`): the usual CUPS filter
  arguments (job, user, title, copies, options, file). It reads the PDF
  (from the file, or stdin saved to a temporary file), takes the defaults
  from the queue's PPD (`PPD` environment variable) and the job's options,
  and rasterises each page at its own size with the colour table from
  `/etc/maintop-linux/colour/<dpi>.npz` (`StreamRaster` and
  `convert.stream`). Empty pages are skipped. Messages go to stderr as
  `INFO:` and `ERROR:` lines.
- **Backend `xhg`** (`xhg/cupsbackend.py`): without arguments it reports
  `direct xhg://XP600 ...` when the printer is connected. With a job it
  opens the printer, reads the stream and sends each job with `Sender`.
  If another program (MainTop, the calibration tool) holds the printer it
  exits with 6 (retry later); on an error with 1 and the advice to switch
  the printer off and on. It is installed with mode 0700 so CUPS runs it as
  root, like its own USB backend: the printer is only open to the group
  `usb`.
- **PPD** (`cups/xp600-maintop-linux.ppd`): page sizes A4 to A0, rolls of
  1600 and 1800 mm × 1 m, and custom sizes up to 1800 mm wide; resolution
  720 or 1080 dpi (default 1080); `XHGDeepBlack` (off) and `XHGRichBlack`
  (on). Checked with `cupstestppd`.
- **`cups/install.sh`** (as root): copies `native/xhg` to
  `/usr/local/lib/maintop-linux`, the filter and backend to CUPS's
  `serverbin`, the colour tables of the user who runs sudo to
  `/etc/maintop-linux/colour/`, and creates the queue `XP600` with
  `lpadmin`. `--uninstall` removes the queue and the files and keeps the
  colour tables.
- `bluenoise.matrix()` still works when its cache folder cannot be written
  (the filter runs as `lp`).

## Testing

- The stream format round-trips several jobs; passes come out one by one.
- The filter turns a PDF (made in the test) into a stream with the chosen
  resolution, honours the PPD default, skips empty pages, and stops with an
  `ERROR:` line when the colour table is missing.
- The backend reports the device only when it is there, sends a stream to
  a fake board, and returns 6 when the printer is busy.
- After installing: `lpstat -v` shows the queue; `lp` of a small PDF on
  paper, after approval.
