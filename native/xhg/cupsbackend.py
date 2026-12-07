# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Gert Pellin
"""CUPS backend xhg://: sends the print stream of the xhgrip filter to the printer.

Without arguments it lists the printer if it is connected. Exit codes are CUPS's:
0 done, 1 failed, 6 try again later (another program has the printer open).
"""
RETRY = 6
DEVICE = ('direct xhg://XP600 "XP600 eco-solvent (maintop-linux)" '
          '"XP600 eco-solvent (maintop-linux)" "MFG:PRINTER;MDL:aPRINTER;" ""\n')


def main(argv, stdin, stdout, stderr, find=None, open_printer=None):
    from . import usb
    from .jobfile import read_stream
    from .sender import Sender
    if len(argv) == 1:
        if (find or usb.find_device)():
            stdout.write(DEVICE)
        return 0
    if len(argv) not in (6, 7):
        stderr.write("Usage: xhg job user title copies options [file]\n")
        return 1
    try:
        printer = (open_printer or (lambda: usb.Printer().__enter__()))()
    except usb.PrinterBusy as e:
        stderr.write(f"INFO: {e}; trying again later\n")
        return RETRY
    except (usb.PrinterNotFound, usb.UsbError) as e:
        stderr.write(f"ERROR: {e}\n")
        return 1
    src = open(argv[6], "rb") if len(argv) == 7 else stdin
    try:
        for job in read_stream(src):
            stderr.write(f"INFO: printing {job.source}\n")
            stderr.flush()

            def progress(i, total, name=job.source):
                stderr.write(f"INFO: {name}: pass {i}\n")
                stderr.flush()
            Sender(printer).run(job, progress=progress)
        return 0
    except Exception as e:
        stderr.write(f"ERROR: {e}; switch the printer off and on before printing again\n")
        return 1
    finally:
        printer.close()
        if src is not stdin:
            src.close()
