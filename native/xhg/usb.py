# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Gert Pellin
"""Talk to the printer with libusb-1.0 (through ctypes, no extra Python packages)."""
import ctypes
import ctypes.util
import glob
import os

VID, PID = 0x2408, 0x0003
EP_OUT, EP_IN = 0x02, 0x86
INTERFACE = 0
WRITE_TIMEOUT_MS = 20000
READ_TIMEOUT_MS = 30000


class PrinterBusy(Exception):
    pass


class PrinterNotFound(Exception):
    pass


class UsbError(Exception):
    pass


def find_device():
    """(bus, address, sysfs path) of the printer, or None."""
    for d in glob.glob("/sys/bus/usb/devices/*"):
        try:
            with open(f"{d}/idVendor") as f:
                vid = int(f.read(), 16)
            with open(f"{d}/idProduct") as f:
                pid = int(f.read(), 16)
        except (OSError, ValueError):
            continue
        if (vid, pid) == (VID, PID):
            with open(f"{d}/busnum") as f:
                bus = int(f.read())
            with open(f"{d}/devnum") as f:
                dev = int(f.read())
            return bus, dev, d
    return None


def users_of(node):
    """Processes (pid, name) that have the device node open; only our own are visible."""
    found = []
    me = os.getpid()
    for fd in glob.glob("/proc/[0-9]*/fd/*"):
        try:
            if os.readlink(fd) != node:
                continue
        except OSError:
            continue
        pid = int(fd.split("/")[2])
        if pid == me:
            continue
        try:
            with open(f"/proc/{pid}/comm") as f:
                name = f.read().strip()
        except OSError:
            name = "?"
        found.append((pid, name))
    return sorted(set(found))


def _lib():
    name = ctypes.util.find_library("usb-1.0") or "libusb-1.0.so.0"
    lib = ctypes.CDLL(name)
    vp = ctypes.c_void_p
    lib.libusb_init.argtypes = [ctypes.POINTER(vp)]
    lib.libusb_exit.argtypes = [vp]
    lib.libusb_open_device_with_vid_pid.argtypes = [vp, ctypes.c_uint16, ctypes.c_uint16]
    lib.libusb_open_device_with_vid_pid.restype = vp
    lib.libusb_close.argtypes = [vp]
    lib.libusb_set_auto_detach_kernel_driver.argtypes = [vp, ctypes.c_int]
    lib.libusb_claim_interface.argtypes = [vp, ctypes.c_int]
    lib.libusb_release_interface.argtypes = [vp, ctypes.c_int]
    lib.libusb_bulk_transfer.argtypes = [vp, ctypes.c_ubyte, ctypes.c_void_p, ctypes.c_int,
                                         ctypes.POINTER(ctypes.c_int), ctypes.c_uint]
    lib.libusb_error_name.argtypes = [ctypes.c_int]
    lib.libusb_error_name.restype = ctypes.c_char_p
    return lib


LIBUSB_ERROR_ACCESS, LIBUSB_ERROR_BUSY, LIBUSB_ERROR_TIMEOUT = -3, -6, -7


class Printer:
    """The printer, claimed for this process only. Use as a context manager."""

    def __init__(self):
        self.lib = None
        self.ctx = ctypes.c_void_p()
        self.handle = None
        self.claimed = False

    def __enter__(self):
        found = find_device()
        if not found:
            raise PrinterNotFound("printer 2408:0003 not found: is it switched on and connected?")
        bus, dev, _ = found
        node = f"/dev/bus/usb/{bus:03d}/{dev:03d}"
        others = users_of(node)
        if others:
            names = ", ".join(f"{n} (pid {p})" for p, n in others)
            raise PrinterBusy(f"the printer is in use by {names}. Close MainTop, the Print "
                              "Manager and the calibration tool first; this program never "
                              "stops them for you.")
        self.lib = _lib()
        self._check(self.lib.libusb_init(ctypes.byref(self.ctx)), "libusb_init")
        self.handle = self.lib.libusb_open_device_with_vid_pid(self.ctx, VID, PID)
        if not self.handle:
            self.close()
            raise PrinterNotFound(f"cannot open {node}: check its permissions (see the tutorial)")
        self.lib.libusb_set_auto_detach_kernel_driver(self.handle, 1)
        rc = self.lib.libusb_claim_interface(self.handle, INTERFACE)
        if rc == LIBUSB_ERROR_BUSY:
            self.close()
            raise PrinterBusy("the printer is claimed by another program (MainTop/Wine?)")
        self._check(rc, "claim interface")
        self.claimed = True
        return self

    def __exit__(self, *exc):
        self.close()

    def close(self):
        if self.handle:
            if self.claimed:
                self.lib.libusb_release_interface(self.handle, INTERFACE)
                self.claimed = False
            self.lib.libusb_close(self.handle)
            self.handle = None
        if self.lib and self.ctx:
            self.lib.libusb_exit(self.ctx)
            self.ctx = ctypes.c_void_p()

    def _check(self, rc, what):
        if rc < 0:
            raise UsbError(f"{what}: {self.lib.libusb_error_name(rc).decode()}")

    def write(self, data):
        buf = ctypes.create_string_buffer(bytes(data), len(data))
        done = ctypes.c_int(0)
        rc = self.lib.libusb_bulk_transfer(self.handle, EP_OUT, buf, len(data),
                                           ctypes.byref(done), WRITE_TIMEOUT_MS)
        self._check(rc, "write")
        if done.value != len(data):
            raise UsbError(f"short write: {done.value} of {len(data)} bytes")

    def read(self):
        buf = ctypes.create_string_buffer(128)
        done = ctypes.c_int(0)
        rc = self.lib.libusb_bulk_transfer(self.handle, EP_IN, buf, 128,
                                           ctypes.byref(done), READ_TIMEOUT_MS)
        self._check(rc, "read")
        return buf.raw[:done.value]
