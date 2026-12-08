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
    choices: tuple = ()  # names of the values 0, 1, 2, ... as the vendor tool shows them

    def value(self, blocks):
        payload = blocks.get(self.sub)
        if payload is None or self.offset + struct.calcsize(self.fmt) > len(payload):
            return None
        raw = struct.unpack_from(self.fmt, payload, self.offset)[0]
        if 0 <= raw < len(self.choices):
            return self.choices[raw]
        return raw * self.scale if self.scale != 1 else raw


MEDIA = ("DYE", "ECO", "Photo", "Film", "PVC", "Others")
PASSES = (2, 3, 4, 6, 8)


def _coefficients():
    """VERTI-AXIS COEFFICIENT per PRINT MEDIA and PASS NUM (answer to 0x30, from offset 18)."""
    yield Field("step_1pass", "COEFFICIENT 1PASS:", "Paper", 0x30, 18)
    for m, media in enumerate(MEDIA):
        for p, passes in enumerate(PASSES):
            yield Field(f"step_{media.lower()}_{passes}pass", f"COEFFICIENT {media} {passes}PASS:", "Paper",
                        0x30, 20 + 10 * m + 2 * p)


# Where each value is: docs/board-parameters.md. PRT ORIGIN (1/180 inch on the board) is shown in
# mm. It is the vendor tool's PRT ORIGIN (behind its password); the origin on the printer's panel
# showed about the same, but changing it there changed neither this value nor the prints (2026-12-07).
FIELDS = (
    Field("prt_origin", "PRT ORIGIN:", "Print setup", 0x31, 16, unit="mm", scale=25.4 / 180),
    Field("print_offset", "PRINT OFFSET:", "Print setup", 0x30, 80, unit="mm"),
    Field("feather_mode", "FEATHER MODE:", "Print setup", 0x30, 84, "<B",
          choices=("MODE1", "MODE2", "MODE3", "MODE4", "MODE5", "MODE6")),
    Field("feather_depth", "FEATHER DEPTH:", "Print setup", 0x30, 85, "<B", unit="%"),
    Field("bar_margin", "MARGIN:", "Print setup", 0x30, 90, "<B", unit="mm"),
    Field("bar_width", "WIDTH:", "Print setup", 0x30, 91, "<B", unit="mm"),
    Field("config1", "CONFIG1:", "Print setup", 0x30, 82),
    Field("config2", "CONFIG2:", "Print setup", 0x31, 12),
    Field("print_media", "PRINT MEDIA:", "Paper", 0x30, 86, "<B", choices=MEDIA),
    Field("step_pulse", "PULSES:", "Paper", 0x30, 8, "<I"),
    *_coefficients(),
    Field("bidir_high", "BI-DIR HIGH:", "Alignment", 0x31, 20, "<B"),
    Field("bidir_mid", "BI-DIR MID:", "Alignment", 0x31, 21, "<B"),
    Field("bidir_low", "BI-DIR LOW:", "Alignment", 0x31, 22, "<B"),
    *(Field(f"ink_{name.lower()}", f"{name}:", "Others", 0x31, 34 + i, "<B")
      for i, name in enumerate(("K1", "Y1", "M2", "M1", "C2", "C1"))),
    Field("config", "CONFIG:", "Others", 0x31, 72),
)


# What the printer's own panel does (vendor's "C7 control panel menu instructions", chapters 4 and 5);
# xhgcal points there instead of rebuilding it.
PANEL = {
    "Maintenance": "Nozzle check and cleaning are on the printer's panel: OPERATION, then PRINT NOZZLE or "
                   "CLEANING (automatic, or pump, wipe and nozzle clean by hand).",
    "Station": "Cap, wipe and spit settings are on the printer's panel: SETUP, then STATION SETUP.",
    "Machine": "Machine settings are on the printer's panel: SETUP, then SYSTEM SETUP (MACHINE SET: hold the "
               "right key and press confirm; set by the factory).",
}


def field(key):
    return next(f for f in FIELDS if f.key == key)


# BI-DIR SAVE of the vendor tool (captures of 2026-12-06 and 2026-12-07): query 0x47 with the bytes
# 01, value, 00, speed from payload offset 7. Speed 0 is HIGH, 1 is MID; LOW was never written.
BIDIR_SPEEDS = {"HIGH": 0, "MID": 1}
BIDIR_FIELDS = {"HIGH": "bidir_high", "MID": "bidir_mid", "LOW": "bidir_low"}
IDLE = ("The board refused the setting: put the printer's panel on the IDLE screen (press cancel until "
        "IDLE shows) and try again.")


class NotIdle(Exception):
    """The board refuses settings while its panel is not on the IDLE screen."""


def save_bidir(sender, speed, value, timeout=30):
    """Write BI-DIR for a speed, as the vendor tool's SAVE does."""
    if speed not in BIDIR_SPEEDS or not 0 <= value <= 255:
        raise ValueError(f"BI-DIR {speed} {value} cannot be written")
    payload = P.query_payload(0x47)[:7] + bytes([1, value, 0, BIDIR_SPEEDS[speed]])
    try:
        sender.query(payload, timeout=timeout)
    except P.Refused as e:
        raise NotIdle(IDLE) from e


def firmware(blocks):
    """The firmware versions as the vendor tool shows them, from the answer to 0x31."""
    payload = blocks.get(0x31)
    if payload is None or len(payload) < 82:
        return ""
    main, car = payload[74:78], payload[78:82]
    return f"M:{main[0]}.{main[1]}.{main[2]}{chr(main[3])} C:{car[0]}.{car[1]}.{car[2]}{chr(car[3])}"


def read_blocks(sender, reads=READS, wait_busy=None, timeout=120):
    """{sub-command: answer payload} for every read."""
    return {sub: sender.query(P.query_payload(sub, args), timeout=timeout, wait_busy=wait_busy).payload
            for sub, args in reads}


LOG_ANSWERS = 600       # the board's log is a ring buffer of 48,000 bytes, 80 per answer to 0x4b


def read_log(sender, answers=LOG_ANSWERS, timeout=120):
    """The board's log as text (the vendor tool's GET INFO); GBK, with CRLF line ends on the board.
    A log shorter than the buffer is read round and round: reading stops where it starts again."""
    raw = b""
    for _ in range(answers):
        raw += sender.query(P.query_payload(0x4b), timeout=timeout).payload[8:88]
        again = raw.find(raw[:80], 1)
        if again > 0:
            raw = raw[:again]
            break
    return raw.replace(b"\0", b"").decode("gbk", errors="replace").replace("\r\n", "\n")


def by_group(blocks, fields=None):
    """{group: [(field, value or None)]} for every group, in GROUPS order."""
    out = {g: [] for g in GROUPS}
    for f in (FIELDS if fields is None else fields):
        out[f.group].append((f, f.value(blocks)))
    return out


def words(payload, start=8):
    """(offset, value) of every u16 after the answer's status words."""
    return [(o, struct.unpack_from("<H", payload, o)[0]) for o in range(start, len(payload) - 1, 2)]
