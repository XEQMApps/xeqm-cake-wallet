#!/usr/bin/env python3
"""Opens Cake Wallet and unlocks it with the XEQM wallet password (or, with --no-login, only
starts it and waits for the login screen). Not a test: it just gets the
wallet to its dashboard (used by the "Open wallet" button on test/test_suite.html).

Starts Cake with `make cake-wallet` unless it is already running, waits for the login screen,
and unlocks whichever wallet the login screen shows.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import config  # noqa: E402
from lib.cake import Cake, wait_for  # noqa: E402
from lib.report import run, step  # noqa: E402


NO_LOGIN = "--no-login" in sys.argv


def body():
    password = None if NO_LOGIN else config.password("xeqm")
    cake = Cake()
    cake.ensure_running()
    wait_for(lambda: cake.on_login() or cake.on_dashboard(), 60, "login screen or dashboard")
    if cake.on_dashboard():
        step("Cake is already open and unlocked")
        return
    if NO_LOGIN:
        step("Cake is open at the login screen (not logged in)")
        return
    cake.login(password)
    step("Wallet unlocked")


if __name__ == "__main__":
    run("open_wallet", body)
