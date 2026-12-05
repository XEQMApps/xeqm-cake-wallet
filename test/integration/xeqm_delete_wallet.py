#!/usr/bin/env python3
"""xeqm_delete_wallet (B3): create a throwaway XEQM wallet, then delete it.

Runs in your normal Cake with My XEQM Test Wallet open. Steps:
1. Check the open wallet has no Edit button, so it can't be deleted.
2. Create "XEQM Test Throwaway HHMMSS". As a brand-new wallet its sync must start near the chain
   tip and never above it (this was xeqm_new_wallet; a restore height above the chain once made a
   wallet skip every block, so receives never showed).
3. Switch back to My XEQM Test Wallet, so the throwaway is not the open wallet.
4. Wallets -> the throwaway's Edit button -> Delete -> password -> confirm Delete.
Checks: the throwaway is gone from the list and from disk, and My XEQM Test Wallet is untouched.
Only names starting "XEQM Test " are ever deleted. Your other wallets are never touched.
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import config, flows  # noqa: E402
from lib.cake import Cake, act, actions, ensure_xeqm_dashboard, find, find_any, tap_any, walk, wait_for  # noqa: E402
from lib.report import check, run, step  # noqa: E402

SAFE_PREFIX = "XEQM Test "


def edit_button_for(app, name):
    """The Edit (pencil) button inside the wallet's own row of the wallet list. The row is named
    "<name>, <coin>"; the open wallet's row ("..., Current wallet") has no Edit, so: None."""
    for row in walk(app):
        nm = (row.get_name() or "").strip()
        if not nm.startswith(f"{name}, "):
            continue
        for n in walk(row):
            if n is not row and (n.get_name() or "").strip() == "Edit" and actions(n):
                return n
    return None


def delete_wallet(cake, name, wdir):
    step(f"Deleting {name}")
    tap_any(cake.app, "the Wallets tab", labels=("Wallets",), role="button")
    btn = wait_for(lambda: edit_button_for(cake.app, name), 20, f"the Edit button for {name}")
    a = actions(btn); act(btn, "Tap" if "Tap" in a else a[0]); time.sleep(1)
    tap_any(cake.app, "Delete on the edit page", ids=("wallet_edit_page_delete_button_key",),
            labels=("Delete",), role="button")
    if wait_for(lambda: find(cake.app, "password text") or find_any(cake.app, contains=("Delete wallet",)), 30,
                "the password prompt or the delete confirmation") and find(cake.app, "password text"):
        step("Password prompt: unlocking")
        cake.unlock(config.password("xeqm"))
    wait_for(lambda: find_any(cake.app, contains=("Delete wallet",)), 30, "the 'Delete wallet' confirmation")
    tap_any(cake.app, "Delete in the confirmation", ids=("wallet_edit_page_confirm_delete_button_key",),
            labels=("Delete",), role="button")
    step("Verifying the wallet was deleted")
    wait_for(lambda: find_any(cake.app, contains=(f"{name},",)) is None, 30, f"{name} to leave the wallet list")
    check(True, f"{name} is no longer in the wallet list")
    wait_for(lambda: not wdir.exists(), 30, "the wallet folder to be removed")
    check(not wdir.exists(), f"its folder is gone from disk ({wdir})")


def body():
    """B3: create a throwaway wallet, then delete it (never the open wallet)."""
    from xeqm_create_wallet import check_created, create_xeqm_wallet
    config.require_passwords("xeqm")
    cake = Cake()
    ensure_xeqm_dashboard(cake)                     # My XEQM Test Wallet open

    step("The open wallet cannot be deleted")
    tap_any(cake.app, "the Wallets tab", labels=("Wallets",), role="button")
    wait_for(lambda: find(cake.app, contains=", Current wallet"), 20, "the wallet list")
    check(edit_button_for(cake.app, config.CAKE_WALLET) is None,
          f"no Edit (so no Delete) for the open wallet {config.CAKE_WALLET}")
    tap_any(cake.app, "the Home tab", labels=("Home",), role="button")

    spare = f"{SAFE_PREFIX}Throwaway {time.strftime('%H%M%S')}"
    node = flows.node_height()
    step(f"Creating a throwaway wallet: {spare} (chain at {node})")
    create_xeqm_wallet(cake, spare)
    check_created(cake, spare)

    # (was xeqm_new_wallet) a brand-new wallet starts near the tip, and never above the chain
    margin = int(os.environ.get("XEQM_TEST_NEW_WALLET_START_MARGIN", "2000"))
    wait_for(lambda: cake.on_dashboard() and cake.sync_panel(), 90, f"{spare} dashboard")
    wh, _ = wait_for(lambda: (lambda h: h if h[0] is not None else None)(cake.sync_heights()), 60,
                     "the new wallet's first block height")
    check(node is None or wh >= node - margin,
          f"the new wallet starts near the chain tip (wallet block {wh}, chain {node})")
    check(node is None or wh <= node + 1,
          f"the new wallet's block {wh} is not above the chain ({node}), so no blocks are skipped")
    wdir = config.CAKE_DATA / "wallets" / "xeqm" / spare

    step(f"Back to {config.CAKE_WALLET}, so {spare} is not the open wallet")
    cake.switch_to(config.CAKE_WALLET, config.password("xeqm"))
    wait_for(lambda: cake.on_dashboard() and cake.sync_panel(), 90, f"{config.CAKE_WALLET} dashboard")
    check(spare.startswith(SAFE_PREFIX), "only a test-created wallet is deleted")
    delete_wallet(cake, spare, wdir)
    tap_any(cake.app, "the Home tab", labels=("Home",), role="button")
    wait_for(lambda: cake.on_dashboard() and cake.sync_panel(), 30, f"{config.CAKE_WALLET} dashboard")
    check((config.CAKE_DATA / "wallets" / "xeqm" / config.CAKE_WALLET).exists(),
          f"{config.CAKE_WALLET} is untouched and still opens")


if __name__ == "__main__":
    run("xeqm_delete_wallet", body)
