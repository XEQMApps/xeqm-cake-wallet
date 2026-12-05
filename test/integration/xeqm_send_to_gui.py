#!/usr/bin/env python3
"""xeqm_send_to_gui: Cake sends XEQM to the XEQMLabs GUI, with the tip shown before confirming.

SPENDS REAL XEQM: sends XEQM_TEST_SEND_AMOUNT (default 1) from Cake to dom-wallet, plus the
network fee and (if the tip is on) the XEQMApps tip.
The send is confirmed through the swiper's accessibility tap action (same code as a completed swipe;
the drag itself is tested in test/new-ui/widgets/confirm_swiper_test.dart). On a build without that
action the test falls back to waiting up to XEQM_TEST_SWIPE_TIMEOUT for a hand swipe.

Tip arrival (this was xeqm_tip_arrives): with the tip on, the review's tip must follow the tip rule
(0.25%, minimum 0.015), and the tip must reach the XEQMApps tip wallet in the same transaction.
The tip wallet is DOM-Fee-Wallet in the XEQMLabs GUI (config.TIP_WALLET; XEQM_TEST_TIP_WALLET
overrides). Its password is the page's "DOM-Fee-Wallet password" (XEQM_TEST_TIP_PASSWORD; empty
means the same as the XEQMLabs-GUI password). The test checks the opened wallet's address is the
hardcoded tip address before looking for the tip.
"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import config, dom, flows  # noqa: E402
from lib.cake import Cake, ensure_xeqm_dashboard, find, labels, wait_for  # noqa: E402
from lib.report import check, require_funds, run, step  # noqa: E402


def body():
    config.require_passwords("xeqm", "dom")
    amount = config.SEND_AMOUNT
    c = dom.ensure_running()
    dom.login(c, config.password("dom"))
    to = dom.address(c)
    check(len(to) == 98, f"read dom-wallet's address ({to[:12]}…{to[-8:]})")
    dom_before = dom.transactions(c)

    cake = Cake()
    ensure_xeqm_dashboard(cake)
    cake.start_freeze_monitor()
    wait_for(lambda: "READY" in cake.sync_panel(), config.SYNC_TIMEOUT, "Cake synced (READY)", interval=3)
    before = cake.history()
    # The home card shows the spendable (unlocked) balance; amount + tip + fee must fit in it.
    require_funds(cake.balance(), config.required_balance(amount), config.CAKE_WALLET)

    step(f"Cake: Send {amount} XEQM to dom-wallet")
    cake.open_send_and_fill(to, amount)
    if wait_for(lambda: find(cake.app, "password text") or find(cake.app, contains="Swipe to send"), 30, "password or review screen"):
        if find(cake.app, "password text"):
            step("Wallet password screen: unlocking")
            cake.unlock(config.password("xeqm"))
    wait_for(lambda: find(cake.app, contains="Swipe to send"), 60, "the send review screen")
    review = " ".join(labels(cake.app))
    step("Review screen: " + review[:300])
    check(re.search(rf"panel:{re.escape(amount)} \| XEQM", review) is not None, f"review shows {amount} XEQM")
    check(to in review, "review shows dom-wallet's address")
    check("Fee |" in review, "review shows the network fee")
    tip = "Tip to XEQMApps" in review
    step(f"Tip row {'shown' if tip else 'not shown (tip switched off)'}")
    tip_amount = flows.tip_shown(review)
    if tip:
        expected = max(0.015, float(amount) * 0.0025)
        check(tip_amount is not None and abs(tip_amount - expected) < 1e-9,
              f"the review shows a {expected:g} XEQM tip (read {tip_amount})")

    if not cake.confirm_send():           # swiper tap action; older builds: swipe by hand
        step(f">>> SWIPE TO SEND NOW in the Cake window (waiting up to {config.SWIPE_TIMEOUT} s) <<<")
    def sent():
        cake.dismiss_sent_screen()          # the "Done" confirmation hides the history
        rows = cake.history()
        return any(k == "Sent" for k, _, _ in rows[:3]) and rows != before
    wait_for(sent, config.SWIPE_TIMEOUT + config.ARRIVAL_TIMEOUT, "the Sent row in Cake's history", interval=5)
    check(True, f"Cake history shows Sent {amount} XEQM")

    step("Waiting for dom-wallet to show the incoming transaction")
    wait_for(lambda: any(d == "Received" and float(a) == float(amount)
                         for d, a, _, _ in dom.transactions(c)[:3]) and dom.transactions(c) != dom_before,
             config.ARRIVAL_TIMEOUT, "Received row in dom-wallet", interval=10)
    rows = dom.transactions(c)
    step(f"dom-wallet newest: {rows[0] if rows else '-'}")
    check(True, f"dom-wallet received {amount} XEQM")
    check(cake.stop_freeze_monitor() is None, "UI thread never blocked on the wallet lock")

    if not tip:
        step("Tip arrival check skipped: the tip is switched off (xeqm_tip_off covers that case)")
        return
    # (was xeqm_tip_arrives) the tip reaches the XEQMApps tip wallet, in the same transaction
    tip_wallet = config.TIP_WALLET
    tip_pw = config.password("tip")
    details = flows.open_history_row(cake, 0, "Sent")
    m = re.search(r"\b([0-9a-f]{64})\b", details)
    check(m is not None, "read the transaction ID")
    txid = m.group(1)
    flows.back(cake)
    step(f"Opening the tip wallet '{tip_wallet}' in the XEQMLabs GUI")
    c = dom.switch_wallet(c)
    dom.open_wallet(c, tip_wallet, tip_pw)
    try:
        src = (config.REPO / "cw_xeqm" / "lib" / "xeqm_service_fee.dart").read_text()
        tip_addr = re.search(r"xeqmServiceFeeAddress\s*=\s*'([^']+)'", src).group(1)
        check(dom.address(c) == tip_addr, f"{tip_wallet} holds the hardcoded tip address ({tip_addr[:12]}…)")
        wait_for(lambda: any(t == txid and d == "Received" and abs(float(a) - tip_amount) < 1e-9
                             for d, a, t, _ in dom.transactions(c)), config.ARRIVAL_TIMEOUT,
                 "the tip in the tip wallet", interval=15)
        check(True, f"the tip wallet received {tip_amount:g} XEQM in transaction {txid[:16]}…")
    finally:
        c = dom.switch_wallet(c)
        dom.login(c, config.password("dom"))


if __name__ == "__main__":
    run("xeqm_send_to_gui", body)
