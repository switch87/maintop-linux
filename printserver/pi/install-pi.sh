#!/bin/bash
# Installs the USB/IP print server on a Raspberry Pi (Raspberry Pi OS / Debian).
#
#   sudo ./install-pi.sh                 # any device on the LAN may attach
#   sudo ./install-pi.sh 192.168.1.20    # only this PC may attach
# SPDX-License-Identifier: LGPL-2.1-or-later
set -euo pipefail

here=$(dirname "$(readlink -f "$0")")
client=${1:-}

[[ $EUID -eq 0 ]] || { echo "Run this with sudo." >&2; exit 1; }
if [[ -n $client && ! $client =~ ^([0-9]{1,3}\.){3}[0-9]{1,3}$ ]]; then
    echo "'$client' is not an IPv4 address." >&2
    exit 1
fi

echo "== installing usbip"
apt-get install -y usbip
modprobe usbip-host || { echo "This kernel has no usbip-host module." >&2; exit 1; }
echo usbip-host > /etc/modules-load.d/printer-usbip.conf

# Only one usbipd: disable a usbipd.service shipped by the distribution.
if systemctl list-unit-files usbipd.service >/dev/null 2>&1; then
    systemctl disable --now usbipd.service 2>/dev/null || true
fi

echo "== installing files"
install -m 0755 "$here/printer-usbip-bind" /usr/local/sbin/
install -m 0644 "$here/printer-usbipd.service" "$here/printer-usbip-bind@.service" \
    /etc/systemd/system/
install -m 0644 "$here/90-printer-usbip.rules" /etc/udev/rules.d/

if [[ -n $client ]]; then
    echo "== firewall: only $client"
    apt-get install -y nftables
    sed "s/@CLIENT@/$client/" "$here/printer-usbip.nft.in" > /etc/printer-usbip.nft
    install -m 0644 "$here/printer-usbip-firewall.service" /etc/systemd/system/
fi

systemctl daemon-reload
if [[ -n $client ]]; then
    systemctl enable --now printer-usbip-firewall.service
fi
systemctl enable --now printer-usbipd.service

echo "== looking for the printer"
udevadm control --reload
udevadm trigger --action=add --subsystem-match=usb --attr-match=idVendor=2408
udevadm settle
sleep 1
usbip list -l
echo
echo "Done. If the printer is switched on, it is listed above as 2408:0003."
