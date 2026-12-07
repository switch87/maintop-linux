# Native RIP: PDF and SVG, streaming, deep black — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `xhgprint rip` and `xhgprint go` take PDF, SVG and raster images; `go` rasterises, converts and prints in one stream; `--deep-black` gives dark colours full K.

**Architecture:** Sources give RGB bands at 360 × ydpi (pdftoppm crops for PDF, rsvg-convert to PDF for SVG, Pillow for images). `StreamRaster` rasterises band by band and serves `line(y)`; `convert.passes()` is a generator, `convert.stream()` returns a job with it; `stream.prefetch()` computes ahead in a thread while `Sender.run` sends.

**Tech Stack:** Python 3, numpy, Pillow, poppler (`pdfinfo`, `pdftoppm`), librsvg (`rsvg-convert`), pytest. Spec: `docs/superpowers/specs/2026-12-07-rip-input-stream-design.md`.

---

## File structure

| File | Change |
|---|---|
| `native/xhg/sources.py` (new) | ArraySource, image_source, PdfSource, svg_source, open_source |
| `native/xhg/stream.py` (new) | prefetch() |
| `native/xhg/rip.py` | raster_block(), deep black, StreamRaster; load_image() uses sources |
| `native/xhg/convert.py` | `_Lines` reads `line(y)`; passes() generator, stream(), StreamJob |
| `native/xhg/sender.py` | progress with an unknown number of passes |
| `native/xhgprint` | `rip` takes PDF/SVG/`--page`/`--deep-black`, new `go` |
| `native/tests/test_sources.py`, `test_stream.py` (new); `test_rip.py`, `test_convert.py`, `test_protocol.py` | tests |
| `native/README.md`, `README.md` | docs |

Work on branch `rip-stream`. Run `python3 -m pytest -q native/tests` after every task.

---

### Task 1: Sources

**Files:** Create `native/xhg/sources.py`, `native/tests/test_sources.py`

- [ ] **Step 1: Failing tests** — `native/tests/test_sources.py`:

```python
# SPDX-License-Identifier: LGPL-2.1-or-later
"""Tests for the sources: PDF, SVG and raster images as RGB bands at 360 x ydpi dpi."""
import os
import shutil
import subprocess
import sys

import numpy as np
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from xhg import sources                    # noqa: E402

SVG = ('<svg xmlns="http://www.w3.org/2000/svg" width="20mm" height="10mm" viewBox="0 0 20 10">'
       '<rect x="0" y="0" width="10" height="10" fill="#000"/></svg>')
tools = pytest.mark.skipif(not all(shutil.which(t) for t in ("rsvg-convert", "pdftoppm", "pdfinfo")),
                           reason="needs rsvg-convert, pdftoppm and pdfinfo")


def make_pdf(tmp_path, svg=SVG):
    (tmp_path / "a.svg").write_text(svg)
    subprocess.run(["rsvg-convert", "-f", "pdf", "-o", str(tmp_path / "a.pdf"), str(tmp_path / "a.svg")],
                   check=True)
    return tmp_path / "a.pdf"


@tools
def test_svg_at_its_own_size(tmp_path):
    (tmp_path / "a.svg").write_text(SVG)
    for ydpi in (720, 1080):
        src = sources.open_source(tmp_path / "a.svg", ydpi)
        assert (src.width, src.height) == (283, round(10 / 25.4 * ydpi))
        band = src.strip(0, src.height)
        assert band.shape == (src.height, 283, 3)
        middle = src.height // 2
        assert band[middle, 50].tolist() == [0, 0, 0] and band[middle, 230].tolist() == [255, 255, 255]
        src.close()


@tools
def test_svg_scaled_to_a_width(tmp_path):
    (tmp_path / "a.svg").write_text(SVG)
    src = sources.open_source(tmp_path / "a.svg", 720, width_mm=40)
    assert (src.width, src.height) == (567, 567)
    src.close()


@tools
def test_pdf_bands_join_up(tmp_path):
    pdf = make_pdf(tmp_path, SVG.replace('fill="#000"', 'fill="#3a7"'))
    src = sources.open_source(pdf, 720)
    whole = src.strip(0, src.height)
    bands = np.concatenate([src.strip(y, 50) for y in range(0, src.height, 50)])
    assert bands.shape == whole.shape and np.abs(bands.astype(int) - whole).max() <= 2


@tools
def test_missing_page_is_refused(tmp_path):
    with pytest.raises(sources.SourceError, match="page 2"):
        sources.open_source(make_pdf(tmp_path), 720, page=2)


def test_image_without_resolution_needs_a_width(tmp_path):
    from PIL import Image
    Image.new("RGB", (10, 10)).save(tmp_path / "a.png")
    with pytest.raises(sources.SourceError, match="--width"):
        sources.open_source(tmp_path / "a.png", 720)


def test_image_with_resolution_keeps_its_size(tmp_path):
    from PIL import Image
    Image.new("RGB", (72, 36)).save(tmp_path / "a.png", dpi=(72, 72))     # 1 x 0.5 inch
    src = sources.open_source(tmp_path / "a.png", 720)
    assert (src.width, src.height) == (360, 360)
```

- [ ] **Step 2: Run, see the import fail:** `python3 -m pytest -q native/tests/test_sources.py`

- [ ] **Step 3: Module** — `native/xhg/sources.py`:

```python
# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Gert Pellin
"""Pictures to print, as RGB bands at 360 x ydpi dpi: PDF and SVG (vectors and text
stay sharp) and raster images.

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


def image_source(path, ydpi, width_mm=None):
    """A raster image, on white, resized to width_mm (or its own size) at 360 x ydpi dpi."""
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
        width = round(width_mm / 25.4 * 360)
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

    def __init__(self, path, ydpi, width_mm=None, page=1, tmpdir=None):
        _need("pdftoppm")
        self.path, self.page, self._tmp = str(path), page, tmpdir
        w_mm, h_mm = pdf_page_size(path, page)
        scale = 1.0 if width_mm is None else width_mm / w_mm
        self.rx, self.ry = 360 * scale, ydpi * scale
        self.width = round(w_mm * scale / 25.4 * 360)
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


def svg_source(path, ydpi, width_mm=None):
    """An SVG, turned into a PDF by rsvg-convert (vectors stay vectors) and read as PDF."""
    _need("rsvg-convert")
    tmp = tempfile.TemporaryDirectory(prefix="xhg-")
    pdf = os.path.join(tmp.name, "page.pdf")
    out = subprocess.run(["rsvg-convert", "-f", "pdf", "-o", pdf, str(path)],
                         capture_output=True, text=True)
    if out.returncode:
        tmp.cleanup()
        raise SourceError(f"cannot read {path}: {out.stderr.strip()}")
    return PdfSource(pdf, ydpi, width_mm, 1, tmpdir=tmp)


def open_source(path, ydpi, width_mm=None, page=1):
    suffix = os.path.splitext(str(path))[1].lower()
    if suffix == ".pdf":
        return PdfSource(path, ydpi, width_mm, page)
    if suffix in (".svg", ".svgz"):
        return svg_source(path, ydpi, width_mm)
    return image_source(path, ydpi, width_mm)
```

- [ ] **Step 4: Run:** `python3 -m pytest -q native/tests/test_sources.py` — 6 passed.
- [ ] **Step 5: Commit** "Add sources: PDF, SVG and images as bands at the printer's resolution".

---

### Task 2: Raster blocks, deep black and StreamRaster

**Files:** Modify `native/xhg/rip.py`, `native/tests/test_rip.py`

- [ ] **Step 1: Failing tests** — append to `native/tests/test_rip.py` (and add `sources` to the `from xhg import ...` line):

```python
def test_deep_black_gives_full_black_ink():
    table = random_table()
    rgb = np.full((20, 3, 3), 255, np.uint8)
    rgb[:, 0] = (10, 20, 64)                            # all at most 64
    rgb[:, 1] = (10, 20, 65)                            # one channel above
    deep = raster.planes(rip.rip(rgb, table, 720, THRESHOLDS, deep_black=64))
    plain = raster.planes(rip.rip(rgb, table, 720, THRESHOLDS))
    assert (deep[0, :, 0] == 3).all()
    assert (deep[1:] == plain[1:]).all()                # C, M and Y as the table says
    assert (deep[:, :, 1:] == plain[:, :, 1:]).all()    # above the threshold: untouched


def test_stream_raster_gives_the_same_lines():
    rgb = np.random.default_rng(6).integers(0, 256, (700, 40, 3), dtype=np.uint8)
    table = random_table()
    whole = rip.rip(rgb, table, 720, THRESHOLDS)
    s = rip.StreamRaster(sources.ArraySource(rgb), table, 720, THRESHOLDS)
    assert (s.width, s.height, s.bytes_per_plane) == (40, 700, 10)
    assert s.lines() == whole.lines()
    assert (s.to_raster().data == whole.data).all()
```

- [ ] **Step 2: Run, see them fail** (`deep_black` unknown, no `StreamRaster`).

- [ ] **Step 3: Change `native/xhg/rip.py`** — replace `load_image` and `rip` with:

```python
BAND = 512             # lines a StreamRaster asks of its source at a time


def load_image(path, width_mm, ydpi):
    """The image as (lines, width, 3) uint8 RGB at 360 x ydpi dpi, width_mm wide, on white."""
    return sources.image_source(path, ydpi, width_mm).rgb


def raster_block(rgb, y0, table, thresholds, deep_black=None):
    """(lines, width, 3) RGB starting at picture line y0 -> (4, lines, bytes) packed values."""
    lines, width = rgb.shape[:2]
    data = np.zeros((4, lines, (width * 2 + 7) // 8), np.uint8)
    for y in range(0, lines, STRIP):
        part = rgb[y:y + STRIP]
        shares = lookup(part, table)
        if deep_black is not None:
            shares[part.max(axis=-1) <= deep_black, 0] = (0, 0, 1)    # K: value 3
        values = screen(shares, y0 + y, thresholds)
        for c in range(4):
            data[c, y:y + STRIP] = pack(values[c])
    return data


def rip(rgb, table, ydpi, thresholds=None, deep_black=None):
    """(lines, width, 3) uint8 RGB at 360 x ydpi dpi -> Raster."""
    if thresholds is None:
        thresholds = bluenoise.matrix()
    return Raster(raster_block(rgb, 0, table, thresholds, deep_black), rgb.shape[1], ydpi)


class StreamRaster:
    """A raster made band by band from a source while convert() reads its lines in order."""
    xdpi = 360
    colours = 4

    def __init__(self, source, table, ydpi, thresholds=None, deep_black=None):
        self.source, self.table, self.ydpi, self.deep_black = source, table, ydpi, deep_black
        self.thresholds = bluenoise.matrix() if thresholds is None else thresholds
        self.width, self.height = source.width, source.height
        self.bytes_per_plane = (self.width * 2 + 7) // 8
        self._band = None

    def _block(self, y0):
        rgb = self.source.strip(y0, min(BAND, self.height - y0))
        return raster_block(rgb, y0, self.table, self.thresholds, self.deep_black)

    def line(self, y):
        y0 = y // BAND * BAND
        if self._band is None or self._band[0] != y0:
            self._band = (y0, self._block(y0))
        data = self._band[1][:, y - y0]
        planes = [data[c].tobytes() for c in range(self.colours)]
        return planes if any(p.strip(b"\0") for p in planes) else None

    def lines(self):
        return [self.line(y) for y in range(self.height)]

    def to_raster(self):
        data = np.zeros((4, self.height, self.bytes_per_plane), np.uint8)
        for y0 in range(0, self.height, BAND):
            block = self._block(y0)
            data[:, y0:y0 + block.shape[1]] = block
        return Raster(data, self.width, self.ydpi)
```

and add `from . import bluenoise, sources` (instead of `from . import bluenoise`).

- [ ] **Step 4: Run all tests** — all pass.
- [ ] **Step 5: Commit** "RIP: deep black and a raster made band by band".

---

### Task 3: Passes as a stream

**Files:** Modify `native/xhg/convert.py`, `native/tests/test_convert.py`

- [ ] **Step 1: Failing tests** — append to `native/tests/test_convert.py`:

```python
def test_streaming_gives_the_same_passes():
    pixels = random_pixels(30, 600, seed=7)
    a = convert.convert(image(30, 600, pixels), job_id=5)
    b = convert.stream(image(30, 600, pixels), job_id=5)
    assert (b.setup, b.prepare, b.start, b.end) == (a.setup, a.prepare, a.start, a.end)
    assert list(b.passes) == a.passes


class Counting:
    """A picture with line(y) that remembers how far it has been read."""

    def __init__(self, mrl):
        self.all = mrl.lines()
        self.width, self.height = mrl.width, len(self.all)
        self.xdpi, self.ydpi, self.colours = mrl.xdpi, mrl.ydpi, mrl.colours
        self.bytes_per_plane = mrl.bytes_per_plane
        self.furthest = -1

    def line(self, y):
        self.furthest = max(self.furthest, y)
        return self.all[y]


def test_streaming_reads_the_picture_as_it_goes():
    picture = Counting(image(20, 2000, random_pixels(20, 2000, seed=8)))
    job = convert.stream(picture)
    next(job.passes)
    assert picture.furthest < 1000
```

- [ ] **Step 2: Run, see `convert.stream` missing.**

- [ ] **Step 3: Change `native/xhg/convert.py`.** In `_Lines.__init__`, replace `self.lines = mrl.lines()` with:

```python
        if hasattr(mrl, "line"):                  # a picture made while it is read
            self.count, self.get = mrl.height, mrl.line
        else:
            lines = mrl.lines()
            self.count, self.get = len(lines), lines.__getitem__
```

`__len__` returns `self.count`, and `ink()` reads `planes = self.get(y)` instead of `self.lines[y]`. Replace `convert()` with:

```python
def _check(mrl):
    if mrl.xdpi != 360 or mrl.ydpi not in RESOLUTIONS:
        raise ConvertError(f"only 360 x 720 and 360 x 1080 dpi are understood yet "
                           f"(this file: {mrl.xdpi} x {mrl.ydpi})")
    if mrl.colours != 4:
        raise ConvertError(f"only 4 colours are understood yet (this file: {mrl.colours})")
    return RESOLUTIONS[mrl.ydpi]


def _passes(mrl, rich_black, res):
    """The passes as (OP_PASS payload, data), made one at a time. A data pass is held
    back until the next one is made, because its command names where that one starts."""
    lines = _Lines(mrl)
    pending, skipped, number, made = None, 0, 0, 0
    for q in range(1, (len(lines) - 1 + res.reach) // FEED + 1):
        rows = _rows(lines, q, rich_black, res)
        lines.forget_before(FEED * (q + 1) - res.reach)
        if not rows:
            skipped += 1
            continue
        direction = made % 2
        made += 1
        data, start, ink_end = _place(rows, direction, lines.length)
        if pending is not None:
            number += 1
            pdata, pstart, pend, pdir = pending
            yield (pass_command(number, len(pdata), FEED, pstart, pend, start, pdir, res.feed_steps),
                   pdata)
        if skipped:
            number += 1
            yield pass_command(number, 0, FEED * skipped, 0, 0, 0, 0, res.feed_steps), b""
            skipped = 0
        pending = (data, start, ink_end, direction)
    if pending is None:
        raise ConvertError("there is nothing to print in this file")
    data, start, ink_end, direction = pending
    yield (pass_command(number + 1, len(data), FEED, start, ink_end, ink_end, direction,
                        res.feed_steps), data)


def _job_id(job_id):
    return (KEY << 16) | (int(time.time()) & 0xFFFF) if job_id is None else job_id


def convert(mrl, job_id=None, rich_black=True, source=""):
    """A Job (see jobfile.py) that prints the spool file or raster `mrl`."""
    res = _check(mrl)
    passes = list(_passes(mrl, rich_black, res))
    setup, prepare, start, end = _job_commands(mrl, _job_id(job_id), res)
    return Job(setup, prepare, start, passes, end, source)


class StreamJob:
    """A job whose passes (an iterator) are made while it is sent."""

    def __init__(self, setup, prepare, start, passes, end, source=""):
        self.setup, self.prepare, self.start = setup, prepare, start
        self.passes, self.end, self.source = passes, end, source


def stream(mrl, job_id=None, rich_black=True, source=""):
    """Like convert(), but the passes are made one at a time while they are sent."""
    res = _check(mrl)
    setup, prepare, start, end = _job_commands(mrl, _job_id(job_id), res)
    return StreamJob(setup, prepare, start, _passes(mrl, rich_black, res), end, source)
```

- [ ] **Step 4: Run all tests**, also with `XHG_PAIRS` (the three pairs of 2026-12-07): the converted jobs must not change.
- [ ] **Step 5: Commit** "convert: make passes one at a time (stream)".

---

### Task 4: Prefetch and the sender

**Files:** Create `native/xhg/stream.py`, `native/tests/test_stream.py`; modify `native/xhg/sender.py`, `native/tests/test_protocol.py`

- [ ] **Step 1: Failing tests** — `native/tests/test_stream.py`:

```python
# SPDX-License-Identifier: LGPL-2.1-or-later
"""Tests for prefetch: computing the next items in a thread."""
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from xhg.stream import prefetch            # noqa: E402


def test_keeps_the_order():
    assert list(prefetch(iter(range(100)), depth=3)) == list(range(100))


def test_passes_errors_on():
    def items():
        yield 1
        yield 2
        raise ValueError("broken")
    got = prefetch(items())
    assert next(got) == 1 and next(got) == 2
    with pytest.raises(ValueError, match="broken"):
        next(got)
```

and in `native/tests/test_protocol.py` a test that `Sender.run` takes passes from a generator, built like the existing job test in that file but with `job.passes = (p for p in passes)` and a progress callback that records `(i, n)`; it expects `n is None`.

- [ ] **Step 2: Run, see them fail.**

- [ ] **Step 3: `native/xhg/stream.py`:**

```python
# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Gert Pellin
"""Compute the next items in a thread while the current one is used (passes are made
while the previous one goes over USB; the USB calls release the interpreter lock)."""
import queue
import threading

_END = object()


class _Failure:
    def __init__(self, error):
        self.error = error


def prefetch(items, depth=8):
    q = queue.Queue(maxsize=depth)

    def work():
        try:
            for item in items:
                q.put(item)
        except BaseException as e:            # handed to the reader below
            q.put(_Failure(e))
            return
        q.put(_END)

    threading.Thread(target=work, daemon=True).start()
    while True:
        item = q.get()
        if item is _END:
            return
        if isinstance(item, _Failure):
            raise item.error
        yield item
```

In `Sender.run`, before the pass loop: `total = len(job.passes) if hasattr(job.passes, "__len__") else None`, and call `progress(i + 1, total)`.

- [ ] **Step 4: Run all tests.**
- [ ] **Step 5: Commit** "Send passes while the next ones are made".

---

### Task 5: Commands

**Files:** Modify `native/xhgprint`

- [ ] **Step 1:** Replace `cmd_rip` and the body of `cmd_print` after the job is loaded with these helpers and commands:

```python
def _colour_table(a):
    from xhg import chart
    path = a.table or chart.default_table(a.dpi)
    if not os.path.exists(path):
        sys.exit(f"xhgprint: no colour table for 360 x {a.dpi} dpi at {path}; "
                 "see native/README.md, 'Colour table'")
    table, ydpi = chart.load_table(path)
    if ydpi != a.dpi:
        sys.exit(f"xhgprint: {path} is for 360 x {ydpi} dpi, not {a.dpi}")
    return table


def _raster(a):
    from xhg import rip, sources
    table = _colour_table(a)
    try:
        src = sources.open_source(a.file, a.dpi, a.width, a.page)
    except (sources.SourceError, OSError) as e:
        sys.exit(f"xhgprint: cannot read {a.file}: {e}")
    raster = rip.StreamRaster(src, table, a.dpi, deep_black=a.deep_black)
    print(f"{a.file}: {raster.width} x {raster.height} pixels at 360 x {a.dpi} dpi "
          f"({raster.width * 25.4 / 360:.1f} x {raster.height * 25.4 / a.dpi:.1f} mm)")
    return src, raster


def _confirm(a):
    if not a.yes:
        answer = input("This prints on the printer (ink and media). Continue? [y/N] ")
        if answer.strip().lower() not in ("y", "yes", "j", "ja"):
            sys.exit("cancelled")


def _send(job):
    from xhg.stream import prefetch
    if not isinstance(job.passes, list):
        job.passes = prefetch(job.passes)
    printer = open_printer()
    try:
        Sender(printer).run(job, progress=lambda i, n: print(
            f"\rpass {i}/{n}" if n else f"\rpass {i}", end="", flush=True))
        print("\ndone")
    except KeyboardInterrupt:
        print("\nstopped. The board may still wait for passes: switch the printer off and on "
              "before using MainTop again.")
        sys.exit(130)
    except Exception as e:
        print(f"\nfailed: {e}\nSwitch the printer off and on before trying again or using MainTop.")
        sys.exit(1)
    finally:
        printer.close()


def cmd_print(a):
    job = Job.load(a.job)
    print(f"{a.job}: {describe(job)}")
    print(f"source: {job.source}")
    _confirm(a)
    _send(job)


def cmd_rip(a):
    from xhg.convert import ConvertError, convert
    from xhg.sources import SourceError
    src, raster = _raster(a)
    try:
        if a.mrl:
            raster.to_raster().save(a.mrl)
        job = convert(raster, rich_black=not a.no_rich_black,
                      source=f"ripped from {os.path.basename(a.file)}")
    except (ConvertError, SourceError) as e:
        sys.exit(f"xhgprint: {e}")
    finally:
        src.close()
    job.save(a.output)
    print(f"{a.output}: {describe(job)}")


def cmd_go(a):
    from xhg.convert import stream
    src, raster = _raster(a)
    try:
        job = stream(raster, rich_black=not a.no_rich_black,
                     source=f"ripped from {os.path.basename(a.file)}")
        _confirm(a)
        _send(job)
    finally:
        src.close()
```

- [ ] **Step 2: Parsers.** Add a helper and use it for `rip` and `go`:

```python
def _rip_arguments(p):
    p.add_argument("file", help="PDF, SVG, PNG, JPEG or TIFF")
    p.add_argument("--width", type=float, help="width on the media in mm (default: the file's own size)")
    p.add_argument("--dpi", type=int, choices=(720, 1080), default=1080, help="vertical resolution")
    p.add_argument("--page", type=int, default=1, help="page of a PDF (default 1)")
    p.add_argument("--table", help="colour table (default: the one for --dpi)")
    p.add_argument("--deep-black", type=int, nargs="?", const=64, metavar="N",
                   help="full black ink where R, G and B are all at most N (default 64)")
    p.add_argument("--no-rich-black", action="store_true",
                   help="do not raise C, M and Y under full black (MainTop raises them to at least 2)")
```

`rip`: `_rip_arguments(p)`, `--mrl`, `-o/--output` (required). `go`: `_rip_arguments(p)`, `--yes`. Update the docstring:

```
  xhgprint rip FILE [--width MM] [--dpi 720|1080] -o JOB.xhg
                                     turn a PDF, SVG, PNG, JPEG or TIFF into a job file
  xhgprint go FILE [--width MM] [--dpi 720|1080]
                                     rasterise and print in one go, while it is made (asks first)
```

- [ ] **Step 3: Try:** `native/xhgprint rip` on an SVG made with a rectangle (no printer needed) prints the size and writes a job; `native/xhgprint info` on it shows passes.
- [ ] **Step 4: Run all tests and commit** "xhgprint rip takes PDF and SVG; new xhgprint go".

---

### Task 6: Documentation, merge, push

- [ ] `native/README.md`, section "Colour table and RIP": input formats, default size, `--page`, `--deep-black`, and `go`:

```markdown
`rip` and `go` take PDF and SVG too. A PDF or SVG prints at its own size
(the page size set in Inkscape or VectorCraft) unless you give `--width`;
vectors and text are rasterised directly at the printer's resolution
(pdftoppm, and rsvg-convert for SVG). `--page` picks a page of a PDF. A
raster image prints at its own resolution if it has one, otherwise give
`--width`.

`--deep-black` gives every pixel whose R, G and B are all at most 64 (or the
number you give) full black ink, with C, M and Y under it. MainTop only does
that for pure black (0, 0, 0). Use it for deep black on textile; it uses
more ink.

`go` does `rip` and `print` in one go: it rasterises the picture band by
band and sends each pass as soon as it is ready, so a large print starts
after a few seconds and needs little memory.
```

- [ ] `README.md`: the RIP item names PDF and SVG.
- [ ] Commit, fast-forward `main`, delete the branch, push.
