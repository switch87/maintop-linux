# SPDX-License-Identifier: LGPL-2.1-or-later
"""Tests for the blue-noise threshold matrix."""
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from xhg import bluenoise                 # noqa: E402


def block_sums(pattern, n=4):
    s = pattern.shape[0] // n
    return pattern.reshape(s, n, s, n).sum(axis=(1, 3))


def test_every_rank_once():
    ranks = bluenoise.generate(size=32)
    assert sorted(ranks.ravel().tolist()) == list(range(32 * 32))


def test_spreads_points_more_evenly_than_random():
    ranks = bluenoise.generate(size=32)
    pattern = ranks < 32 * 32 // 4
    rnd = np.zeros(32 * 32, bool)
    rnd[np.random.default_rng(0).choice(32 * 32, 32 * 32 // 4, replace=False)] = True
    assert block_sums(pattern).std() < 0.6 * block_sums(rnd.reshape(32, 32)).std()


def test_same_matrix_every_time():
    assert (bluenoise.generate(size=16) == bluenoise.generate(size=16)).all()


def test_matrix_without_a_cache(tmp_path):
    blocked = tmp_path / "file"
    blocked.write_text("not a folder")
    assert bluenoise.matrix(size=16, cache_dir=str(blocked / "cache")).shape == (16, 16)


def test_matrix_is_cached(tmp_path):
    first = bluenoise.matrix(size=16, cache_dir=str(tmp_path))
    assert os.listdir(tmp_path) == ["bluenoise-16.npy"]
    assert (bluenoise.matrix(size=16, cache_dir=str(tmp_path)) == first).all()
    assert 0 < first.min() and first.max() < 1
