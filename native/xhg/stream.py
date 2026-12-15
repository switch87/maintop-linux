# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Gert Pellin
"""Make or read the next passes in a thread while the current one goes over USB (the USB
calls release the interpreter lock)."""
import collections
import threading

START = 24                       # passes to have before the first one goes to the board
LIMIT = 256 * 1024 * 1024        # bytes of passes to keep ahead (a pass of 1 m wide is 5 MB)

def readahead(passes, start=START, limit=LIMIT):
    """Read passes (command, data) ahead in a thread, up to `limit` bytes of data.

    Returns an iterator over them, but only when `start` passes (or all of them, or `limit`
    bytes) are there; an error before that is raised here, when nothing was sent yet.

    Once a job has started, the board resets itself (it leaves the USB bus and comes back)
    when the next pass takes too long. On 2026-12-15 that stopped all four jobs that were
    made while the computer was compiling a large program; made that way, passes were up to
    13 s late, against 5 s at most on a quiet computer, where every job went through. The
    passes held here are what the board prints in the meantime."""
    ready = threading.Condition()
    held = collections.deque()
    size, full, done, error = 0, False, False, None

    def work():
        nonlocal size, full, done, error
        try:
            for item in passes:
                with ready:
                    full = bool(held) and size + len(item[1]) > limit
                    ready.notify_all()
                    ready.wait_for(lambda: not held or size + len(item[1]) <= limit)
                    held.append(item)
                    size += len(item[1])
                    ready.notify_all()
        except BaseException as e:            # handed to the reader below
            error = e
        with ready:
            done = True
            ready.notify_all()

    def items():
        nonlocal size
        while True:
            with ready:
                ready.wait_for(lambda: held or done)
                if not held:
                    if error is not None:
                        raise error
                    return
                item = held.popleft()
                size -= len(item[1])
                ready.notify_all()
            yield item

    with ready:
        threading.Thread(target=work, daemon=True).start()
        ready.wait_for(lambda: done or full or len(held) >= start)
        if error is not None:
            raise error
    return items()
