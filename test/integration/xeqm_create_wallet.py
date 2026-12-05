#!/usr/bin/env python3
"""xeqm_create_wallet (B1): create My XEQM Test Wallet in your normal Cake (the one `make
cake-wallet` opens). B4-B24 use this wallet.

If Cake has no wallets it starts on the first-run welcome screen, and B1 also checks that screen
shows "by PeerLabX" and "XEQM v<version>". Otherwise it uses Wallets -> Create New Wallet ->
XEQM -> Create New Seed, and leaves other wallets alone. Steps: name, password twice, the three
pre-seed warnings, the 25 seed words (kept in memory), the verification questions, Open wallet.
Checks: the XEQM dashboard opens, the address file holds a valid XEQM address, the .keys and
wallet files exist, and the wallet is listed as the current wallet.
B1 needs a clean start: exactly one wallet in Cake, a Monero wallet, and no XEQM wallet. Otherwise it
fails at once and asks you to delete all wallets except one Monero wallet.
create_xeqm_wallet() is also used by B3 (xeqm_delete_wallet).
"""
import os
import re
import shutil
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import config  # noqa: E402
from lib.cake import (Cake, act, actions, find, find_any, find_app, labels, running_profile, set_text,  # noqa: E402
                      tap_any, walk, wait_for)
from lib.report import CheckFailed, check, run, step  # noqa: E402

WORD = re.compile(r"^[a-z]{3,12}$")


def edition_version():
    src = (config.REPO / "lib" / "entities" / "xeqm_edition.dart").read_text()
    m = re.search(r"XEQM_EDITION_VERSION', defaultValue: '([^']+)'", src)
    return m.group(1) if m else "?"


def read_seed_words(app, count=25):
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


def _question(app):
    for n in walk(app):
        m = re.search(r"What is the (\d+)(?:st|nd|rd|th)", n.get_name() or "")
        if m:
            return int(m.group(1))
    return None


def _open_button(app):
    return find_any(app, ids=("wallet_seed_page_open_wallet_button_key",), contains=("open wallet",), role="button")


def create_xeqm_wallet(cake: Cake, name: str, from_welcome=False):
    """Create an XEQM wallet called `name`, from the first-run welcome screen or the wallet list,
    through to its dashboard. The seed is held in memory only."""
    app = cake.app
    password = config.password("xeqm")
    config.require_seed_backup_dir()          # never create a wallet whose seed can't be saved
    if from_welcome:
        tap_any(app, "Set up a Wallet", ids=("create_pin_welcome_page_create_a_pin_button_key",),
                labels=("Set up a Wallet",), contains=("Set up a Wallet",))
        tap_any(app, "Create New Wallet", ids=("welcome_page_create_new_wallet_button_key",),
                labels=("Create New Wallet",))
    else:
        tap_any(app, "the Wallets tab", labels=("Wallets",), role="button")
        tap_any(app, "Create New Wallet", ids=("wallet_list_page_create_new_wallet_button_key",),
                labels=("Create New Wallet",))
    tap_any(app, "XEQM in the wallet type list", ids=("new_wallet_type_xeqm_button_key",),
            labels=("XEQM",), contains=("XEQM",))
    # With other wallets present Cake may offer "choose a wallet group" or "Create New Seed"
    if wait_for(lambda: find(app, "password text") or
                find_any(app, ids=("wallet_group_description_page_create_new_seed_button_key",),
                         contains=("Create New Seed",)), 30, "the new wallet form") and not find(app, "password text"):
        tap_any(app, "Create New Seed", ids=("wallet_group_description_page_create_new_seed_button_key",),
                labels=("Create New Seed",), contains=("Create New Seed",))

    step("New wallet form: name and password")
    wait_for(lambda: find(app, "password text"), 30, "the new wallet form (password fields)")
    name_field = next((n for n in walk(app) if n.get_role_name() == "text"), None)
    check(name_field is not None, "found the wallet name field")
    set_text(name_field, name)
    pws = [n for n in walk(app) if n.get_role_name() == "password text"]
    check(len(pws) >= 2, f"found password and repeat-password fields ({len(pws)})")
    set_text(pws[0], password)
    set_text(pws[1], password)
    tap_any(app, "the Next / Continue button", ids=("new_wallet_page_confirm_button_key",),
            labels=("Next", "Continue", "Create"), role="button")

    step("Pre-seed warnings: tick all three and continue")
    wait_for(lambda: find(app, "check box"), 60, "the pre-seed page")
    from gi.repository import Atspi
    for box in [n for n in walk(app) if n.get_role_name() == "check box"]:
        if not box.get_state_set().contains(Atspi.StateType.CHECKED):
            a = actions(box)
            act(box, "Tap" if "Tap" in a else a[0]); time.sleep(0.4)
    tap_any(app, "the pre-seed continue button", ids=("pre_seed_page_button_key",),
            labels=("Show me my Recovery Phrase",),
            contains=("Show me my Recovery Phrase", "understand", "continue", "next"), role="button")

    step("Seed page: reading the 25 words (not logged)")
    words = wait_for(lambda: read_seed_words(app), 60, "the 25 seed words")
    saved = config.backup_seed(name, "XEQM", words, note="created by the Cake XEQM tests")
    step(f"Seed backed up to {saved}")
    tap_any(app, "Verify", ids=("wallet_seed_page_verify_seed_button_key",), contains=("verify",), role="button")

    step("Seed verification")
    for _ in range(25):
        q = wait_for(lambda: _question(app) or _open_button(app), 60, "a verification question or Open wallet")
        if not isinstance(q, int):
            break
        step(f"  question: word #{q}")
        before = q
        tap_any(app, f"the option for word #{q}", labels=(words[q - 1],), timeout=10)
        wait_for(lambda: _question(app) != before, 20, "the next question")
    del words
    tap_any(app, "Open wallet", ids=("wallet_seed_page_open_wallet_button_key",),
            contains=("open wallet",), role="button")
    wait_for(lambda: cake.on_dashboard() and cake.sync_panel(), 120, "the new wallet's XEQM dashboard")


def check_created(cake: Cake, name: str):
    addr_file = config.CAKE_DATA / "wallets" / "xeqm" / name / f"{name}.address.txt"
    addr = addr_file.read_text().strip() if addr_file.exists() else ""
    _append_address(name, addr)
    check(len(addr) == 98 and addr.startswith("XEQ"), f"new wallet has a valid XEQM address ({addr[:12]}…)")
    wdir = config.CAKE_DATA / "wallets" / "xeqm" / name
    check((wdir / f"{name}.keys").exists() and (wdir / name).exists(), f"wallet files exist on disk ({wdir})")


def _append_address(name, addr):
    """Add the address to the newest seed backup of this wallet (it's known only after Open wallet)."""
    if not addr:
        return
    import re as _re
    safe = _re.sub(r"[^A-Za-z0-9 ._-]", "_", name).strip()
    files = sorted(config.SEED_BACKUP_DIR.glob(f"*_{safe}.txt")) if config.SEED_BACKUP_DIR.exists() else []
    if files and "Address:" not in files[-1].read_text():
        with open(files[-1], "a") as fh:
            fh.write(f"Address: {addr}\n")


def close_test_cake():
    """Close a Cake that runs in the test profile (never the normal one)."""
    from lib.cake import WATCH, Cake as _C
    app = find_app()
    if not app:
        return
    c = _C(profile=config.FRESH_PROFILE)
    c.app = app
    c.pid = c._pid()
    if running_profile(c.pid) != str(config.FRESH_PROFILE / "home" / ".config" / "cake_wallet"):
        raise SystemExit("setup: your normal Cake is open: close it first (B1-B3 run in a separate test profile)")
    step("Closing the test-profile Cake")
    WATCH["cake"] = False
    c.close()
    wait_for(lambda: find_app() is None, 60, "Cake to close")
    time.sleep(2)


def existing_wallets():
    """[(coin, wallet name)] for every wallet folder in Cake's data (wallets/<coin>/<name>/)."""
    root = config.CAKE_DATA / "wallets"
    out = []
    if root.exists():
        for coin in sorted(p for p in root.iterdir() if p.is_dir()):
            out += [(coin.name, w.name) for w in sorted(coin.iterdir()) if w.is_dir()]
    return out


def body():
    """B1: create My XEQM Test Wallet (config.CAKE_WALLET) in your normal Cake."""
    config.require_passwords("xeqm")
    name = config.CAKE_WALLET
    wdir = config.CAKE_DATA / "wallets" / "xeqm" / name

    # B1 starts from a clean Cake: exactly one wallet, and it is a Monero wallet (no XEQM wallets).
    wallets = existing_wallets()
    step("Wallets in Cake before B1: " + (", ".join(f"{n} ({c})" for c, n in wallets) or "none"))
    check(len(wallets) == 1 and wallets[0][0] == "monero",
          "Cake starts clean: exactly one wallet, a Monero wallet, and no XEQM wallet. "
          "Please delete all wallets and leave only one Monero wallet, then run B1 again"
          + (f" (found: {', '.join(f'{n} ({c})' for c, n in wallets)})" if wallets else " (found none)"))

    cake = Cake()                          # normal profile only (refuses a test-profile Cake)
    cake.ensure_running()
    app = cake.app
    wait_for(lambda: cake.on_login() or cake.on_dashboard() or find_any(app, contains=("Set up a Wallet",)),
             90, "the login screen, a dashboard or the first-run welcome screen")
    first_run = find_any(app, contains=("Set up a Wallet",)) is not None
    if first_run:
        ver = edition_version()
        texts = [(n.get_name() or "") for n in walk(app)]
        check(any("by PeerLabX" in t for t in texts), "the welcome screen shows 'by PeerLabX'")
        check(any(f"XEQM v{ver}" in t for t in texts), f"the welcome screen shows 'XEQM v{ver}'")
    elif cake.on_login():
        cake.login(config.password("xeqm"))
    step(f"Creating {name}" + (" as the first wallet" if first_run else " (other wallets are left alone)"))
    cake.start_freeze_monitor()
    create_xeqm_wallet(cake, name, from_welcome=first_run)
    check_created(cake, name)
    check(cake.stop_freeze_monitor() is None, "UI thread never blocked on the wallet lock")
    tap_any(app, "the Wallets tab", labels=("Wallets",), role="button")
    cur = wait_for(lambda: find(app, contains=", Current wallet"), 20, "the wallet list")
    check((cur.get_name() or "").startswith(f"{name}, XEQM"), f"{name} is listed as the current wallet")
    tap_any(app, "the Home tab", labels=("Home",), role="button")
    config.FRESH_STATE.write_text(name + "\n")      # tells B2 the wallet is brand new
    step(f"{name} created. It will hold real XEQM: back up its seed (Settings -> Recovery & Keys)")


if __name__ == "__main__":
    run("xeqm_create_wallet", body)
