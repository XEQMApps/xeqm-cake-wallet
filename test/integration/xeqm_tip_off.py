#!/usr/bin/env python3
"""xeqm_tip_off: with Tip XEQMApps switched off the review has no tip row and only the amount leaves
the wallet (plus the network fee). SPENDS REAL XEQM (XEQM_TEST_SEND_AMOUNT, default 1, to
dom-wallet). The final swipe is done by hand. The tip is switched back on afterwards."""
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import config, dom, flows  # noqa: E402,F401
from lib.cake import Cake, ensure_xeqm_dashboard, find, find_any, labels, set_text, text_of, walk, wait_for  # noqa: E402,F401
from lib.report import check, require_funds, run, step  # noqa: E402,F401

def body():
    config.require_passwords("xeqm", "dom")
    amount = config.SEND_AMOUNT
    c = dom.ensure_running()
    dom.login(c, config.password("dom"))
    to = dom.address(c)
    cake = Cake()
    ensure_xeqm_dashboard(cake)
    flows.wait_ready(cake)
    require_funds(cake.balance(), config.required_balance(amount, tip=False), config.CAKE_WALLET)
    flows.set_tip(cake, False)
    try:
        flows.go_home(cake)                  # set_tip leaves Cake on XEQM Settings (no history there)
        before = cake.history()
        review = flows.open_send_review(cake, to, amount)
        check(flows.tip_shown(review) is None, "the review has no 'Tip to XEQMApps' row")
        flows.wait_for_swipe(cake, before)
        kind, _, sent = cake.history()[0]
        check(kind == "Sent" and abs(float(sent.replace(",", "")) - float(amount)) < 1e-9,
              f"the Sent row is exactly {amount} XEQM (no tip added; shown {sent})")
        details = flows.open_history_row(cake, 0, "Sent")
        check(to in details.replace(" ", ""), "the details list dom-wallet as the only recipient")
        flows.back(cake)
    finally:
        flows.set_tip(cake, True)

if __name__ == "__main__":
    run("xeqm_tip_off", body)
