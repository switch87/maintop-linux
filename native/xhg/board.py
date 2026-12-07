# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Gert Pellin
"""The board's parameters: what the vendor's calibration tool reads, decoded.

See docs/board-parameters.md for where each value is and how it was found.
"""
import struct
from dataclasses import dataclass

from . import protocol as P

# (sub-command, arguments) of the read-only queries the calibration tool sends
READS = ((0x30, bytes.fromhex("01001100")), (0x31, b""), (0x32, b""), (0x43, b""), (0x45, b""))
# the tabs of the window, in the vendor tool's order
GROUPS = ("Print setup", "Paper", "Alignment", "Maintenance", "Station", "Machine", "Others")


@dataclass(frozen=True)
class Field:
    key: str            # our name
    label: str          # the vendor tool's label
    group: str          # one of GROUPS
    sub: int            # the query whose answer holds it
    offset: int         # in the answer's payload
    fmt: str = "<H"
    unit: str = ""
    scale: float = 1.0  # shown value = raw value * scale

    def value(self, blocks):
        payload = blocks.get(self.sub)
        if payload is None or self.offset + struct.calcsize(self.fmt) > len(payload):
            return None
        raw = struct.unpack_from(self.fmt, payload, self.offset)[0]
        return raw * self.scale if self.scale != 1 else raw


FIELDS = ()             # filled in task 7 from docs/board-parameters.md


def read_blocks(sender, reads=READS, wait_busy=None, timeout=120):
    """{sub-command: answer payload} for every read."""
    return {sub: sender.query(P.query_payload(sub, args), timeout=timeout, wait_busy=wait_busy).payload
            for sub, args in reads}


def by_group(blocks, fields=None):
    """{group: [(field, value or None)]} for every group, in GROUPS order."""
    out = {g: [] for g in GROUPS}
    for f in (FIELDS if fields is None else fields):
        out[f.group].append((f, f.value(blocks)))
    return out


def words(payload, start=8):
    """(offset, value) of every u16 after the answer's status words."""
    return [(o, struct.unpack_from("<H", payload, o)[0]) for o in range(start, len(payload) - 1, 2)]
