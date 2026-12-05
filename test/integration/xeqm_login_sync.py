#!/usr/bin/env python3
"""xeqm_login_sync (B2): My XEQM Test Wallet logs in and syncs to the chain tip.

Reopens Cake to the login screen, logs in, and makes sure My XEQM Test Wallet is open.
Checks: right after B1 creates it, the wallet starts near the chain tip, not from an old block; the
sync panel reads READY with wallet block = chain block; the node is a public XEQMLabs node on 9232;
a balance is shown; no UI freeze.
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import config, flows  # noqa: E402
from lib.cake import Cake, ensure_xeqm_dashboard, find, find_any, find_app, labels, wait_for  # noqa: E402
from lib.report import check, run, step  # noqa: E402

START_MARGIN = int(os.environ.get("XEQM_TEST_NEW_WALLET_START_MARGIN", "2000"))   # blocks


def body():
    config.require_passwords("xeqm")
    wallet = config.CAKE_WALLET
    brand_new = config.FRESH_STATE.exists() and config.FRESH_STATE.read_text().strip() == wallet
    cake = Cake()
    cake.ensure_running()
    if not cake.launched_here:
        step("Restarting Cake so the login is tested too")
        cake = flows.restart_to_login(cake)
    wait_for(lambda: cake.on_login() or cake.on_dashboard(), 90, "the login screen")
    if cake.on_login():
        cake.login(config.password("xeqm"))
    ensure_xeqm_dashboard(cake)
    cake.start_freeze_monitor()
    wait_for(lambda: cake.on_dashboard() and cake.sync_panel(), 90, "the XEQM sync panel")

    node = flows.node_height()
    first, _ = wait_for(lambda: (lambda h: h if h[0] is not None else None)(cake.sync_heights()), 60,
                        "the first wallet block height")
    step(f"First wallet height seen: {first}; chain (node): {node}")
    if brand_new:
        check(node is None or first >= node - START_MARGIN,
              f"the new wallet starts near the chain tip (block {first}, chain {node}), not from an old block")

    step("Waiting for the sync panel to read READY")
    flows.wait_ready(cake)
    panel = cake.sync_panel()
    step(f"Sync panel: {panel}")
    wallet_h, chain_h = cake.sync_heights()
    check(wallet_h is not None and chain_h, "sync panel shows wallet and chain block heights")
    check(chain_h - wallet_h <= 1, f"wallet block {wallet_h} is at the chain tip {chain_h}")
    check("xeqmlabs.com:9232" in panel, "connected to a public XEQMLabs node on 9232")
    check(cake.balance() is not None, f"balance is displayed ({cake.balance()} XEQM)")
    check(cake.stop_freeze_monitor() is None, "UI thread never blocked on the wallet lock")
    config.FRESH_STATE.unlink(missing_ok=True)


if __name__ == "__main__":
    run("xeqm_login_sync", body)
