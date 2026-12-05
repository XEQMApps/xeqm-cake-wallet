#!/usr/bin/env python3
"""xeqm_receive_from_gui: XEQM sent from the XEQMLabs GUI (dom-wallet) arrives in Cake and confirms.

SPENDS REAL XEQM: sends XEQM_TEST_RECEIVE_AMOUNT (default 10, the per-test limit) from dom-wallet to Cake.
Steps: Cake on the XEQM dashboard; note its history and balance; dom-wallet sends to Cake's
address and returns a txid; Cake shows a new Received row with that amount; the confirming row
counts up (n/10) to XEQM_TEST_WAIT_CONFIRMATIONS (default 10, as with Monero); the spendable
balance is unchanged before 6/10 and includes the amount from 6/10 (XEQM unlocks at 6; this was
xeqm_unlock_at_6); the row counts to 10 and disappears; Cake's details for the receive match the
GUI's transaction ID, amount and block height, with confirmations as n/10 (this was
xeqm_txid_matches); no UI freeze.
"""
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import config, dom, flows  # noqa: E402
from lib.cake import Cake, ensure_xeqm_dashboard, wait_for  # noqa: E402
from lib.report import check, require_funds, run, step  # noqa: E402


def same_amount(a: str, b: str) -> bool:
    return abs(float(a.replace(",", "")) - float(b.replace(",", ""))) < 1e-9


def body():
    config.require_passwords("xeqm", "dom")
    amount = config.RECEIVE_AMOUNT
    cake = Cake()
    ensure_xeqm_dashboard(cake)
    cake.start_freeze_monitor()
    wait_for(lambda: "READY" in cake.sync_panel(), config.SYNC_TIMEOUT, "Cake synced (READY)", interval=3)
    before = cake.history()
    bal_before = cake.balance()
    step(f"Cake before: balance {bal_before} XEQM, {len(before)} history rows")

    c = dom.ensure_running()
    dom.login(c, config.password("dom"))
    # dom-wallet (the XEQMLabs GUI) charges no tip: amount + network fee
    require_funds(dom.unlocked_balance(c), config.required_balance(amount, tip=False), config.DOM_WALLET)
    to = config.cake_address()
    step(f"dom-wallet: sending {amount} XEQM to Cake ({to[:12]}…{to[-8:]})")
    res = dom.send(c, to, amount, config.password("dom"))
    step(f"dom-wallet confirm dialog: {res['confirm'][:160]}")
    check(to in res["confirm"].replace(" ", ""), "confirm dialog shows Cake's address")
    check(f"Amount: {amount} XEQM" in res["confirm"], f"confirm dialog shows {amount} XEQM")
    check(res["ok"], f"dom-wallet reports Transaction Sent (txid {res['txid'][:16]}…)")

    step("Waiting for Cake to show the incoming transaction")
    def new_receive():
        rows = cake.history()
        return any(k == "Received" and same_amount(a, amount) for k, _, a in rows[:3]) and rows != before
    wait_for(new_receive, config.ARRIVAL_TIMEOUT, "the Received row in Cake's history", interval=5)
    check(True, f"Cake history shows Received {amount} XEQM")

    if config.WAIT_CONFIRMATIONS > 0:
        step(f"Waiting for {config.WAIT_CONFIRMATIONS}/10 confirmations")
        seen = {}            # confirmation n -> spendable balance at that moment
        def confirmed():
            n = cake.confirming()
            b = cake.balance()
            if n and n[0] not in seen:
                seen[n[0]] = b
                step(f"  confirming {n[0]}/{n[1]}: spendable {b}")
            return (n and n[0] >= config.WAIT_CONFIRMATIONS) or (n is None and seen)
        wait_for(confirmed, config.CONFIRM_TIMEOUT, f"{config.WAIT_CONFIRMATIONS} confirmations", interval=10)
        check(True, f"confirmation count reached {max(seen) if seen else 'done'}/10")
        if config.WAIT_CONFIRMATIONS >= 10:
            # (was xeqm_unlock_at_6) XEQM unlocks at 6 while Cake counts to 10, like the GUI
            wait_for(lambda: cake.confirming() is None, 600, "the confirming row to disappear", interval=10)
            check(bool(seen) and max(seen) >= 9,
                  f"the confirming row counted up to {max(seen) if seen else 0}/10 before disappearing")
            before6 = [b for n, b in seen.items() if n < 6]
            from6 = [b for n, b in seen.items() if n >= 6]
            check(all(abs((b or 0) - (bal_before or 0)) < 1e-9 for b in before6),
                  "spendable balance unchanged before 6/10")
            check(bool(from6) and all((b or 0) >= (bal_before or 0) + float(amount) - 1e-9 for b in from6),
                  f"spendable balance rose by {amount} XEQM at 6/10")
            wait_for(lambda: (cake.balance() or 0) >= (bal_before or 0) + float(amount) - 1e-9, 120,
                     "the spendable balance to include the receive", interval=5)
            check(True, f"spendable balance rose by {amount} XEQM ({bal_before} -> {cake.balance()})")
        else:
            step(f"Unlock-at-6 check skipped: XEQM_TEST_WAIT_CONFIRMATIONS={config.WAIT_CONFIRMATIONS} (< 10)")

    # (was xeqm_txid_matches) Cake's details for this receive match the XEQMLabs GUI
    sent_txid = res["txid"]   # empty if the GUI's notification didn't show it: then use its newest matching Sent row
    def gui_match(r):
        same = r[2] == sent_txid if sent_txid else (r[0] == "Sent" and same_amount(r[1], amount))
        return same and "Height:" in r[3]
    gui_row = dom._wait(lambda: next((r for r in dom.transactions(c) if gui_match(r)), None),
                        config.CONFIRM_TIMEOUT, "the transaction's block height in dom-wallet")
    d, a, txid, s = gui_row
    step(f"GUI: {d} {a} XEQM, {s}")
    details = flows.open_history_row(cake, 0, "Received")
    flows.back(cake)
    m = re.search(r"\b([0-9a-f]{64})\b", details)
    check(m is not None and m.group(1) == txid, f"Cake's transaction ID matches the GUI's ({txid[:16]}…)")
    check(a.replace(",", "") in details.replace(",", ""), f"amount {a} XEQM matches")
    h = re.search(r"Height: (\d+)", s)
    check(h and h.group(1) in details, f"block height {h.group(1) if h else '?'} matches")
    # The row reads "Confirmations⏎315⏎/10" (count and "/10" are separate texts); screen_text turns
    # the line breaks into " | ", so allow them between the parts.
    conf = re.search(r"Confirmations\s*\|\s*(\d+)\s*\|?\s*/\s*10\b", details)
    check(conf is not None, f"confirmations read n/10 ({conf.group(1) + '/10' if conf else 'no Confirmations row'})")

    check(cake.stop_freeze_monitor() is None, "UI thread never blocked on the wallet lock")


if __name__ == "__main__":
    run("xeqm_receive_from_gui", body)
