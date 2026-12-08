# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Gert Pellin
"""The vendor tool's BI-DIR pattern (BI-DIR PRINT), placed for the board's BI-DIR value.

The job itself is vendor data and is not in this repository: record it with the vendor tool
(ezusbwine capture, then `xhgprint extract`) and keep it at pattern_path().

In the vendor tool's jobs at BI-DIR 21, 22 and 23 (captures of 2026-12-06 and 2026-12-07) the
pass data were the same; only the window of the right-to-left pass moved, by one record
(1/720 inch) per step, rounded to 1/180 inch: right end ceil((8827 - value) / 4), left end
(2203 - value) / 4 rounded half up. The left-to-right pass names the right end as where the
next pass starts.
"""
import os
import struct
from pathlib import Path

from .jobfile import Job

RIGHT, LEFT = 8827, 2203          # ends of the right-to-left pass in records of 1/720 inch, at BI-DIR 0


def pattern_path():
    base = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    return Path(base) / "maintop-linux" / "jobs" / "bidir-alignment.xhg"


def window(value):
    """(right end, left end) of the right-to-left pass in 1/180 inch, for a BI-DIR value."""
    return -(-(RIGHT - value) // 4), (LEFT - value + 2) // 4


def pattern(job, value):
    """The pattern job with its right-to-left pass placed as the vendor tool places it for value."""
    right, left = window(value)
    passes = []
    for command, data in job.passes:
        c = bytearray(command)
        if c[56] == 1:
            struct.pack_into("<HH", c, 46, right, left)
        else:
            struct.pack_into("<H", c, 50, right)
        passes.append((bytes(c), data))
    return Job(job.setup, job.prepare, job.start, passes, job.end, job.source)
