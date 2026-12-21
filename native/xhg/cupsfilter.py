# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Gert Pellin
"""CUPS filter xhgrip: PDF -> print stream for the XP600 (see jobfile.write_stream).

Arguments as for every CUPS filter: job user title copies options [file]. The input is
the PDF that CUPS prepared (application/vnd.cups-pdf: page size, page ranges and copies
already applied, so copies is not used here). Each page is rasterised at its own size
with the colour table in /etc/maintop-linux/colour and written as one job, pass by
pass, so the backend can print while the next passes are made. Options (from the job,
or the queue's PPD): Resolution, a choice of RESOLUTIONS (an unknown one prints at the
queue's default, with a warning), and XHGMedium, a medium of media.json.
One setting of the medium can be changed for the job: XHGIntensity (MainTop's Intensity: 1
most ink .. 5 least ink), XHGBlack, XHGFlowK, XHGFlowC, XHGFlowM, XHGFlowY (0 .. 1),
XHGLimit (drops a pixel, 0 = none) and XHGDeepBlack; "Medium" leaves it as it is.
XHGRichBlack=False leaves out the C, M and Y that MainTop adds under full black.
XHGMarks puts marks around each page (marks.STYLES: registration marks for a cutting plotter,
or crop marks), XHGMarkSize and XHGMarkGap their size and distance in mm ("Standard": the
style's own); the page grows by the border they need.

The test page (Print Test Page in the printer settings) comes as a CUPS banner, which the
queue gives to this filter as it is: it prints the ink test (inktest.py) with the medium and
resolution of the job, which are the queue's defaults. Other banner pages are not printed.
"""
import itertools
import os
import re
import shutil
import subprocess
import tempfile

TABLES = "/etc/maintop-linux/colour"
SETTINGS = {"XHGIntensity": "intensity", "XHGBlack": "black", "XHGFlowK": "k", "XHGFlowC": "c",
            "XHGFlowM": "m", "XHGFlowY": "y", "XHGLimit": "limit", "XHGDeepBlack": "deep_black"}
DEFAULTS = {"Resolution": "1080dpi", "XHGMedium": "Standard", "XHGRichBlack": "True",
            "XHGMarks": "None", "XHGMarkSize": "Standard", "XHGMarkGap": "Standard",
            **{option: "Medium" for option in SETTINGS}}
BANNERS = (b"#PDF-BANNER", b"#CUPS-BANNER")
# The Resolution choices of the PPD, as (xdpi, ydpi). Keep the names: CUPS keeps a queue's
# default only while the PPD has its choice (see cupsqueue.ppd).
RESOLUTIONS = {"720dpi": (360, 720), "1080dpi": (360, 1080), "1440dpi": (360, 1440)}


def test_page(banner):
    """Whether a CUPS banner is the test page: the template of cups-filters, or CUPS's header."""
    template = re.search(rb"^Template\s+(\S+)", banner, re.M)
    if template:
        return template.group(1).startswith(b"default-testpage")
    return re.search(rb"^Header\s.*test page", banner, re.M | re.I) is not None


def print_test_page(banner, table, xdpi, ydpi, medium, stdout, stderr):
    """The ink test for the test page; nothing for other banner pages."""
    from . import inktest
    from .convert import stream
    from .jobfile import write_stream
    if not test_page(banner):
        stderr.write("INFO: banner pages are not printed, only the test page (as the ink test)\n")
        return 0
    title = f"{medium.name}, Intensity {medium.intensity:g}, {xdpi} x {ydpi} dpi"
    stderr.write(f"INFO: test page: the ink test, {title}\n")
    stderr.flush()
    write_stream(stream(inktest.make(table, ydpi, title, medium, xdpi=xdpi), source=f"ink test: {title}"),
                 stdout)
    return 0


def ppd_defaults(path):
    out = {}
    try:
        with open(path, encoding="latin-1") as f:
            for line in f:
                m = re.match(r"\*Default(\w+):\s*(\S+)", line)
                if m:
                    out[m.group(1)] = m.group(2)
    except OSError:
        pass
    return out


def job_options(text, ppd=None):
    """The options of a job as a dict; "words" has the loose words, such as fit-to-page."""
    out, words = dict(DEFAULTS), set()
    if ppd:
        out.update({k: v for k, v in ppd_defaults(ppd).items() if k in DEFAULTS})
    for word in text.split():
        if "=" in word:
            key, value = word.split("=", 1)
            out[key] = value
        elif word.startswith("no") and word[2:] in DEFAULTS:
            out[word[2:]] = "False"
        elif word in DEFAULTS:
            out[word] = "True"
        else:
            words.add(word.lower())
    out["words"] = words
    return out


def resolution(value):
    """(xdpi, ydpi) of a Resolution: a choice of the PPD, or written as 360x720dpi; None if unknown."""
    written = {f"{x}x{y}dpi": (x, y) for x, y in RESOLUTIONS.values()}
    return {**written, **RESOLUTIONS}.get(value.lower())


def job_resolution(opts, ppd, stderr):
    """(xdpi, ydpi) of the job. An unknown Resolution prints, with a warning, at the queue's
    default (1080dpi when the queue has none that is known), never at a guess from its name."""
    if resolution(opts["Resolution"]):
        return resolution(opts["Resolution"])
    default = ppd_defaults(ppd).get("Resolution", "") if ppd else ""
    default = default if resolution(default) else DEFAULTS["Resolution"]
    xdpi, ydpi = resolution(default)
    stderr.write(f"WARNING: unknown Resolution {opts['Resolution']}; printing at the default, "
                 f"{default} ({xdpi} x {ydpi} dpi)\n")
    return xdpi, ydpi


def _true(value):
    return value.lower() in ("true", "on", "yes", "1")


def job_medium(opts, known):
    """The medium of the job, with the settings that the job changes."""
    from . import media
    changes = {}
    for option, setting in SETTINGS.items():
        value = opts[option]
        if value.lower() == "medium":
            continue
        try:
            changes[setting] = _true(value) if setting == "deep_black" else float(value)
        except ValueError:
            raise media.MediaError(f"{option} must be a number, not {value}") from None
    # CUPS does not quote: XHGMedium="Dik papier" arrives as XHGMedium=Dik with a loose word
    # papier, not always next to it. Take the longest name of which all words are there.
    name = opts["XHGMedium"]
    whole = [m.name for m in known if m.name.lower().split()[0] == name.lower()
             and set(m.name.lower().split()[1:]) <= opts["words"]]
    return media.change(media.find(max(whole, key=len, default=name), known), **changes)


def job_marks(opts):
    """(style, size_mm, gap_mm) of the job's marks; None for the style's own size or gap."""
    from . import marks
    values = []
    for option in ("XHGMarkSize", "XHGMarkGap"):
        value = opts[option]
        if value.lower() == "standard":
            values.append(None)
            continue
        try:
            values.append(float(value))
        except ValueError:
            raise marks.MarkError(f"{option} must be a number, not {value}") from None
    marks.check(opts["XHGMarks"], *values)
    return (opts["XHGMarks"], *values)


def pdf_pages(path):
    out = subprocess.run(["pdfinfo", str(path)], capture_output=True, text=True)
    m = re.search(r"^Pages:\s+(\d+)", out.stdout, re.M)
    return int(m.group(1)) if m else 0


def main(argv, stdin, stdout, stderr, tables=TABLES, environ=os.environ):
    from . import chart, marks, media, rip, sources
    from .convert import ConvertError, stream
    from .jobfile import write_stream
    if len(argv) not in (6, 7):
        stderr.write("Usage: xhgrip job user title copies options [file]\n")
        return 1
    opts = job_options(argv[5], environ.get("PPD"))
    xdpi, ydpi = job_resolution(opts, environ.get("PPD"), stderr)
    rich = _true(opts["XHGRichBlack"])
    try:
        medium = job_medium(opts, media.load(media.path(environ)))
        style, size, gap = job_marks(opts)
    except (media.MediaError, marks.MarkError) as e:
        stderr.write(f"ERROR: {e}\n")
        return 1
    deep, intensity = rip.DEEP_BLACK if medium.deep_black else None, medium.intensity
    path = (chart.find_table(tables, ydpi, intensity, xdpi)
            or os.path.join(tables, chart.table_name(ydpi, intensity, xdpi)))
    if not os.path.exists(path):
        stderr.write(f"ERROR: no colour table for {xdpi} x {ydpi} dpi at Intensity {intensity:g} "
                     f"at {path}; install it with cups/install.sh\n")
        return 1
    stderr.write(f"INFO: {medium.name}: {medium}\n")
    table, _ = chart.load_table(path)
    with tempfile.TemporaryDirectory(prefix="xhgrip-") as tmp:
        pdf = argv[6] if len(argv) == 7 else os.path.join(tmp, "job.pdf")
        if len(argv) == 6:
            with open(pdf, "wb") as f:
                shutil.copyfileobj(stdin, f)
        with open(pdf, "rb") as f:
            head = f.read(65536)
        if head.startswith(BANNERS):
            return print_test_page(head, table, xdpi, ydpi, medium, stdout, stderr)
        pages = pdf_pages(pdf)
        if not pages:
            stderr.write("ERROR: the job is not a readable PDF\n")
            return 1
        for page in range(1, pages + 1):
            stderr.write(f"INFO: rasterising page {page} of {pages}\n")
            stderr.flush()
            src = sources.PdfSource(pdf, ydpi, None, page, xdpi=xdpi)
            if style != "None":
                stderr.write(f"INFO: page {page}: " + marks.describe(
                    style, src.width * 25.4 / xdpi, src.height * 25.4 / ydpi, size, gap) + "\n")
            src = marks.wrap(src, style, xdpi, ydpi, size, gap)
            raster = rip.StreamRaster(src, table, ydpi, deep_black=deep, ink=medium.ink, rich_black=rich,
                                      xdpi=xdpi)
            try:
                job = stream(raster, rich_black=rich, source=f"{argv[3]} page {page}")
                passes = iter(job.passes)
                try:
                    first = next(passes)
                except ConvertError:
                    stderr.write(f"INFO: page {page} is empty\n")
                    continue
                job.passes = itertools.chain([first], passes)
                write_stream(job, stdout)
            finally:
                raster.close()
                src.close()
    return 0
