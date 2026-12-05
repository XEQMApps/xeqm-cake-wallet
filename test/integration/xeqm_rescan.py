#!/usr/bin/env python3
"""xeqm_rescan: a rescan from a block height brings back the same balance and history, moving
between screens during the rescan never freezes the app (audit X-M4; this was
xeqm_responsive_during_rescan), and the rescan height survives a restart (no new rescan from block 0).

XEQM_TEST_RESCAN_HEIGHT (default 298900, before My XEQM Test Wallet's first transaction) must be before the wallet's first transaction."""
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import config, dom, flows  # noqa: E402,F401
from lib.cake import Cake, ensure_xeqm_dashboard, find, find_any, labels, set_text, text_of, walk, wait_for  # noqa: E402,F401
from lib.report import check, require_funds, run, step  # noqa: E402,F401

def timed(what, fn, limit=10):
    t = time.time()
    fn()
    took = time.time() - t
    check(took <= limit, f"{what} opened in {took:.1f} s")


def body():
    config.require_passwords("xeqm")
    cake = Cake()
    ensure_xeqm_dashboard(cake)
    flows.wait_ready(cake)
    bal, hist = cake.balance(), cake.history()
    height = int(os.environ.get("XEQM_TEST_RESCAN_HEIGHT", "298900"))
    cake.start_freeze_monitor()
    flows.rescan_from(cake, height)
    flows.go_home(cake)
    try:
        wait_for(lambda: "READY" not in cake.sync_panel(), 60, "the sync panel to leave READY", interval=1)
        step(f"Sync panel: {cake.sync_panel()}")
    except TimeoutError:
        step("Sync panel stayed READY (rescan was very quick)")
    # (was xeqm_responsive_during_rescan, audit X-M4) move between screens while the rescan runs
    for i in range(3):
        step(f"Round {i + 1} of 3 while the rescan runs ({cake.sync_panel()[:60]})")
        timed("Settings", lambda: flows.open_settings(cake))
        timed("Home", lambda: flows.go_home(cake))
        timed("Receive", lambda: flows.tap_any(cake.app, "Receive", labels=("Receive",), role="button"))
        timed("Home again", lambda: (flows.back(cake), flows.go_home(cake)))
        timed("Wallets", lambda: flows.tap_any(cake.app, "the Wallets tab", labels=("Wallets",), role="button"))
        timed("Home", lambda: flows.go_home(cake))
    check(cake.stop_freeze_monitor() is None, "UI thread never blocked on the wallet lock for 6 s")
    flows.wait_ready(cake, config.SYNC_TIMEOUT * 4)
    check(cake.balance() == bal, f"balance after the rescan matches ({cake.balance()} vs {bal})")
    check(cake.history()[:5] == hist[:5], "history after the rescan matches")
    cake = flows.restart(cake)
    lowest = None
    end = time.time() + 45
    while time.time() < end:
        wh, _ = cake.sync_heights()
        if wh is not None:
            lowest = wh if lowest is None else min(lowest, wh)
        time.sleep(3)
    check(lowest is None or lowest >= height, f"after the restart the wallet never scans below {height} (lowest seen {lowest})")
    flows.wait_ready(cake, config.SYNC_TIMEOUT * 2)
    check(cake.balance() == bal, f"balance still correct after the restart ({cake.balance()})")

if __name__ == "__main__":
    run("xeqm_rescan", body)
