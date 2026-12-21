# Split the driver from the Wine port, and release it

Date: 2026-12-21. Decided with Gert: repositories `xhg-linux` (driver) and `maintop-linux`
(Wine port), first driver release v0.1.0, and a built-in colour table so the packages print
without MainTop.

## Two repositories

**switch87/xhg-linux** (new, public, LGPL-2.1-or-later): the native driver.

- `xhg/` (the Python package, today `native/xhg/`), `xhgprint`, `xhgcal`, `tests/`, `pages/`;
- `cups/` (filter, backend, PPD, MIME types), the udev rule, the xhgcal menu entry;
- docs: print from programs, protocol, board parameters, higher resolutions,
  troubleshooting (driver part), images, and the driver's specs and plans.

Made with `git filter-repo` from maintop-linux, so the history of those files comes along.

**switch87/maintop-linux** keeps the Wine port: `ezusbwine/`, the MainTop menu entries,
`printserver/` (USB/IP, which both can use), `tools/ezcap.py`, the tutorial and the
how-it-works page. After the driver's release, `native/` and `cups/` leave it and its README
points to xhg-linux, also for making MainTop colour tables.

## Names and places

| What | Before | After |
|---|---|---|
| Python package | `/usr/local/lib/maintop-linux/xhg` | packages: `/usr/lib/xhg-linux/xhg`; generic installer: `/usr/local/lib/xhg-linux/xhg` |
| Commands | `native/xhgprint`, `native/xhgcal` | `/usr/bin/xhgprint`, `/usr/bin/xhgcal` (or `/usr/local/bin`) |
| System settings | `/etc/maintop-linux/{colour,media}` | `/etc/xhg-linux/{colour,media}` |
| User data | `~/.local/share/maintop-linux` | `~/.local/share/xhg-linux` |
| CUPS | `maintop-linux.types`, `xp600-maintop-linux.ppd` | `xhg-linux.types`, `xp600-xhg-linux.ppd` |

The queue stays `XP600` and the backend `xhg://`. Old places keep working: where the new
folder does not exist, the code reads the old one (no data is moved), so Gert's tables,
media, board backups and pairs stay where they are.

## Built-in colour table

`xhg/defaulttable.py` computes a colour table (same shape as a measured one) from a simple
separation of its own, nothing taken from MainTop: C, M, Y = 1 − R, G, B; black ink only
where all three are high (grey component replacement towards full black); each amount
turned into the drop levels 1, 2 and 3; Intensity 1 to 5 scales the ink from most to least.
`find_table` returns a measured table when there is one, else the built-in one, and the
filter and xhgprint say which. Colours will differ from MainTop's; a measured table (from
MainTop through maintop-linux, `xhgprint measure`) still wins.

## Installers

- **Generic** (`install.sh` in the release tarball): copies to `/usr/local`, installs the
  CUPS filter, backend, MIME types and udev rule, and sets up the queue. `--uninstall`.
- **Debian/Ubuntu (.deb) and Fedora/RHEL (.rpm)**: one `nfpm.yaml`, built by a GitHub
  Actions workflow on a version tag; the workflow also installs each package in a
  `debian:stable` and a `fedora:latest` container and rasterises a test PDF through the
  filter. Dependencies: python3, numpy, Pillow, poppler-utils, librsvg, cups, libusb-1.0;
  PySide6 recommended (xhgcal only).
- **Gentoo**: `net-print/xhg-linux-0.1.0.ebuild` in the ::snakebyte overlay, from the
  release tarball.
- Queue: `xhgprint queue` (as root) creates or updates XP600; the packages run it after
  installing, and it does nothing harmful when CUPS is not running.

## Release v0.1.0

Tag `v0.1.0` in xhg-linux; release notes in English (what works and was printed, what is
experimental, supported modes 360 × 720 / 1080 / 1440), assets: tarball, .deb, .rpm.
Publishing the repository and the release waits for Gert's OK.

## Testing

All tests in the new layout (with the reference pairs and captures where present), the
filter on a test PDF with only the built-in table, the packages in containers in CI, and on
gaia: Gert's install moved to the package layout with his measured tables still used.
