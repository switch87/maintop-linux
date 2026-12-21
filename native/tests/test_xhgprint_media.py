# SPDX-License-Identifier: LGPL-2.1-or-later
"""Tests for the ink settings and media on xhgprint's command line. Nothing is printed."""
import json
import os
import re
import subprocess
import sys

import numpy as np
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

from PIL import Image                          # noqa: E402

from xhg import chart, cupsfilter              # noqa: E402
from xhg.jobfile import Job                    # noqa: E402
from test_chart import fake_chart_raster       # noqa: E402


@pytest.fixture
def xhgprint(tmp_path, monkeypatch):
    """Run xhgprint with a colour table of its own (black gives K = 3) and two media."""
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    monkeypatch.setenv("XHG_MEDIA", str(tmp_path / "media.json"))
    (tmp_path / "media.json").write_text(json.dumps([{"name": "Dik papier", "black": 0.5}, {"name": "Wol", "intensity": 4}]))
    table = np.zeros((17, 17, 17, 4, 3), np.float32)
    table[0, 0, 0, 0, 2] = 1
    for intensity in (2, 4):
        chart.save_table(chart.default_table(1080, intensity), table / (intensity / 2), 1080, "test")
    Image.new("RGB", (144, 144), "black").save(tmp_path / "black.png", dpi=(360, 360))

    def run(*args):
        tool = os.path.join(os.path.dirname(HERE), "xhgprint")
        return subprocess.run([sys.executable, tool, *args], cwd=tmp_path, capture_output=True, text=True)
    return run


def drops(file, area=144 * 432):
    """Drops a pixel in a job file."""
    return sum(int(np.unpackbits(np.frombuffer(d, np.uint8)).sum()) for _, d in Job.load(file).passes) / area


@pytest.mark.parametrize("args, want", [
    ((), 8), (("--medium", "dik papier"), 5), (("--medium", "Dik-papier", "--black", "1"), 8),
    (("--black", "0"), 2), (("--limit", "4"), 4), (("--k", "0.5"), 7), (("--intensity", "4"), 4),
    (("--limit", "10", "--no-rich-black"), 2),
])
def test_rip_prints_with_the_ink_that_was_asked(xhgprint, tmp_path, args, want):
    done = xhgprint("rip", "black.png", "-o", "out.xhg", *args)
    assert done.returncode == 0, done.stderr
    assert abs(drops(tmp_path / "out.xhg") - want) < 0.2


def test_rip_says_how_to_convert_an_mrl_with_its_own_black(xhgprint, tmp_path):
    said = xhgprint("rip", "black.png", "-o", "a.xhg", "--mrl", "a.mrl", "--black", "0").stdout
    assert "--no-rich-black" in said
    assert xhgprint("convert", "a.mrl", "-o", "b.xhg", "--no-rich-black").returncode == 0
    assert abs(drops(tmp_path / "b.xhg") - 2) < 0.2
    assert "--no-rich-black" not in xhgprint("rip", "black.png", "-o", "a.xhg", "--mrl", "a.mrl").stdout


@pytest.mark.parametrize("args, message", [
    (("--medium", "vinyl"), "there is no medium vinyl; there is: Standard, Dik papier, Wol"),
    (("--black", "2"), "black must be from 0 to 1"),
    (("--intensity", "3"), "no colour table for 360 x 1080 dpi at Intensity 3"),
])
def test_rip_refuses_what_it_cannot_do(xhgprint, tmp_path, args, message):
    done = xhgprint("rip", "black.png", "-o", "out.xhg", *args)
    assert done.returncode and message in done.stderr and not (tmp_path / "out.xhg").exists()


@pytest.mark.parametrize("xdpi, ydpi, message", [
    (720, 1080, "t.npz is for 720 x 1080 dpi, not 360 x 1080"),
    (360, 720, "t.npz is for 360 x 720 dpi, not 360 x 1080"),
])
def test_rip_refuses_a_table_for_another_resolution(xhgprint, tmp_path, xdpi, ydpi, message):
    chart.save_table(tmp_path / "t.npz", np.zeros((17, 17, 17, 4, 3), np.float32), ydpi, "test", xdpi=xdpi)
    done = xhgprint("rip", "black.png", "-o", "out.xhg", "--table", "t.npz")
    assert done.returncode and message in done.stderr and not (tmp_path / "out.xhg").exists()


def load_tool():
    """xhgprint as a module, to run it in the test with the printer taken away."""
    from importlib.machinery import SourceFileLoader
    from importlib.util import module_from_spec, spec_from_loader
    loader = SourceFileLoader("xhgprint_tool", os.path.join(os.path.dirname(HERE), "xhgprint"))
    tool = module_from_spec(spec_from_loader("xhgprint_tool", loader))
    loader.exec_module(tool)
    return tool


def test_go_refuses_a_table_for_720_across(xhgprint, tmp_path, monkeypatch):
    chart.save_table(tmp_path / "t.npz", np.zeros((17, 17, 17, 4, 3), np.float32), 1080, "test", xdpi=720)
    tool, done = load_tool(), []
    monkeypatch.setattr(tool, "_send", lambda job: done.append("send"))
    monkeypatch.setattr(tool, "open_printer", None)          # whatever happens, no printer
    monkeypatch.setattr("builtins.input", lambda text: done.append("ask") or "n")
    monkeypatch.setattr(sys, "argv", ["xhgprint", "go", str(tmp_path / "black.png"), "--table", str(tmp_path / "t.npz")])
    with pytest.raises(SystemExit, match="is for 720 x 1080 dpi, not 360 x 1080"):
        tool.main()
    assert done == []


def test_rip_takes_a_table_from_before_xdpi(xhgprint, tmp_path):
    table = np.zeros((17, 17, 17, 4, 3), np.float32)
    table[0, 0, 0, 0, 2] = 1
    with open(tmp_path / "old.npz", "wb") as f:     # as every table measured before 720 across
        np.savez(f, table=table, ydpi=1080, source="chart_v360x1080.prn")
    done = xhgprint("rip", "black.png", "-o", "out.xhg", "--table", "old.npz")
    assert done.returncode == 0, done.stderr
    assert abs(drops(tmp_path / "out.xhg") - 8) < 0.2


@pytest.mark.parametrize("xdpi, ydpi, name", [(720, 720, "720x720-i2.npz"), (360, 720, "720-i2.npz")])
def test_measure_names_the_table_after_both_resolutions(xhgprint, tmp_path, xdpi, ydpi, name):
    colour = tmp_path / "maintop-linux" / "colour"
    old = np.full((17, 17, 17, 4, 3), 0.5, np.float32)
    chart.save_table(colour / "720-i2.npz", old, 720, "chart_v360x720.prn")
    before = (colour / "720-i2.npz").read_bytes()
    fake_chart_raster(ydpi, xdpi=xdpi).save(tmp_path / "chart.prn")
    done = xhgprint("measure", "chart.prn")
    assert done.returncode == 0, done.stderr
    assert done.stdout == f"{colour / name}: colour table for {xdpi} x {ydpi} dpi, Intensity 2\n"
    table, got = chart.load_table(colour / name)
    assert (chart.table_xdpi(colour / name), got) == (xdpi, ydpi) and table[0, 0, 0, 0].tolist() == [0, 0, 0]
    if xdpi != 360:
        assert (colour / "720-i2.npz").read_bytes() == before         # the 360 x 720 table is left alone


def test_media_lists_the_media_and_writes_the_ppd(xhgprint, tmp_path):
    said = xhgprint("media").stdout
    assert "Standard: Intensity 2\n" in said and "Dik papier: Intensity 2, black 0.5\n" in said
    assert xhgprint("media", "--ppd", "q.ppd").returncode == 0
    text = (tmp_path / "q.ppd").read_text(encoding="latin-1")
    assert "*XHGMedium Dik-papier/Dik papier:" in text
    assert sorted(re.findall(r"^\*Resolution (\S+?)/", text, re.M)) == sorted(cupsfilter.RESOLUTIONS)


def test_inktest_asks_before_it_prints(xhgprint, tmp_path, monkeypatch):
    tool, done = load_tool(), []
    monkeypatch.setattr(tool, "_send", lambda job: done.append("send"))
    monkeypatch.setattr(tool, "open_printer", None)          # whatever happens, no printer
    monkeypatch.setattr("builtins.input", lambda text: done.append("ask") or "y")
    monkeypatch.setattr(sys, "argv", ["xhgprint", "inktest"])
    tool.main()
    assert done == ["ask", "send"]
    done.clear()
    monkeypatch.setattr(sys, "argv", ["xhgprint", "inktest", "-o", str(tmp_path / "t.xhg")])
    tool.main()
    assert done == []
    monkeypatch.setattr("builtins.input", lambda text: "n")
    monkeypatch.setattr(sys, "argv", ["xhgprint", "inktest"])
    with pytest.raises(SystemExit, match="cancelled"):
        tool.main()
    assert done == []


def test_inktest_writes_a_job_at_the_intensity_of_the_medium(xhgprint, tmp_path):
    done = xhgprint("inktest", "--medium", "wol", "-o", "test.xhg")
    assert done.returncode == 0 and "ink test: Wol, Intensity 4, 360 x 1080 dpi" in done.stdout
    assert Job.load(tmp_path / "test.xhg").passes


def test_rip_prints_at_1440_dpi_with_the_1080_table(xhgprint, tmp_path):
    done = xhgprint("rip", "black.png", "-o", "out.xhg", "--dpi", "1440")
    assert done.returncode == 0, done.stderr
    job = Job.load(tmp_path / "out.xhg")
    assert int.from_bytes(job.setup[1][18:20], "little") == 1440
    assert abs(drops(tmp_path / "out.xhg", area=144 * 576) - 8) < 0.2


def test_rip_puts_marks_around_the_picture(xhgprint, tmp_path):
    lines = lambda name: int.from_bytes(Job.load(tmp_path / name).setup[1][12:16], "little")   # noqa: E731
    assert xhgprint("rip", "black.png", "-o", "plain.xhg").returncode == 0
    done = xhgprint("rip", "black.png", "-o", "marked.xhg", "--marks", "Summa")
    assert done.returncode == 0, done.stderr
    assert lines("marked.xhg") - lines("plain.xhg") == 2 * round(8 / 25.4 * 1080)    # 5 mm + 3 mm squares
    assert "Summa squares of 3 mm" in done.stdout
