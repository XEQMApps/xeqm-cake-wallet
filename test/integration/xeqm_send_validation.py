#!/usr/bin/env python3
"""xeqm_send_validation: the send screen refuses a mistyped XEQM address, a Monero address, more than
the spendable balance and an empty amount. Nothing is sent (it never reaches the swipe)."""
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import config, dom, flows  # noqa: E402,F401
from lib.cake import Cake, ensure_xeqm_dashboard, find, find_any, labels, set_text, text_of, walk, wait_for  # noqa: E402,F401
from lib.report import check, require_funds, run, step  # noqa: E402,F401

MONERO = "44AFFq5kSiGBoZ4NMDwYtN18obc8AemS33DBLWs3H7otXft3XjrpDtQGv7SqSsaBYBb98uNbr2VBBEt7f2wfn3RVGQBEP3A"


def refused(cake, address, amount, what):
    flows.go_home(cake)
    # Never swipes (a review screen is closed), so amounts up to VALIDATION_MAX are allowed here.
    cake.open_send_and_fill(address, amount, config.VALIDATION_MAX)
    try:
        wait_for(lambda: find(cake.app, contains="Swipe to send") or find(cake.app, "password text"), 20, "review")
        reached = find(cake.app, contains="Swipe to send") is not None
        if find(cake.app, "password text"):
            cake.unlock(config.password("xeqm"))
            try:
                wait_for(lambda: find(cake.app, contains="Swipe to send"), 30, "review")
                reached = True
            except TimeoutError:
                reached = False
    except TimeoutError:
        reached = False
    msg = [x for x in labels(cake.app) if re.search(r"rror|nvalid|balance|correspond|must|enough", x)]
    if reached:
        flows.close_review(cake)
    check(not reached, f"{what} is refused ({msg[:2] if msg else 'no review screen'})")
    flows.back(cake)


def body():
    config.require_passwords("xeqm")
    cake = Cake()
    ensure_xeqm_dashboard(cake)
    flows.wait_ready(cake)
    good = config.cake_address()
    i = 20
    typo = good[:i] + ("2" if good[i] != "2" else "3") + good[i + 1:]
    refused(cake, typo, "1", "an XEQM address with one character changed")
    refused(cake, MONERO, "1", "a Monero address")
    over = "20"
    flows.go_home(cake)
    bal = cake.balance()
    check(bal is not None and bal < float(over),
          f"the spendable balance ({bal}) is below the {over} XEQM used for the over-balance check")
    refused(cake, good, over, f"{over} XEQM, more than the spendable balance")
    refused(cake, good, "", "an empty amount")

if __name__ == "__main__":
    run("xeqm_send_validation", body)
