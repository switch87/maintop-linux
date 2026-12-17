# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Gert Pellin
"""The CUPS queue XP600: its PPD with the media in it, and how to put that in the queue.

The print dialog takes the list of media from the PPD; their settings stay in media.json,
which the filter reads for every job. So the queue changes only when a name does."""
import ctypes
import os
import re
import shutil
import subprocess
import tempfile

from . import media

QUEUE = "XP600"
PPD = os.path.join(os.path.dirname(os.path.realpath(__file__)), "..", "..", "cups", "xp600-maintop-linux.ppd")


def current():
    """The text of the queue's PPD as CUPS has it, or "" without a queue. Through libcups:
    lpoptions mixes in the user's own defaults and does not tell a custom page size."""
    try:
        cups = ctypes.CDLL("libcups.so.2")
    except OSError:
        return ""
    cups.cupsGetPPD.restype = ctypes.c_char_p
    file = cups.cupsGetPPD(QUEUE.encode())                   # a temporary copy
    if not file:
        return ""
    try:
        with open(file, encoding="latin-1") as f:
            return f.read()
    finally:
        os.unlink(file)


def names(text):
    """The media in a PPD, as words for CUPS."""
    return set(re.findall(r"^\*XHGMedium (\S+)/", text, re.M))


def ppd(known, now=""):
    """The PPD with these media. CUPS forgets the queue's defaults when it gets a PPD, so the
    defaults in `now`, the queue's PPD, go into it if they still exist. A queue from before
    the media had other choices: its ink options start again from the medium."""
    with open(PPD, encoding="latin-1") as f:
        text = media.ppd(f.read(), known)
    for option, default in re.findall(r"^\*Default(\w+):[ \t]*(\S+)", now, re.M):
        if option.startswith("XHG") and not names(now):
            continue
        if (re.search(rf"^\*{option} {re.escape(default)}[/:]", text, re.M)
                or option == "PageSize" and default.startswith("Custom.")):
            text = re.sub(rf"^(\*Default{option}: ).*$", lambda m: m.group(1) + default, text, flags=re.M)
    return text


def save_ppd(known, file):
    with open(file, "w", encoding="latin-1", errors="replace") as f:
        f.write(ppd(known, current()))


def update(known):
    """Put the names of the media in the print dialog; False if they were there. Only the
    administrator may change a queue, so pkexec asks for the password when the names differ."""
    now = names(current())
    if not now:
        raise RuntimeError("install the print queue first: sudo cups/install.sh")
    if now == {m.slug for m in [media.STANDARD, *known]}:
        return False
    with tempfile.TemporaryDirectory(prefix="xhg-") as folder:
        file = os.path.join(folder, "xp600.ppd")
        save_ppd(known, file)
        done = subprocess.run(["pkexec", shutil.which("lpadmin") or "/usr/sbin/lpadmin", "-p", QUEUE, "-P", file],
                              capture_output=True, text=True)
    if done.returncode in (126, 127):                   # pkexec: cancelled, or not allowed
        raise RuntimeError("no permission to change the print queue")
    if done.returncode:
        raise RuntimeError(done.stderr.strip().splitlines()[-1] if done.stderr.strip() else "lpadmin failed")
    return True
