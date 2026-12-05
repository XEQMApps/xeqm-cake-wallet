#!/usr/bin/env python3
"""Creates the XEQM test wallet (config.CAKE_WALLET, "My XEQM Test Wallet") in your NORMAL Cake
(the one `make cake-wallet` opens) when it doesn't exist yet. Not a test: B4-B24 use this wallet.

Opens Cake, logs in to whatever wallet is current, then Wallets -> Create New Wallet -> XEQM ->
Create New Seed with the usual password, and ends on the new wallet's dashboard. Existing wallets
are left alone. The seed is never printed: back it up yourself from Settings -> Recovery & Keys,
because this wallet will hold real XEQM.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import config  # noqa: E402
from lib.cake import Cake, wait_for  # noqa: E402
from lib.report import check, run, step  # noqa: E402
from xeqm_create_wallet import check_created, create_xeqm_wallet  # noqa: E402


def body():
    config.require_passwords("xeqm")
    wdir = config.CAKE_DATA / "wallets" / "xeqm" / config.CAKE_WALLET
    if wdir.exists():
        step(f"{config.CAKE_WALLET} already exists ({wdir}); nothing to do")
        return
    cake = Cake()                      # normal profile; refuses if a test-profile Cake is open
    cake.ensure_running()
    wait_for(lambda: cake.on_login() or cake.on_dashboard(), 90, "login screen or dashboard")
    if cake.on_login():
        cake.login(config.password("xeqm"))
    step(f"Creating {config.CAKE_WALLET} in your normal Cake")
    create_xeqm_wallet(cake, config.CAKE_WALLET)
    check_created(cake, config.CAKE_WALLET)
    check(True, f"{config.CAKE_WALLET} is ready. Back up its seed: Settings -> Recovery & Keys")


if __name__ == "__main__":
    run("setup_xeqm_test_wallet", body)
