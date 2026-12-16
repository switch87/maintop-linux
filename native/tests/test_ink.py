# SPDX-License-Identifier: LGPL-2.1-or-later
"""Tests for the ink settings: how many drops a colour gets on top of the colour table."""
import os
import sys

import numpy as np
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from xhg import bluenoise, convert, ink, raster, rip          # noqa: E402
from xhg.ink import Ink                                       # noqa: E402

FULL = np.zeros((1, 4, 3), np.float32)
FULL[..., 2] = 1                                              # value 3 in every plane


def some_shares(n=200, seed=3):
    s = np.random.default_rng(seed).random((n, 4, 4)).astype(np.float32)
    return (s / s.sum(axis=-1, keepdims=True))[..., :3]       # the fourth share is "no ink"


def test_thin_keeps_the_share_of_the_drops():
    shares = some_shares()
    for keep in (1, 0.9, 0.5, 0.2, 0):
        out = ink.thin(shares, keep)
        assert np.allclose(ink.drops(out), ink.drops(shares) * keep, atol=1e-5)
        assert (out >= -1e-6).all() and (out.sum(axis=-1) <= 1 + 1e-5).all()
    assert np.allclose(ink.thin(shares, 1), shares, atol=1e-6)


def test_thin_spreads_the_ink_over_the_pixels():
    # half the ink of a solid: every pixel still gets some, in stead of half the pixels
    out = ink.thin(FULL, 0.5)[0]
    assert np.allclose(out[0], (1, 0, 0)) and np.allclose(out[3], (1, 0, 0))      # K and Y: 1 of 2 drops
    assert np.allclose(out[1], (0, 1, 0)) and np.allclose(out[2], (0, 1, 0))      # C and M: 2 of 4


def test_rich_black_is_what_the_converter_does():
    shares = np.zeros((1, 4, 3), np.float32)
    shares[0, 0, 2], shares[0, 1] = 1, (0.25, 0.25, 0.25)
    out = ink.rich(shares)[0]
    assert np.allclose(out[1], (0, 0.5, 0.5))                 # 0 and 2 -> 2, 1 and 3 -> 3
    assert np.allclose(out[2], (0, 1, 0)) and np.allclose(out[0], (0, 0, 1))


def test_black_takes_colour_away_under_full_black_only():
    black = np.zeros((1, 4, 3), np.float32)
    black[0, 0, 2] = 1                                        # pure black: K = 3, no C, M or Y
    assert np.allclose(ink.per_pixel(black), [[2, 2, 2, 2]])
    assert np.allclose(ink.per_pixel(black, Ink(black=0.5)), [[2, 1, 1, 1]])
    assert np.allclose(ink.per_pixel(black, Ink(black=0)), [[2, 0, 0, 0]])
    other = some_shares()
    other[:, 0, 2] = 0                                        # no K = 3
    assert np.allclose(ink.per_pixel(other, Ink(black=0)), ink.per_pixel(other))


def test_flow_takes_one_ink_away_everywhere():
    shares = some_shares()
    before, after = ink.per_pixel(shares), ink.per_pixel(shares, Ink(m=0.6))
    assert np.allclose(after[:, 2], before[:, 2] * 0.6, atol=1e-5)
    assert np.allclose(after[:, [0, 1, 3]], before[:, [0, 1, 3]], atol=1e-5)


def test_limit_touches_only_colours_above_it_and_keeps_the_hue():
    shares = some_shares()
    before, after = ink.per_pixel(shares), ink.per_pixel(shares, Ink(limit=5))
    total = before.sum(axis=1)
    assert (total > 5).any() and (total < 5).any()
    assert np.allclose(after.sum(axis=1), np.minimum(total, 5), atol=1e-4)
    assert np.allclose(after[total < 5], before[total < 5], atol=1e-5)
    high = total > 5
    assert np.allclose(after[high, 0], before[high, 0], atol=1e-5)                # K stays
    assert np.allclose(after[high, 1] * before[high, 2], after[high, 2] * before[high, 1], atol=1e-3)


def test_limit_below_the_black_ink_takes_black_too():
    assert np.allclose(ink.per_pixel(FULL, Ink(limit=1)), [[1, 0, 0, 0]], atol=1e-5)


@pytest.mark.parametrize("bad", [{"black": 1.1}, {"k": -0.1}, {"limit": 13}, {"m": float("nan")}])
def test_values_out_of_range_are_refused(bad):
    with pytest.raises(ValueError, match=next(iter(bad))):
        Ink(**bad)


def solid_table(shares):
    table = np.zeros((17, 17, 17, 4, 3), np.float32)
    table[:-1] = shares
    return table


def printed(table, **kw):
    """Drops a pixel per plane in the raster of a solid, and the raster."""
    rgb = np.zeros((128, 128, 3), np.uint8)
    out = rip.rip(rgb, table, 1080, bluenoise.matrix(), **kw)
    v = raster.planes(out)
    return np.array([(np.r_[0, ink.DROPS[c]][v[c]]).mean() for c in range(4)]), out


def test_the_raster_gets_the_ink_that_was_asked():
    shares = np.zeros((4, 3), np.float32)
    shares[0], shares[1], shares[2], shares[3] = (0.1, 0, 0.6), (0.3, 0.2, 0.1), (0, 0, 0.9), (0, 0.4, 0)
    for setting in (Ink(black=0.3), Ink(m=0.5, y=0.8), Ink(limit=4), Ink(black=0.5, k=0.7, limit=5)):
        got, _ = printed(solid_table(shares), ink=setting)
        assert np.allclose(got, ink.per_pixel(shares[None], setting)[0], atol=0.12), setting


def test_all_the_ink_leaves_the_raster_alone():
    shares = some_shares(1)[0]
    a, b = printed(solid_table(shares))[1], printed(solid_table(shares), ink=Ink())[1]
    assert np.array_equal(a.data, b.data) and not a.rich_black_done
    assert printed(solid_table(shares), ink=Ink(black=0.5))[1].rich_black_done


def test_the_converter_does_not_add_rich_black_again():
    black = np.zeros((4, 3), np.float32)
    black[0, 2] = 1
    for setting, want in ((Ink(), 8), (Ink(black=0.5), 5), (Ink(black=0), 2)):
        out = printed(solid_table(black), ink=setting)[1]
        job = convert.convert(out, job_id=1)
        fired = sum(int(np.unpackbits(np.frombuffer(d, np.uint8)).sum()) for _, d in job.passes)
        assert abs(fired / 128 / 128 - want) < 0.1, setting
