# SPDX-License-Identifier: LGPL-2.1-or-later
"""Tests for printing through CUPS: the print stream, the filter and the backend."""
import glob
import io
import os
import re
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
QUEUE_PPD = os.path.join(os.path.dirname(os.path.dirname(HERE)), "cups", "xp600-maintop-linux.ppd")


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


def job_resolution(out):
    """(xdpi, ydpi) in the job query of the first job of a stream."""
    out.seek(0)
    return struct.unpack_from("<HH", next(jobfile.read_stream(out)).setup[1], 16)


def run_resolution(tmp_path, options, ppd=None):
    """(return code, (xdpi, ydpi) of the job, messages) for the square with these options;
    ppd is the text of the queue's PPD, or None for a queue without one."""
    env = dict(ENV)
    if ppd is not None:
        (tmp_path / "q.ppd").write_text(ppd)
        env["PPD"] = str(tmp_path / "q.ppd")
    out, err = io.BytesIO(), io.StringIO()
    rc = cupsfilter.main(["xhgrip", "1", "g", "t", "1", options, str(make_pdf(tmp_path, SVG))], io.BytesIO(), out,
                         err, tables=save_tables(tmp_path / "colour"), environ=env)
    return rc, job_resolution(out) if rc == 0 else None, err.getvalue()


@tools
@pytest.mark.parametrize("value, ydpi", [("720dpi", 720), ("1080dpi", 1080), ("360x720dpi", 720),
                                         ("360x1080dpi", 1080)])
def test_filter_knows_each_resolution(tmp_path, value, ydpi):
    rc, got, err = run_resolution(tmp_path, f"Resolution={value}")
    assert rc == 0 and got == (360, ydpi) and "WARNING" not in err, err


@tools
@pytest.mark.parametrize("options, ppd, unknown, ydpi", [
    ("Resolution=720x1440dpi", "*DefaultResolution: 1080dpi\n", "720x1440dpi", 1080),     # not 360 x 720
    ("Resolution=720x1440dpi", None, "720x1440dpi", 1080),
    ("Resolution=540dpi", "*DefaultResolution: 720dpi\n", "540dpi", 720),
    ("Resolution=720", "*DefaultResolution: 1080dpi\n", "720", 1080),
    ("", "*DefaultResolution: 720x1440dpi\n", "720x1440dpi", 1080),        # a queue default it does not know
])
def test_an_unknown_resolution_prints_at_the_queue_default(tmp_path, options, ppd, unknown, ydpi):
    rc, got, err = run_resolution(tmp_path, options, ppd)
    assert rc == 0 and got == (360, ydpi), err
    assert f"WARNING: unknown Resolution {unknown}" in err


@tools
@pytest.mark.parametrize("ppd, ydpi", [("*DefaultResolution: 720dpi\n", 720), (None, 1080), ("queue", 1080)])
def test_without_a_resolution_the_filter_takes_the_queue_default(tmp_path, ppd, ydpi):
    if ppd == "queue":
        with open(QUEUE_PPD, encoding="latin-1") as f:
            ppd = f.read()
    rc, got, err = run_resolution(tmp_path, "", ppd)
    assert rc == 0 and got == (360, ydpi) and "WARNING" not in err, err


def test_the_resolutions_in_the_print_dialog_are_those_of_the_filter():
    # the names stay as they are: CUPS keeps a queue's default only while its choice is in the PPD
    with open(QUEUE_PPD, encoding="latin-1") as f:
        text = f.read()
    names = re.findall(r"^\*Resolution (\S+?)[/:]", text, re.M)
    choices = re.findall(r'^\*Resolution (\S+?)/(\d+) x (\d+) dpi: "<</HWResolution\[(\d+) (\d+)\]>>setpagedevice"$',
                         text, re.M)
    assert sorted(names) == sorted(cupsfilter.RESOLUTIONS) and len(choices) == len(names)
    for name, *dpi in choices:
        x, y, hx, hy = map(int, dpi)
        assert cupsfilter.RESOLUTIONS[name] == (x, y) == (hx, hy)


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


TEST_PAGES = {                  # what Print Test Page in the printer settings sends (cups-filters, CUPS)
    "pdf-banner": b"#PDF-BANNER\nTemplate default-testpage.pdf\nShow printer-name printer-info paper-size\n",
    "cups-banner": b"#CUPS-BANNER\n#\n# Test page file for CUPS.\nShow printer-name\nHeader Printer Test Page\n"
                   b"Footer Printer Test Page\n",
}


@pytest.mark.parametrize("given", ["file", "stdin"])
@pytest.mark.parametrize("banner", sorted(TEST_PAGES))
def test_the_test_page_is_the_ink_test(tmp_path, monkeypatch, banner, given):
    from xhg import inktest, media
    thick = media.Medium("Thick paper", 2, black=0.3, limit=4)
    media.save([thick], tmp_path / "media.json")
    made, make = [], inktest.make
    monkeypatch.setattr(inktest, "make", lambda table, ydpi, title, medium, xdpi: made.append(
        (table.shape, xdpi, ydpi, title, medium)) or make(table, ydpi, title, medium, xdpi=xdpi))
    (tmp_path / "testprint").write_bytes(TEST_PAGES[banner])
    args = ["xhgrip", "1", "g", "t", "1", "Resolution=720dpi XHGMedium=Thick paper"]
    args += [str(tmp_path / "testprint")] if given == "file" else []
    out, err = io.BytesIO(), io.StringIO()
    rc = cupsfilter.main(args, io.BytesIO(TEST_PAGES[banner] if given == "stdin" else b""), out, err,
                         tables=save_tables(tmp_path / "colour"), environ={"XHG_MEDIA": str(tmp_path / "media.json")})
    assert rc == 0, err.getvalue()
    assert made == [((17, 17, 17, 4, 3), 360, 720, "Thick paper, Intensity 2, 360 x 720 dpi", thick)]
    assert "INFO: test page: the ink test, Thick paper, Intensity 2, 360 x 720 dpi" in err.getvalue()
    out.seek(0)
    job = next(jobfile.read_stream(out))
    assert job.source == "ink test: Thick paper, Intensity 2, 360 x 720 dpi" and any(d for _, d in job.passes)


@tools
def test_the_filter_takes_both_resolutions_from_the_choice(tmp_path, monkeypatch):
    # a choice at 720 across, which the converter does not take yet: the colour table, the
    # picture, the raster and the test page all get 720 across from it, and convert refuses it
    from xhg import convert, inktest, rip
    from xhg.convert import ConvertError
    monkeypatch.setitem(cupsfilter.RESOLUTIONS, "720x720dpi", (720, 720))
    table = np.zeros((17, 17, 17, 4, 3), np.float32)
    table[:8, :8, :8, 0, 2] = 1
    chart.save_table(tmp_path / chart.table_name(720, 2, xdpi=720), table, 720, "test", xdpi=720)
    made, stream = [], convert.stream
    monkeypatch.setattr(convert, "stream", lambda raster, **kw: made.append(
        (raster.xdpi, raster.ydpi, raster.width)) or stream(raster, **kw))
    monkeypatch.setattr(inktest, "make", lambda table, ydpi, title, medium, xdpi: made.append(
        (title, xdpi)) or rip.rip(np.zeros((8, 8, 3), np.uint8), table, ydpi, xdpi=xdpi))
    args = ["xhgrip", "1", "g", "t", "1", "Resolution=720x720dpi"]
    for given, stdin, want in (
            ([str(make_pdf(tmp_path, SVG))], b"", [(720, 720, 567)]),                       # 20 mm at 720 dpi
            ([], TEST_PAGES["pdf-banner"], [("Standard, Intensity 2, 720 x 720 dpi", 720), (720, 720, 8)])):
        made.clear()
        with pytest.raises(ConvertError, match="this file: 720 x 720"):
            cupsfilter.main(args + given, io.BytesIO(stdin), io.BytesIO(), io.StringIO(), tables=str(tmp_path),
                            environ=ENV)
        assert made == want


def test_other_banner_pages_are_not_printed(tmp_path):
    out, err = io.BytesIO(), io.StringIO()
    rc = cupsfilter.main(["xhgrip", "1", "g", "t", "1", ""], io.BytesIO(b"#PDF-BANNER\nTemplate standard.pdf\n"),
                         out, err, tables=save_tables(tmp_path / "colour"), environ=ENV)
    assert rc == 0 and out.getvalue() == b"" and "INFO: banner pages are not printed" in err.getvalue()


@pytest.mark.parametrize("banner", [b"#CUPS-BANNER\nShow job-id\nHeader Standard\nFooter Standard\n",
                                    b"#PDF-BANNER\nTemplate default.pdf\n",
                                    b"#PDF-BANNER\nTemplate classified.pdf\n"])
def test_job_sheets_are_not_the_test_page(tmp_path, banner):
    out, err = io.BytesIO(), io.StringIO()
    rc = cupsfilter.main(["xhgrip", "1", "g", "t", "1", ""], io.BytesIO(banner), out, err,
                         tables=save_tables(tmp_path / "colour"), environ=ENV)
    assert rc == 0 and out.getvalue() == b"" and "INFO: banner pages are not printed" in err.getvalue()


@tools
def test_a_pdf_that_mentions_a_banner_is_printed_as_it_is(tmp_path, monkeypatch):
    from xhg import inktest
    monkeypatch.setattr(inktest, "make", lambda *a: pytest.fail("printed the ink test"))
    pdf = make_pdf(tmp_path, SVG)
    pdf.write_bytes(pdf.read_bytes() + b"\n#PDF-BANNER\nTemplate default-testpage.pdf\n")
    out, err = io.BytesIO(), io.StringIO()
    rc = cupsfilter.main(["xhgrip", "1", "g", "t", "1", "Resolution=720dpi", str(pdf)], io.BytesIO(), out, err,
                         tables=save_tables(tmp_path / "colour"), environ=ENV)
    out.seek(0)
    assert rc == 0 and next(jobfile.read_stream(out)).source == "t page 1", err.getvalue()


def test_the_installed_filter_can_make_the_test_page(tmp_path):
    native = os.path.dirname(HERE)
    with open(os.path.join(os.path.dirname(native), "cups", "install.sh")) as f:
        script = f.read()
    lib = tmp_path / "xhg"
    (lib / "gui").mkdir(parents=True)
    for f in glob.glob(os.path.join(native, "xhg", "*.py")):        # as install.sh copies them
        shutil.copy(f, lib)
    for name in ("__init__.py", "i18n.py"):                        # and the texts of the ink test
        assert f"native/xhg/gui/{name}" in script
        shutil.copy(os.path.join(native, "xhg", "gui", name), lib / "gui")
    code = "import sys; sys.path.insert(0, sys.argv[1]); import xhg.cupsfilter, xhg.inktest"
    assert subprocess.run([sys.executable, "-B", "-c", code, str(tmp_path)], cwd=tmp_path).returncode == 0


def test_the_queue_takes_the_test_page_itself():
    ppd = os.path.join(os.path.dirname(os.path.dirname(HERE)), "cups", "xp600-maintop-linux.ppd")
    with open(ppd) as f:
        text = f.read()
    # cups-filters turns a banner into a PDF at cost 0 (universal); the PDF costs more here, so
    # CUPS gives the banner itself to xhgrip, which knows the test page
    for kind, cost in (("vnd.cups-pdf", 10), ("vnd.cups-pdf-banner", 0), ("vnd.cups-banner", 0)):
        assert f'*cupsFilter2: "application/{kind} application/vnd.xhg-stream {cost} xhgrip"' in text


@tools
def test_filter_prints_at_1440_dpi_with_the_720_table(tmp_path):
    pdf, tables = make_pdf(tmp_path, SVG), save_tables(tmp_path / "colour")
    os.remove(os.path.join(tables, "1080-i2.npz"))
    out, err = io.BytesIO(), io.StringIO()
    rc = cupsfilter.main(["xhgrip", "1", "gert", "test", "1", "Resolution=1440dpi", str(pdf)],
                         io.BytesIO(), out, err, tables=tables, environ=ENV)
    assert rc == 0, err.getvalue()
    assert b"6801a005" in out.getvalue()[:4096]          # 360 and 1440 dpi in the 0x35 query


def test_filter_needs_the_colour_table(tmp_path):
    err = io.StringIO()
    assert cupsfilter.main(["xhgrip", "1", "g", "t", "1", "", "x.pdf"], io.BytesIO(), io.BytesIO(), err,
                           tables=str(tmp_path), environ=ENV) == 1
    assert err.getvalue().startswith("ERROR: no colour table")


def test_filter_does_not_take_a_table_for_720_across(tmp_path):
    table = np.ones((17, 17, 17, 4, 3), np.float32)
    chart.save_table(tmp_path / chart.table_name(1080, 2, xdpi=720), table, 1080, "test", xdpi=720)
    err = io.StringIO()
    assert cupsfilter.main(["xhgrip", "1", "g", "t", "1", "", "x.pdf"], io.BytesIO(), io.BytesIO(), err,
                           tables=str(tmp_path), environ=ENV) == 1
    assert err.getvalue().startswith(f"ERROR: no colour table for 360 x 1080 dpi at Intensity 2 "
                                     f"at {tmp_path / '1080-i2.npz'};")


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


def page_lines(out, **kw):
    """Height in lines of the first job of a filter's stream (the 0x35 query)."""
    out.seek(0)
    return struct.unpack_from("<I", next(jobfile.read_stream(out)).setup[1], 12)[0]


def run_marks(tmp_path, options):
    pdf, tables = make_pdf(tmp_path, SVG), save_tables(tmp_path / "colour")
    out, err = io.BytesIO(), io.StringIO()
    rc = cupsfilter.main(["xhgrip", "1", "gert", "test", "1", f"Resolution=720dpi {options}", str(pdf)],
                         io.BytesIO(), out, err, tables=tables, environ=ENV)
    return rc, out, err.getvalue()


def test_ppd_offers_every_kind_of_marks():
    from xhg import marks
    with open(os.path.join(os.path.dirname(os.path.dirname(HERE)), "cups", "xp600-maintop-linux.ppd")) as f:
        text = f.read()
    assert re.findall(r"^\*XHGMarks (\w+)/", text, re.M) == list(marks.STYLES)
    assert "*DefaultXHGMarks: None" in text
    assert "*DefaultXHGMarkSize: Standard" in text and "*DefaultXHGMarkGap: Standard" in text


@tools
def test_filter_puts_marks_around_the_page(tmp_path):
    rc, plain, _ = run_marks(tmp_path, "")
    assert rc == 0
    rc, marked, err = run_marks(tmp_path, "XHGMarks=Corners")
    assert rc == 0, err
    assert page_lines(marked) - page_lines(plain) == 2 * round(15 / 25.4 * 720)     # 5 mm + 10 mm arms
    assert "corner marks with 10 mm arms" in err and "30.0 x 20.0 mm apart" in err
    rc, bigger, err = run_marks(tmp_path, "XHGMarks=Corners XHGMarkSize=20 XHGMarkGap=10")
    assert rc == 0 and page_lines(bigger) - page_lines(plain) == 2 * round(30 / 25.4 * 720)


@tools
@pytest.mark.parametrize("options, message", [
    ("XHGMarks=Roland", "there are no marks Roland"),
    ("XHGMarks=Corners XHGMarkSize=big", "XHGMarkSize must be a number"),
])
def test_filter_refuses_unknown_marks(tmp_path, options, message):
    rc, out, err = run_marks(tmp_path, options)
    assert rc == 1 and message in err and out.getvalue() == b""


@pytest.mark.skipif(not shutil.which("cupstestppd"), reason="needs cupstestppd")
def test_cups_can_read_the_ppd():
    ppd = os.path.join(os.path.dirname(os.path.dirname(HERE)), "cups", "xp600-maintop-linux.ppd")
    done = subprocess.run(["cupstestppd", "-W", "translations", ppd], capture_output=True, text=True)
    assert "Unable to open PPD file" not in done.stdout + done.stderr, done.stdout
