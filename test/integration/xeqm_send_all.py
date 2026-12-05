#!/usr/bin/env python3
"""xeqm_send_all (last B test): clean out the whole of My XEQM Test Wallet, every account.

Send all (Max) only ever spends the selected account, so the test sweeps each funded account in
turn, primary last, back to the test bed wallet (DOM-Dev-Wallet in the XEQMLabs GUI).

SPENDS REAL XEQM: each account's whole spendable balance, each 20 XEQM or less (the test refuses
otherwise). One transaction per funded account, each with its network fee and XEQMApps tip.
Nothing is sent back to Cake.

Steps:
1. Un-archive every archived account (Accounts -> Archived Accounts -> account -> Continue) so it
   can be selected; they are archived again at the end.
2. For each account other than the primary, then the primary: select it; if it holds at least
   MIN_SWEEP XEQM, Send -> DOM-Dev-Wallet's address -> Max -> Continue -> swipe.
   Checks per send: the review's amount + fee + tip add up to the account's balance, and the
   account's spendable balance ends near 0.
3. Archive again the accounts that were archived, and end on the primary account.
Checks at the end: the sync panel's wallet total (all accounts) is exactly 0, Cake's log shows
the exact send-all split for every sweep and never the fallback, and dom-wallet received every
amount shown on the reviews. Accounts holding less than MIN_SWEEP (too little to pay the fee
and tip) are listed, not swept.

Send all with the tip on builds the transaction twice: once to learn the exact fee, then
amount = largest fit and tip = the rest, so amount + fee + tip == balance and no dust is left
(cw_xeqm _createTransactionWithTip, 2026-12-01). Each account here exercises it: the 1 XEQM
accounts use the minimum-tip range (0.015), the primary the 0.25% range.
"""
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import config, dom, flows  # noqa: E402,F401
from lib.cake import Cake, act, actions, ensure_xeqm_dashboard, find, find_any, labels, walk, wait_for  # noqa: E402,F401
from lib.report import check, require_funds, run, step  # noqa: E402,F401
import xeqm_accounts as acc  # noqa: E402  (account helpers proven in B14)

# Below this an account cannot pay the network fee plus the minimum 0.015 XEQM tip
MIN_SWEEP = 0.05


def num(rx, text):
    m = re.search(rx, text)
    return float(m.group(1).replace(",", "")) if m else None


def archived_names(cake):
    """Account labels ('N. name') on the Archived Accounts page (opens it, then closes). Each
    row's accessible name also carries its balance lines; only the first line is the label."""
    acc.open_accounts(cake)
    flows.tap_any(cake.app, "Archived Accounts", labels=("Archived Accounts",), role="button")
    time.sleep(2)
    skip = {"Minimize", "Maximize", "Close", "Go back", "Back", "Archived Accounts"}
    names = [(n.get_name() or "").strip().split("\n")[0].strip() for n in walk(cake.app)
             if n.get_role_name() == "button" and (n.get_name() or "").strip()
             and (n.get_name() or "").strip() not in skip]
    flows.back(cake)
    acc.close_accounts_sheet(cake)
    flows.go_home(cake)
    return names


def unarchive(cake, name):
    """Accounts -> Archived Accounts -> tap the account -> Continue."""
    acc.open_accounts(cake)
    flows.tap_any(cake.app, "Archived Accounts", labels=("Archived Accounts",), role="button")
    row = wait_for(lambda: next((n for n in walk(cake.app) if n.get_role_name() == "button"
                                 and name in (n.get_name() or "") and actions(n)), None),
                   20, f"'{name}' on the Archived Accounts page")
    act(row, "Tap" if "Tap" in actions(row) else actions(row)[0])
    flows.tap_any(cake.app, "Continue", labels=("Continue",), role="button")
    time.sleep(2)
    acc.close_accounts_sheet(cake)
    flows.go_home(cake)
    acc.open_accounts(cake)
    shown = wait_for(lambda: next((x for x in acc.account_labels(cake) if x == name), None),
                     20, f"'{name}' back in the accounts list")
    acc.close_accounts_sheet(cake)
    flows.go_home(cake)
    step(f"Un-archived '{shown}'")
    return shown


def sweep_selected(cake, to, what):
    """Max-send the selected account to [to]. Returns the amount sent, or None if too little."""
    flows.go_home(cake)
    bal = cake.balance()
    if bal is None or bal < MIN_SWEEP:
        step(f"{what}: {bal} XEQM spendable, too little to sweep (< {MIN_SWEEP}); left as is")
        return None
    # History fills a little after an account switch; the swipe check needs it on screen.
    before = wait_for(lambda: cake.history(), 90, f"{what}'s history to load", interval=3)
    review = flows.open_send_review(cake, to, use_max=True)
    amount = num(r"panel:([\d.,]+) \| XEQM", review)
    fee = num(r"Fee[^|]*\|\s*([\d.,]+)", review)
    tip = flows.tip_shown(review) or 0.0
    step(f"{what}: review amount {amount}, fee {fee}, tip {tip}, balance {bal}")
    check(None not in (amount, fee), f"{what}: the review shows the amount and the network fee")
    # Exact to the review's display precision (it rounds the amount it shows)
    check(abs(amount + fee + tip - bal) < 0.000002,
          f"{what}: amount + fee + tip = {amount + fee + tip:.9f}, the whole balance {bal}")
    flows.wait_for_swipe(cake, before)
    flows.go_home(cake)
    wait_for(lambda: cake.balance() == 0, 60, f"{what}'s spendable balance to be 0", interval=3)
    check(True, f"{what}: spendable balance is exactly 0 (no dust)")
    return amount


def body():
    config.require_passwords("xeqm", "dom")
    c = dom.ensure_running()
    dom.login(c, config.password("dom"))
    to = dom.address(c)
    dom_before = dom.transactions(c)
    cake = Cake()
    ensure_xeqm_dashboard(cake)
    flows.wait_ready(cake)
    total0, spend0 = cake.wallet_total()
    step(f"Wallet total before: {total0} XEQM ({spend0} spendable), all accounts")
    require_funds(spend0, config.MIN_BALANCE, config.CAKE_WALLET)

    step("Un-archiving archived accounts so they can be swept")
    archived = archived_names(cake)
    step(f"Archived accounts: {archived or 'none'}")
    reshown = [unarchive(cake, n) for n in archived]

    acc.open_accounts(cake)
    accounts = acc.account_labels(cake)
    acc.close_accounts_sheet(cake)
    flows.go_home(cake)
    primary = next((x for x in accounts if x.startswith("1. ")), None)
    check(primary is not None, f"the primary account is listed ({accounts})")
    order = [x for x in accounts if x != primary] + [primary]
    step(f"Sweeping {len(order)} accounts, primary last: {order}")

    sent = []
    for label in order:
        acc.select_account(cake, label.split(" ")[0] + " ")
        amount = sweep_selected(cake, to, label)
        if amount is not None:
            sent.append((label, amount))
    check(sent, f"swept {len(sent)} account(s): {[(l, a) for l, a in sent]}")

    if reshown:
        step("Archiving again the accounts that were archived")
        for label in reshown:
            acc.archive_account(cake, label)
    acc.select_account(cake, "1. ")

    wait_for(lambda: cake.wallet_total() == (0.0, 0.0), 120, "the wallet total to be 0", interval=5)
    check(True, f"the wallet total (all accounts) is exactly 0 (was {(total0, spend0)})")
    log = cake.log_text()
    if log:
        exact = log.count("xeqm send-all: exact split")
        fallback = log.count("xeqm send-all: falling back")
        check(exact >= len(sent) and fallback == 0,
              f"Cake's log: {exact} exact send-all split(s) for {len(sent)} sweep(s), {fallback} fallback(s)")
    else:
        step("(Cake was already running: its log isn't available, skipped the exact-split log check)")

    def all_received():
        rows = dom.transactions(c)
        if rows == dom_before:
            return False
        got = [float(a) for d, a, _, _ in rows[:len(sent) + 5] if d == "Received"]
        return all(any(abs(g - amount) < 1e-9 for g in got) for _, amount in sent)
    wait_for(all_received, config.ARRIVAL_TIMEOUT, "dom-wallet to receive every swept amount", interval=15)
    check(True, f"dom-wallet received all {len(sent)} amounts: My XEQM Test Wallet is cleaned out")


if __name__ == "__main__":
    run("xeqm_send_all", body)
