# Troubleshooting

All examples assume `export WINEPREFIX=~/.local/share/wineprefixes/maintop`.
The driver log is `$WINEPREFIX/drive_c/ezusbwine/ezusbwine.log`; most
problems show up there first.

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
  tool while printing from the Print Manager, and the other way around.

## The print stops with a USB error (error 008), printing from a program

The panel shows error 008 (USB connection error), CUPS says
`write: LIBUSB_ERROR_NO_DEVICE`, and `journalctl -k` shows the printer leaving
the USB bus, often again every 5 seconds. The board resets itself when the next
pass takes too long to arrive, for example because the computer is busy with
heavy work.

- Switch the printer off and on before printing again.
- CUPS keeps the job and prints it again by itself. Look with `lpstat -o XP600`
  and remove what you no longer want with `cancel XP600-<number>`.
- The driver makes the passes ahead of the printer since 2026-12-15. With an
  older version, do not run heavy work while it prints; install the new one with
  `sudo cups/install.sh`, not during a print, because it restarts CUPS.
- If it still happens on a quiet computer, check the USB cable and the port.

## Printing from a program: the ink or the medium is wrong

- **Too much ink** (wet, shiny, wavy paper, colours that run): make a medium
  for the material and find its settings with the ink test, see
  [Media](print-from-programs.md#media).
- **The job does not print and CUPS says `there is no medium ...`:** the job
  asked for a medium that is not in the media file, for example one that was
  deleted while the print dialog still showed it. Nothing is printed, so no
  material is wasted. CUPS stops that job and goes on with the next one:
  `lpstat -l -o XP600` shows it, with the reason after *Status:*, and
  `cancel XP600-<number>` removes it. Choose another medium, or make the
  medium again in `xhgcal`. On the command line, write the name as
  `lpoptions -p XP600 -l` shows it after `XHGMedium`.
- **CUPS says `no colour table for 360 x ... dpi at Intensity ...`:** there
  is no colour table for the medium's Intensity at that resolution in
  `/etc/maintop-linux/colour`: for 360 × 1080 dpi at Intensity 2 that is
  `1080-i2.npz`. At 360 dpi across a table for another vertical resolution
  serves as well (`720-i2.npz` for 1440, for example: MainTop's raster is the
  same per pixel). A table measured at 720 dpi across (`720x1080-i2.npz`) does
  not count. Make it once from MainTop (see
  [Colour table and RIP](../native/README.md#colour-table-and-rip)) and run
  `sudo cups/install.sh` again (not during a print), or give the medium an
  Intensity that has one. The job stays in the queue, as above.
- **A new medium is not in the print dialog:** press **Update print dialog**
  on the Media tab of `xhgcal` (it asks for the administrator's password), and
  start the program you print from again.
- **The Media tab shows an error and everything on it is grey:** the media
  file cannot be read; the tab says why and where the file is. Until it is
  fixed, the print queue refuses every job, Standard too. Correct the file
  (it is JSON), or write `[]` in it to start again with Standard only. Then
  start `xhgcal` again and press **Update print dialog**. Do not delete
  `/etc/maintop-linux/media/media.json`: `xhgcal` then saves in your own
  folder, where the print queue does not look. (When the tab shows
  *Standard*, only its settings are grey: Standard cannot be changed.)
- **The black of a design does not get less ink:** *Colour under pure black*
  works on pure black, and only partly on colours very close to it. See
  [When a colour gets too much ink](print-from-programs.md#when-a-colour-gets-too-much-ink).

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
