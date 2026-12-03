#!/bin/bash
# Installs the USB/IP client service on the PC that runs MainTop (systemd).
#
#   sudo ./install-client.sh printserver.local    # or the IP address of the Pi
# SPDX-License-Identifier: LGPL-2.1-or-later
set -euo pipefail

here=$(dirname "$(readlink -f "$0")")
server=${1:?usage: sudo ./install-client.sh <hostname-or-IP-of-the-Pi>}

[[ $EUID -eq 0 ]] || { echo "Run this with sudo." >&2; exit 1; }

if ! command -v usbip >/dev/null; then
    cat >&2 <<'EOF'
The usbip tool is not installed. Install it first:
  Debian:         apt install usbip
  Ubuntu:         apt install linux-tools-generic
  Fedora:         dnf install usbip
  Arch:           pacman -S usbip
  Gentoo:         echo "net-misc/usbip ~amd64" > /etc/portage/package.accept_keywords/usbip
                  emerge net-misc/usbip
EOF
    exit 1
fi

modprobe vhci-hcd || { echo "This kernel has no vhci-hcd module (CONFIG_USBIP_VHCI_HCD)." >&2; exit 1; }
echo vhci-hcd > /etc/modules-load.d/printer-usbip.conf

install -m 0755 "$here/printer-usbip-attach" /usr/local/sbin/
install -m 0644 "$here/printer-usbip-attach.service" /etc/systemd/system/
printf 'SERVER=%s\n' "$server" > /etc/printer-usbip.conf

systemctl daemon-reload
systemctl enable --now printer-usbip-attach.service
sleep 3
systemctl --no-pager status printer-usbip-attach.service | tail -n 5
