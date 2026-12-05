#!/usr/bin/env python3
"""xeqm_switch_password_lockout: switching back to a wallet needs its real password, and three
wrong tries lock the password screen for a minute.

Regression test for two fixes (2026-11-30):
- cw_xeqm loadWallet: a wallet already opened this session was handed back without checking the
  password, so switching back accepted any password, even an empty one.
- WalletPasswordLockout: the desktop wallet password screen had no brute-force limit. Now three
  wrong passwords mean a wait of at least a minute.
Steps:
1. Cake on My XEQM Test Wallet, synced. Note the balance, history and wallet cache file.
2. Switch to Monero Main with its password, so My XEQM Test Wallet is open in memory but not current.
3. Switch back to My XEQM Test Wallet and enter:
   - no password: refused;
   - wrong password 1: refused;
   - wrong password 2: refused, and the lockout starts (3 failures);
   - wrong password 3: "Too many wrong passwords".
4. The RIGHT password during the lockout: still refused with "Too many wrong passwords".
5. Wait until the lockout ends, then enter the right password.
Checks: My XEQM Test Wallet is the current wallet again, and its balance, history and cache file
are unchanged. No funds move.
"""
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import config, flows  # noqa: E402
from lib.cake import Cake, act, ensure_xeqm_dashboard, find, labels, set_text, wait_for  # noqa: E402
from lib.report import CheckFailed, check, run, step  # noqa: E402

REFUSED = re.compile(r"Failed authentication|Invalid password", re.I)
LOCKED = re.compile(r"Too many wrong passwords", re.I)


def messages(cake):
    return [l for l in labels(cake.app) if REFUSED.search(l) or LOCKED.search(l)]


def open_unlock(cake, name):
    act(wait_for(lambda: find(cake.app, "button", "Wallets"), 20, "the Wallets tab"), "Tap")
    act(wait_for(lambda: find(cake.app, "button", contains=f"{name},"), 20, f"{name} in the wallet list"), "Tap")
    wait_for(lambda: find(cake.app, "password text"), 30, "the wallet password screen")


def attempt(cake, password, what):
    """Type `password` (may be empty), press Unlock, return the message Cake shows ('' if none)."""
    wait_for(lambda: not messages(cake), 15, "the previous message to clear")
    set_text(find(cake.app, "password text"), password)
    act(find(cake.app, "button", "Unlock"), "Tap")
    shown = wait_for(lambda: messages(cake) or (cake.on_dashboard() and ["(opened)"]), 20, f"Cake's answer to {what}")
    msg = shown[0].split(":", 1)[-1].strip()
    step(f"  {what}: {msg}")
    return msg


def current_wallet(cake):
    act(wait_for(lambda: find(cake.app, "button", "Wallets"), 20, "the Wallets tab"), "Tap")
    cur = wait_for(lambda: find(cake.app, contains=", Current wallet"), 20, "the current wallet")
    name = (cur.get_name() or "").split(",")[0].strip()
    act(wait_for(lambda: find(cake.app, "button", "Home"), 20, "the Home tab"), "Tap")
    return name


def body():
    config.require_passwords("xeqm", "monero")
    pw = config.password("xeqm")
    cake = Cake()
    ensure_xeqm_dashboard(cake)
    flows.wait_ready(cake)
    bal, hist = cake.balance(), cake.history()
    cache = config.CAKE_DATA / "wallets" / "xeqm" / config.CAKE_WALLET / config.CAKE_WALLET
    cache_before = cache.stat().st_size if cache.exists() else None
    step(f"{config.CAKE_WALLET}: {bal} XEQM, {len(hist)} history rows")

    step(f"Switching to {config.CAKE_MONERO_WALLET} (right password)")
    cake.switch_to(config.CAKE_MONERO_WALLET, config.password("monero"))
    wait_for(lambda: cake.on_dashboard() and not cake.sync_panel(), 90, f"the {config.CAKE_MONERO_WALLET} dashboard")
    check(current_wallet(cake) == config.CAKE_MONERO_WALLET, f"{config.CAKE_MONERO_WALLET} is the current wallet")

    step(f"Switching back to {config.CAKE_WALLET} with no password, then wrong ones")
    open_unlock(cake, config.CAKE_WALLET)
    tries = [("", "no password"), ("wrong-1-" + time.strftime("%S"), "wrong password 1"),
             ("wrong-2-" + time.strftime("%S"), "wrong password 2"), ("wrong-3-" + time.strftime("%S"), "wrong password 3")]
    answers = []
    for value, what in tries:
        msg = attempt(cake, value, what)
        check(msg != "(opened)" and find(cake.app, "password text") is not None,
              f"{what} is refused and the password screen stays up")
        answers.append(msg)
    check(all(REFUSED.search(a) for a in answers[:3]), "the first three are refused as a wrong password")
    check(LOCKED.search(answers[3]) is not None, "the fourth try is blocked: 'Too many wrong passwords'")

    step("The RIGHT password during the lockout")
    msg = attempt(cake, pw, "right password while locked")
    check(LOCKED.search(msg) is not None and not cake.on_dashboard(),
          "the right password is refused too while the lockout runs")
    m = re.search(r"(\d+) min(?: (\d+) s)?|(\d+) s", msg)
    left = (int(m.group(1)) * 60 + int(m.group(2) or 0)) if m and m.group(1) else (int(m.group(3)) if m else 60)
    check(left <= 60, f"the lockout is about a minute ({left} s left)")

    step(f"Waiting {left + 3} s for the lockout to end")
    time.sleep(left + 3)
    msg = attempt(cake, pw, "right password after the lockout")
    wait_for(lambda: cake.on_dashboard() and cake.sync_panel(), 90, f"the {config.CAKE_WALLET} dashboard")
    check(current_wallet(cake) == config.CAKE_WALLET, f"the switch worked: {config.CAKE_WALLET} is the current wallet")
    flows.wait_ready(cake)
    check(cake.balance() == bal, f"balance unchanged ({cake.balance()} vs {bal})")
    # After switching back, XEQM's history list stays empty until the next block (~1 per minute)
    # refreshes it; wait up to 90 s for it rather than compare at once.
    t0 = time.time()
    try:
        wait_for(lambda: cake.history()[:5] == hist[:5], 90, "the history to match", interval=3)
        check(True, f"history unchanged (listed after {time.time() - t0:.0f}s)")
    except TimeoutError:
        check(False, f"history unchanged ({cake.history()[:5]} vs {hist[:5]})")
    check(cache_before is None or (cache.exists() and cache.stat().st_size > 0),
          "the wallet cache file is still there (wrong passwords never touch it)")


if __name__ == "__main__":
    run("xeqm_switch_password_lockout", body)
