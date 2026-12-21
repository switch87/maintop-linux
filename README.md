# MainTop on Linux

Run the software of Chinese large-format eco-solvent printers with an Epson
XP600 head on Linux, without a Windows PC.

Many of these printers (1.6 m, 1.8 m, 3.2 m, one or two XP600 heads) ship
with **MainTop 5.3** as RIP, a head calibration tool, and a main board that
shows up on USB as **`2408:0003 PRINTER aPRINTER`**. The Windows software
talks to that board through the old Cypress EZ-USB driver (`ezusbdrv.sys`),
which Wine cannot load. This project replaces that driver with
**`ezusbwine.sys`**, a small Wine kernel driver that passes the same requests
to the printer through Wine's own USB stack (libusb). MainTop, the Print
Manager and the calibration tool then run under Wine as they do on Windows.

```
MainTop DTP ─▶ Print Manager ─▶ aPrinter.dll ─▶ xhgi.dll ─▶ ezusbwine.sys ─▶ wineusb.sys ─▶ libusb ─▶ printer
└──────────── vendor software, unchanged, under Wine ────┘  └ this project ┘  └──────── Wine / Linux ────────┘
```

## Status

Tested on one printer so far:

| | |
|---|---|
| Board | F1080_4C_BL, firmware M:1.1.8a / C:1.1.1a, 1 × XP600 (KYMMCC) |
| Software | MainTop 5.3c0 (DTP 5.3B2 PRO), curve F1901 XP1H-C8 ECO 1.0.23, calibration tool 1.0.17 |
| Linux | Gentoo, kernel 6.18, Wine 11.0 (vanilla), 64-bit prefix |

What works:

- The calibration tool goes **ON LINE** and reads all board parameters.
- **Printing with ink:** on the first day of real use, 9 MainTop jobs (up to
  73 passes and 168 MB of USB traffic each) and 11 nozzle checks and
  calibration prints went through without a single USB error.

Experimental:

- The [Raspberry Pi print server](docs/print-server.md) has not been tested
  on a printer yet.

If you have a printer with a different board or curve, please report whether
it works (see [Reporting problems](#reporting-problems)).

## What is in this repository

| Path | What |
|---|---|
| [`ezusbwine/`](ezusbwine) | The Wine driver: source, INF file, Makefile, install script |
| [`desktop/`](desktop) | Adds MainTop, the Print Manager and the calibration tool to your application menu |
| [`udev/`](udev) | udev rule that gives your user access to the printer |
| [`printserver/`](printserver) | Optional: share the printer from a Raspberry Pi over the network (USB/IP), for this Wine port and for xhg-linux |
| [`tools/ezcap.py`](tools/ezcap.py) | Reads the USB captures the driver writes |
| [`docs/`](docs) | Tutorial and background |

**Not included:** MainTop, the printer curves, the calibration tool or any
other vendor software. Those are proprietary. Use the copies that came with
your printer (usually on a USB stick or in a download from your dealer).

## Quick start

The [tutorial](docs/tutorial.md) explains every step. In short:

```bash
# 1. a 64-bit Wine prefix
export WINEPREFIX=~/.local/share/wineprefixes/maintop
wineboot -i

# 2. MainTop from the vendor's zip, default folder C:\MainTop
cd 5.3c0/INSTALL && wine INSTALL.EXE

# 3. the curve: MainTop DTP → File → Printer Setup → Install → Custom → the curve's .inf

# 4. the bridge driver (or put the prebuilt ezusbwine.sys from the releases next to install.sh)
cd maintop-linux/ezusbwine && make && ./install.sh

# 5. menu entries
../desktop/install-desktop-entries.sh
```

Then switch the printer on, start the calibration tool and check that it says
ON LINE.

## Without Wine: xhg-linux

The native driver now lives in its own project,
[xhg-linux](https://github.com/switch87/xhg-linux). It talks to the board
without Wine and without MainTop. It has:

- a RIP for PDF, SVG, PNG, JPEG and TIFF, and `xhgprint`, the command-line
  tool;
- a CUPS print queue, so you can print from Inkscape and any other program;
- `xhgcal`, a calibration tool with ink settings per material;
- packages for Debian, Fedora and Gentoo, and an `install.sh` for other
  distributions.

To get MainTop's colours, xhg-linux measures a colour chart that MainTop
rasterises (`xhgprint chart` and `xhgprint measure`). You run MainTop for
that through this Wine port. See
[Colour table and RIP](https://github.com/switch87/xhg-linux/blob/main/docs/usage.md#colour-table-and-rip).

Only one program can use the printer at a time. Close MainTop, the Print
Manager and the calibration tool before you print with xhg-linux.

## Documentation

- [Tutorial](docs/tutorial.md): from a fresh Linux install to printing
- [Troubleshooting](docs/troubleshooting.md)
- [How it works](docs/how-it-works.md): why a driver is needed and what it does
- [Print server on a Raspberry Pi](docs/print-server.md) (experimental)
- [xhg-linux](https://github.com/switch87/xhg-linux): the native driver,
  with its [protocol notes](https://github.com/switch87/xhg-linux/blob/main/docs/protocol.md),
  [board parameters](https://github.com/switch87/xhg-linux/blob/main/docs/board-parameters.md)
  and [higher resolutions](https://github.com/switch87/xhg-linux/blob/main/docs/higher-resolutions.md)

## Reporting problems

Open an issue with:

- your distribution and `wine --version`;
- the output of `lsusb -d 2408:` and the board name and firmware the
  calibration tool shows;
- the names of the MainTop zip, curve and calibration tool your vendor
  supplied;
- `ezusbwine.log` from `drive_c/ezusbwine/` in your Wine prefix.

The `capture_*.bin` files in that folder contain your print data. Only attach
one if you are fine with sharing that.

Problems with the native driver, the CUPS queue or `xhgcal` belong in the
[xhg-linux issues](https://github.com/switch87/xhg-linux/issues).

## Legal

This project is not affiliated with MainTop, the printer vendors or the board
manufacturer. All product names belong to their owners. The driver was
written for interoperability: it implements the requests the vendor tools
make, and does not contain or modify any vendor code. It does not touch
licensing or board activation. If your board asks to be activated, contact
your vendor.

Printers are expensive machines. Use this at your own risk.

## License

[LGPL-2.1-or-later](LICENSE), the same license as Wine.
