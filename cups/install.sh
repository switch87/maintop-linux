#!/bin/sh
# SPDX-License-Identifier: LGPL-2.1-or-later
# Install (or with --uninstall remove) the CUPS queue XP600 of maintop-linux:
# print from Inkscape, VectorCraft or any program through the native RIP.
# Run as root from the repository:  sudo cups/install.sh  [--uninstall]
set -eu

QUEUE=XP600
LIB=/usr/local/lib/maintop-linux
ETC=/etc/maintop-linux
REPO=$(cd "$(dirname "$0")/.." && pwd)
SERVERBIN=$(cups-config --serverbin)

if [ "$(id -u)" != 0 ]; then
    echo "run as root: sudo $0 ${1:-}" >&2
    exit 1
fi

if [ "${1:-}" = "--uninstall" ]; then
    lpadmin -x "$QUEUE" 2>/dev/null || true
    rm -f "$SERVERBIN/filter/xhgrip" "$SERVERBIN/backend/xhg"
    rm -rf "$LIB"
    echo "removed the queue $QUEUE, the filter, the backend and $LIB"
    echo "kept the colour tables in $ETC (remove them yourself if you no longer need them)"
    exit 0
fi

USER_HOME=$(getent passwd "${SUDO_USER:-root}" | cut -d: -f6)
TABLES="$USER_HOME/.local/share/maintop-linux/colour"
if [ ! -f "$TABLES/720.npz" ] && [ ! -f "$TABLES/1080.npz" ]; then
    echo "no colour tables in $TABLES: make them first (native/README.md, 'Colour table')" >&2
    exit 1
fi

install -d "$LIB/xhg" "$ETC/colour"
for f in "$REPO"/native/xhg/*.py; do
    install -m 644 "$f" "$LIB/xhg/"
done
install -m 755 "$REPO/cups/xhgrip" "$SERVERBIN/filter/xhgrip"
install -m 700 "$REPO/cups/xhg" "$SERVERBIN/backend/xhg"     # as root, like CUPS's own usb backend
for t in 720 1080; do
    if [ -f "$TABLES/$t.npz" ]; then
        install -m 644 "$TABLES/$t.npz" "$ETC/colour/$t.npz"
    fi
done
lpadmin -p "$QUEUE" -E -v xhg://XP600 -P "$REPO/cups/xp600-maintop-linux.ppd" \
    -D "XP600 eco-solvent (maintop-linux)"
echo "installed the queue $QUEUE (xhg://XP600)"
