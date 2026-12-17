# SPDX-License-Identifier: LGPL-2.1-or-later
"""Tests for the media in the CUPS queue, with stand-ins for lpoptions, lpadmin and pkexec."""
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from xhg import cupsfilter, cupsqueue, media                 # noqa: E402

PAPER, WOOL = media.Medium("Paper", 4, black=0.25), media.Medium("Wool", deep_black=True)
NEW = "Resolution/Resolution: *720dpi 1080dpi\nXHGMedium/Medium: {}\nXHGBlack/Colour: Medium *0.5 0\n"


@pytest.fixture
def queue(tmp_path, monkeypatch):
    """queue(lpoptions text, exit code of pkexec) puts the stand-ins in place."""
    def make(text, answer=0):
        (tmp_path / "options").write_text(text)
        for name, script in (("lpoptions", f"cat {tmp_path}/options"), ("lpadmin", "exit 9"),
                             ("pkexec", f'cp "$5" {tmp_path}/new.ppd; echo "$@" > {tmp_path}/asked; '
                                        f'echo "lpadmin: no" >&2; exit {answer}')):
            (tmp_path / name).write_text(f"#!/bin/sh\n{script}\n")
            (tmp_path / name).chmod(0o755)
        monkeypatch.setenv("PATH", f"{tmp_path}:{os.environ['PATH']}")
        return tmp_path
    return make


def test_update_sends_the_names_and_keeps_the_defaults(queue):
    folder = queue(NEW.format("Standard *Paper"))
    assert cupsqueue.update([PAPER, WOOL]) is True
    assert f"{folder}/lpadmin -p XP600 -P " in (folder / "asked").read_text()
    assert "*XHGMedium Wool/Wool:" in (folder / "new.ppd").read_text(encoding="latin-1")
    defaults = cupsfilter.ppd_defaults(folder / "new.ppd")
    assert (defaults["Resolution"], defaults["XHGMedium"], defaults["XHGBlack"]) == ("720dpi", "Paper", "0.5")


def test_a_default_that_is_gone_becomes_standard(queue):
    folder = queue(NEW.format("Standard *Paper"))
    cupsqueue.update([WOOL])
    assert cupsfilter.ppd_defaults(folder / "new.ppd")["XHGMedium"] == "Standard"


def test_the_users_own_defaults_stay_out_of_the_queue(queue, tmp_path, monkeypatch):
    # lpoptions mixes ~/.cups/lpoptions in, and the PPD is everybody's
    folder = queue("")
    (folder / "lpoptions").write_text('#!/bin/sh\n[ -e "$HOME/.cups/lpoptions" ] && echo "Resolution/R: *720dpi 1080dpi"\n')
    (tmp_path / "home" / ".cups").mkdir(parents=True)
    (tmp_path / "home" / ".cups" / "lpoptions").write_text("Default XP600 Resolution=720dpi\n")
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    assert cupsqueue.options() == {}


def test_update_asks_nothing_when_the_names_are_there(queue):
    folder = queue(NEW.format("*Standard Wool Paper"))
    assert cupsqueue.update([PAPER, WOOL]) is False
    assert not (folder / "new.ppd").exists()


@pytest.mark.parametrize("text, answer, message", [
    ("XHGIntensity/Ink: 1 *2", 0, "install the print queue first"),
    ("", 0, "install the print queue first"),
    (NEW.format("*Standard"), 126, "no permission"),
    (NEW.format("*Standard"), 1, "lpadmin: no"),
])
def test_update_says_what_went_wrong(queue, text, answer, message):
    queue(text, answer)
    with pytest.raises(RuntimeError, match=message):
        cupsqueue.update([PAPER])


def test_the_queue_from_before_the_media_starts_with_the_medium(queue):
    queue("PageSize/Media Size: A4 *A3 Custom.WIDTHxHEIGHT\nXHGIntensity/Ink: 1 *2 3\nXHGDeepBlack/Deep: True *False")
    text = cupsqueue.ppd([PAPER], cupsqueue.options())
    assert "*DefaultXHGIntensity: Medium\n" in text and "*DefaultXHGDeepBlack: Medium\n" in text
    for name in cupsqueue.PAGE:
        assert f"*Default{name}: A3\n" in text
