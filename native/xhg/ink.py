# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Gert Pellin
"""How much ink a colour gets, on top of MainTop's Intensity (the colour table).

The colour table says per colour and plane (K C M Y) which share of the pixels gets value
1, 2 or 3; convert.py turns those values into drops (DROPS). An Ink takes drops away:

- black: C, M and Y under full black (K = 3), 1 = all of it, 0 = none. MainTop raises them
  to at least value 2 there (rich black) at every Intensity, so black gets 9 to 12 drops a
  pixel, where a full red gets 3 to 5.
- k, c, m, y: the flow of one ink, 1 = all of it, 0 = none, in every colour.
- limit: the most drops a pixel gets on average, 0 = no limit. Only colours above it
  change: C, M and Y go down together, so the hue stays; K goes down last.

Drops are taken from the pixels with the most ink first (value 3 -> 2 -> 1 -> 0), so the
ink stays spread over as many pixels as it can.
"""
from dataclasses import dataclass, fields

import numpy as np

DROPS = np.array([[1, 2, 2], [1, 2, 4], [1, 2, 4], [1, 2, 2]], np.float32)  # K C M Y, value 1 2 3
MOST = 12                                # drops of a pixel with value 3 in every plane


@dataclass(frozen=True)
class Ink:
    black: float = 1
    k: float = 1
    c: float = 1
    m: float = 1
    y: float = 1
    limit: float = 0

    def __post_init__(self):
        for f in fields(self):
            value, most = getattr(self, f.name), MOST if f.name == "limit" else 1
            if not 0 <= value <= most:
                raise ValueError(f"{f.name} must be from 0 to {most}, not {value:g}")


ALL = Ink()                              # as MainTop


def drops(shares):
    """(..., 4, 3) shares -> (..., 4) drops a pixel on average."""
    return (shares * DROPS).sum(axis=-1)


def thin(shares, keep):
    """(n, 4, 3) shares with `keep` (broadcast to (n, 4), 0..1) of their drops left."""
    f1, f2, f3 = (shares[..., i].copy() for i in range(3))
    excess = drops(shares) * (1 - np.broadcast_to(np.asarray(keep, np.float32), f1.shape))
    step = DROPS[:, 2] - DROPS[:, 1]                    # what 3 -> 2 saves: nothing for K and Y
    part = np.where(step > 0, np.minimum(f3, excess / np.maximum(step, 1)), 0)
    f3, f2, excess = f3 - part, f2 + part, excess - part * step
    part = np.where(step > 0, 0, np.minimum(f3, excess))          # K and Y: 3 -> 1 saves one
    f3, f1, excess = f3 - part, f1 + part, excess - part
    part = np.minimum(f2, excess)
    f2, f1, excess = f2 - part, f1 + part, excess - part
    f1 = np.maximum(f1 - excess, 0)
    return np.stack([f1, f2, f3], axis=-1).astype(np.float32)


def rich(shares):
    """What MainTop does with C, M and Y under K = 3: value | 2 (K itself stays)."""
    out = shares.copy()
    f1, f3 = shares[..., 1:, 0], shares[..., 1:, 2]
    out[..., 1:, 0] = 0
    out[..., 1:, 2] = f1 + f3
    out[..., 1:, 1] = 1 - f1 - f3
    return out


def apply(shares, ink, rich_black=True):
    """(n, 4, 3) shares of n colours -> (normal, under, full).

    full (n,) is the share of the pixels with K = 3 before the ink was taken away; those get
    C, M and Y from `under`, the others from `normal`. K is the same in both."""
    full = shares[:, 0, 2].copy()
    flow = np.array([ink.k, ink.c, ink.m, ink.y], np.float32)
    normal = thin(shares, flow)
    under = thin(rich(shares) if rich_black else shares, flow * [1, ink.black, ink.black, ink.black])
    if ink.limit:
        a, b = drops(normal), drops(under)
        k = a[:, 0]
        cmy = (1 - full) * a[:, 1:].sum(axis=1) + full * b[:, 1:].sum(axis=1)
        keep = np.ones_like(a)
        keep[:, 0] = np.minimum(1, ink.limit / np.maximum(k, 1e-6))
        keep[:, 1:] = np.clip((ink.limit - k) / np.maximum(cmy, 1e-6), 0, 1)[:, None]
        normal, under = thin(normal, keep), thin(under, keep)
    return normal, under, full


def per_pixel(shares, ink=ALL, rich_black=True):
    """(n, 4, 3) shares -> (n, 4) drops a pixel on average that K, C, M and Y print."""
    normal, under, full = apply(shares, ink, rich_black)
    return (1 - full[:, None]) * drops(normal) + full[:, None] * drops(under)
