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
def test_svg_and_pdf_at_720_across(tmp_path):
    (tmp_path / "a.svg").write_text(SVG)
    for path in (tmp_path / "a.svg", make_pdf(tmp_path)):
        narrow = sources.open_source(path, 720)
        src = sources.open_source(path, 720, xdpi=720)
        assert (src.width, src.height) == (567, narrow.height)           # 20 mm: 283 pixels at 360
        middle = src.height // 2
        band = src.strip(0, src.height)
        assert band.shape == (src.height, 567, 3)
        assert band[middle, 270].tolist() == [0, 0, 0] and band[middle, 297].tolist() == [255, 255, 255]
        scaled = sources.open_source(path, 1080, width_mm=40, xdpi=720)
        assert (scaled.width, scaled.height) == (1134, 850)
        for s in (narrow, src, scaled):
            s.close()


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


def test_image_at_720_across_has_twice_the_columns(tmp_path):
    from PIL import Image
    img = Image.new("RGB", (72, 36), (255, 255, 255))
    img.paste((0, 0, 0), (0, 0, 36, 36))                                # left half black
    img.save(tmp_path / "a.png", dpi=(72, 72))                          # 1 x 0.5 inch
    src = sources.open_source(tmp_path / "a.png", 720, xdpi=720)
    assert (src.width, src.height) == (720, 360)
    band = src.strip(0, src.height)
    assert band[180, 300].tolist() == [0, 0, 0] and band[180, 420].tolist() == [255, 255, 255]
    src = sources.open_source(tmp_path / "a.png", 1080, width_mm=50.8, xdpi=720)
    assert (src.width, src.height) == (1440, 1080)
