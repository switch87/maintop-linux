#!/bin/bash
# Adds MainTop DTP, the MainTop Print Manager and the head calibration tool to
# your application menu (category "Graphics"), with their own icons when
# icoutils (wrestool, icotool) is installed.
#
#   ./install-desktop-entries.sh [WINEPREFIX]   (default: ~/.local/share/wineprefixes/maintop)
#
# Remove them again with:  ./install-desktop-entries.sh --remove
set -euo pipefail

DATA=${XDG_DATA_HOME:-$HOME/.local/share}
APPS=$DATA/applications
ICONS=$DATA/icons/hicolor
IDS=(maintop-dtp maintop-printmanager maintop-calibration)

refresh_menu() {
    [[ -n ${MAINTOP_NO_MENU_REFRESH:-} ]] && return 0
    command -v update-desktop-database >/dev/null && update-desktop-database "$APPS" 2>/dev/null || true
    for k in kbuildsycoca6 kbuildsycoca5; do
        command -v $k >/dev/null && { $k >/dev/null 2>&1 || true; break; }
    done
}

if [[ ${1:-} == --remove ]]; then
    for id in "${IDS[@]}"; do
        rm -f "$APPS/$id.desktop" "$ICONS"/*/apps/"$id".png
    done
    refresh_menu
    echo "Menu entries removed."
    exit 0
fi

PREFIX=${1:-${WINEPREFIX:-$HOME/.local/share/wineprefixes/maintop}}
C=$PREFIX/drive_c
[[ -f $PREFIX/system.reg ]] || { echo "No Wine prefix found in $PREFIX" >&2; exit 1; }
[[ -f $C/MainTop/DTP/DTPW.exe ]] || { echo "MainTop is not installed in C:\\MainTop of $PREFIX" >&2; exit 1; }

# Extract the largest standard-size icon from a Windows executable.
install_icon() {   # exe id
    command -v wrestool >/dev/null && command -v icotool >/dev/null || return 1
    local tmp best="" bestw=0 png w
    tmp=$(mktemp -d)
    wrestool -x -t 14 -o "$tmp" "$1" 2>/dev/null || true
    for ico in "$tmp"/*.ico; do
        [[ -e $ico ]] && icotool -x -o "$tmp" "$ico" 2>/dev/null || true
    done
    for png in "$tmp"/*.png; do
        [[ -e $png ]] || continue
        w=$(basename "$png" | sed -nE 's/.*_([0-9]+)x[0-9]+x[0-9]+\.png$/\1/p')
        case $w in 16|22|24|32|48|64|128|256) ;; *) continue ;; esac
        (( w > bestw )) && { best=$png; bestw=$w; }
    done
    if [[ -n $best ]]; then
        install -D -m 0644 "$best" "$ICONS/${bestw}x${bestw}/apps/$2.png"
    fi
    rm -rf "$tmp"
    [[ -n $best ]]
}

# Write one .desktop file. rel is the path below drive_c, with forward slashes.
entry() {   # id name generic comment rel keywords
    local id=$1 name=$2 generic=$3 comment=$4 rel=$5 keywords=$6
    local exe=$C/$rel dir winpath icon=printer
    dir=$(dirname "$exe")
    # C:\MainTop\DTP\DTPW.exe, with every backslash written as \\\\ (desktop
    # entry escaping plus Exec quoting).
    winpath=$(printf 'C:\\%s' "${rel//\//\\}" | sed 's/\\/\\\\\\\\/g')
    install_icon "$exe" "$id" && icon=$id
    mkdir -p "$APPS"
    cat > "$APPS/$id.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=$name
GenericName=$generic
Comment=$comment
Exec=env "WINEPREFIX=$PREFIX" wine "$winpath"
Path=$dir
Icon=$icon
Categories=Graphics;
Keywords=$keywords
StartupNotify=true
StartupWMClass=$(basename "$exe" | tr '[:upper:]' '[:lower:]')
EOF
    echo "added: $name"
}

entry maintop-dtp "MainTop DTP" "Printer RIP" \
    "Design, rasterise and print on the eco-solvent printer" \
    MainTop/DTP/DTPW.exe "printer;RIP;MainTop;XP600;eco-solvent;"
entry maintop-printmanager "MainTop Print Manager" "Print queue" \
    "Queue and progress of jobs for the eco-solvent printer" \
    MainTop/MON/mt_mon.exe "printer;queue;MainTop;"

calib=$(cd "$C" && ls MainTop/CURVE/CalibrationTool*.exe 2>/dev/null | head -n 1 || true)
if [[ -n $calib ]]; then
    entry maintop-calibration "Printer head calibration" "Printer calibration" \
        "Nozzle check, cleaning and head calibration of the eco-solvent printer" \
        "$calib" "printer;calibration;nozzle;cleaning;XP600;"
else
    echo "skipped: calibration tool (copy it to C:\\MainTop\\CURVE\\CalibrationTool.exe first)"
fi

refresh_menu
echo "Done. The entries are in the Graphics category of your application menu."
