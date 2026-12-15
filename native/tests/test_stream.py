# SPDX-License-Identifier: LGPL-2.1-or-later
"""Tests for readahead: making or reading the next passes in a thread."""
import os
import sys
import threading

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from xhg.stream import readahead            # noqa: E402


def items(*names):
    return [(name, bytes(3)) for name in names]


def test_keeps_the_order():
    want = items(*range(100))
    assert list(readahead(iter(want), start=3, limit=30)) == want


def test_passes_errors_on():
    def passes():
        yield from items(1, 2)
        raise ValueError("broken")
    got = readahead(passes(), start=1, limit=1)      # holds one pass, so the error is still to come
    assert next(got)[0] == 1 and next(got)[0] == 2
    with pytest.raises(ValueError, match="broken"):
        next(got)


class Source:
    """Passes of 10 bytes that are only made as far as the test allows."""

    def __init__(self, count, error=None):
        self.count, self.error = count, error
        self.made = 0
        self.allowed = threading.Semaphore(0)
        self.waiting = threading.Event()

    def allow(self, n):
        for _ in range(n):
            self.allowed.release()

    def __iter__(self):
        for i in range(self.count):
            self.allowed.acquire()
            self.made += 1
            yield b"cmd%d" % i, bytes(10)
        self.allowed.acquire()
        if self.error:
            raise self.error


def test_readahead_waits_for_a_start_before_it_returns():
    src = Source(10)
    src.allow(4)
    got = []
    t = threading.Thread(target=lambda: got.append(readahead(src, start=5)), daemon=True)
    t.start()
    t.join(0.2)
    assert not got, "only 4 of the 5 passes to start with are there"
    src.allow(1)
    t.join(10)
    assert got and src.made == 5
    src.allow(6)
    assert [c for c, _ in got[0]] == [b"cmd%d" % i for i in range(10)]


def test_readahead_starts_a_short_job_with_all_its_passes():
    src = Source(3)
    src.allow(4)
    assert [c for c, _ in readahead(src, start=5)] == [b"cmd0", b"cmd1", b"cmd2"]
    assert list(readahead(iter(()), start=5)) == []


def test_readahead_keeps_at_most_limit_bytes():
    src = Source(20)
    src.allow(21)
    got = readahead(src, start=50, limit=40)      # returns although 50 passes never fit
    assert src.made <= 5                          # 4 passes held, one more made and waiting
    assert len(list(got)) == 20
    big = Source(2)
    big.allow(3)
    assert len(list(readahead(big, start=2, limit=1))) == 2     # one pass over the limit still goes through


def test_readahead_raises_before_it_returns_when_the_start_fails():
    src = Source(2, error=ValueError("broken"))
    src.allow(3)
    with pytest.raises(ValueError, match="broken"):
        readahead(src, start=5)


def test_readahead_raises_a_later_error_after_the_passes_before_it():
    src = Source(4, error=ValueError("broken"))
    src.allow(2)
    got = readahead(src, start=2)
    src.allow(3)
    assert next(got)[0] == b"cmd0"
    with pytest.raises(ValueError, match="broken"):
        list(got)
