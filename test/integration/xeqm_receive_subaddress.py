#!/usr/bin/env python3
"""xeqm_receive_subaddress: a payment to a new Cake subaddress arrives and its details name that
subaddress. SPENDS REAL XEQM (1 XEQM from dom-wallet)."""
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import config, dom, flows  # noqa: E402,F401
from lib.cake import Cake, ensure_xeqm_dashboard, find, find_any, labels, set_text, text_of, walk, wait_for  # noqa: E402,F401
from lib.report import check, require_funds, run, step  # noqa: E402,F401

# XEQM mainnet: addresses start "XEQM" (prefix 0x191eb4), subaddresses "Wu11" (0x191eb2)
B58 = "[1-9A-HJ-NP-Za-km-z]"
ADDR = re.compile(rf"(?:XEQ|Wu11){B58}{{94,95}}")
SUBADDR = re.compile(rf"Wu11{B58}{{94}}")


def body():
    config.require_passwords("xeqm", "dom")
    cake = Cake()
    ensure_xeqm_dashboard(cake)
    flows.wait_ready(cake)
    primary = config.cake_address()
    flows.go_home(cake)
    flows.tap_any(cake.app, "Receive", labels=("Receive",), role="button")
    seen = set(ADDR.findall(flows.screen_text(cake).replace(" ", "")))
    # Cake's new UI: "Get new address" on the Receive page creates the next subaddress
    def shown():
        return SUBADDR.findall(flows.screen_text(cake).replace(" ", ""))
    old = shown()
    flows.tap_any(cake.app, "Get new address", ids=("receive_page_rotate_button_key",),
                  labels=("Get new address",), role="button")
    new = wait_for(lambda: [a for a in shown() if a not in old and a not in seen and a != primary], 20,
                   "a new subaddress on the Receive page")
    sub = new[0]
    check(len(sub) == 98, f"Receive shows a new subaddress ({sub[:12]}…{sub[-8:]})")
    flows.tap_any(cake.app, "the addresses list", labels=("Addresses",), role="button")
    wait_for(lambda: find_any(cake.app, contains=("Long press to edit address",)), 20, "the Addresses page")
    check(any(sub in l.replace("\n", "").replace(" ", "") for l in labels(cake.app)) or
          sub in flows.screen_text(cake).replace(" ", ""), "the new subaddress is in the Addresses list")
    flows.go_home(cake)
    before = cake.history()
    c = dom.ensure_running()
    dom.login(c, config.password("dom"))
    require_funds(dom.unlocked_balance(c), config.required_balance("1", tip=False), config.DOM_WALLET)
    check(dom.send(c, sub, "1", config.password("dom"))["ok"], "dom-wallet sent 1 XEQM to the subaddress")
    wait_for(lambda: cake.history() != before and cake.history()[0][0] == "Received", config.ARRIVAL_TIMEOUT,
             "the receive in Cake", interval=10)
    check(True, "Cake's history shows the receive")
    # Like Monero, the receiving address is shown only with Settings -> Privacy ->
    # "Save recipient address" on. Check both states on this receive, then restore the switch.
    toggle = "Save recipient address"
    was = flows.set_privacy_switch(cake, toggle, False)
    try:
        details = flows.open_history_row(cake, 0, "Received")
        check(sub not in details.replace(" ", ""),
              f"with '{toggle}' off, the transaction details do not show the subaddress")
        flows.back(cake)
        flows.set_privacy_switch(cake, toggle, True)
        details = flows.open_history_row(cake, 0, "Received")
        check(sub in details.replace(" ", ""),
              f"with '{toggle}' on, the transaction details show the subaddress it went to")
        flows.back(cake)
    finally:
        if was is not None:
            flows.set_privacy_switch(cake, toggle, was)

if __name__ == "__main__":
    run("xeqm_receive_subaddress", body)
