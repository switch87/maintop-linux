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
