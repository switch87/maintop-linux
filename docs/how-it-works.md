# How it works

## The chain on Windows

```
MainTop DTP (DTPW.exe)          rasterises the job, writes a spool file (MRL raster)
  └─ Print Manager (mt_mon.exe) reads the spool file
       └─ aPrinter.dll          printer plugin, loaded from the curve (.wpk archive)
            └─ xhgi.dll         printer driver: passes, nozzle mapping, protocol
                 └─ DeviceIoControl(...) on the device handle
                      └─ ezusbdrv.sys   Cypress EZ-USB generic driver (kernel)
                           └─ USB → main board (2408:0003)
```

The calibration tool contains its own copy of the protocol code and talks to
`ezusbdrv.sys` the same way.

## Why Wine needs help

Wine can run MainTop, the Print Manager and the calibration tool as they
are. Two things fail at the bottom of the chain:

1. **Finding the device.** The tools enumerate USB devices with
   `SetupDiGetClassDevs` on `GUID_DEVINTERFACE_USB_DEVICE`
   `{a5dcbf10-6530-11d2-901f-00c04fb951ed}` and look for the strings
   `vid_2408` and `pid_0003` in the device path. On Windows the USB hub
   driver registers that interface for every device. Wine's USB driver,
   `wineusb.sys`, does not.
2. **Talking to it.** The tools open the device and send EZ-USB IOCTLs to
   it. `ezusbdrv.sys` is a Windows kernel driver for real USB hardware and
   cannot run in Wine.

## What ezusbwine.sys does

`ezusbwine.sys` is a Wine kernel driver (a PE file built with mingw-w64
against Wine's DDK headers). It runs in Wine's `winedevice.exe`, like Wine's
own drivers.

```
wineusb.sys   creates a device object (PDO) for every USB device it sees through libusb
   │          Wine's PnP manager looks for a matching INF in C:\windows\inf
   ▼          and finds ezusbwine.inf (USB\VID_2408&PID_0003)
ezusbwine.sys AddDevice: attaches on top of the PDO,
              registers GUID_DEVINTERFACE_USB_DEVICE  ← fixes problem 1
              START_DEVICE: reads the descriptors, selects the configuration
              DEVICE_CONTROL: EZ-USB IOCTL → URB → wineusb.sys → libusb  ← fixes problem 2
```

The tools only use four IOCTLs (verified in the disassembly of `xhgi.dll`
and the calibration tool):

| IOCTL | code | use |
|---|---|---|
| `BULK_WRITE` | `0x222051` | pipe 0 → endpoint 0x02 OUT: commands and print data |
| `BULK_READ` | `0x22204e` | pipe 2 ← endpoint 0x86 IN: 128-byte answers |
| `GET_STRING_DESCRIPTOR` | `0x222044` | USB string descriptors |
| `RESET` | `0x222031` | port reset; a no-op here, libusb does not need it |

The driver also implements the other common EZ-USB IOCTLs
(`GET_DEVICE_DESCRIPTOR`, `GET_CONFIG_DESCRIPTOR`, `BULK_OR_INT_READ/WRITE`,
`RESETPIPE`, `ABORTPIPE`) for completeness.

Details worth knowing if you work on the driver:

- Large writes are split into chunks of 1 MiB (a multiple of the 512-byte
  packet size, so no short packets in the middle of a stream).
- Every transfer has a timeout (10 s read, 60 s write, 5 s control). On a
  timeout the IRP is cancelled. If the cancel does not complete within 5 s,
  the request is abandoned on the heap rather than freed, so a late
  completion cannot write into freed memory.
- The completion routine returns `STATUS_MORE_PROCESSING_REQUIRED`: the
  driver owns and frees its own IRPs.

## Logging

The driver logs to `C:\ezusbwine\` in the prefix:

- `ezusbwine.log`: one line per transfer, with the first 64 bytes in hex.
- `capture_YYYYMMDD_HHMMSS.bin`: all data of one Wine session. The file is
  created at the first transfer, so a session without printer traffic leaves
  no file. Each record is a 40-byte header followed by the data:

  | offset | type | field |
  |---|---|---|
  | 0 | char[4] | magic `EZC1` |
  | 4 | u32 | sequence number |
  | 8 | i64 | time, 100 ns units since 1601-01-01 UTC |
  | 16 | u32 | IOCTL code |
  | 20 | u32 | pipe index (0xffffffff if not applicable) |
  | 24 | u32 | endpoint address |
  | 28 | u32 | bytes requested |
  | 32 | u32 | bytes transferred = data bytes that follow |
  | 36 | i32 | NTSTATUS |

  All values are little-endian. [`tools/ezcap.py`](../tools/ezcap.py) reads
  this format.

## The native path

The [native sender](../native/README.md) does without Wine and MainTop, and
the [CUPS queue](print-from-programs.md) puts it in every print dialog:

```
program ─▶ CUPS ─▶ xhgrip (filter) ──────────────────────────────▶ xhg (backend) ─▶ libusb ─▶ printer
                   │ PDF → RGB, band by band         (pdftoppm)       cuts each pass into packets
                   │ RGB → shares of values 1, 2, 3  (colour table)   and sends them one after the
                   │ less ink per medium             (ink settings)   other, as the board asks
                   │ shares → dots                   (blue noise)
                   └ dots → passes                   (converter)
```

- The **colour table** is measured once from MainTop for each resolution and
  Intensity. For every colour it holds how many pixels of each ink get the
  value 1, 2 or 3 (a higher value is more drops), so colours come out as in
  MainTop. It stays on your computer.
- The **ink settings** of the chosen [medium](print-from-programs.md#media)
  take drops away from those shares: the colour under pure black, each ink,
  and a limit of drops a pixel.
- The **converter** spreads the drops over nozzles and passes by the rules
  of MainTop's driver ([From pixels to drops](protocol.md#from-pixels-to-drops)).
- The **backend** cuts each pass into packets, with sequence numbers and
  checksums, and sends them when the board asks for them.

