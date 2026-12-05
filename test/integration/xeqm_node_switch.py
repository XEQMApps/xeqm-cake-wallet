#!/usr/bin/env python3
"""xeqm_node_switch: switching to pn-3 reaches READY; an unreachable node (127.0.0.1:1) shows OFFLINE
within a minute while the app stays responsive; then back to pn-1."""
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import config, dom, flows  # noqa: E402,F401
from lib.cake import Cake, ensure_xeqm_dashboard, find, find_any, labels, set_text, text_of, walk, wait_for  # noqa: E402,F401
from lib.report import check, require_funds, run, step  # noqa: E402,F401

def body():
    config.require_passwords("xeqm")
    cake = Cake()
    ensure_xeqm_dashboard(cake)
    cake.start_freeze_monitor()
    try:
        flows.select_node(cake, "pn-3.xeqmlabs.com")
        flows.go_home(cake)
        wait_for(lambda: "pn-3" in cake.sync_panel() and "READY" in cake.sync_panel(), config.SYNC_TIMEOUT,
                 "READY on pn-3", interval=3)
        check(True, "the sync panel shows pn-3 and READY")
        flows.add_node(cake, "127.0.0.1", 1)
        flows.select_node(cake, "127.0.0.1")
        flows.go_home(cake)
        # CONNECTING... shows at once after a switch; only OFFLINE proves the dead node is reported
        t0 = time.time()
        wait_for(lambda: "OFFLINE" in cake.sync_panel(), 60, "OFFLINE on the unreachable node", interval=3)
        check(True, f"the unreachable node shows OFFLINE after {time.time() - t0:.0f}s "
                    f"({cake.sync_panel()[:80]})")
        t = time.time(); flows.open_settings(cake); flows.go_home(cake)
        check(time.time() - t < 15, "the app stays responsive")
    finally:
        flows.select_node(cake, "pn-1.xeqmlabs.com")
        flows.go_home(cake)
    flows.wait_ready(cake)
    check("pn-1" in cake.sync_panel(), "back on pn-1 and READY")
    check(cake.stop_freeze_monitor() is None, "UI thread never blocked on the wallet lock")

if __name__ == "__main__":
    run("xeqm_node_switch", body)
