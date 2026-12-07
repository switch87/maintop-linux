# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Gert Pellin
"""Compute the next items in a thread while the current one is used (passes are made
while the previous one goes over USB; the USB calls release the interpreter lock)."""
import queue
import threading

_END = object()


class _Failure:
    def __init__(self, error):
        self.error = error


def prefetch(items, depth=8):
    q = queue.Queue(maxsize=depth)

    def work():
        try:
            for item in items:
                q.put(item)
        except BaseException as e:            # handed to the reader below
            q.put(_Failure(e))
            return
        q.put(_END)

    threading.Thread(target=work, daemon=True).start()
    while True:
        item = q.get()
        if item is _END:
            return
        if isinstance(item, _Failure):
            raise item.error
        yield item
