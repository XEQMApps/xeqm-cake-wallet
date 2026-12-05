#!/usr/bin/env python3
"""xeqm_node_outage: an XEQM node outage must never freeze Cake. With the node silent (accepts
connections, never answers) or refusing connections, Cake stays responsive, the sync panel shows
OFFLINE, and when the node is back the wallet returns to READY by itself.

Regression test for the freeze found 2026-12-01: pn-1/pn-3 went silent, the wallet engine held its
lock while waiting on the node, a balance read on Cake's main thread waited for that lock and the
whole app (every coin) froze after login. Reproduced with lib/mock_node.py in silent mode.

Uses the mock node (lib/mock_node.py) on 127.0.0.1:19232, passing traffic to a real node
(XEQM_TEST_MOCK_UPSTREAM, default pn-2.xeqmlabs.com:9232) when healthy. Cake must be closed at
the start or is closed: its XEQM node is switched to the mock while it is closed, and switched
back at the end. No funds move.

Steps:
1. Close Cake, start the mock (proxy), make it Cake's XEQM node, open My XEQM Test Wallet: READY.
2. Silent node: for 75 s Cake answers every probe within PROBE_LIMIT s, Settings opens and
   closes, and the sync panel shows OFFLINE within 60 s.
3. Refusing node: still OFFLINE, still responsive.
4. Node healthy again: the wallet is READY again within 3 minutes, without user action.
Checks: the freeze monitor never sees Cake's main thread blocked; no probe timed out.
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import config, flows, mock_node  # noqa: E402
from lib.cake import Cake, WATCH, ensure_xeqm_dashboard, find_app, labels, wait_for  # noqa: E402
from lib.report import check, run, step  # noqa: E402

MOCK_PORT = int(os.environ.get("XEQM_TEST_MOCK_PORT", "19232"))
MOCK_URI = f"127.0.0.1:{MOCK_PORT}"
UPSTREAM = os.environ.get("XEQM_TEST_MOCK_UPSTREAM", "pn-2.xeqmlabs.com:9232")
PROBE_LIMIT = 5.0      # seconds: a responsive app answers an accessibility read far faster
OUTAGE_SECONDS = 75


def close_cake(cake):
    if find_app() is None:
        return
    WATCH["cake"] = False
    cake.app = find_app()
    cake.close()
    wait_for(lambda: find_app() is None, 60, "Cake to close")
    time.sleep(2)


def probe(cake, what):
    """One accessibility read of Cake's window; returns the seconds it took."""
    t0 = time.time()
    labels(cake.app)
    dt = time.time() - t0
    check(dt < PROBE_LIMIT, f"{what}: Cake answered in {dt:.1f}s")
    return dt


def ride_out(cake, mode, seconds, need_offline_within=None):
    """Keep probing for [seconds] while the node is in [mode]; returns when OFFLINE was first seen."""
    t0, offline_at, worst = time.time(), None, 0.0
    while time.time() - t0 < seconds:
        t = time.time()
        labels(cake.app)
        worst = max(worst, time.time() - t)
        if offline_at is None and "OFFLINE" in cake.sync_panel():
            offline_at = time.time() - t0
            step(f"{mode}: the sync panel shows OFFLINE after {offline_at:.0f}s")
        time.sleep(3)
    check(worst < PROBE_LIMIT, f"{mode} node: Cake stayed responsive for {seconds}s (slowest read {worst:.1f}s)")
    if need_offline_within is not None:
        check(offline_at is not None and offline_at <= need_offline_within,
              f"{mode} node: OFFLINE shown within {need_offline_within}s "
              f"({'after %.0fs' % offline_at if offline_at is not None else 'never'})")
    return offline_at


def body():
    config.require_passwords("xeqm")
    cake = Cake()
    step("Closing Cake to switch its XEQM node to the mock")
    close_cake(cake)

    node = mock_node.MockNode(port=MOCK_PORT, upstream=UPSTREAM, mode="proxy").start()
    previous = mock_node.point_cake_at(MOCK_URI, backup_dir=str(config.LOG_DIR / "cake_backup"))
    step(f"Mock node on {MOCK_URI} (proxy to {UPSTREAM}) is Cake's XEQM node (was node id {previous})")
    try:
        cake = Cake()
        ensure_xeqm_dashboard(cake)
        cake.start_freeze_monitor()
        wait_for(lambda: "READY" in cake.sync_panel() and MOCK_URI in cake.sync_panel(),
                 config.SYNC_TIMEOUT * 2, "READY through the healthy mock node", interval=5)
        check(True, f"healthy node: READY ({cake.sync_panel()[:90]})")
        probe(cake, "healthy node")

        step("The node goes silent (accepts connections, never answers)")
        node.set_mode("silent")
        ride_out(cake, "silent", OUTAGE_SECONDS, need_offline_within=60)
        t = time.time()
        flows.open_settings(cake)
        flows.go_home(cake)
        check(time.time() - t < 20, f"silent node: Settings opened and closed in {time.time() - t:.0f}s")

        step("The node refuses connections")
        node.set_mode("refuse")
        ride_out(cake, "refusing", 30)
        check("OFFLINE" in cake.sync_panel(), f"refusing node: still OFFLINE ({cake.sync_panel()[:60]})")

        step("The node is healthy again")
        node.set_mode("proxy")
        t = time.time()
        wait_for(lambda: "READY" in cake.sync_panel(), 180, "READY again after the outage", interval=5)
        check(True, f"recovered by itself: READY again after {time.time() - t:.0f}s")
        probe(cake, "after recovery")
        frozen = cake.stop_freeze_monitor()
        check(frozen is None, f"Cake's main thread was never blocked ({frozen or 'no freeze'})")
    finally:
        close_cake(cake)
        node.stop()
        mock_node.restore_cake_node(previous)
        step(f"Cake's XEQM node switched back to node id {previous}; mock stopped")


if __name__ == "__main__":
    run("xeqm_node_outage", body)
