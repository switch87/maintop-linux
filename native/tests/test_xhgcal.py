# SPDX-License-Identifier: LGPL-2.1-or-later
"""Tests for how xhgcal starts xhgprint, with a stand-in for xhgprint."""
import json
import os
import subprocess
import sys
import time
from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_loader

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
TOOL = os.path.join(os.path.dirname(HERE), "xhgcal")
sys.path.insert(0, os.path.dirname(HERE))

from xhg import media                          # noqa: E402


@pytest.fixture
def xhgcal(tmp_path):
    """xhgcal(code) -> the module, which runs `code` in stead of xhgprint."""
    def load(code):
        (tmp_path / "xhgprint").write_text(code)
        loader = SourceFileLoader("xhgcal", TOOL)
        module = module_from_spec(spec_from_loader("xhgcal", loader))
        loader.exec_module(module)
        module.HERE = str(tmp_path)
        return module
    return load


def test_ink_test_of_a_medium_that_is_not_saved(xhgcal, tmp_path):
    tool = xhgcal("import json, os, sys\n"
                  f"json.dump([sys.argv[1:], json.load(open(os.environ['XHG_MEDIA']))], open({str(tmp_path / 'got')!r}, 'w'))")
    tool.print_ink_test(media.Medium("Dik papier", 4, black=0.5))
    args, file = json.loads((tmp_path / "got").read_text())
    assert args == ["inktest", "--medium", "Dik papier", "--dpi", "1080", "--yes"]
    assert file == [{"name": "Dik papier", "intensity": 4, "black": 0.5}]
    tool.print_ink_test(media.STANDARD)
    assert json.loads((tmp_path / "got").read_text())[1] == []


@pytest.mark.parametrize("code, message", [
    ("import sys; print('pass 1'); sys.exit('xhgprint: no printer')", "^xhgprint: no printer$"),
    ("print('pass 1\\npass 2\\nfailed: timeout\\nSwitch the printer off'); raise SystemExit(1)",
     "^failed: timeout Switch the printer off$"),
    ("raise SystemExit(3)", r"xhgprint go failed \(3\)"),
])
def test_a_print_that_fails_says_why(xhgcal, code, message):
    with pytest.raises(RuntimeError, match=message):
        xhgcal(code).print_origin_test()


def test_a_print_goes_on_when_the_window_closes(xhgcal, tmp_path):
    # its progress went to a pipe of the window's, and the job stopped halfway when that closed
    code = ("import time\nfor i in range(12):\n    print('pass', i, flush=True); time.sleep(0.05)\n"
            f"open({str(tmp_path / 'done')!r}, 'w')")
    xhgcal(code)
    window = ("import sys, threading, time\n"
              "from importlib.machinery import SourceFileLoader\n"
              "from importlib.util import module_from_spec, spec_from_loader\n"
              f"loader = SourceFileLoader('xhgcal', {TOOL!r})\n"
              "m = module_from_spec(spec_from_loader('xhgcal', loader)); loader.exec_module(m)\n"
              f"m.HERE = {str(tmp_path)!r}\n"
              "threading.Thread(target=m.print_origin_test, daemon=True).start(); time.sleep(0.3)")
    subprocess.run([sys.executable, "-c", window], check=True)
    assert not (tmp_path / "done").exists()
    for _ in range(100):
        if (tmp_path / "done").exists():
            return
        time.sleep(0.05)
    raise AssertionError("the print stopped with the window")
