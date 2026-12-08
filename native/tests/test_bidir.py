# SPDX-License-Identifier: LGPL-2.1-or-later
"""Tests for the BI-DIR pattern, placed for the board's BI-DIR value."""
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from xhg import bidir, convert               # noqa: E402
from xhg.jobfile import Job                  # noqa: E402


def test_window_matches_the_vendor_tool():
    # right and left end of the right-to-left pass in the vendor tool's jobs at BI-DIR 21, 22, 23
    assert [bidir.window(v) for v in (21, 22, 23)] == [(2202, 546), (2202, 545), (2201, 545)]


def test_pattern_moves_only_the_return_pass_window():
    forward = convert.pass_command(1, 64, 0, 541, 2198, 2202, 0)
    back = convert.pass_command(2, 64, 0, 2202, 545, 0, 1)
    a, b = b"a" * 64, b"b" * 64
    job = Job([b"s"], b"p", b"t", [(forward, a), (back, b)], b"e", "x")
    out = bidir.pattern(job, 23)
    (f, fd), (r, rd) = out.passes
    assert struct.unpack_from("<3H", f, 46) == (541, 2198, 2201) and fd == a
    assert struct.unpack_from("<3H", r, 46) == (2201, 545, 0) and rd == b
    assert f[:46] == forward[:46] and f[52:] == forward[52:]
    assert r[:46] == back[:46] and r[50:] == back[50:]
    assert job.passes[1][0] == back                   # the stored job is not changed
    assert (out.setup, out.prepare, out.start, out.end) == ([b"s"], b"p", b"t", b"e")


def test_pattern_path_follows_xdg(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    assert bidir.pattern_path() == tmp_path / "maintop-linux" / "jobs" / "bidir-alignment.xhg"
