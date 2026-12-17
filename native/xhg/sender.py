# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Gert Pellin
"""Send a job to the board, the way the vendor software does it.

The transport only needs write(bytes) and read() -> 128 bytes; that makes the
logic testable against recorded captures without a printer.
"""
import struct
import time

from . import protocol as P

BUSY_DELAY = 0.3          # the vendor software waits 300 ms before resending a pass
REFUSED_DELAY = 1.0       # our own choice: how often to ask again while a query is refused
PREPARE_POLL = 0.02
PREPARE_TIMEOUT = 300.0   # the board may home the carriage or warm up first
PASS_TIMEOUT = 900.0      # how long one pass may stay "buffer full"
JOB_ORIGIN = 410          # PRT ORIGIN (1/180 inch) the converter's positions and the recorded jobs were made for


def board_origin(payload):
    """PRT ORIGIN from the board's answer to query 0x35, or None."""
    if len(payload) < 24:
        return None
    origin = struct.unpack_from("<H", payload, 22)[0]
    return origin or None


def shift_pass(command, shift):
    """The OP_PASS payload with its carriage positions (u16 at 46, 48, 50) moved by shift."""
    if not shift:
        return command
    out = bytearray(command)
    for offset in (46, 48, 50):
        value = struct.unpack_from("<H", out, offset)[0]
        if value:
            value += shift
            if not 0 < value <= 0xFFFF:
                raise P.ProtocolError(f"PRT ORIGIN moves the print off the carriage's range ({value})")
            struct.pack_into("<H", out, offset, value)
    return bytes(out)


def board_coefficient(payload):
    """COEFFICIENT (paper feed for the job's number of passes) from the board's answer to
    query 0x35, or None."""
    if len(payload) < 10:
        return None
    return struct.unpack_from("<H", payload, 8)[0] or None


def job_ydpi(query):
    """The vertical resolution in a job's 0x35 query, or None."""
    if len(query) < 20:
        return None
    return struct.unpack_from("<H", query, 18)[0] or None


def restep_coefficient(ydpi, coefficient):
    """The board's COEFFICIENT if the motor steps of the passes must be computed for it, else None.

    Only resolutions with a COEFFICIENT assumed here (P.JOB_COEFFICIENT) are recomputed, so the
    calibration tool's jobs (180 dpi) keep their steps.
    """
    assumed = P.JOB_COEFFICIENT.get(ydpi)
    return coefficient if assumed and coefficient and coefficient != assumed else None


def restep_pass(command, ydpi, coefficient):
    """The OP_PASS payload with the motor steps of its feed (u32 at 36) for coefficient, if any."""
    feed = struct.unpack_from("<I", command, 32)[0]
    if coefficient is None or not feed:
        return command
    out = bytearray(command)
    struct.pack_into("<I", out, 36, P.feed_steps(feed, ydpi, coefficient, P.regular_feed(ydpi // 180)))
    return bytes(out)


class Sender:
    def __init__(self, transport, sleep=time.sleep, clock=time.monotonic, seq=1):
        # MainTop starts every job at sequence number 1; the calibration tool
        # keeps counting within one session. The board accepts both.
        self.t = transport
        self.sleep = sleep
        self.clock = clock
        self.seq = seq

    # -- low level ---------------------------------------------------------
    def _command(self, payload):
        self.t.write(P.command(self.seq, payload))
        self.seq += 1

    def _reply(self):
        return P.Reply(self.t.read())

    def query(self, payload, timeout=60.0, wait_busy=None):
        """Send an OP_QUERY and return its reply.

        Seen in captures: a busy board first answers with empty replies (op 0),
        which the vendor software reads away; an answer with ok == 2 makes it ask
        again.

        An answer with ok == 0 is a refusal. The board refuses the hello (0x30)
        for a short while after power-up and right after a job. With wait_busy
        set, the query is asked again every second until the timeout, and
        wait_busy(reply) is called for every refusal.
        """
        sub = payload[6]
        deadline = self.clock() + timeout
        while True:
            self._command(payload)
            while True:
                r = self._reply()
                if r.op != 0:
                    break
                if self.clock() > deadline:
                    raise TimeoutError(f"no answer to query {sub:#x}")
                self.sleep(PREPARE_POLL)
            if r.op != sub:
                raise P.ProtocolError(f"query {sub:#x} was answered with {r}")
            if r.ok == 1:
                return r
            if r.ok == 0 and wait_busy is not None:
                if self.clock() > deadline:
                    raise TimeoutError(f"query {sub:#x} still refused after {timeout:.0f} s: {r}")
                wait_busy(r)
                self.sleep(REFUSED_DELAY)
                continue
            if r.ok != 2 or self.clock() > deadline:
                raise P.Refused(f"query {sub:#x} refused: {r}", r)
            self.sleep(BUSY_DELAY)

    # -- a whole job ---------------------------------------------------------
    def run(self, job, progress=None):
        # MainTop puts the board's PRT ORIGIN into every pass and computes its motor steps from the
        # board's COEFFICIENT; jobs made here assume JOB_ORIGIN and P.JOB_COEFFICIENT, so the passes
        # follow the board where it differs (the answer to 0x35 reports both).
        shift, ydpi, coefficient = 0, None, None
        for payload in job.setup:
            r = self.query(payload)
            if payload[6] == 0x35:
                if board_origin(r.payload):
                    shift = board_origin(r.payload) - JOB_ORIGIN
                ydpi = job_ydpi(payload)
                coefficient = restep_coefficient(ydpi, board_coefficient(r.payload))
        self.shift = shift

        self._command(job.prepare)
        deadline = self.clock() + PREPARE_TIMEOUT
        while True:
            r = self._reply()
            if r.op == P.OP_PREPARE and r.ok == 1:
                break
            if r.op not in (0, P.OP_PREPARE):
                raise P.ProtocolError(f"unexpected answer while preparing: {r}")
            if self.clock() > deadline:
                raise TimeoutError("the printer did not get ready")
            self.sleep(PREPARE_POLL)

        self._command(job.start)
        r = self._reply()
        if r.op != P.OP_START or r.ok != 1:
            raise P.ProtocolError(f"start refused: {r}")

        total = len(job.passes) if hasattr(job.passes, "__len__") else None
        for i, (command, data) in enumerate(job.passes):
            command = restep_pass(shift_pass(command, shift), ydpi, coefficient)
            number, _ = P.pass_fields(command)
            deadline = self.clock() + PASS_TIMEOUT
            while True:
                self._command(command)
                if data:
                    for transfer in P.data_transfers(self.seq, data):
                        self.t.write(transfer)
                    self.seq += 1
                r = self._reply()
                if r.op != P.OP_PASS:
                    raise P.ProtocolError(f"unexpected answer to pass {number}: {r}")
                if r.ok == 1 and r.received == number:
                    break
                if r.ok != 0:
                    raise P.ProtocolError(f"pass {number} refused: {r}")
                if self.clock() > deadline:
                    raise TimeoutError(f"the printer did not accept pass {number}")
                self.sleep(BUSY_DELAY)          # buffer full: send the pass again
            if progress:
                progress(i + 1, total)

        self._command(job.end)
        r = self._reply()
        if r.op != P.OP_END or r.ok != 1:
            raise P.ProtocolError(f"end of job refused: {r}")
