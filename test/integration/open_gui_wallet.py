#!/usr/bin/env python3
"""Opens the XEQMLabs GUI (dom-wallet) and unlocks its wallet. Not a test (used by the
"Open XEQMLabs-GUI" button on test/test_suite.html).

Starts the AppImage with its debugging port unless it is already running that way, then opens
XEQM_TEST_DOM_WALLET (default DOM-Dev-Wallet) with XEQM_TEST_DOM_PASSWORD.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import config, dom  # noqa: E402
from lib.report import run, step  # noqa: E402


NO_LOGIN = "--no-login" in sys.argv


def body():
    password = None if NO_LOGIN else config.password("dom")
    c = dom.ensure_running()
    if NO_LOGIN:
        dom._wait(lambda: c.eval('location.hash') in ("#/wallet-select", "#/wallet") or
                  c.eval('!!document.querySelector(".q-item")'), 60, "the XEQMLabs-GUI start screen")
        where = "its wallet" if c.eval("location.hash") == "#/wallet" else "the wallet list"
        step(f"The XEQMLabs-GUI is open at {where} (not logged in)")
        return
    dom.login(c, password)
    step(f"{config.DOM_WALLET} is open and unlocked")


if __name__ == "__main__":
    run("open_gui_wallet", body)
