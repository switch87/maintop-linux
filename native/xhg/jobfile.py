# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Gert Pellin
"""A print job in a form the native sender can replay.

File layout: b"XHGJOB01", u32 length of a JSON header, the JSON header, then the
data of all passes back to back (sizes are in the header).

JSON header:
  setup    list of OP_QUERY payloads (hex) sent before the job, one reply each
  prepare  OP_PREPARE payload (hex)
  start    OP_START payload (hex)
  passes   list of {"command": OP_PASS payload (hex), "size": bytes of data}
  end      OP_END payload (hex)
  source   free text: where the job came from
"""
import json
import struct

from . import protocol as P

FILE_MAGIC = b"XHGJOB01"
STREAM_MAGIC = b"XHGSTRM1"
END_OF_PASSES = struct.pack("<II", 0xFFFFFFFF, 0)


class StreamJob:
    """A job whose passes (an iterator) are made, or read, while it is sent."""

    def __init__(self, setup, prepare, start, passes, end, source=""):
        self.setup, self.prepare, self.start = setup, prepare, start
        self.passes, self.end, self.source = passes, end, source


def write_stream(job, f):
    """Write a job as a print stream (b"XHGSTRM1", u32 length of a JSON header with
    setup, prepare, start, end and source, then per pass u32 command length, u32 data
    length, command, data, and an end marker); each pass is flushed as soon as it is made."""
    head = json.dumps({"source": job.source, "setup": [p.hex() for p in job.setup],
                       "prepare": job.prepare.hex(), "start": job.start.hex(),
                       "end": job.end.hex()}).encode()
    f.write(STREAM_MAGIC + struct.pack("<I", len(head)) + head)
    for command, data in job.passes:
        f.write(struct.pack("<II", len(command), len(data)) + command + data)
        f.flush()
    f.write(END_OF_PASSES)
    f.flush()


def _read_exactly(f, n):
    data = b""
    while len(data) < n:
        more = f.read(n - len(data))
        if not more:
            raise ValueError("the print stream ends in the middle of a job")
        data += more
    return data


def read_stream(f):
    """The jobs of a print stream, one by one; a job's passes are read as they arrive."""
    while True:
        magic = f.read(len(STREAM_MAGIC))
        if not magic:
            return
        magic += _read_exactly(f, len(STREAM_MAGIC) - len(magic))
        if magic != STREAM_MAGIC:
            raise ValueError("not a print stream")
        (n,) = struct.unpack("<I", _read_exactly(f, 4))
        head = json.loads(_read_exactly(f, n))

        def passes():
            while True:
                lc, ld = struct.unpack("<II", _read_exactly(f, 8))
                if lc == 0xFFFFFFFF:
                    return
                command = _read_exactly(f, lc)
                yield command, _read_exactly(f, ld) if ld else b""

        rest = passes()
        yield StreamJob([bytes.fromhex(p) for p in head["setup"]], bytes.fromhex(head["prepare"]),
                        bytes.fromhex(head["start"]), rest, bytes.fromhex(head["end"]),
                        head.get("source", ""))
        for _ in rest:              # the reader stopped early: skip the rest of this job
            pass


class Job:
    def __init__(self, setup, prepare, start, passes, end, source=""):
        self.setup = list(setup)          # list of payloads (bytes)
        self.prepare = prepare
        self.start = start
        self.passes = list(passes)        # list of (OP_PASS payload, data)
        self.end = end
        self.source = source
        for command, data in self.passes:
            number, size = P.pass_fields(command)
            if size != len(data):
                raise ValueError(f"pass {number} announces {size} bytes but has {len(data)}")

    @property
    def data_size(self):
        return sum(len(d) for _, d in self.passes)

    def save(self, path):
        head = {
            "source": self.source,
            "setup": [p.hex() for p in self.setup],
            "prepare": self.prepare.hex(),
            "start": self.start.hex(),
            "passes": [{"command": c.hex(), "size": len(d)} for c, d in self.passes],
            "end": self.end.hex(),
        }
        blob = json.dumps(head, indent=1).encode()
        with open(path, "wb") as f:
            f.write(FILE_MAGIC + struct.pack("<I", len(blob)) + blob)
            for _, d in self.passes:
                f.write(d)

    @classmethod
    def load(cls, path):
        with open(path, "rb") as f:
            if f.read(8) != FILE_MAGIC:
                raise ValueError(f"{path} is not a job file")
            (n,) = struct.unpack("<I", f.read(4))
            head = json.loads(f.read(n))
            passes = []
            for p in head["passes"]:
                data = f.read(p["size"])
                if len(data) != p["size"]:
                    raise ValueError(f"{path} is truncated")
                passes.append((bytes.fromhex(p["command"]), data))
            if f.read(1):
                raise ValueError(f"{path} has trailing data")
        return cls([bytes.fromhex(h) for h in head["setup"]], bytes.fromhex(head["prepare"]),
                   bytes.fromhex(head["start"]), passes, bytes.fromhex(head["end"]),
                   head.get("source", ""))
