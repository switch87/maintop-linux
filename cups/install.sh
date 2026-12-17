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
MIME="$(cups-config --datadir)/mime"

restart_cups() {        # CUPS reads MIME types only when it starts
    if command -v systemctl >/dev/null 2>&1 && systemctl is-active -q cups; then
        systemctl restart cups
    elif command -v rc-service >/dev/null 2>&1; then
        rc-service cupsd restart
    else
        echo "restart CUPS yourself so it reads $MIME/maintop-linux.types" >&2
    fi
}

if [ "$(id -u)" != 0 ]; then
    echo "run as root: sudo $0 ${1:-}" >&2
    exit 1
fi

if [ "${1:-}" = "--uninstall" ]; then
    lpadmin -x "$QUEUE" 2>/dev/null || true
    rm -f "$SERVERBIN/filter/xhgrip" "$SERVERBIN/backend/xhg" "$MIME/maintop-linux.types"
    rm -rf "$LIB"
    restart_cups
    echo "removed the queue $QUEUE, the filter, the backend and $LIB"
    echo "kept the colour tables and the media in $ETC (remove them yourself if you no longer need them)"
    exit 0
fi

USER_HOME=$(getent passwd "${SUDO_USER:-root}" | cut -d: -f6)
TABLES="$USER_HOME/.local/share/maintop-linux/colour"
if ! ls "$TABLES"/*-i*.npz >/dev/null 2>&1; then
    echo "no colour tables in $TABLES: make them first (native/README.md, 'Colour table')" >&2
    exit 1
fi

install -d "$LIB/xhg/gui" "$ETC/colour"
MEDIA="$ETC/media/media.json"                     # the ink settings per medium, kept by xhgcal
install -d -m 755 -o "${SUDO_USER:-root}" "$ETC/media"
if [ ! -e "$MEDIA" ]; then
    OWN="$USER_HOME/.local/share/maintop-linux/media.json"
    [ -f "$OWN" ] || OWN=/dev/null
    install -m 644 -o "${SUDO_USER:-root}" "$OWN" "$MEDIA"
    [ -s "$MEDIA" ] || echo "[]" > "$MEDIA"
fi
PPD=$(mktemp)
trap 'rm -f "$PPD"' EXIT                          # before CUPS restarts: it reads the queue's defaults
PYTHONDONTWRITEBYTECODE=1 XHG_MEDIA="$MEDIA" python3 "$REPO/native/xhgprint" media --ppd "$PPD"
for f in "$REPO"/native/xhg/*.py; do
    install -m 644 "$f" "$LIB/xhg/"
done
install -m 644 "$REPO/native/xhg/gui/__init__.py" "$REPO/native/xhg/gui/i18n.py" "$LIB/xhg/gui/"   # the ink test's texts
install -m 755 "$REPO/cups/xhgrip" "$SERVERBIN/filter/xhgrip"
install -m 700 "$REPO/cups/xhg" "$SERVERBIN/backend/xhg"     # as root, like CUPS's own usb backend
install -m 644 "$REPO/cups/maintop-linux.types" "$MIME/maintop-linux.types"
restart_cups
rm -f "$ETC"/colour/*.npz                         # one table per resolution and Intensity
for t in "$TABLES"/*-i*.npz; do
    install -m 644 "$t" "$ETC/colour/"
done
lpadmin -p "$QUEUE" -E -v xhg://XP600 -P "$PPD" \
    -D "XP600 eco-solvent (maintop-linux)"
echo "installed the queue $QUEUE (xhg://XP600)"
