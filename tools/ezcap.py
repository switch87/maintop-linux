#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Gert Pellin
"""Read capture_*.bin files written by ezusbwine.sys.

Usage:
  ezcap.py CAPTURE.bin                 overview, one line per record
  ezcap.py CAPTURE.bin -d 50 52        full hex dump of records 50 and 52
  ezcap.py CAPTURE.bin -x OUT_DIR      data of each record to OUT_DIR/NNNN_<kind>_epXX.bin
"""
import argparse
import os
import signal
import struct
import sys
from datetime import datetime, timedelta, timezone

HEADER = struct.Struct("<4sIqIIIIIi")   # magic, seq, time, ioctl, pipe, endpoint, requested, actual, status
IOCTL_NAMES = {
    0x222051: "WRITE",
    0x22204E: "READ",
    0x22200D: "WRITE",
    0x222012: "READ",
    0x222044: "STRING",
    0x222031: "RESET",
}


def records(path):
    with open(path, "rb") as f:
        data = f.read()
    pos = 0
    while pos + HEADER.size <= len(data):
        magic, seq, t, ioctl, pipe, ep, req, actual, status = HEADER.unpack_from(data, pos)
        if magic != b"EZC1":
            raise ValueError(f"unexpected magic at offset {pos}: {magic!r}")
        payload = data[pos + HEADER.size: pos + HEADER.size + actual]
        pos += HEADER.size + actual
        yield {
            "seq": seq,
            "time": (datetime(1601, 1, 1, tzinfo=timezone.utc) + timedelta(microseconds=t // 10)).astimezone(),
            "ioctl": ioctl,
            "kind": IOCTL_NAMES.get(ioctl, hex(ioctl)),
            "pipe": pipe,
            "ep": ep,
            "requested": req,
            "actual": actual,
            "status": status & 0xFFFFFFFF,
            "data": payload,
        }


def hexdump(data, width=16):
    for off in range(0, len(data), width):
        chunk = data[off:off + width]
        hx = " ".join(f"{b:02x}" for b in chunk)
        asc = "".join(chr(b) if 32 <= b < 127 else "." for b in chunk)
        print(f"  {off:04x}  {hx:<{width * 3}} {asc}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("capture")
    ap.add_argument("-d", "--dump", type=int, nargs="*", help="show these records (seq) in full")
    ap.add_argument("-x", "--extract", metavar="DIR", help="write the data of each record to DIR")
    args = ap.parse_args()

    recs = list(records(args.capture))
    if args.extract:
        os.makedirs(args.extract, exist_ok=True)
        for r in recs:
            name = f"{r['seq']:04d}_{r['kind'].lower()}_ep{r['ep']:02x}.bin"
            with open(os.path.join(args.extract, name), "wb") as f:
                f.write(r["data"])
        print(f"{len(recs)} records written to {args.extract}")
        return

    wanted = set(args.dump or [])
    for r in recs:
        if wanted and r["seq"] not in wanted:
            continue
        head = r["data"][:24].hex(" ")
        print(f"#{r['seq']:<5} {r['time'].strftime('%H:%M:%S.%f')[:-3]} {r['kind']:<6} "
              f"ep {r['ep']:#04x} {r['actual']:>7}/{r['requested']:<7} st {r['status']:#x}  {head}")
        if wanted:
            hexdump(r["data"])


if __name__ == "__main__":
    signal.signal(signal.SIGPIPE, signal.SIG_DFL)   # exit quietly when piped into head
    sys.exit(main())
