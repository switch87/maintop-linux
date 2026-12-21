# Troubleshooting

All examples assume `export WINEPREFIX=~/.local/share/wineprefixes/maintop`.
The driver log is `$WINEPREFIX/drive_c/ezusbwine/ezusbwine.log`; most
problems show up there first.

This page is about MainTop under Wine. For problems with the native driver,
the CUPS print queue or `xhgcal`, see the
[troubleshooting page of xhg-linux](https://github.com/switch87/xhg-linux/blob/main/docs/troubleshooting.md).

## The calibration tool stays OFF LINE

Work through these in order.

1. **Does Linux see the printer?** `lsusb -d 2408:` must show
   `2408:0003 PRINTER aPRINTER`. If not: cable, power, another USB port.
2. **Can your user open it?** See step 2 of the [tutorial](tutorial.md).
   The device node (`/dev/bus/usb/BUS/DEVICE`, numbers from `lsusb`) must
   be writable for you: an ACL (`+` in `ls -l`) or a group you are in.
3. **Is the driver loaded?** The log must contain
   `ezusbwine loaded`. If there is no log at all, the driver was never
   started:
   - Run `ezusbwine/install.sh` again. It makes Wine forget a printer it saw
     before the driver was installed.
   - Check that the files are in place:
     `ls $WINEPREFIX/drive_c/windows/system32/drivers/ezusbwine.sys $WINEPREFIX/drive_c/windows/inf/ezusbwine.inf`
4. **Did the device start?** The log must contain
   `interface registered` and `started, interface enabled: 0`. If you see
   `start failed` or `config descriptor failed`, Wine could not open the
   device through libusb. Check permissions, and that no other program
   (another Wine prefix, a VM with USB passthrough) holds the printer.
5. **Does Wine have USB support?** Wine needs to be built with libusb. Look
   for `wineusb.sys` in your Wine installation:
   `find / -name wineusb.sys -path '*x86_64-windows*' 2>/dev/null`. On
   Gentoo, build Wine with `USE="usb"`.
6. **Start clean:** `wineserver -k`, switch the printer off and on, start
   the tool again.

## "Please use the correct driver version."

The printer driver (`xhgi.dll`) shows this when the raster data has a format
it does not accept, not only when the driver version is wrong. The common
cause is a job rasterised with 4 bits per pixel. Fix it in MainTop:
**Print → Properties**, choose a resolution, click **Auto-set Paper**, then
**OK**, and set your scale again (Auto-set Paper resets it to 100%).

The driver only accepts:

- 4 or 6 colours,
- 2 bits per pixel,
- a resolution of 180, 360, 540, 720, 1080 or 1440 dpi (or 300, 600, 900,
  1200, 1800, 2400).

## "Please activate the board first."

This comes from the board and the vendor software, not from this project.
Board activation is between you and your vendor. This project does not
change or bypass it.

## A font is missing when opening a file

Files made on Chinese systems often use Chinese fonts. MainTop asks for a
replacement; accept it, or install CJK fonts into the prefix
(`winetricks cjkfonts`).

## The job stays in the Print Manager, or stops halfway

- Look at the end of `ezusbwine.log`. A line with `! timeout after` means
  the board did not accept or answer a transfer in time. Note what the
  printer was doing (head parked, media out, error LED) and report it.
- Check that the media sensor sees media. These printers refuse to print
  without media, and the vendor manual describes how to switch the sensor
  off for tests.
- Only one program can use the printer at a time. Close the calibration
  tool while printing from the Print Manager, and the other way around. The
  same goes for `xhgprint`, `xhgcal` and the CUPS queue of xhg-linux.

## MainTop or the menu entries don't start

- The menu entries use the prefix path at the time you ran
  `install-desktop-entries.sh`. Run it again if you moved the prefix.
- KDE Plasma caches its menu. If new entries don't appear, run
  `kbuildsycoca6` (Plasma 6) or log out and in.
- Start the program from a terminal to see Wine's messages, for example
  `cd "$WINEPREFIX/drive_c/MainTop/DTP" && wine DTPW.exe`.

## Reading a capture

For every session in which the printer was used, the driver writes all USB
traffic to `capture_YYYYMMDD_HHMMSS.bin`. `tools/ezcap.py` reads it:

```bash
tools/ezcap.py "$WINEPREFIX/drive_c/ezusbwine/capture_20261203_114718.bin" | head
```

```bash
tools/ezcap.py capture.bin -d 1 2        # full hex dump of records 1 and 2
```

```bash
tools/ezcap.py capture.bin -x records/   # each record as a separate file
```

Captures contain the print data of your jobs. Think about that before
sharing one.
