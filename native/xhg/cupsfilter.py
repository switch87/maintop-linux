# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Gert Pellin
"""CUPS filter xhgrip: PDF -> print stream for the XP600 (see jobfile.write_stream).

Arguments as for every CUPS filter: job user title copies options [file]. The input is
the PDF that CUPS prepared (application/vnd.cups-pdf: page size, page ranges and copies
already applied, so copies is not used here). Each page is rasterised at its own size
with the colour table in /etc/maintop-linux/colour and written as one job, pass by
pass, so the backend can print while the next passes are made. Options (from the job,
or the queue's PPD): Resolution (720dpi, 1080dpi), XHGIntensity (MainTop's Intensity:
1 most ink .. 5 least ink, default 2), XHGDeepBlack, XHGRichBlack.
"""
import itertools
import os
import re
import shutil
import subprocess
import tempfile

TABLES = "/etc/maintop-linux/colour"
DEFAULTS = {"Resolution": "1080dpi", "XHGIntensity": "2", "XHGDeepBlack": "False", "XHGRichBlack": "True"}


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
    out = dict(DEFAULTS)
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
    return out


def _true(value):
    return value.lower() in ("true", "on", "yes", "1")


def pdf_pages(path):
    out = subprocess.run(["pdfinfo", str(path)], capture_output=True, text=True)
    m = re.search(r"^Pages:\s+(\d+)", out.stdout, re.M)
    return int(m.group(1)) if m else 0


def main(argv, stdin, stdout, stderr, tables=TABLES, environ=os.environ):
    from . import chart, rip, sources
    from .convert import ConvertError, stream
    from .jobfile import write_stream
    if len(argv) not in (6, 7):
        stderr.write("Usage: xhgrip job user title copies options [file]\n")
        return 1
    opts = job_options(argv[5], environ.get("PPD"))
    ydpi = 720 if opts["Resolution"].startswith("720") else 1080
    deep = 64 if _true(opts["XHGDeepBlack"]) else None
    rich = _true(opts["XHGRichBlack"])
    intensity = float(opts["XHGIntensity"])
    path = os.path.join(tables, chart.table_name(ydpi, intensity))
    if not os.path.exists(path):
        stderr.write(f"ERROR: no colour table for 360 x {ydpi} dpi at Intensity {intensity:g} "
                     f"at {path}; install it with cups/install.sh\n")
        return 1
    table, _ = chart.load_table(path)
    with tempfile.TemporaryDirectory(prefix="xhgrip-") as tmp:
        pdf = argv[6] if len(argv) == 7 else os.path.join(tmp, "job.pdf")
        if len(argv) == 6:
            with open(pdf, "wb") as f:
                shutil.copyfileobj(stdin, f)
        pages = pdf_pages(pdf)
        if not pages:
            stderr.write("ERROR: the job is not a readable PDF\n")
            return 1
        for page in range(1, pages + 1):
            stderr.write(f"INFO: rasterising page {page} of {pages}\n")
            stderr.flush()
            src = sources.PdfSource(pdf, ydpi, None, page)
            raster = rip.StreamRaster(src, table, ydpi, deep_black=deep)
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
