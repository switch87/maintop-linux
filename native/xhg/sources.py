# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Gert Pellin
"""Pictures to print, as RGB bands at xdpi x ydpi dpi (360 across unless given): PDF and
SVG (vectors and text stay sharp) and raster images.

A source has width and height in pixels and strip(y0, lines), which returns that band
as a (lines, width, 3) uint8 array; close() removes temporary files.
"""
import os
import re
import shutil
import subprocess
import tempfile

import numpy as np


class SourceError(Exception):
    pass


def _need(tool):
    if shutil.which(tool) is None:
        raise SourceError(f"{tool} is needed for this file but is not installed")


class ArraySource:
    """An RGB array that is already at the printer's resolution."""

    def __init__(self, rgb):
        self.rgb = rgb
        self.height, self.width = rgb.shape[:2]

    def strip(self, y0, lines):
        return self.rgb[y0:y0 + lines]

    def close(self):
        pass


def image_source(path, ydpi, width_mm=None, xdpi=360):
    """A raster image, on white, resized to width_mm (or its own size) at xdpi x ydpi dpi."""
    from PIL import Image
    with Image.open(path) as im:
        im.load()
        if width_mm is None:
            dpi = im.info.get("dpi")
            if not dpi or not dpi[0]:
                raise SourceError(f"{path} does not say its resolution: give --width")
            width_mm = im.width / float(dpi[0]) * 25.4
        if im.mode in ("RGBA", "LA", "PA", "P") or "transparency" in im.info:
            im = im.convert("RGBA")
            white = Image.new("RGBA", im.size, (255, 255, 255, 255))
            im = Image.alpha_composite(white, im)
        im = im.convert("RGB")
        width = round(width_mm / 25.4 * xdpi)
        lines = round(width_mm / 25.4 * ydpi * im.height / im.width)
        return ArraySource(np.asarray(im.resize((width, lines), Image.LANCZOS)))


def pdf_page_size(path, page=1):
    """(width, height) of a PDF page in mm, as it is shown (rotation applied)."""
    _need("pdfinfo")
    out = subprocess.run(["pdfinfo", "-f", str(page), "-l", str(page), str(path)],
                         capture_output=True, text=True)
    size = re.search(rf"Page\s+{page} size:\s+([\d.]+) x ([\d.]+) pts", out.stdout)
    if out.returncode or not size:
        raise SourceError(f"cannot read page {page} of {path}: {out.stderr.strip() or 'no such page'}")
    w, h = float(size.group(1)) * 25.4 / 72, float(size.group(2)) * 25.4 / 72
    rot = re.search(rf"Page\s+{page} rot:\s+(\d+)", out.stdout)
    return (h, w) if rot and int(rot.group(1)) % 180 else (w, h)


def _read_ppm(data, width, lines):
    """A binary PPM (P6) as (lines, width, 3), cut or padded with white to that size."""
    fields, pos = [], 0
    while len(fields) < 4 and pos < len(data):
        while pos < len(data) and data[pos:pos + 1].isspace():
            pos += 1
        end = pos
        while end < len(data) and not data[end:end + 1].isspace():
            end += 1
        fields.append(data[pos:end])
        pos = end
    pos += 1                                   # one whitespace byte after the maximum value
    if len(fields) < 4 or fields[0] != b"P6":
        raise SourceError("pdftoppm did not return a picture")
    w, h = int(fields[1]), int(fields[2])
    if len(data) < pos + w * h * 3:
        raise SourceError("pdftoppm returned a short picture")
    rgb = np.frombuffer(data, np.uint8, w * h * 3, pos).reshape(h, w, 3)
    out = np.full((lines, width, 3), 255, np.uint8)
    out[:min(h, lines), :min(w, width)] = rgb[:lines, :width]
    return out


class PdfSource:
    """One page of a PDF, rendered band by band by pdftoppm."""

    def __init__(self, path, ydpi, width_mm=None, page=1, tmpdir=None, xdpi=360):
        _need("pdftoppm")
        self.path, self.page, self._tmp = str(path), page, tmpdir
        w_mm, h_mm = pdf_page_size(path, page)
        scale = 1.0 if width_mm is None else width_mm / w_mm
        self.rx, self.ry = xdpi * scale, ydpi * scale
        self.width = round(w_mm * scale / 25.4 * xdpi)
        self.height = round(h_mm * scale / 25.4 * ydpi)

    def strip(self, y0, lines):
        lines = min(lines, self.height - y0)
        out = subprocess.run(["pdftoppm", "-f", str(self.page), "-l", str(self.page),
                              "-rx", f"{self.rx:.6f}", "-ry", f"{self.ry:.6f}", "-x", "0",
                              "-y", str(y0), "-W", str(self.width), "-H", str(lines), self.path],
                             capture_output=True)
        if out.returncode:
            raise SourceError(f"pdftoppm failed on {self.path}: "
                              f"{out.stderr.decode(errors='replace').strip()}")
        return _read_ppm(out.stdout, self.width, lines)

    def close(self):
        if self._tmp is not None:
            self._tmp.cleanup()
            self._tmp = None


def svg_source(path, ydpi, width_mm=None, xdpi=360):
    """An SVG, turned into a PDF by rsvg-convert (vectors stay vectors) and read as PDF."""
    _need("rsvg-convert")
    tmp = tempfile.TemporaryDirectory(prefix="xhg-")
    pdf = os.path.join(tmp.name, "page.pdf")
    out = subprocess.run(["rsvg-convert", "-f", "pdf", "-o", pdf, str(path)],
                         capture_output=True, text=True)
    if out.returncode:
        tmp.cleanup()
        raise SourceError(f"cannot read {path}: {out.stderr.strip()}")
    return PdfSource(pdf, ydpi, width_mm, 1, tmpdir=tmp, xdpi=xdpi)


def open_source(path, ydpi, width_mm=None, page=1, xdpi=360):
    suffix = os.path.splitext(str(path))[1].lower()
    if suffix == ".pdf":
        return PdfSource(path, ydpi, width_mm, page, xdpi=xdpi)
    if suffix in (".svg", ".svgz"):
        return svg_source(path, ydpi, width_mm, xdpi)
    return image_source(path, ydpi, width_mm, xdpi)
