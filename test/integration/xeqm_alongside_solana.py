#!/usr/bin/env python3
"""xeqm_alongside_solana: a Solana wallet can be added next to the XEQM test wallet, both work,
switching between them leaves XEQM's balance and history untouched, and both survive a restart.

Steps:
1. Cake on My XEQM Test Wallet, synced. Note the balance and history.
2. Wallets -> Create New Wallet -> Solana -> Create New Seed. Name it "XEQM Test SOL HHMMSS",
   set the password twice, then go through the pre-seed warnings, the 12-word seed and the
   verification, and open the wallet.
3. Solana dashboard: SOL shown, no XEQM sync panel, and the wallet's folder exists. The wallet
   list shows both wallets with Solana as the current one.
4. Switch back to XEQM, then to Solana and back to XEQM again from the Wallets tab. Each switch
   takes one unlock, leaves no second unlock screen and shows no error popup (the regression test
   for the unlock-screen bug fixed in 8b06798; this was xeqm_switch_coin_and_back). XEQM ends READY
   with the same balance and history.
5. Restart Cake: both wallets are still listed.
6. Clean up: delete the Solana test wallet. It is never the open wallet at this point, and only a
   name starting with "XEQM Test " is ever deleted.
No funds move. The Solana wallet is new and empty.
"""
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import config, flows  # noqa: E402
from lib.cake import (Cake, act, actions, ensure_xeqm_dashboard, find, find_any, labels, set_text,  # noqa: E402
                      tap_any, walk, wait_for)
from lib.report import CheckFailed, check, run, step  # noqa: E402
from xeqm_delete_wallet import edit_button_for  # noqa: E402

WORD = re.compile(r"^[a-z]{3,12}$")
SAFE_PREFIX = "XEQM Test "


def read_words(app, count):
    """`count` seed words from the screen (one phrase node, 'N word' cells, or number/word pairs)."""
    names = [(n.get_name() or "").strip() for n in walk(app)]
    for nm in names:
        ws = nm.split()
        if len(ws) == count and all(WORD.match(w) for w in ws):
            return ws
    numbered = {}
    for nm in names:
        m = re.match(r"^(\d{1,2})[.):\s]+([a-z]{3,12})$", nm) or re.match(r"^([a-z]{3,12})\s+(\d{1,2})$", nm)
        if m:
            a, b = m.groups()
            idx, w = (int(a), b) if a.isdigit() else (int(b), a)
            numbered[idx] = w
    if all(i in numbered for i in range(1, count + 1)):
        return [numbered[i] for i in range(1, count + 1)]
    pairs, i = {}, 0
    while i < len(names) - 1:
        if names[i].isdigit() and WORD.match(names[i + 1]):
            pairs[int(names[i])] = names[i + 1]; i += 2
        else:
            i += 1
    if all(k in pairs for k in range(1, count + 1)):
        return [pairs[k] for k in range(1, count + 1)]
    return None


def question(app):
    for n in walk(app):
        m = re.search(r"What is the (\d+)(?:st|nd|rd|th)", n.get_name() or "")
        if m:
            return int(m.group(1))
    return None


def open_button(app):
    return find_any(app, ids=("wallet_seed_page_open_wallet_button_key",), contains=("open wallet",), role="button")


def create_solana_wallet(cake, name, password):
    app = cake.app
    config.require_seed_backup_dir()          # never create a wallet whose seed can't be saved
    tap_any(app, "the Wallets tab", labels=("Wallets",), role="button")
    tap_any(app, "Create New Wallet", ids=("wallet_list_page_create_new_wallet_button_key",),
            labels=("Create New Wallet",))
    tap_any(app, "Solana in the wallet type list", ids=("new_wallet_type_solana_button_key",),
            labels=("Solana",), contains=("Solana",))
    # Other wallets exist, so Cake offers "choose a wallet group" or "create new seed".
    # Pick a new seed: adding to an existing group is broken on Linux (see A17).
    # The new UI calls the button "Create New Recovery Phrase" (it was "Create New Seed").
    new_seed = ("Create New Recovery Phrase", "Create New Seed")
    if wait_for(lambda: find(app, "password text") or
                find_any(app, ids=("wallet_group_description_page_create_new_seed_button_key",),
                         contains=new_seed), 30, "the new wallet form or the wallet group page") \
            and not find(app, "password text"):
        tap_any(app, "Create New Recovery Phrase", ids=("wallet_group_description_page_create_new_seed_button_key",),
                labels=new_seed, contains=new_seed)
    wait_for(lambda: find(app, "password text"), 30, "the new wallet form (password fields)")
    name_field = next((n for n in walk(app) if n.get_role_name() == "text"), None)
    check(name_field is not None, "found the wallet name field")
    set_text(name_field, name)
    pws = [n for n in walk(app) if n.get_role_name() == "password text"]
    check(len(pws) >= 2, f"found password and repeat-password fields ({len(pws)})")
    set_text(pws[0], password)
    set_text(pws[1], password)
    tap_any(app, "Next", ids=("new_wallet_page_confirm_button_key",), labels=("Next", "Continue", "Create"),
            role="button")

    step("Pre-seed warnings")
    wait_for(lambda: find(app, "check box"), 60, "the pre-seed page")
    from gi.repository import Atspi
    for box in [n for n in walk(app) if n.get_role_name() == "check box"]:
        if not box.get_state_set().contains(Atspi.StateType.CHECKED):
            a = actions(box)
            act(box, "Tap" if "Tap" in a else a[0]); time.sleep(0.4)
    tap_any(app, "Show me my Recovery Phrase", ids=("pre_seed_page_button_key",),
            labels=("Show me my Recovery Phrase",), contains=("Show me my Recovery Phrase",), role="button")

    step("Seed page: reading the 12 words (kept in memory, not logged)")
    words = wait_for(lambda: read_words(app, 12), 60, "the 12 seed words")
    step(f"Seed backed up to {config.backup_seed(name, 'Solana', words, note='created by the Cake XEQM tests (B24)')}")
    tap_any(app, "Verify", ids=("wallet_seed_page_verify_seed_button_key",), contains=("verify",), role="button")
    for _ in range(12):
        q = wait_for(lambda: question(app) or open_button(app), 60, "a verification question or Open wallet")
        if not isinstance(q, int):
            break
        before = q
        tap_any(app, f"the option for word #{q}", labels=(words[q - 1],), timeout=10)
        wait_for(lambda: question(app) != before, 20, "the next question")
    del words
    tap_any(app, "Open wallet", ids=("wallet_seed_page_open_wallet_button_key",), contains=("open wallet",),
            role="button")


def switched(cake: Cake, want_xeqm: bool, label: str):
    """(was xeqm_switch_coin_and_back) Dashboard with (XEQM) or without (other coin) the XEQM sync
    panel, with no unlock screen left and no error popup."""
    wait_for(lambda: cake.on_dashboard() and bool(cake.sync_panel()) == want_xeqm, 90, f"{label} dashboard")
    time.sleep(3)  # the old bug left an unlock screen up / showed a popup a moment after loading
    check(not find(cake.app, "button", "Unlock"), f"{label}: no second unlock screen")
    check(not cake.error_popup(), f"{label}: no error popup")
    check(cake.on_dashboard(), f"{label}: dashboard is displayed")


def current_wallet(cake):
    tap_any(cake.app, "the Wallets tab", labels=("Wallets",), role="button")
    cur = wait_for(lambda: find(cake.app, contains=", Current wallet"), 20, "the current wallet in the list")
    text = cur.get_name() or ""
    rows = [(n.get_name() or "") for n in walk(cake.app) if ", " in (n.get_name() or "")
            and re.search(r", (XEQM|Solana|Monero|Ethereum|Bitcoin)", n.get_name() or "")]
    flows.go_home(cake)
    return text, rows


def body():
    config.require_passwords("xeqm")
    password = config.password("xeqm")
    cake = Cake()
    ensure_xeqm_dashboard(cake)
    flows.wait_ready(cake)
    bal, hist = cake.balance(), cake.history()
    step(f"{config.CAKE_WALLET}: {bal} XEQM, {len(hist)} history rows")
    cake.start_freeze_monitor()

    name = SAFE_PREFIX + "SOL " + time.strftime("%H%M%S")
    step(f"Creating a Solana wallet next to XEQM: {name}")
    create_solana_wallet(cake, name, password)
    wait_for(cake.on_dashboard, 120, "the Solana wallet's dashboard")
    time.sleep(3)
    screen = flows.screen_text(cake)
    check("SOL" in screen, "the dashboard shows SOL")
    check(not cake.sync_panel(), "no XEQM sync panel on the Solana dashboard")
    sol_dir = config.CAKE_DATA / "wallets" / "solana" / name
    check(sol_dir.exists(), f"the Solana wallet's folder exists ({sol_dir})")

    cur, rows = current_wallet(cake)
    check(cur.startswith(f"{name}, Solana"), f"the Solana wallet is the current one ({cur})")
    check(any(r.startswith(f"{config.CAKE_WALLET}, XEQM") for r in rows), "the XEQM wallet is still listed")

    step("Back to XEQM")
    cake.switch_to(config.CAKE_WALLET, password)
    switched(cake, want_xeqm=True, label=config.CAKE_WALLET)
    step("Solana and back again: one unlock each, no error")
    cake.switch_to(name, password)
    switched(cake, want_xeqm=False, label=name)
    cake.switch_to(config.CAKE_WALLET, password)
    switched(cake, want_xeqm=True, label=config.CAKE_WALLET)
    if cake.launched_here:
        n = cake.log_text().count("WalletUnlockPage.close: removing unlock route")
        check(n >= 3, f"log shows the unlock screen closed after each switch ({n}x)")
    else:
        step("(Cake was already running: its log isn't available to this test, skipped the log check)")
    flows.wait_ready(cake)
    check(cake.balance() == bal, f"XEQM balance unchanged ({cake.balance()} vs {bal})")
    # After a wallet switch XEQM's history list stays empty until the next block (~1 per minute)
    # refreshes it; wait up to 90 s for it rather than compare at once.
    t0 = time.time()
    try:
        wait_for(lambda: cake.history()[:5] == hist[:5], 90, "the XEQM history to match", interval=3)
        check(True, f"XEQM history unchanged (listed after {time.time() - t0:.0f}s)")
    except TimeoutError:
        check(False, f"XEQM history unchanged ({cake.history()[:5]} vs {hist[:5]})")
    check(cake.stop_freeze_monitor() is None, "UI thread never blocked on the wallet lock")

    step("Restart: both wallets survive")
    cake = flows.restart(cake)
    cur, rows = current_wallet(cake)
    check(cur.startswith(f"{config.CAKE_WALLET}, XEQM"), f"Cake reopens on XEQM ({cur})")
    check(any(r.startswith(f"{name}, Solana") for r in rows), "the Solana wallet is still listed after the restart")

    step(f"Cleaning up: deleting {name} (not the open wallet)")
    check(name.startswith(SAFE_PREFIX), "only a test-created wallet is deleted")
    tap_any(cake.app, "the Wallets tab", labels=("Wallets",), role="button")
    btn = wait_for(lambda: edit_button_for(cake.app, name), 20, f"the Edit button for {name}")
    a = actions(btn); act(btn, "Tap" if "Tap" in a else a[0]); time.sleep(1)
    tap_any(cake.app, "Delete", ids=("wallet_edit_page_delete_button_key",), labels=("Delete",), role="button")
    if wait_for(lambda: find(cake.app, "password text") or find_any(cake.app, contains=("Delete wallet",)), 30,
                "the password prompt or the delete confirmation") and find(cake.app, "password text"):
        cake.unlock(password)
    wait_for(lambda: find_any(cake.app, contains=("Delete wallet",)), 30, "the 'Delete wallet' confirmation")
    tap_any(cake.app, "Delete in the confirmation", ids=("wallet_edit_page_confirm_delete_button_key",),
            labels=("Delete",), role="button")
    wait_for(lambda: find_any(cake.app, contains=(f"{name},",)) is None, 30, f"{name} to leave the list")
    wait_for(lambda: not sol_dir.exists(), 30, "the Solana wallet folder to be removed")
    check(True, f"{name} deleted; {config.CAKE_WALLET} untouched")
    flows.go_home(cake)


if __name__ == "__main__":
    run("xeqm_alongside_solana", body)
