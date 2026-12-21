# Tutorial: MainTop on Linux

This tutorial takes you from a Linux PC without any printer software to
MainTop printing on your eco-solvent printer. It takes about an hour. Every
command is run as your normal user, unless it starts with `sudo`.

To print without Wine and MainTop, use the native driver
[xhg-linux](https://github.com/switch87/xhg-linux) instead. It has its own packages and instructions.

- [0. Before you start](#0-before-you-start)
- [1. Install Wine and the build tools](#1-install-wine-and-the-build-tools)
- [2. Give your user access to the printer](#2-give-your-user-access-to-the-printer)
- [3. Create a Wine prefix](#3-create-a-wine-prefix)
- [4. Install MainTop](#4-install-maintop)
- [5. Install the printer curve](#5-install-the-printer-curve)
- [6. Copy the calibration tool](#6-copy-the-calibration-tool)
- [7. Install the ezusbwine driver](#7-install-the-ezusbwine-driver)
- [8. First connection test](#8-first-connection-test)
- [9. Add the programs to your menu](#9-add-the-programs-to-your-menu)
- [10. Print from MainTop](#10-print-from-maintop)
- [11. First-time setup of the printer](#11-first-time-setup-of-the-printer)
- [12. Updating and uninstalling](#12-updating-and-uninstalling)

## 0. Before you start

### Is this your printer?

Connect the printer to your PC with its USB cable, switch it on and run:

```bash
lsusb -d 2408:
```

You should see:

```
Bus 001 Device 012: ID 2408:0003 PRINTER aPRINTER
```

If you see `2408:0003`, the board is the one this project was written for.
If you see nothing, check the cable and the power. If you see another ID,
your printer uses a different board and this project will not work as is.
Please open an issue anyway: it may be a small change.

### What you need

- A 64-bit x86 Linux PC (`uname -m` says `x86_64`). ARM boards such as the
  Raspberry Pi cannot run MainTop, but one can act as a
  [network print server](print-server.md).
- The software that came with your printer. Typically:
  - a MainTop zip, for example `5.3c0_MTOP.zip`;
  - one or more curve zips, for example `F1901- 1.0.23-XP1H-C8_20250525.zip`
    (XP1H = one head, XP2H = two heads);
  - a head calibration tool, often with a Chinese name such as
    `打印头校准工具_1.0.17_0706.exe` ("print head calibration tool"). It is
    usually inside the curve zip;
  - the vendor's installation and maintenance manuals.
- About 1 GB of free disk space.

You do **not** need the `ezusbdrv.sys` USB driver from the vendor's "USB
drive" folder. It is a Windows kernel driver and is replaced by this project.

### Which curve?

The curve is the printer driver for MainTop. Pick the one that matches your
machine:

- the number of heads: `XP1H` for one XP600 head, `XP2H` for two;
- the ink: `ECO` for eco-solvent ink, `DYE` for dye/water-based ink.

The rest of this tutorial uses the one-head eco-solvent curve as example
(`XP1H` + `ECO`).

## 1. Install Wine and the build tools

You need Wine with USB support (libusb), and to build the driver yourself
also the mingw-w64 cross compiler and Wine's development headers. If you use
the prebuilt driver from the
[releases page](https://github.com/switch87/maintop-linux/releases), Wine
alone is enough.

| Distribution | Command |
|---|---|
| Debian, Ubuntu | `sudo apt install wine wine64 gcc-mingw-w64-x86-64 libwine-dev make` |
| Fedora | `sudo dnf install wine wine-devel mingw64-gcc make` |
| Arch | `sudo pacman -S wine mingw-w64-gcc make` |
| Gentoo | `sudo emerge app-emulation/wine-vanilla dev-util/mingw64-toolchain` (Wine needs `USE="usb"`) |

This project was tested with Wine 11.0. Older versions that have
`wineusb.sys` (Wine 6 and newer) may work but were not tested. Check your
version with `wine --version`.

You also need `unzip`, and for nice menu icons `icoutils` (`wrestool`,
`icotool`). Both are optional extras on most distributions.

## 2. Give your user access to the printer

Wine talks to the printer through libusb as your user, so your user needs
read and write access to the USB device. Install the udev rule from this
repository:

```bash
sudo cp udev/70-maintop-printer.rules /etc/udev/rules.d/
```

```bash
sudo udevadm control --reload && sudo udevadm trigger
```

Then switch the printer off and on again. Check access with:

```bash
ls -l /dev/bus/usb/$(lsusb -d 2408: | awk '{print $2 "/" substr($4, 1, 3)}')
```

A `+` at the end of the permissions (from the access control list), or a
group you are in, means it worked.

Some distributions (Gentoo with a `usb` group, for example) already give
access to all USB devices. Then you can skip this step.

## 3. Create a Wine prefix

Keep MainTop in its own Wine prefix, so it cannot interfere with other
Windows programs:

```bash
export WINEPREFIX=~/.local/share/wineprefixes/maintop
```

```bash
wineboot -i
```

Keep the `export` line in mind: every `wine` command in this tutorial
assumes `WINEPREFIX` is set like this in your terminal.

The prefix must be 64-bit (the default). Do not set `WINEARCH=win32`: the
driver is a 64-bit driver.

## 4. Install MainTop

Unzip the MainTop archive somewhere temporary and start its installer:

```bash
mkdir -p ~/maintop-install && cd ~/maintop-install
```

```bash
unzip /path/to/5.3c0_MTOP.zip
```

```bash
cd 5.3c0/INSTALL && wine INSTALL.EXE
```

In the installer:

1. Confirm the start screen.
2. Keep the default installation folder **`C:\MainTop`**. The rest of this
   tutorial and the scripts assume that folder.
3. When it asks to restart, choose **Restart later**. Wine does not need a
   restart.

MainTop now lives in `~/.local/share/wineprefixes/maintop/drive_c/MainTop/`.
You can start it with:

```bash
cd "$WINEPREFIX/drive_c/MainTop/DTP" && wine DTPW.exe
```

MainTop 5.3 did not ask for a dongle or activation on the tested system. If
your copy does, that is between you and your vendor: this project does not
deal with licensing.

## 5. Install the printer curve

Unzip the curve archive and find the folder that contains the curve's `.inf`
file (for the XP600 curves often `yleps4b.inf`, together with `.wpk`,
`.prs` and `.mcm` files):

```bash
cd ~/maintop-install && unzip "/path/to/F1901- 1.0.23-XP1H-C8_20250525.zip"
```

```bash
find . -iname '*.inf'
```

A curve zip can contain several variants. Take the one that matches your ink
(for example a folder with `ECO` in its name). If the vendor's installation
manual names a specific folder, follow the manual.

Copy that whole folder into the MainTop folder of the prefix, for example:

```bash
mkdir -p "$WINEPREFIX/drive_c/MainTop/CURVE/XP1H_ECO"
```

```bash
cp "/path/to/the/folder/with/the/inf/"* "$WINEPREFIX/drive_c/MainTop/CURVE/XP1H_ECO/"
```

Then install it in MainTop, the same way as on Windows:

1. Start MainTop DTP.
2. Open **File → Printer Setup** and click **Install**.
3. Click **Custom**. A file dialog opens.
4. Type the path of the `.inf` file in the file name field, for example
   `C:\MainTop\CURVE\XP1H_ECO\yleps4b.inf`, and click **Open**.
5. Confirm the printer that MainTop proposes. Its port is **`aPrinter`**.
6. Make it the default printer and close Printer Setup.

## 6. Copy the calibration tool

The calibration tool does the nozzle check, head cleaning, ink filling and
the head calibration. Copy it next to the curves and give it a plain ASCII
name, which makes it easier to start from a menu:

```bash
cp "/path/to/打印头校准工具_1.0.17_0706.exe" "$WINEPREFIX/drive_c/MainTop/CURVE/CalibrationTool.exe"
```

Any name that starts with `CalibrationTool` and ends in `.exe` is picked up
by the menu script in step 9.

## 7. Install the ezusbwine driver

Get this repository:

```bash
git clone https://github.com/switch87/maintop-linux.git
```

```bash
cd maintop-linux/ezusbwine
```

Then either build the driver:

```bash
make
```

or download the prebuilt one from the releases page instead:

```bash
curl -LO https://github.com/switch87/maintop-linux/releases/latest/download/ezusbwine.sys
```

If `make` cannot find Wine's headers or import libraries, it tells you so.
You can point it at them (see the comments at the top of the
[Makefile](../ezusbwine/Makefile)) or use the prebuilt driver.

Install the driver into the prefix:

```bash
./install.sh
```

The script stops Wine in that prefix, copies `ezusbwine.sys` to
`C:\windows\system32\drivers\` and `ezusbwine.inf` to `C:\windows\inf\`, and
makes Wine forget a printer it saw earlier without a driver. The next time
Wine starts with the printer connected, it binds the driver automatically.

If your prefix is somewhere else, pass it as argument:
`./install.sh /path/to/prefix`.

## 8. First connection test

1. Switch the printer on and connect it with the USB cable.
2. Start the calibration tool:

   ```bash
   cd "$WINEPREFIX/drive_c/MainTop/CURVE" && wine CalibrationTool.exe
   ```

3. After a few seconds the tool shows **ON LINE**, and the board name and
   firmware versions appear.

Check the driver log to see what happened:

```bash
cat "$WINEPREFIX/drive_c/ezusbwine/ezusbwine.log"
```

A good start looks like this:

```
11:40:18.177 ezusbwine loaded (EZ-USB bridge for Wine)
11:40:18.178 interface registered: \??\USB#VID_2408&PID_0003#...
11:40:18.179 device 2408:0003, bcdDevice 0001, 1 configuration(s)
11:40:18.180 pipe 0: endpoint 0x02 OUT, type 2, max 512 bytes
11:40:18.180 pipe 1: endpoint 0x04 OUT, type 2, max 512 bytes
11:40:18.180 pipe 2: endpoint 0x86 IN , type 2, max 512 bytes
11:40:18.180 pipe 3: endpoint 0x88 IN , type 2, max 512 bytes
11:40:18.181 started, interface enabled: 0
11:40:20.512 device opened
```

followed by `WRITE` and `READ` lines when the tool talks to the board. If the
tool stays OFF LINE, see [Troubleshooting](troubleshooting.md).

Without a print head installed you can already do a dry test: **PRINT
NOZZLE** in the calibration tool sends a nozzle check to the board. The
carriage moves and the media feeds, but nothing is printed.

## 9. Add the programs to your menu

```bash
../desktop/install-desktop-entries.sh
```

This adds **MainTop DTP**, **MainTop Print Manager** and **Printer head
calibration** to the Graphics category of your application menu. With
icoutils installed they get their own icons. Pass the prefix as argument if
it is not the default one.

Wine also creates its own entries under Wine → Programs → MainTop DTP. You
can use either.

## 10. Print from MainTop

Printing works as on Windows: MainTop DTP rasterises the job and hands it to
the Print Manager, which sends it to the printer through the driver. Keep the
Print Manager running while you print.

One setting needs attention for every job. In **Print → Properties**:

1. Choose a resolution, for example **v360x720**.
2. Click **Auto-set Paper**.
3. Click **OK**.
4. Check the scale and size of your job again: Auto-set Paper resets the
   scale to 100%.

If you skip Auto-set Paper, MainTop may rasterise with 4 bits per pixel and
the printer driver refuses the job with the misleading message
"Please use the correct driver version." The printer driver only accepts
2 bits per pixel.

The Print Manager shows the progress, and each transfer appears in
`ezusbwine.log`.

## 11. First-time setup of the printer

Installing the head, filling ink, the first cleaning and the head calibration
are done with the calibration tool, exactly as described in your vendor's
manual. Nothing about that is different on Linux.

Two warnings from experience with these printers:

- Only fill ink once you have media to print on. A filled XP600 head must
  print or clean regularly, or its nozzles dry out.
- Check the head cables and their orientation carefully before you switch
  the printer on with a head installed. A wrongly connected head can be
  destroyed instantly.

The ink and head steps have not been tested under Linux yet. If you do them,
please report how it went.

## 12. Updating and uninstalling

- **New driver version:** `git pull`, then `make` (or download the new
  release) and `./install.sh` again.
- **Remove the menu entries:** `desktop/install-desktop-entries.sh --remove`.
- **Remove the driver:** delete `ezusbwine.sys` from
  `drive_c/windows/system32/drivers/` and `ezusbwine.inf` from
  `drive_c/windows/inf/` in the prefix.
- **Remove everything:** delete the prefix folder
  `~/.local/share/wineprefixes/maintop`. That also removes MainTop and your
  MainTop settings.
- **Clean up the logs:** the driver appends to `ezusbwine.log` and writes a
  `capture_*.bin` file with all USB data for every session in which the
  printer was used. Delete them from `drive_c/ezusbwine/` whenever you like.
