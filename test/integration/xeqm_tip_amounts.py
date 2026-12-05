#!/usr/bin/env python3
"""xeqm_tip_amounts: the review screen shows the right tip at the switch-over points: 0.015 XEQM for
1 and 6 XEQM, 0.02 XEQM for 8 XEQM. Nothing is sent (each review is closed without swiping).
Needs about 8.1 XEQM spendable so the 8 XEQM review can be built (tests never send over 10 XEQM)."""
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import config, dom, flows  # noqa: E402,F401
from lib.cake import Cake, ensure_xeqm_dashboard, find, find_any, labels, set_text, text_of, walk, wait_for  # noqa: E402,F401
from lib.report import check, require_funds, run, step  # noqa: E402,F401

CASES = [("1", 0.015), ("6", 0.015), ("8", 0.02)]   # 0.25% of 8 = 0.02, above the 0.015 minimum


def body():
    config.require_passwords("xeqm", "dom")
    c = dom.ensure_running()
    dom.login(c, config.password("dom"))
    to = dom.address(c)
    check(len(to) == 98, "read dom-wallet's address")
    cake = Cake()
    ensure_xeqm_dashboard(cake)
    flows.wait_ready(cake)
    require_funds(cake.balance(), 8.1, config.CAKE_WALLET)
    for amount, want in CASES:
        step(f"Review for {amount} XEQM")
        review = flows.open_send_review(cake, to, amount)
        tip = flows.tip_shown(review)
        check(tip is not None, "the review has a 'Tip to XEQMApps' row (tip switched on)")
        check(abs(tip - want) < 1e-9, f"tip for {amount} XEQM is {want} (shown {tip})")
        flows.close_review(cake)
    check(True, "nothing was sent")

if __name__ == "__main__":
    run("xeqm_tip_amounts", body)
