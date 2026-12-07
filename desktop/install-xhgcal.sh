#!/bin/bash
# Adds the native calibration tool (native/xhgcal) to your application menu.
#
#   ./install-xhgcal.sh            add it
#   ./install-xhgcal.sh --remove   remove it again
set -euo pipefail

DATA=${XDG_DATA_HOME:-$HOME/.local/share}
FILE=$DATA/applications/maintop-linux-xhgcal.desktop

refresh_menu() {
    command -v update-desktop-database >/dev/null && update-desktop-database "$DATA/applications" 2>/dev/null || true
    for k in kbuildsycoca6 kbuildsycoca5; do
        command -v $k >/dev/null && { $k >/dev/null 2>&1 || true; break; }
    done
}

if [[ ${1:-} == --remove ]]; then
    rm -f "$FILE"
    refresh_menu
    echo "Menu entry removed."
    exit 0
fi

EXE=$(cd "$(dirname "$0")/../native" && pwd)/xhgcal
install -d "$DATA/applications"
cat > "$FILE" <<EOF
[Desktop Entry]
Type=Application
Name=XP600 calibration (maintop-linux)
Name[nl]=XP600-kalibratie (maintop-linux)
Comment=The printer's settings, without Wine
Comment[nl]=De instellingen van de printer, zonder Wine
Exec="$EXE"
Icon=printer
Categories=Graphics;Settings;
Terminal=false
EOF
refresh_menu
echo "Added $FILE"
