#!/usr/bin/env python3
"""xeqm_seed_cross_restore: Cake's test wallet restores in the official XEQMLabs GUI wallet with the
same public spend key, public view key, address and balance, so Cake's seeds are standard XEQM
seeds. Seeds stay in memory only.

Restores from XEQM_TEST_RESTORE_HEIGHT (default 298900, before My XEQM Test Wallet's first
transaction). Deletes its GUI copy "XEQM Test Cross HHMMSS" at the end, pass or fail.
(The GUI -> Cake direction was dropped on 2026-12-01: it re-tests the same seed conversion, and
Cake's new seed box cannot be filled by automation on Wayland.)"""
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import config, dom, flows  # noqa: E402,F401
from lib.cake import Cake, ensure_xeqm_dashboard, find, find_any, labels, set_text, text_of, walk, wait_for  # noqa: E402,F401
from lib.report import check, require_funds, run, step  # noqa: E402,F401
from lib.xeqm_address import public_keys  # noqa: E402


def check_same_keys(expected_addr, got_addr, where):
    """Compare the public spend and view keys inside two addresses, one check each."""
    _, es, ev = public_keys(expected_addr)
    _, gs, gv = public_keys(got_addr)
    step(f"{where}: public spend key {gs}")
    step(f"{where}: public view key  {gv}")
    check(gs == es, f"{where}: the public spend key matches ({es[:16]}…)")
    check(gv == ev, f"{where}: the public view key matches ({ev[:16]}…)")


def body():
    config.require_passwords("xeqm", "dom")
    height = int(os.environ.get("XEQM_TEST_RESTORE_HEIGHT", "298900"))
    name = "XEQM Test Cross " + time.strftime("%H%M%S")
    cake = Cake()
    ensure_xeqm_dashboard(cake)
    flows.wait_ready(cake)
    cake_addr, cake_bal = config.cake_address(), cake.balance()
    words = flows.read_wallet_seed(cake)
    flows.back(cake)
    flows.go_home(cake)

    step("Cake -> XEQMLabs GUI")
    c = dom.ensure_running()
    dom.login(c, config.password("dom"))
    c = dom.switch_wallet(c)
    ok = False
    try:
        dom.restore_from_seed(c, name, words, height, config.password("dom"))
        del words
        dom._wait(lambda: dom.address(c) == cake_addr, 120, "the restored wallet's address")
        check(True, "the GUI shows Cake's address for the restored wallet")
        check_same_keys(cake_addr, dom.address(c), "GUI restore of Cake's seed")
        dom._wait(lambda: dom.unlocked_balance(c) is not None and abs(dom.unlocked_balance(c) - cake_bal) < 1e-9,
                  config.SYNC_TIMEOUT * 4, "the restored balance to match Cake's")
        check(True, f"the GUI shows Cake's balance ({cake_bal} XEQM)")
        ok = True
    finally:
        # Delete the GUI copy, pass or fail, so the next run starts fresh. Guarded by Cake's
        # address: only a wallet with that address is ever deleted.
        try:
            c = dom.delete_wallet(c, name, cake_addr[:20], config.password("dom"))
            check(True, f"deleted the GUI's test copy '{name}'")
        except Exception as e:
            if ok:
                raise
            step(f"could not delete the GUI's test copy '{name}': {e}")
    dom.login(c, config.password("dom"))

if __name__ == "__main__":
    run("xeqm_seed_cross_restore", body)
