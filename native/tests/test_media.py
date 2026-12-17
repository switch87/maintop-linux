# SPDX-License-Identifier: LGPL-2.1-or-later
"""Tests for the media (named ink settings), their file and their place in the PPD."""
import json
import os
import shutil
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from xhg import media                          # noqa: E402
from xhg.media import STANDARD, Medium, MediaError         # noqa: E402

PPD = os.path.join(os.path.dirname(os.path.dirname(HERE)), "cups", "xp600-maintop-linux.ppd")
PAPER, WOOL = Medium("Dik papier", 4, black=0.25, limit=4.5), Medium("Wol", deep_black=True)


def test_media_survive_the_file(tmp_path):
    file = tmp_path / "a" / "media.json"
    assert media.load(file) == []                             # no file: no media
    media.save([PAPER, WOOL], file)
    assert media.load(file) == [PAPER, WOOL]
    assert json.loads(file.read_text()) == [           # only what differs from Standard
        {"name": "Dik papier", "intensity": 4, "black": 0.25, "limit": 4.5},
        {"name": "Wol", "deep_black": True}]


def test_a_save_that_fails_keeps_the_old_media(tmp_path, monkeypatch):
    file = media.save([PAPER], tmp_path / "media.json")

    def full(fd):
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(os, "fsync", full)
    with pytest.raises(OSError, match="No space"):
        media.save([PAPER, WOOL], file)
    assert media.load(file) == [PAPER] and os.listdir(tmp_path) == ["media.json"]


def test_the_print_filter_may_read_what_is_saved(tmp_path):
    old = os.umask(0o077)
    try:
        file = media.save([PAPER], tmp_path / "media.json")
    finally:
        os.umask(old)
    assert file.stat().st_mode & 0o777 == 0o644


def test_save_follows_a_link(tmp_path):
    (tmp_path / "real.json").write_text("[]")
    (tmp_path / "media.json").symlink_to("real.json")
    media.save([PAPER], tmp_path / "media.json")
    assert (tmp_path / "media.json").is_symlink() and media.load(tmp_path / "real.json") == [PAPER]


@pytest.mark.parametrize("text, message", [
    ("{", "cannot read"),
    ('{"name": "x"}', "not a list"),
    ('[{"black": 1}]', "not a list"),
    ('[{"name": "x", "colour": 1}]', "unknown setting colour"),
    ('[{"name": "x", "black": 2}]', "x: black must be from 0 to 1"),
    ('[{"name": "x", "black": "1"}]', "x: black must be a number"),
    ('[{"name": "x", "limit": NaN}]', "x: limit must be a number"),
    ('[{"name": "x", "deep_black": 1}]', "x: deep_black must be true or false"),
    ('[{"name": "!"}]', "needs a name"),
    ('[{"name": 3}]', "needs a name"),
    ('[{"name": "custom"}]', "cannot be called custom"),              # a word of its own in a PPD
    ('[{"name": "a\\tb"}]', "cannot be called"),
    (json.dumps([{"name": "x" * 61}]), "at most 60 characters"),
    ('[{"name": "a b"}, {"name": "A-B"}]', "already a medium a b"),
    ('[{"name": "standard"}]', "already a medium Standard"),
])
def test_a_bad_file_is_refused_with_a_reason(tmp_path, text, message):
    file = tmp_path / "media.json"
    file.write_text(text)
    with pytest.raises(MediaError, match=message):
        media.load(file)


def test_find_by_name_or_slug():
    known = [PAPER, WOOL]
    assert media.find("dik papier", known) is PAPER and media.find("Dik-papier", known) is PAPER
    assert media.find("Standard", known) is STANDARD
    with pytest.raises(MediaError, match="no medium vinyl; there is: Standard, Dik papier, Wol"):
        media.find("vinyl", known)


def test_slug_is_one_word_for_cups():
    assert media.slug("Crème papier: 90 g/m²") == "Creme-papier-90-g-m2"
    assert len(media.slug("a" * 60)) == 40


def test_change_leaves_none_alone():
    assert media.change(PAPER, black=None, m=0.5) == Medium("Dik papier", 4, black=0.25, m=0.5, limit=4.5)


def test_the_system_file_goes_before_the_users(tmp_path):
    env = {"XDG_DATA_HOME": str(tmp_path)}
    assert media.path(env, tmp_path / "etc.json") == tmp_path / "maintop-linux" / "media.json"
    (tmp_path / "etc.json").write_text("[]")
    assert media.path(env, tmp_path / "etc.json") == tmp_path / "etc.json"
    assert str(media.path({**env, "XHG_MEDIA": "/x.json"}, tmp_path / "etc.json")) == "/x.json"


@pytest.mark.skipif(not shutil.which("cupstestppd"), reason="needs cupstestppd")
def test_ppd_lists_the_media(tmp_path):
    with open(PPD, encoding="latin-1") as f:
        text = media.ppd(f.read(), [PAPER, Medium('Crème: "90 g/m"')])
    (tmp_path / "q.ppd").write_text(text, encoding="latin-1")
    assert '*XHGMedium Dik-papier/Dik papier: ""\n*XHGMedium Creme-90-g-m/Crème 90 g m: ""\n*CloseUI' in text
    subprocess.run(["cupstestppd", "-q", "-W", "sizes", "-W", "filters", str(tmp_path / "q.ppd")], check=True)
