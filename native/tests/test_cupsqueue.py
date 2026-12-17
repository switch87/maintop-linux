# SPDX-License-Identifier: LGPL-2.1-or-later
"""Tests for the media in the CUPS queue, with stand-ins for CUPS and pkexec."""
import os
import re
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from xhg import cupsfilter, cupsqueue, media                 # noqa: E402

PAPER, WOOL = media.Medium("Paper", 4, black=0.25), media.Medium("Wool", deep_black=True)
OLD = "*DefaultPageSize: A3\n*DefaultPageRegion: A3\n*DefaultXHGIntensity: 4\n*DefaultXHGDeepBlack: False\n"


@pytest.fixture
def queue(tmp_path, monkeypatch):
    """queue(PPD of the queue, exit code of pkexec) -> the list of commands; the PPD that
    would go to CUPS ends up in new.ppd. Nothing can reach the real queue."""
    def make(text, code=0):
        asked = []

        def run(command, **kw):
            asked.append(command)
            (tmp_path / "new.ppd").write_bytes(open(command[-1], "rb").read())
            return subprocess.CompletedProcess(command, code, "", "lpadmin: no\n" if code else "")
        monkeypatch.setattr(cupsqueue, "current", lambda: text)
        monkeypatch.setattr(cupsqueue.subprocess, "run", run)
        return asked
    return make


def with_defaults(known, **defaults):
    """The queue's PPD with these media and defaults."""
    text = cupsqueue.ppd(known)
    for option, value in defaults.items():
        line = f"*Default{option}: "
        assert line in text
        text = "\n".join(line + value if x.startswith(line) else x for x in text.split("\n"))
    return text


def test_update_sends_the_names_and_keeps_the_defaults(queue, tmp_path):
    asked = queue(with_defaults([PAPER], PageSize="A2", Resolution="720dpi", XHGMedium="Paper", XHGBlack="0.5"))
    assert cupsqueue.update([PAPER, WOOL]) is True
    assert len(asked) == 1 and asked[0][0] == "pkexec" and os.path.basename(asked[0][1]) == "lpadmin"
    assert asked[0][2:5] == ["-p", "XP600", "-P"]
    assert cupsqueue.names((tmp_path / "new.ppd").read_text(encoding="latin-1")) == {"Standard", "Paper", "Wool"}
    got = cupsfilter.ppd_defaults(tmp_path / "new.ppd")
    assert (got["PageSize"], got["Resolution"], got["XHGMedium"], got["XHGBlack"], got["XHGLimit"]) == (
        "A2", "720dpi", "Paper", "0.5", "Medium")


@pytest.mark.parametrize("default, kept", [("720dpi", "720dpi"), ("1080dpi", "1080dpi"),
                                           ("720x1440dpi", "1080dpi")])     # a choice that is not there
def test_the_resolutions_and_their_default_stay(default, kept):
    text = cupsqueue.ppd([PAPER], with_defaults([WOOL], Resolution=default))
    assert sorted(re.findall(r"^\*Resolution (\S+?)/", text, re.M)) == sorted(cupsfilter.RESOLUTIONS)
    assert re.findall(r"^\*DefaultResolution: (\S+)", text, re.M) == [kept]


def test_a_custom_page_size_stays_the_default(queue, tmp_path):
    queue(with_defaults([PAPER], PageSize="Custom.400x500"))
    cupsqueue.update([WOOL])
    assert cupsfilter.ppd_defaults(tmp_path / "new.ppd")["PageSize"] == "Custom.400x500"


def test_a_default_that_is_gone_becomes_standard(queue, tmp_path):
    queue(with_defaults([PAPER], XHGMedium="Paper"))
    cupsqueue.update([WOOL])
    assert cupsfilter.ppd_defaults(tmp_path / "new.ppd")["XHGMedium"] == "Standard"


def test_update_asks_nothing_when_the_names_are_there(queue):
    asked = queue(with_defaults([WOOL, PAPER]))
    assert cupsqueue.update([PAPER, WOOL]) is False and asked == []


@pytest.mark.parametrize("text, code, message", [
    (OLD, 0, "install the print queue first"),
    ("", 0, "install the print queue first"),
    (None, 126, "no permission"),
    (None, 1, "lpadmin: no"),
])
def test_update_says_what_went_wrong(queue, text, code, message):
    queue(with_defaults([]) if text is None else text, code)
    with pytest.raises(RuntimeError, match=message):
        cupsqueue.update([PAPER])


def test_the_queue_from_before_the_media_starts_with_the_medium(tmp_path):
    (tmp_path / "q.ppd").write_text(cupsqueue.ppd([PAPER], OLD), encoding="latin-1")
    got = cupsfilter.ppd_defaults(tmp_path / "q.ppd")
    assert (got["PageSize"], got["PageRegion"]) == ("A3", "A3")
    assert got["XHGIntensity"] == got["XHGDeepBlack"] == "Medium"
