# SPDX-License-Identifier: LGPL-2.1-or-later
"""Tests for printing through CUPS: the print stream, the filter and the backend."""
import io
import os
import shutil
import struct
import subprocess
import sys

import numpy as np
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

from xhg import chart, cupsbackend, cupsfilter, jobfile, usb   # noqa: E402
from xhg import protocol as P              # noqa: E402
from xhg.convert import convert            # noqa: E402
from test_convert import image, random_pixels   # noqa: E402
from test_protocol import FakeBoard, small_job   # noqa: E402

ENV = {"XHG_MEDIA": "/nonexistent/media.json"}       # not the media of the computer the tests run on


def test_stream_round_trip():
    a = convert(image(30, 300, random_pixels(30, 300, seed=9)), job_id=1)
    b = small_job()
    f = io.BytesIO()
    jobfile.write_stream(a, f)
    jobfile.write_stream(b, f)
    f.seek(0)
    got = [(j.setup, j.prepare, j.start, list(j.passes), j.end, j.source) for j in jobfile.read_stream(f)]
    assert got == [(x.setup, x.prepare, x.start, x.passes, x.end, x.source) for x in (a, b)]


SVG = ('<svg xmlns="http://www.w3.org/2000/svg" width="20mm" height="10mm" viewBox="0 0 20 10">'
       '<rect x="0" y="0" width="10" height="10" fill="#000"/></svg>')
tools = pytest.mark.skipif(not all(shutil.which(t) for t in ("rsvg-convert", "pdftoppm", "pdfinfo")),
                           reason="needs rsvg-convert, pdftoppm and pdfinfo")


def make_pdf(tmp_path, svg):
    (tmp_path / "a.svg").write_text(svg)
    subprocess.run(["rsvg-convert", "-f", "pdf", "-o", str(tmp_path / "a.pdf"), str(tmp_path / "a.svg")],
                   check=True)
    return tmp_path / "a.pdf"


def save_tables(folder, ink_to=8):
    """Colour tables for Intensity 2 in which colours up to 112 (ink_to=8) give value 3 in K,
    and tables for Intensity 5 that give no ink at all."""
    table = np.zeros((17, 17, 17, 4, 3), np.float32)
    table[:ink_to, :ink_to, :ink_to, 0, 2] = 1
    for ydpi in (720, 1080):
        chart.save_table(folder / chart.table_name(ydpi, 2), table, ydpi, "test")
        chart.save_table(folder / chart.table_name(ydpi, 5), table * 0, ydpi, "test")
    return str(folder)


@tools
def test_filter_takes_the_table_of_the_intensity(tmp_path):
    pdf, tables = make_pdf(tmp_path, SVG), save_tables(tmp_path / "colour")
    out, err = io.BytesIO(), io.StringIO()
    assert cupsfilter.main(["xhgrip", "1", "g", "t", "1", "XHGIntensity=5", str(pdf)], io.BytesIO(), out,
                           err, tables=tables, environ=ENV) == 0
    assert out.getvalue() == b"" and "empty" in err.getvalue()      # the Intensity 5 table has no ink


@tools
def test_filter_turns_a_pdf_into_a_stream(tmp_path):
    pdf, tables = make_pdf(tmp_path, SVG), save_tables(tmp_path / "colour")
    out, err = io.BytesIO(), io.StringIO()
    rc = cupsfilter.main(["xhgrip", "1", "gert", "test", "1", "Resolution=720dpi", str(pdf)],
                         io.BytesIO(), out, err, tables=tables, environ=ENV)
    assert rc == 0, err.getvalue()
    out.seek(0)
    jobs = [(j.setup, list(j.passes)) for j in jobfile.read_stream(out)]
    assert len(jobs) == 1 and any(d for _, d in jobs[0][1])
    assert struct.unpack_from("<H", jobs[0][0][1], 18)[0] == 720


@tools
def test_filter_reads_stdin_and_the_ppd_default(tmp_path):
    pdf, tables = make_pdf(tmp_path, SVG), save_tables(tmp_path / "colour")
    ppd = tmp_path / "q.ppd"
    ppd.write_text("*DefaultResolution: 720dpi\n")
    out = io.BytesIO()
    rc = cupsfilter.main(["xhgrip", "1", "gert", "test", "1", ""], io.BytesIO(pdf.read_bytes()), out,
                         io.StringIO(), tables=tables, environ={**ENV, "PPD": str(ppd)})
    out.seek(0)
    job = next(jobfile.read_stream(out))
    assert rc == 0 and struct.unpack_from("<H", job.setup[1], 18)[0] == 720


@tools
def test_filter_skips_empty_pages(tmp_path):
    empty = '<svg xmlns="http://www.w3.org/2000/svg" width="20mm" height="10mm"></svg>'
    pdf, tables = make_pdf(tmp_path, empty), save_tables(tmp_path / "colour")
    out, err = io.BytesIO(), io.StringIO()
    assert cupsfilter.main(["xhgrip", "1", "g", "t", "1", "", str(pdf)], io.BytesIO(), out, err,
                           tables=tables, environ=ENV) == 0
    assert out.getvalue() == b"" and "empty" in err.getvalue()


def run_filter(tmp_path, options, media, svg=SVG, ink_to=8):
    """(return code, drops a pixel of the square, messages) for a job on the queue."""
    (tmp_path / "media.json").write_text(media)
    out, err = io.BytesIO(), io.StringIO()
    rc = cupsfilter.main(["xhgrip", "1", "g", "t", "1", options, str(make_pdf(tmp_path, svg))], io.BytesIO(),
                         out, err, tables=save_tables(tmp_path / "colour", ink_to),
                         environ={"XHG_MEDIA": str(tmp_path / "media.json")})
    out.seek(0)
    fired = sum(int(np.unpackbits(np.frombuffer(d, np.uint8)).sum())
                for job in jobfile.read_stream(out) for _, d in job.passes)
    return rc, fired / (10 / 25.4 * 360) / (10 / 25.4 * 1080), err.getvalue()


MEDIA = '[{"name": "Dik papier", "black": 0.5}, {"name": "Niets", "intensity": 5}]'


@tools
@pytest.mark.parametrize("options, drops", [
    ("", 8),                                                  # Standard: K 2 and C, M and Y 2 each
    ("XHGMedium=Dik-papier", 5),
    ("XHGMedium=Dik-papier XHGBlack=Medium XHGIntensity=Medium XHGDeepBlack=Medium", 5),
    ("XHGMedium=Dik-papier XHGBlack=0.0", 2),                 # one setting changed for this job
    ("XHGMedium=Dik-papier XHGFlowK=0.5", 4),
    ("XHGLimit=4", 4),
    ("XHGMedium=Niets XHGIntensity=2", 8),
    ("XHGIntensity=2 XHGDeepBlack=False XHGRichBlack=False", 2),       # options of the old queue
    ("noXHGDeepBlack noXHGRichBlack", 2),
    ("XHGLimit=10 XHGRichBlack=False", 2),                    # no rich black with an ink setting either
    ("XHGMedium=Dik papier", 5),                              # as CUPS passes lp -o XHGMedium="Dik papier"
    ("fit-to-page papier number-up=1 XHGMedium=Dik", 5),      # or lp -o "XHGMedium=Dik papier"
])
def test_filter_prints_with_the_ink_of_the_medium(tmp_path, options, drops):
    rc, got, err = run_filter(tmp_path, options, MEDIA)
    assert rc == 0 and abs(got - drops) < 0.25, err


@tools
@pytest.mark.parametrize("options, drops", [("", 0), ("XHGDeepBlack=True", 8), ("XHGDeepBlack", 8),
                                            ("XHGMedium=Wol", 8), ("XHGMedium=Wol noXHGDeepBlack", 0)])
def test_filter_knows_deep_black(tmp_path, options, drops):
    # dark red, for which the table has no ink: only deep black gives it any
    svg = SVG.replace("#000", "#300000")
    rc, got, err = run_filter(tmp_path, options, '[{"name": "Wol", "deep_black": true}]', svg, ink_to=0)
    assert rc == 0 and abs(got - drops) < 0.25, err


def test_the_longest_name_wins():
    # "Vinyl" must not be printed when "Vinyl mat" was asked
    from xhg.media import Medium
    known = [Medium("Vinyl"), Medium("Vinyl mat", 4), Medium("Vinyl mat wit", 5)]
    for options, want in (("XHGMedium=Vinyl", 0), ("XHGMedium=Vinyl mat", 1), ("mat XHGMedium=vinyl wit", 2),
                          ("XHGMedium=Vinyl-mat", 1), ("XHGMedium=Vinyl collate", 0)):
        assert cupsfilter.job_medium(cupsfilter.job_options(options), known) == known[want]


def test_the_labels_in_the_print_dialog_say_what_the_choices_do():
    import re
    ppd = os.path.join(os.path.dirname(os.path.dirname(HERE)), "cups", "xp600-maintop-linux.ppd")
    with open(ppd, encoding="latin-1") as f:
        text = f.read()
    titles = {"XHGFlowK": "Black ink", "XHGFlowC": "Cyan", "XHGFlowM": "Magenta", "XHGFlowY": "Yellow",
              "XHGBlack": "Colour under pure black", "XHGLimit": "Most ink", "XHGDeepBlack": "Deep black",
              "XHGIntensity": "Ink amount"}
    assert set(titles) == set(cupsfilter.SETTINGS)
    for option, title in titles.items():
        assert f"*OpenUI *{option}/{title}" in text
        choices = re.findall(rf"^\*{option} (\S+?)/(.*?): \"\"$", text, re.M)
        assert choices[0] == ("Medium", "As the medium says") and len(choices) > 2
        for value, label in choices[1:]:
            cupsfilter.job_medium(cupsfilter.job_options(f"{option}={value}"), [])           # no error
            assert label.startswith({"True": "On", "False": "Off"}.get(value, value)) or (
                option, value, label) == ("XHGLimit", "0", "No limit")


def test_every_option_changes_its_own_setting():
    from xhg.media import STANDARD, Medium
    for options, want in (("XHGIntensity=4", {"intensity": 4}), ("XHGBlack=0.1", {"black": 0.1}),
                          ("XHGFlowK=0.2", {"k": 0.2}), ("XHGFlowC=0.3", {"c": 0.3}), ("XHGFlowM=0.4", {"m": 0.4}),
                          ("XHGFlowY=0.5", {"y": 0.5}), ("XHGLimit=6", {"limit": 6}),
                          ("XHGDeepBlack=True", {"deep_black": True}), ("XHGBlack=Medium", {})):
        assert cupsfilter.job_medium(cupsfilter.job_options(options), []) == Medium("Standard", **want)
    assert cupsfilter.job_medium(cupsfilter.job_options(""), []) == STANDARD


@tools
@pytest.mark.parametrize("options, media, message", [
    ("XHGMedium=Vinyl", MEDIA, "ERROR: there is no medium Vinyl"),
    ("XHGBlack=much", MEDIA, "ERROR: XHGBlack must be a number"),
    ("XHGBlack=7", MEDIA, "ERROR: Standard: black must be from 0 to 1"),
    ("", "not json", "ERROR: cannot read"),
])
def test_filter_prints_nothing_when_the_ink_is_not_clear(tmp_path, options, media, message):
    rc, got, err = run_filter(tmp_path, options, media)
    assert rc == 1 and got == 0 and err.startswith(message)


def test_filter_and_queue_agree_on_the_options():
    ppd = os.path.join(os.path.dirname(os.path.dirname(HERE)), "cups", "xp600-maintop-linux.ppd")
    defaults = cupsfilter.ppd_defaults(ppd)
    assert {k: v for k, v in cupsfilter.DEFAULTS.items() if k != "XHGRichBlack"} == \
        {k: defaults[k] for k in cupsfilter.DEFAULTS if k != "XHGRichBlack"}


def test_filter_needs_the_colour_table(tmp_path):
    err = io.StringIO()
    assert cupsfilter.main(["xhgrip", "1", "g", "t", "1", "", "x.pdf"], io.BytesIO(), io.BytesIO(), err,
                           tables=str(tmp_path), environ=ENV) == 1
    assert err.getvalue().startswith("ERROR: no colour table")


class Board(FakeBoard):
    closed = False

    def close(self):
        self.closed = True


def test_backend_reports_the_printer_only_when_it_is_there():
    out = io.StringIO()
    assert cupsbackend.main(["xhg"], None, out, io.StringIO(), find=lambda: None) == 0
    assert out.getvalue() == ""
    cupsbackend.main(["xhg"], None, out, io.StringIO(), find=lambda: (1, 2, "/sys/x"))
    assert out.getvalue().startswith("direct xhg://XP600 ")


def test_backend_sends_the_stream():
    f = io.BytesIO()
    jobfile.write_stream(small_job(), f)
    f.seek(0)
    board = Board()
    rc = cupsbackend.main(["xhg", "1", "u", "t", "1", ""], f, io.StringIO(), io.StringIO(),
                          open_printer=lambda: board)
    ops = [struct.unpack_from("<H", w, 32)[0] for w in board.writes if w.startswith(P.MAGIC + P.TAG_CMD)]
    assert rc == 0 and board.closed and ops[-1] == P.OP_END


def test_backend_waits_while_the_printer_is_busy():
    def busy():
        raise usb.PrinterBusy("MainTop has the printer open")
    err = io.StringIO()
    assert cupsbackend.main(["xhg", "1", "u", "t", "1", ""], io.BytesIO(), io.StringIO(), err,
                            open_printer=busy) == cupsbackend.RETRY
    assert "MainTop" in err.getvalue()


def test_backend_sends_nothing_until_it_has_passes_to_start_with():
    # the board resets itself when it has to wait too long for the next pass, so nothing
    # goes out when the stream breaks off right after the first passes
    f = io.BytesIO()
    jobfile.write_stream(small_job(), f)
    broken = io.BytesIO(f.getvalue()[:-len(jobfile.END_OF_PASSES) - 1])
    board, err = Board(), io.StringIO()
    assert cupsbackend.main(["xhg", "1", "u", "t", "1", ""], broken, io.StringIO(), err,
                            open_printer=lambda: board) == 1
    assert board.writes == [] and board.closed
    assert "ends in the middle" in err.getvalue()
