# Print server on a Raspberry Pi (experimental)

> **Status:** written but not tested yet. Please report how it works for you.

A Raspberry Pi stays connected to the printer and shares its USB connection
over the network with USB/IP. The PC that runs MainTop attaches it and sees
the printer as if it were plugged in with a cable. MainTop, Wine and
`ezusbwine` stay exactly as they are.

```
MainTop (Wine) → ezusbwine.sys → wineusb/libusb → vhci-hcd ══ network ══ usbipd → usbip-host → printer
└──────────────────────────── PC ─────────────────────────┘             └─────────── Pi ─────────┘
```

The Pi cannot run MainTop itself: MainTop is x86 Windows software and the Pi
is ARM. It only forwards USB.

The print server works the same for the native driver
[xhg-linux](https://github.com/switch87/xhg-linux). The attached printer looks like a
printer on a cable, so `xhgprint`, `xhgcal` and the CUPS queue on the PC use
it as they are.

## Good to know

- **The PC must stay on while printing.** MainTop (and xhg-linux) stream
  the print data live. A PC that goes to sleep stops the print.
- **Use a network cable for the Pi.** A test job peaked at 3.3 MB/s, which
  fits easily in 100 Mbit Ethernet and in normal Wi-Fi, but if the network
  drops out for too long during a print, the print stops.
- **One PC at a time.** While one PC has the printer attached, others cannot
  use it.
- **Back to the cable** is always possible: plug the printer into the PC and
  the client service notices that USB/IP is not needed.
- **No authentication.** USB/IP has no passwords. Use it only on your own
  network, and preferably with the firewall option below.

## 1. Prepare the SD card

Any Raspberry Pi with Ethernet works; a Pi 3B+ is plenty. Use Raspberry Pi
Imager and choose:

- Operating system: **Raspberry Pi OS Lite (64-bit)**
- Settings: hostname **`printserver`**, your user name, SSH enabled with
  your public key. Wi-Fi only if a cable is impossible.

Put the card in the Pi, connect the network cable and the printer, power it
up and wait a few minutes. Then this should work:

```bash
ssh printserver.local true
```

If `.local` names do not resolve on your PC, use the Pi's IP address and give
it a fixed DHCP lease in your router.

## 2. Install the Pi side

```bash
scp -r printserver/pi printserver.local:printserver-pi
```

```bash
ssh -t printserver.local 'sudo ~/printserver-pi/install-pi.sh 192.168.1.20'
```

Replace `192.168.1.20` with the IP address of your PC: the Pi's firewall
then only lets that PC attach the printer. Without an argument, any device on
the network can.

What gets installed on the Pi:

| File | Purpose |
|---|---|
| `printer-usbipd.service` | the USB/IP server (TCP 3240) |
| `90-printer-usbip.rules`, `printer-usbip-bind@.service`, `/usr/local/sbin/printer-usbip-bind` | exports the printer every time it is switched on |
| `printer-usbip-firewall.service`, `/etc/printer-usbip.nft` | only allow your PC (optional) |

Raspberry Pi OS kernels include the USB/IP modules (`usbip-host`).

## 3. Install the PC side

The PC needs the `usbip` tool and the `vhci-hcd` kernel module (most
distribution kernels have it):

| Distribution | Command |
|---|---|
| Debian | `sudo apt install usbip` |
| Ubuntu | `sudo apt install linux-tools-generic` |
| Fedora | `sudo dnf install usbip` |
| Arch | `sudo pacman -S usbip` |
| Gentoo | accept `~amd64` for `net-misc/usbip`, then `sudo emerge net-misc/usbip` |

Then install the client service (systemd):

```bash
sudo printserver/client/install-client.sh printserver.local
```

`printer-usbip-attach.service`:

- attaches the printer as soon as the Pi offers it, and retries every 30 s
  while the printer is off;
- detaches it when the Pi has been unreachable for 60 s, so the Print
  Manager does not hang on a dead connection;
- releases the printer when the PC shuts down.

## Check

```bash
journalctl -u printer-usbip-attach -f
```

```bash
lsusb -d 2408:
```

Then start the calibration tool: it should go ON LINE, as with the cable.
With xhg-linux, `xhgprint status` should answer.

## Problems

- On the Pi: `usbip list -l` shows whether the printer is exported (driver
  `usbip-host`), `systemctl status printer-usbipd` whether the server runs.
  `LogLevelMax=notice` in that service hides usbipd's connection messages;
  remove the line to debug.
- On the PC: `usbip port` shows the attached port. Detach by hand with
  `sudo usbip detach -p <port>`; the service attaches it again.

## Protect the SD card (recommended)

If the Pi is switched off together with the printer, its SD card can get
corrupted. Turn on the read-only overlay once everything works:

```bash
ssh -t printserver.local 'sudo raspi-config nonint do_overlayfs 0 && sudo reboot'
```

Changes on the Pi are then lost at every reboot. To change something later,
turn the overlay off with `do_overlayfs 1` and reboot first.
