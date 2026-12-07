# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Gert Pellin
"""Backups of the board's parameters: every raw answer, so nothing is lost where the meaning is
not known yet, plus the decoded fields for reading. Stored as JSON in folder()."""
import json
import os
import struct
from datetime import datetime
from pathlib import Path

from . import board


def folder():
    base = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    return Path(base) / "maintop-linux" / "board"


def save(blocks, where=None, when=None):
    """Write the answers to where/backup-YYYYmmdd-HHMMSS.json and return the path."""
    when = when or datetime.now()
    where = Path(where or folder())
    where.mkdir(parents=True, exist_ok=True)
    path = where / f"backup-{when:%Y%m%d-%H%M%S}.json"
    data = {"saved": when.isoformat(timespec="seconds"),
            "firmware": board.firmware(blocks),
            "blocks": {f"{sub:#04x}": payload.hex() for sub, payload in sorted(blocks.items())},
            "fields": {f.key: f.value(blocks) for f in board.FIELDS}}
    path.write_text(json.dumps(data, indent=1) + "\n")
    return path


def load(path):
    """The answers saved in a backup, as {sub-command: payload}."""
    data = json.loads(Path(path).read_text())
    return {int(sub, 16): bytes.fromhex(payload) for sub, payload in data["blocks"].items()}


def differences(old, new, fields=None):
    """[(label, old, new)]: the fields that differ, then the raw bytes no field covers (the status
    words at offsets 0 to 7 are left out: they change with the board's state)."""
    fields = board.FIELDS if fields is None else fields
    out, covered = [], set()
    for f in fields:
        size = struct.calcsize(f.fmt)
        covered.update((f.sub, o) for o in range(f.offset, f.offset + size))
        before, after = f.value(old), f.value(new)
        if before != after:
            out.append((f.label, before, after))
    for sub in sorted(set(old) & set(new)):
        a, b = old[sub], new[sub]
        for offset in range(8, min(len(a), len(b))):
            if a[offset] != b[offset] and (sub, offset) not in covered:
                out.append((f"{sub:#04x} offset {offset}", a[offset], b[offset]))
    return out
