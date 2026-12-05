#!/usr/bin/env python3
"""xeqm_accounts: a second account in the XEQM test wallet keeps its own address, history and funds,
apart from the primary account, and both survive a restart.

SPENDS REAL XEQM: dom-wallet sends 1 XEQM to the new account.
Steps:
1. Settings -> XEQM Settings -> Accounts. Turn "Multiple Accounts" on if it's off.
2. Add Account "Test account HHMMSS". Cake selects the new account.
3. Read its receive address from Receive. It must differ from the primary address.
4. dom-wallet sends 1 XEQM to it. The new account's history shows the receive, and its
   transaction ID is noted. Stay on the new account until 10/10 confirmations; its spendable
   balance is then 1 XEQM.
5. Switch to the primary account. That transaction is not in its history, and its balance is unchanged.
6. Restart Cake. Both accounts are listed, the new account still has the transaction, and the
   test ends on the primary account.
7. Archive the test account (Accounts -> card -> Menu -> Archive Account). Accounts cannot be
   deleted, only archived; its 1 XEQM stays in the wallet.
The test starts by selecting the primary account and closes the Accounts sheet before reading
the dashboard (an open sheet hides the confirming row and shows other accounts' balances).
Labels come from lib/new-ui/pages/wallet_accounts_page.dart and account_creation_modal.dart.
"""
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import config, dom, flows  # noqa: E402
from lib.cake import Cake, act, actions, ensure_xeqm_dashboard, find, find_any, labels, set_text, walk, wait_for  # noqa: E402
from lib.report import CheckFailed, check, require_funds, run, step  # noqa: E402

# Primary addresses start "XEQM" (prefix 0x191eb4); a second account's address is a subaddress, "Wu11"
ADDR = re.compile(r"(?:XEQ|Wu11)[1-9A-HJ-NP-Za-km-z]{94,95}")
TXID = re.compile(r"\b([0-9a-f]{64})\b")
AMOUNT = "1"


def open_accounts(cake):
    flows.open_wallet_settings_row(cake, "Accounts", "settings_page_wallet_accounts_row_key")
    wait_for(lambda: find_any(cake.app, labels=("Multiple Accounts", "Add Account"),
                              contains=("Multiple Accounts", "Add Account")), 20, "the Accounts page")


def account_labels(cake):
    """Account cards, labelled 'N. name'."""
    out = []
    for n in walk(cake.app):
        nm = (n.get_name() or "").strip()
        if re.match(r"^\d+\. \S", nm) and "|" not in nm:
            out.append(nm)
    return out


def ensure_multi_accounts(cake):
    if find_any(cake.app, labels=("Add Account",), contains=("Add Account",)):
        return
    row = find_any(cake.app, contains=("Multiple Accounts",))
    check(row is not None, "the Accounts page has the 'Multiple Accounts' switch")
    toggles = [n for n in walk(row) if n.get_role_name() in ("toggle button", "check box", "switch")] or [row]
    acts = actions(toggles[0])
    act(toggles[0], "Tap" if "Tap" in acts else acts[0])
    wait_for(lambda: find_any(cake.app, contains=("Add Account",)), 20, "'Add Account' after turning accounts on")
    step("Turned 'Multiple Accounts' on")


def accounts_sheet_open(cake):
    return find_any(cake.app, labels=("Add Account",), contains=("Add Account",)) is not None


def close_accounts_sheet(cake):
    """The Accounts sheet sits over the dashboard (which still counts as 'on the dashboard'),
    so close it explicitly: anything read from the screen while it is open is the sheet's."""
    end = time.time() + 20
    while accounts_sheet_open(cake) and time.time() < end:
        flows.back(cake)
        time.sleep(1)
    check(not accounts_sheet_open(cake), "the Accounts sheet is closed")


def archive_account(cake, label_start):
    """Accounts -> tap the card (brings it to the front) -> Menu -> Archive Account -> Continue.
    Accounts cannot be deleted in Cake (or in XEQM/Monero), only archived; this is reversible."""
    open_accounts(cake)
    card = wait_for(lambda: next((n for n in walk(cake.app)
                                  if (n.get_name() or "").strip().startswith(label_start) and actions(n)), None),
                    20, f"the account card '{label_start}'")
    act(card, "Tap")
    time.sleep(1.5)
    flows.tap_any(cake.app, "the front card's Menu", labels=("Menu",), role="button")
    wait_for(lambda: find_any(cake.app, contains=("Edit Account",)), 20, "the Edit Account page")
    shown = label_start.split(". ", 1)[-1]
    check(find_any(cake.app, labels=(shown,), contains=(shown,)) is not None,
          f"the Edit Account page is for '{shown}'")
    arch = wait_for(lambda: next((n for n in walk(cake.app)
                                  if (n.get_name() or "").startswith("Archive Account") and actions(n)), None),
                    10, "the Archive Account option")
    act(arch, "Tap")
    flows.tap_any(cake.app, "Continue", labels=("Continue",), role="button")
    wait_for(lambda: accounts_sheet_open(cake) and not any(x.startswith(label_start) for x in account_labels(cake)),
             20, f"'{label_start}' to leave the accounts list")
    check(True, f"archived '{label_start}' (reversible from Archived Accounts)")
    close_accounts_sheet(cake)
    flows.go_home(cake)


def select_account(cake, label_start):
    open_accounts(cake)
    card = wait_for(lambda: next((n for n in walk(cake.app)
                                  if (n.get_name() or "").strip().startswith(label_start) and actions(n)), None),
                    20, f"the account card '{label_start}'")
    acts = actions(card)
    act(card, "Tap" if "Tap" in acts else acts[0])
    time.sleep(2)
    flows.back(cake)
    close_accounts_sheet(cake)
    flows.go_home(cake)
    step(f"Selected account '{label_start}'")


def receive_address(cake, exclude, account=None):
    """The address on the Receive page. With [account], the page must name that account."""
    flows.go_home(cake)
    flows.tap_any(cake.app, "Receive", labels=("Receive",), role="button")
    time.sleep(2)
    text = flows.screen_text(cake)
    if account:
        check(account in text, f"the Receive page is for '{account}'")
    found = [a for a in ADDR.findall(text.replace(" ", "")) if a not in exclude]
    flows.back(cake)
    return found[0] if found else None


def newest_txids(cake, n=5):
    ids = []
    for i in range(min(n, len(cake.history()))):
        m = TXID.search(flows.open_history_row(cake, i))
        flows.back(cake)
        if m:
            ids.append(m.group(1))
    return ids


def body():
    config.require_passwords("xeqm", "dom")
    cake = Cake()
    ensure_xeqm_dashboard(cake)
    flows.wait_ready(cake)
    # Start on the primary account, whatever account an earlier (interrupted) run left selected
    try:
        select_account(cake, "1. ")
    except TimeoutError:
        step("No account list (Multiple Accounts off): the primary account is the only one")
        flows.go_home(cake)
    primary_addr = config.cake_address()
    primary_bal = cake.balance()
    primary_ids = newest_txids(cake)
    step(f"Primary account: {primary_bal} XEQM, newest transactions {[t[:8] for t in primary_ids]}")
    # Wallet total (sync panel): all accounts together, whichever account is selected
    total0, spend0 = cake.wallet_total()
    check(total0 is not None, f"the sync panel shows the wallet total ({total0} XEQM, {spend0} spendable)")
    check(total0 >= primary_bal - 1e-9, f"the wallet total ({total0}) is at least the primary account's balance ({primary_bal})")

    step("Adding a second account")
    open_accounts(cake)
    ensure_multi_accounts(cake)
    before = account_labels(cake)
    name = "Test account " + time.strftime("%H%M%S")
    flows.tap_any(cake.app, "Add Account", labels=("Add Account",), contains=("Add Account",))
    if find_any(cake.app, contains=("The wallet is syncing",)):
        raise CheckFailed("Cake refused: 'The wallet is syncing' (accounts can only be managed when synced)")
    field = wait_for(lambda: find_any(cake.app, contains=("Account name",), role="text"), 20, "the account name field")
    set_text(field, name)
    flows.tap_any(cake.app, "Continue", labels=("Continue",), role="button")
    wait_for(lambda: any(name in x for x in account_labels(cake)), 30, f"'{name}' in the accounts list")
    after = account_labels(cake)
    check(len(after) == len(before) + 1, f"one more account listed ({before} -> {after})")
    new_label = next(x for x in after if name in x)
    primary_label = next((x for x in after if x.startswith("1. ")), after[0])
    flows.back(cake)
    close_accounts_sheet(cake)
    flows.go_home(cake)

    step("Receiving into the new account")
    new_addr = receive_address(cake, exclude={primary_addr}, account=name)
    check(new_addr is not None, f"the new account has its own receive address ({(new_addr or '')[:12]}…)")
    flows.go_home(cake)
    check(cake.wallet_total() == (total0, spend0),
          f"on the new (empty) account the wallet total is unchanged ({cake.wallet_total()} vs {(total0, spend0)})")
    hist_before = cake.history()
    c = dom.ensure_running()
    dom.login(c, config.password("dom"))
    require_funds(dom.unlocked_balance(c), config.required_balance(AMOUNT, tip=False), config.DOM_WALLET)
    res = dom.send(c, new_addr, AMOUNT, config.password("dom"))
    check(res["ok"], f"dom-wallet sent {AMOUNT} XEQM to the new account (txid {res['txid'][:16]}…)")
    txid = res["txid"]
    wait_for(lambda: cake.history() != hist_before and cake.history()[0][0] == "Received",
             config.ARRIVAL_TIMEOUT, "the receive in the new account's history", interval=10)
    ids = newest_txids(cake, 3)
    check(txid in ids, "the new account's history has the transaction")

    # Stay on the new account until the receive is fully confirmed, then check its funds are its own
    step(f"Waiting on the new account for {config.WAIT_CONFIRMATIONS}/10 confirmations")
    # Only read the dashboard itself: an open sheet (Accounts) hides the confirming row and
    # shows other accounts' balances. Confirmed means 10/10, or the confirming row gone after
    # it had reached at least 9/10 (as in B4).
    seen = set()
    def confirmed():
        if accounts_sheet_open(cake):
            close_accounts_sheet(cake)
            return False
        n = cake.confirming()
        if n and n[0] not in seen:
            seen.add(n[0])
            step(f"  confirming {n[0]}/{n[1]}: spendable {cake.balance()}")
        if n:
            return n[0] >= config.WAIT_CONFIRMATIONS
        return bool(seen) and max(seen) >= min(9, config.WAIT_CONFIRMATIONS)
    wait_for(confirmed, config.CONFIRM_TIMEOUT, f"{config.WAIT_CONFIRMATIONS} confirmations", interval=10)
    check(True, f"the receive reached {max(seen) if seen else '?'}/10 on the new account")
    def spendable_is_amount():
        if accounts_sheet_open(cake):
            close_accounts_sheet(cake)
            return False
        return abs((cake.balance() or 0) - float(AMOUNT)) < 1e-9
    wait_for(spendable_is_amount, 300, f"the new account's spendable balance to be {AMOUNT} XEQM", interval=10)
    check(True, f"the new account's spendable balance is {cake.balance()} XEQM")
    want = (round(total0 + float(AMOUNT), 9), round(spend0 + float(AMOUNT), 9))
    wait_for(lambda: cake.wallet_total() == want, 120, f"the wallet total to be {want}", interval=5)
    check(True, f"the wallet total rose by {AMOUNT} XEQM ({(total0, spend0)} -> {cake.wallet_total()})")

    step("Back to the primary account")
    select_account(cake, primary_label.split(" ")[0] + " ")
    check(txid not in newest_txids(cake), "the primary account's history does not have it")
    check(cake.balance() == primary_bal, f"the primary account's balance is unchanged ({cake.balance()} vs {primary_bal})")
    check(cake.wallet_total() == want,
          f"on the primary account the wallet total still includes the new account ({cake.wallet_total()})")

    step("Restart: both accounts survive")
    cake = flows.restart(cake)
    flows.wait_ready(cake)
    open_accounts(cake)
    listed = account_labels(cake)
    check(any(name in x for x in listed) and any(x.startswith("1. ") for x in listed),
          f"both accounts are listed after the restart ({listed})")
    flows.back(cake)
    select_account(cake, new_label.split(" ")[0] + " ")
    check(txid in newest_txids(cake, 3), "the new account still has the transaction")

    step("Archiving the test account (accounts cannot be deleted, only archived)")
    archive_account(cake, new_label)
    select_account(cake, "1. ")
    check(cake.balance() == primary_bal, "the primary account's balance is still unchanged")
    check(cake.wallet_total() == want,
          f"after archiving, the wallet total still includes the archived account ({cake.wallet_total()})")


if __name__ == "__main__":
    run("xeqm_accounts", body)
