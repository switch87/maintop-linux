# SPDX-License-Identifier: LGPL-2.1-or-later
"""Tests for the calibration tool's window (offscreen)."""
import os
import struct
import sys

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from xhg.gui import i18n                     # noqa: E402


def test_dutch_when_the_system_speaks_dutch():
    assert i18n.tr("Read from printer", "nl") == "Uitlezen"
    assert i18n.tr("Read from printer", "en") == "Read from printer"
    assert i18n.tr("unknown text", "nl") == "unknown text"
    assert i18n.language({"LANGUAGE": "nl_BE:nl", "LANG": "en_US.UTF-8"}) == "nl"
    assert i18n.language({"LANG": "nl_BE.UTF-8"}) == "nl"
    assert i18n.language({}) == "en"
