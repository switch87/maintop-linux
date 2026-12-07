# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Gert Pellin
"""A blue-noise threshold matrix (void and cluster, R. Ulichney 1993), always the same.

generate() returns ranks: an array in which every number 0 .. size*size-1 occurs once;
points with a low rank get ink first, and any set of the lowest ranks is spread evenly.
matrix() turns them into thresholds in (0, 1) and caches them, because generating a
128 x 128 matrix takes a few seconds.
"""
import os

import numpy as np

SIZE = 128
SIGMA = 1.5


def _kernel(size, sigma):
    d = np.minimum(np.arange(size), size - np.arange(size))        # distance on a torus
    return np.exp(-(d[:, None] ** 2 + d[None, :] ** 2) / (2 * sigma ** 2))


def generate(size=SIZE, sigma=SIGMA, seed=1):
    n = size * size
    kernel = _kernel(size, sigma)

    def bump(energy, point, sign):
        energy += sign * np.roll(kernel, point, axis=(0, 1))

    rng = np.random.default_rng(seed)
    pattern = np.zeros((size, size), bool)
    pattern.flat[rng.choice(n, n // 10, replace=False)] = True
    energy = np.real(np.fft.ifft2(np.fft.fft2(pattern.astype(float)) * np.fft.fft2(kernel)))
    for _ in range(10 * n):             # move points from the tightest cluster to the largest void
        cluster = np.unravel_index(np.argmax(np.where(pattern, energy, -np.inf)), energy.shape)
        pattern[cluster] = False
        bump(energy, cluster, -1)
        void = np.unravel_index(np.argmin(np.where(pattern, np.inf, energy)), energy.shape)
        pattern[void] = True
        bump(energy, void, +1)
        if void == cluster:
            break
    ranks = np.zeros((size, size), np.int32)
    ones = int(pattern.sum())
    p, e = pattern.copy(), energy.copy()
    for rank in range(ones - 1, -1, -1):          # take points away, tightest first
        point = np.unravel_index(np.argmax(np.where(p, e, -np.inf)), e.shape)
        p[point] = False
        bump(e, point, -1)
        ranks[point] = rank
    p, e = pattern.copy(), energy.copy()
    for rank in range(ones, n):                   # add points in the largest voids
        point = np.unravel_index(np.argmin(np.where(p, np.inf, e)), e.shape)
        p[point] = True
        bump(e, point, +1)
        ranks[point] = rank
    return ranks


def default_cache_dir():
    base = os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache")
    return os.path.join(base, "maintop-linux")


def matrix(size=SIZE, cache_dir=None):
    """Thresholds in (0, 1) as a (size, size) float32 array."""
    path = os.path.join(cache_dir or default_cache_dir(), f"bluenoise-{size}.npy")
    if os.path.exists(path):
        ranks = np.load(path)
    else:
        ranks = generate(size)
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            np.save(path, ranks)
        except OSError:
            pass            # no cache (for example the CUPS filter as user lp): generate each time
    return ((ranks + 0.5) / (size * size)).astype(np.float32)
