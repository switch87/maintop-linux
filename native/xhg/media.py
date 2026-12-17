# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Gert Pellin
"""Media: named sets of ink settings (paper, vinyl, cloth, ...) to pick when printing.

They are kept in one JSON file, a list of objects with a name and the settings that differ
from STANDARD, which prints as MainTop does at Intensity 2. The file is
/etc/maintop-linux/media/media.json once the CUPS queue is installed (the filter runs as
another user; cups/install.sh gives the folder to the user who installs), before that it is
in the user's own folder. The print dialog's list of media is in the queue's PPD (ppd()).
"""
import json
import math
import os
import re
import unicodedata
from dataclasses import asdict, dataclass, fields, replace
from pathlib import Path

from .ink import Ink

SYSTEM = "/etc/maintop-linux/media/media.json"
LONGEST = 60                 # a name; the text of a choice in a PPD is at most 80
INKS = tuple(f.name for f in fields(Ink))


class MediaError(ValueError):
    pass


@dataclass(frozen=True)
class Medium:
    name: str
    intensity: float = 2
    black: float = 1
    k: float = 1
    c: float = 1
    m: float = 1
    y: float = 1
    limit: float = 0
    deep_black: bool = False

    def __post_init__(self):
        if not isinstance(self.name, str) or not slug(self.name):
            raise MediaError("a medium needs a name with a letter or a digit in it")
        if not self.name.isprintable() or slug(self.name).lower() == "custom":       # Custom means something in a PPD
            raise MediaError(f"a medium cannot be called {self.name!r}" if not self.name.isprintable()
                             else f"a medium cannot be called {self.name}")
        if len(self.name) > LONGEST:
            raise MediaError(f"the name of a medium has at most {LONGEST} characters")
        for f in fields(self)[1:-1]:
            value = getattr(self, f.name)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                raise MediaError(f"{self.name}: {f.name} must be a number, not {value!r}")
        if not isinstance(self.deep_black, bool):
            raise MediaError(f"{self.name}: deep_black must be true or false, not {self.deep_black!r}")
        try:
            self.ink
        except ValueError as e:
            raise MediaError(f"{self.name}: {e}") from None

    @property
    def ink(self):
        return Ink(**{name: getattr(self, name) for name in INKS})

    @property
    def slug(self):
        return slug(self.name)

    def __str__(self):
        parts = [f"Intensity {self.intensity:g}"]
        parts += [f"{name} {getattr(self, name):g}" for name in INKS if getattr(self, name) != getattr(STANDARD, name)]
        return ", ".join(parts + ["deep black"] * self.deep_black)


def slug(name):
    """The name as a word for CUPS options: letters, digits and dashes, at most 40."""
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return re.sub(r"[^A-Za-z0-9]+", "-", plain)[:40].strip("-")


STANDARD = Medium("Standard")


def path(environ=os.environ, system=SYSTEM):
    if environ.get("XHG_MEDIA"):
        return Path(environ["XHG_MEDIA"])
    if os.path.exists(system):
        return Path(system)
    base = environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    return Path(base) / "maintop-linux" / "media.json"


def check(media):
    """The media as a list, with names that the print dialog can tell apart."""
    media = list(media)
    seen = {STANDARD.slug.lower(): STANDARD.name}
    for medium in media:
        key = medium.slug.lower()
        if key in seen:
            raise MediaError(f"there is already a medium {seen[key]}")
        seen[key] = medium.name
    return media


def load(file=None):
    """The media in the file, without STANDARD; none if there is no file."""
    file = Path(file or path())
    try:
        rows = json.loads(file.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []
    except (OSError, ValueError) as e:
        raise MediaError(f"cannot read {file}: {e}") from e
    known = {f.name for f in fields(Medium)}
    if not isinstance(rows, list) or not all(isinstance(r, dict) and "name" in r for r in rows):
        raise MediaError(f"{file} is not a list of media")
    for row in rows:
        if set(row) - known:
            raise MediaError(f"{file}: unknown setting {sorted(set(row) - known)[0]}")
    try:
        return check(Medium(**row) for row in rows)
    except MediaError as e:
        raise MediaError(f"{file}: {e}") from e


def save(media, file=None):
    """Write the media: a new file in the place of the old one, so there is always a whole one."""
    rows = [{k: v for k, v in asdict(m).items() if k == "name" or v != getattr(STANDARD, k)}
            for m in check(media)]
    file = Path(file or path())
    text = json.dumps(rows, indent=2, ensure_ascii=False) + "\n"
    file.parent.mkdir(parents=True, exist_ok=True)
    real = file.resolve()                                # a link stays a link
    new = real.with_name(f".{real.name}.{os.getpid()}")
    try:
        with open(new, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(new, 0o644)                             # the print filter is another user
        os.replace(new, real)
    finally:
        new.unlink(missing_ok=True)
    return file


def find(name, media):
    """The medium with this name (or its slug), in any case."""
    for medium in [STANDARD, *media]:
        if name.lower() in (medium.name.lower(), medium.slug.lower()):
            return medium
    raise MediaError(f"there is no medium {name}; there is: "
                     + ", ".join(m.name for m in [STANDARD, *media]))


def change(medium, **settings):
    """The medium with the settings that are not None."""
    return replace(medium, **{k: v for k, v in settings.items() if v is not None})


def ppd(text, media):
    """The queue's PPD with the media as choices of *XHGMedium."""
    lines = ""
    for medium in check(media):
        label = " ".join(re.sub(r'[:/<>"]', " ", medium.name).split())       # what a PPD text cannot have
        lines += f'*XHGMedium {medium.slug}/{label}: ""\n'
    mark = "*CloseUI: *XHGMedium"
    if text.count(mark) != 1:
        raise MediaError("the PPD has no list of media")
    return text.replace(mark, lines + mark)
