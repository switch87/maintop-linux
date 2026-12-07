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

from xhg import chart, jobfile             # noqa: E402
from xhg import protocol as P              # noqa: E402
from xhg.convert import convert            # noqa: E402
from test_convert import image, random_pixels   # noqa: E402
from test_protocol import small_job        # noqa: E402


def test_stream_round_trip():
    a = convert(image(30, 300, random_pixels(30, 300, seed=9)), job_id=1)
    b = small_job()
    f = io.BytesIO()
    jobfile.write_stream(a, f)
    jobfile.write_stream(b, f)
    f.seek(0)
    got = [(j.setup, j.prepare, j.start, list(j.passes), j.end, j.source) for j in jobfile.read_stream(f)]
    assert got == [(x.setup, x.prepare, x.start, x.passes, x.end, x.source) for x in (a, b)]
