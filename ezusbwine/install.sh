#!/bin/bash
# Installs ezusbwine.sys and ezusbwine.inf into a Wine prefix.
#
#   ./install.sh [WINEPREFIX]     (default: ~/.local/share/wineprefixes/maintop)
#
# If ezusbwine.sys is not next to this script, it is built with make first.
# A prebuilt ezusbwine.sys from the GitHub releases can be placed here instead.
set -euo pipefail

PREFIX="${1:-${WINEPREFIX:-$HOME/.local/share/wineprefixes/maintop}}"
HERE="$(cd "$(dirname "$0")" && pwd)"

[ -f "$PREFIX/system.reg" ] || { echo "No Wine prefix found in $PREFIX" >&2; exit 1; }
[ -d "$PREFIX/drive_c/windows/system32/drivers" ] ||
    { echo "$PREFIX has no system32/drivers: is it a 64-bit prefix?" >&2; exit 1; }
[ -f "$HERE/ezusbwine.sys" ] || make -C "$HERE"

export WINEPREFIX="$PREFIX" WINEDEBUG=-all
wineserver -k 2>/dev/null || true

install -m 0644 "$HERE/ezusbwine.sys" "$PREFIX/drive_c/windows/system32/drivers/ezusbwine.sys"
install -m 0644 "$HERE/ezusbwine.inf" "$PREFIX/drive_c/windows/inf/ezusbwine.inf"

# Forget a device that Wine already saw without a driver, so that Wine looks
# for a driver again and finds the .inf.
wine reg delete 'HKLM\System\CurrentControlSet\Enum\USB\VID_2408&PID_0003' /f >/dev/null 2>&1 || true

echo "Installed into $PREFIX"
echo "Log and captures will appear in $PREFIX/drive_c/ezusbwine/"
