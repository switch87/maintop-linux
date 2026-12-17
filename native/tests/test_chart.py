# SPDX-License-Identifier: LGPL-2.1-or-later
"""Tests for the colour chart and the colour table measured from it."""
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from xhg import chart, raster              # noqa: E402


def test_chart_layout():
    img = chart.make()
    rows = -(-17 ** 3 // chart.COLUMNS)
    assert img.shape == (rows * 32 + 64, chart.COLUMNS * 32 + 64, 3)
    colours = chart.patch_colours()
    assert colours[0].tolist() == [0, 0, 0] and colours[-1].tolist() == [255, 255, 255]
    for i in (0, 1, 69, 70, 4912):
        y, x = 32 + (i // chart.COLUMNS) * 32, 32 + (i % chart.COLUMNS) * 32
        assert (img[y:y + 32, x:x + 32] == colours[i]).all()
    assert (img[:32] == 255).all() and (img[:, :32] == 255).all()


def fake_chart_raster(ydpi, dx=40, dy=24, xdpi=360):
    """A raster as MainTop would make it from the chart, with plane c of patch i
    filled with value (i + c) % 4, starting dx pixels and dy lines from the corner."""
    pw, ph = 32 * xdpi // 360, 32 * ydpi // 360
    rows = -(-17 ** 3 // chart.COLUMNS)
    values = np.zeros((4, dy + rows * ph, dx + chart.COLUMNS * pw), np.uint8)
    for i in range(17 ** 3):
        y, x = dy + (i // chart.COLUMNS) * ph, dx + (i % chart.COLUMNS) * pw
        for c in range(4):
            values[c, y:y + ph, x:x + pw] = (i + c) % 4
    return raster.Raster(np.stack([raster.pack(v) for v in values]), values.shape[2], ydpi, xdpi=xdpi)


def test_measure_reads_back_the_values():
    for xdpi, ydpi in ((360, 720), (360, 1080), (720, 720)):
        table = chart.measure(fake_chart_raster(ydpi, xdpi=xdpi))
        assert table.shape == (17, 17, 17, 4, 3)
        flat = table.reshape(-1, 4, 3)
        for i in (0, 1, 2, 3, 1000, 4912):
            for c in range(4):
                want = [0.0, 0.0, 0.0]
                if (i + c) % 4:
                    want[(i + c) % 4 - 1] = 1.0
                assert flat[i, c].tolist() == want


def test_one_table_per_resolution_and_intensity(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    assert chart.default_table(720) == str(tmp_path / "maintop-linux" / "colour" / "720-i2.npz")
    assert chart.default_table(1080, 4).endswith("/colour/1080-i4.npz")
    assert chart.table_name(720, 5) == "720-i5.npz"


def test_table_names_hold_the_resolution_across(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    assert chart.table_name(720, 2, xdpi=720) == "720x720-i2.npz"
    assert chart.table_name(1440, 3, xdpi=720) == "720x1440-i3.npz"
    assert chart.table_name(1440, 2, xdpi=360) == "1440-i2.npz"        # 360 across keeps today's names
    assert chart.default_table(720, 2, xdpi=720) == str(tmp_path / "maintop-linux" / "colour" / "720x720-i2.npz")
    assert chart.default_table(720, 2, xdpi=360) == chart.default_table(720, 2)


def test_table_saves_and_loads(tmp_path):
    table = np.random.default_rng(3).random((17, 17, 17, 4, 3)).astype(np.float32)
    path = tmp_path / "720.npz"
    chart.save_table(path, table, 720, "chart.prn")
    got, ydpi = chart.load_table(path)
    assert ydpi == 720 and (got == table).all() and chart.table_xdpi(path) == 360
    chart.save_table(path, table, 1440, "chart.prn", xdpi=720)
    got, ydpi = chart.load_table(path)
    assert ydpi == 1440 and (got == table).all() and chart.table_xdpi(path) == 720


def test_a_table_from_before_xdpi_is_for_360_across(tmp_path):
    table = np.zeros((17, 17, 17, 4, 3), np.float32)
    path = tmp_path / "720-i2.npz"
    with open(path, "wb") as f:                     # as every table measured before 720 across
        np.savez(f, table=table, ydpi=720, source="chart_v360x720.prn")
    got, ydpi = chart.load_table(path)
    assert ydpi == 720 and chart.table_xdpi(path) == 360


def test_a_table_serves_every_vertical_resolution_at_360_across(tmp_path):
    # MainTop's raster has the same values per pixel at 720, 1080 and 1440 dpi down (17/12/2026)
    table = np.zeros((17, 17, 17, 4, 3), np.float32)
    chart.save_table(tmp_path / "720-i2.npz", table, 720, "test")
    assert chart.find_table(str(tmp_path), 1440, 2) == str(tmp_path / "720-i2.npz")
    assert chart.find_table(str(tmp_path), 1080, 2) == str(tmp_path / "720-i2.npz")
    chart.save_table(tmp_path / "1440-i2.npz", table, 1440, "test")
    assert chart.find_table(str(tmp_path), 1440, 2) == str(tmp_path / "1440-i2.npz")
    assert chart.find_table(str(tmp_path), 1440, 3) is None
    assert chart.find_table(str(tmp_path), 720, 2, xdpi=720) is None      # across, it does not
