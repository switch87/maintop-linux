# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Gert Pellin
"""Read the capture_*.bin files of ezusbwine.sys and cut them into print jobs."""
import mmap
import struct
from datetime import datetime, timedelta, timezone

from . import protocol as P
from .jobfile import Job

RECORD = struct.Struct("<4sIqIIIIIi")  # magic, seq, time, ioctl, pipe, endpoint, requested, actual, status
WRITE_IOCTLS = {0x222051, 0x22200D}
READ_IOCTLS = {0x22204E, 0x222012}
GAP = 10.0   # seconds of silence that separate unrelated commands


def records(path):
    """Yield (kind, time, data) for each USB transfer; kind is 'W', 'R' or 'other'."""
    with open(path, "rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as m:
        pos = 0
        while pos + RECORD.size <= len(m):
            magic, _, t, ioctl, _, _, _, actual, _ = RECORD.unpack_from(m, pos)
            if magic != b"EZC1":
                raise ValueError(f"{path}: bad record at offset {pos}")
            start = pos + RECORD.size
            kind = "W" if ioctl in WRITE_IOCTLS else "R" if ioctl in READ_IOCTLS else "other"
            when = datetime(1601, 1, 1, tzinfo=timezone.utc) + timedelta(microseconds=t // 10)
            yield kind, when.astimezone(), bytes(m[start:start + actual])
            pos = start + actual


def packets(transfer):
    """Split a data transfer into (header, payload) pairs; packets start every 8192 bytes."""
    for pos in range(0, len(transfer), P.PACKET_SIZE):
        head = transfer[pos:pos + P.HEADER_SIZE]
        if not head.startswith(P.MAGIC + P.TAG_DATA):
            raise P.ProtocolError(f"no data header at offset {pos}")
        if P.checksum(head[:30]) != struct.unpack_from("<H", head, 30)[0]:
            raise P.ProtocolError(f"data header checksum wrong at offset {pos}")
        words = struct.unpack_from("<H", head, 22)[0] + 1
        yield head, transfer[pos + P.HEADER_SIZE:pos + P.HEADER_SIZE + 2 * words]


class CapturedJob:
    def __init__(self, when):
        self.when = when
        self.setup, self.prepare, self.start, self.end = [], None, None, None
        self.passes = {}         # number -> data
        self.commands = {}       # number -> OP_PASS payload
        self.order = []
        self.resends = 0
        self.events = []         # ('W'|'R', bytes) from the first setup command to the end reply

    def job(self, source):
        return Job(self.setup, self.prepare, self.start,
                   [(self.commands[n], self.passes[n]) for n in self.order], self.end, source)


def jobs(path, keep_events=False):
    """Yield CapturedJob for every complete job (setup .. OP_END reply) in a capture."""
    pending, pending_events = [], []
    job = None
    last_t = None
    want = None          # (number, size, buffer) while collecting pass data
    for kind, when, data in records(path):
        t = when.timestamp()
        if last_t is not None and t - last_t > GAP and job is None:
            pending, pending_events = [], []
        last_t = t
        if kind == "other":
            continue
        if kind == "R":
            if job is not None:
                if keep_events:
                    job.events.append(("R", data))
                if job.end is not None:
                    yield job
                    job = None
            else:
                if keep_events:
                    pending_events.append(("R", data))
                # "ask again" (ok == 2): the next query is a retry, not a new one
                if pending and len(data) == P.CMD_SIZE:
                    r = P.Reply(data)
                    if r.op == pending[-1][6] and r.ok == 2:
                        pending.pop()
            continue
        # host write
        if data.startswith(P.MAGIC + P.TAG_DATA):
            if job is None or want is None:
                raise P.ProtocolError("print data outside a pass")
            for _, payload in packets(data):
                want[2].extend(payload)
            if keep_events:
                job.events.append(("W", data))
            if len(want[2]) >= want[1]:
                number, _, buf = want
                if number in job.passes:
                    if job.passes[number] != bytes(buf):
                        raise P.ProtocolError(f"pass {number} was resent with other data")
                    job.resends += 1
                else:
                    job.passes[number] = bytes(buf)
                    job.order.append(number)
                want = None
            continue
        if not data.startswith(P.MAGIC + P.TAG_CMD) or len(data) != P.CMD_SIZE:
            continue
        payload = data[P.HEADER_SIZE:P.HEADER_SIZE + P.CMD_PAYLOAD]
        if P.trailer(data[:126]) != struct.unpack_from("<H", data, 126)[0]:
            raise P.ProtocolError("command with a wrong trailer")
        op = payload[0]
        if job is None:
            if op == P.OP_QUERY:
                pending.append(payload)
                if keep_events:
                    pending_events.append(("W", data))
                continue
            if op != P.OP_PREPARE:
                continue          # stray command outside a job
            job = CapturedJob(when)
            job.setup = pending
            if keep_events:
                # keep only the events that belong to the setup commands
                job.events = _trim_setup_events(pending_events)
            pending, pending_events = [], []
        if keep_events:
            job.events.append(("W", data))
        if op == P.OP_PREPARE:
            job.prepare = payload
        elif op == P.OP_START:
            job.start = payload
        elif op == P.OP_PASS:
            number, size = P.pass_fields(payload)
            if number in job.commands and job.commands[number] != payload:
                raise P.ProtocolError(f"pass {number} was resent with other parameters")
            job.commands[number] = payload
            if size == 0:
                if number in job.passes:
                    job.resends += 1
                else:
                    job.passes[number] = b""
                    job.order.append(number)
            else:
                want = (number, size, bytearray())
        elif op == P.OP_END:
            job.end = payload
        elif op == P.OP_QUERY:
            raise P.ProtocolError("query in the middle of a job")
        else:
            raise P.ProtocolError(f"unknown opcode {op}")


def _trim_setup_events(events):
    """Setup = the queries with their replies; drop replies that came before the first query."""
    while events and events[0][0] == "R":
        events.pop(0)
    return events


def commands(path):
    """Yield (time, payload, reply payload or None) for every command in a capture (not print
    data). Empty replies (op 0, the board is busy) are skipped."""
    pending = None
    for kind, when, data in records(path):
        if len(data) != P.CMD_SIZE or not data.startswith(P.MAGIC + P.TAG_CMD):
            continue
        payload = data[P.HEADER_SIZE:P.HEADER_SIZE + P.CMD_PAYLOAD]
        if kind == "W":
            if pending:
                yield pending + (None,)
            pending = (when, payload)
        elif kind == "R" and pending and struct.unpack_from("<H", payload, 0)[0] != 0:
            yield pending + (payload,)
            pending = None
    if pending:
        yield pending + (None,)
