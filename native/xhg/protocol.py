# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Gert Pellin
"""Packet format of the XHG board (USB 2408:0003), as observed in USB captures.

Every packet starts with a 32-byte header:

  0..11   magic           cd ab 38 ec 2b b9 ae 7c 99 98 f0 c2
  12..15  tag             35 dc aa 0b (command/reply) or 35 dc b5 85 (print data)
  16      type            0x08 command/reply; 0x01/0x04/0x02 first/middle/last data packet
  17      0xf0
  30..31  checksum        sum of the 15 little-endian 16-bit words in bytes 0..29

Commands and replies are 128 bytes: header + 94 bytes payload + a 16-bit trailer
that is the sum of the 63 little-endian words in bytes 0..125.
Print data for one pass is cut into packets of at most 8192 bytes:
header + up to 8128 bytes payload (+ 32 zero bytes when the payload is full),
and sent as USB transfers of up to 7 packets.
"""
import struct

MAGIC = bytes.fromhex("cdab38ec2bb9ae7c9998f0c2")
TAG_CMD = bytes.fromhex("35dcaa0b")
TAG_DATA = bytes.fromhex("35dcb585")
HEADER_SIZE = 32
CMD_SIZE = 128
CMD_PAYLOAD = CMD_SIZE - HEADER_SIZE - 2    # 94; the last 2 bytes are the trailer
CMD_WORDS = (CMD_SIZE - HEADER_SIZE) // 2 - 1   # 0x2f, "words minus one"
PACKET_SIZE = 8192
PACKET_PAYLOAD = PACKET_SIZE - 2 * HEADER_SIZE   # 8128
PACKETS_PER_TRANSFER = 7

TYPE_CMD = 0x08
TYPE_FIRST, TYPE_MIDDLE, TYPE_LAST = 0x01, 0x04, 0x02

# Opcodes (first 16-bit word of a command payload)
OP_QUERY = 1      # sub-command in payload[6:8]: 0x30 hello, 0x31/0x32/0x45 queries, 0x35 job setup
OP_PREPARE = 2    # board answers "not ready" (op 0) until it is ready
OP_START = 3
OP_PASS = 4       # announces pass number + byte count; the pass data follows
OP_END = 9

CONST = 0x8631    # payload[2:4] of every command seen so far

# Paper feed. The board answers the job's 0x35 query with a COEFFICIENT: the paper advance in
# 0.1 mm per VERTI_PULSES motor pulses, for the job's number of passes.
VERTI_PULSES = 409600     # the board's VERTI-AXIS PULSES
# The COEFFICIENT jobs made here assume per vertical resolution (3 passes at 540 dpi, 4, 6 and 8
# at 720, 1080 and 1440): this board's Photo media table, assumed as sender.JOB_ORIGIN is.
JOB_COEFFICIENT = {540: 5645, 720: 8070, 1080: 8070, 1440: 8070}


class ProtocolError(Exception):
    pass


class Refused(ProtocolError):
    """The board did not accept a query (ok 0, or still busy when the time was up)."""

    def __init__(self, message, reply):
        super().__init__(message)
        self.reply = reply


def checksum(first30: bytes) -> int:
    return sum(struct.unpack_from("<15H", first30)) & 0xFFFF


def _finish(head30: bytes) -> bytes:
    assert len(head30) == 30
    return head30 + struct.pack("<H", checksum(head30))


def trailer(first126: bytes) -> int:
    return sum(struct.unpack_from("<63H", first126)) & 0xFFFF


def command(seq: int, payload: bytes) -> bytes:
    """A 128-byte command with sequence number seq."""
    if len(payload) > CMD_PAYLOAD:
        raise ValueError(f"command payload longer than {CMD_PAYLOAD} bytes")
    head = MAGIC + TAG_CMD + bytes([TYPE_CMD, 0xF0]) + struct.pack(
        "<IHHHH", seq, CMD_WORDS, 1, 0, CMD_WORDS)
    body = _finish(head) + payload.ljust(CMD_PAYLOAD, b"\0")
    return body + struct.pack("<H", trailer(body))


def pass_fields(payload: bytes):
    """(number, size) from an OP_PASS payload.

    The rest of the payload describes the pass: u32 at 32 the paper feed in
    lines of the picture, u32 at 36 the same feed in motor steps (feed_steps),
    u16 at 46 the carriage position where the data starts (1/180 inch), byte 56
    the direction. Not certain yet: u16 at 44 and 54 (speed?), u16 at 48/50
    (carriage positions; 46 equals 50 of the previous pass).
    """
    if payload[0] != OP_PASS:
        raise ProtocolError("not a pass command")
    return struct.unpack_from("<H", payload, 28)[0], struct.unpack_from("<I", payload, 8)[0]


def regular_feed(pitch, feather_depth=60):
    """Lines of a regular paper feed with `pitch` passes per band, by MainTop's driver: a FEATHER
    DEPTH of 60 % makes 72 of the 180 nozzles overlap (60 % of 120), and the feed is the largest
    multiple of the pitch in the other nozzles, less one line: 107 at 3, 4 and 6 passes, 103 at 8."""
    return (180 - feather_depth * 120 // 100) // pitch * pitch - 1


def _steps(lines, per_line):
    """Motor steps of `lines`: cut to a whole number, plus one from a fraction of 0.6 on."""
    steps = lines * per_line
    return int(steps) + (1 if steps - int(steps) >= 0.6 else 0)


def feed_steps(lines, ydpi, coefficient, regular):
    """Motor steps (u32 at 36 of the pass command) of a paper feed of `lines` at ydpi, as MainTop
    computes them from the board's COEFFICIENT: each regular feed in a longer feed counts the
    steps of one regular feed, and what is left over is rounded the same way."""
    # pulses per line; a metre is 10000 tenths of a mm and 39.37008 inches
    per_line = VERTI_PULSES * 10000 / (coefficient * ydpi * 39.37008)
    whole, rest = divmod(lines, regular)
    return whole * _steps(regular, per_line) + _steps(rest, per_line)


def data_transfers(seq: int, data: bytes):
    """Cut the print data of one pass into packets and group them into USB transfers."""
    if not data:
        return []
    if len(data) % 2:
        raise ValueError("pass data must have an even length")
    chunks = [data[i:i + PACKET_PAYLOAD] for i in range(0, len(data), PACKET_PAYLOAD)]
    if len(chunks) < 2:
        # Never seen in a capture: every pass had a first and a last packet.
        raise ProtocolError("a pass of a single packet has never been observed")
    words = len(data) // 2
    packets = []
    for i, chunk in enumerate(chunks):
        kind = TYPE_FIRST if i == 0 else TYPE_LAST if i == len(chunks) - 1 else TYPE_MIDDLE
        head = MAGIC + TAG_DATA + bytes([kind, 0xF0]) + struct.pack(
            "<HHHHHH", seq & 0xFFFF, i, len(chunk) // 2 - 1, len(chunks), words >> 16, words & 0xFFFF)
        packets.append(_finish(head) + chunk)
    # Every packet is padded to 8192 bytes, except the last one when it does not
    # fill up a transfer of 7 packets (that is what the vendor software sends).
    full = len(packets) % PACKETS_PER_TRANSFER == 0
    for i in range(len(packets)):
        if i < len(packets) - 1 or full:
            packets[i] = packets[i].ljust(PACKET_SIZE, b"\0")
    return [b"".join(packets[i:i + PACKETS_PER_TRANSFER])
            for i in range(0, len(packets), PACKETS_PER_TRANSFER)]


def normalise(transfer: bytes) -> bytes:
    """Zero what follows the payload of each data packet.

    The vendor software pads with stale buffer contents; the board only reads
    the payload length that the header gives.
    """
    if not transfer.startswith(MAGIC + TAG_DATA):
        return transfer
    out = bytearray(transfer)
    for off in range(0, len(out), PACKET_SIZE):
        words = struct.unpack_from("<H", out, off + 22)[0] + 1
        end = min(off + PACKET_SIZE, len(out))
        out[off + HEADER_SIZE + 2 * words:end] = bytes(end - off - HEADER_SIZE - 2 * words)
    return bytes(out)


class Reply:
    """A 128-byte answer from the board."""

    def __init__(self, raw: bytes):
        if len(raw) != CMD_SIZE or not raw.startswith(MAGIC + TAG_CMD):
            raise ProtocolError(f"not a reply: {raw[:20].hex(' ')}")
        if checksum(raw[:30]) != struct.unpack_from("<H", raw, 30)[0]:
            raise ProtocolError("reply checksum is wrong")
        self.raw = raw
        self.seq = struct.unpack_from("<I", raw, 18)[0]
        self.payload = raw[HEADER_SIZE:HEADER_SIZE + CMD_PAYLOAD]
        # not enforced: one of ~1700 recorded replies had a different trailer
        self.trailer_ok = trailer(raw[:126]) == struct.unpack_from("<H", raw, 126)[0]
        (self.op, self.ok, self.f4, self.state,
         self.received, self.done) = struct.unpack_from("<6H", self.payload, 0)

    def __repr__(self):
        return f"Reply(op={self.op:#x} ok={self.ok} state={self.state:#x} {self.payload[:14].hex(' ')})"


def query_payload(sub: int, args: bytes = b"") -> bytes:
    """Payload of an OP_QUERY command, as the calibration tool builds it."""
    return struct.pack("<HHH", OP_QUERY, CONST, 0x0648) + struct.pack("<H", sub) + args
