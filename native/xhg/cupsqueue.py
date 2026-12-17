# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Gert Pellin
"""The CUPS queue XP600: its PPD with the media in it, and how to put that in the queue.

The print dialog takes the list of media from the PPD; their settings stay in media.json,
which the filter reads for every job. So the queue changes only when a name does."""
import os
import re
import shutil
import subprocess
import tempfile

from . import media

QUEUE = "XP600"
PPD = os.path.join(os.path.dirname(os.path.realpath(__file__)), "..", "..", "cups", "xp600-maintop-linux.ppd")
PAGE = ("PageSize", "PageRegion", "ImageableArea", "PaperDimension")       # have one default together


def options():
    """{option: (choices, default)} of the queue, as lpoptions lists them; {} without a queue."""
    if shutil.which("lpoptions") is None:
        return {}
    # without a home folder: lpoptions would mix in the user's own defaults
    text = subprocess.run(["lpoptions", "-p", QUEUE, "-l"], capture_output=True, text=True,
                          env={**os.environ, "HOME": "/nonexistent"}).stdout
    found = {}
    for option, choices in re.findall(r"^(\w+)/.*?: (.*)$", text, re.M):
        choices = choices.split()
        default = next((c[1:] for c in choices if c.startswith("*")), None)
        found[option] = [c.lstrip("*") for c in choices], default
    return found


def ppd(known, now=None):
    """The PPD with these media. CUPS forgets the queue's defaults when it gets a PPD, so the
    defaults in `now` (see options()) go into it, if they still exist. A queue from before
    the media had other choices: its ink options start again from the medium."""
    with open(PPD, encoding="latin-1") as f:
        text = media.ppd(f.read(), known)
    now = now or {}
    for option, (_, default) in now.items():
        if option.startswith("XHG") and "XHGMedium" not in now:
            continue
        if default and re.search(rf"^\*{option} {re.escape(default)}/", text, re.M):
            for name in PAGE if option == "PageSize" else (option,):
                text = re.sub(rf"^(\*Default{name}: ).*$", lambda m: m.group(1) + default, text, flags=re.M)
    return text


def save_ppd(known, file):
    with open(file, "w", encoding="latin-1", errors="replace") as f:
        f.write(ppd(known, options()))


def update(known):
    """Put the names of the media in the print dialog; False if they were there. Only the
    administrator may change a queue, so pkexec asks for the password when the names differ."""
    now = options()
    if "XHGMedium" not in now:
        raise RuntimeError("install the print queue first: sudo cups/install.sh")
    if set(now["XHGMedium"][0]) == {m.slug for m in [media.STANDARD, *known]}:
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
