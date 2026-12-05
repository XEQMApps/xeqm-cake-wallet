"""Higher-level Cake steps shared by the XEQM tests (settings, rescan, restart, seed, restore,
nodes, receive, transaction details, send review, tip switch) plus a read-only node query.

Labels and keys come from Cake's source (res/values/strings_en.arb, lib/new-ui/...). Every tap
goes through tap_any, which on failure lists what was on screen so a wrong label is quick to fix.
Seeds are only held in memory: never printed, never written.
"""
import json
import re
import time
import urllib.request

from . import config
from .cake import (Cake, act, actions, ensure_xeqm_dashboard, find, find_any, labels, set_text,
                   tap_any, walk, wait_for)
from .report import CheckFailed, check, step

WORD = re.compile(r"^[a-z]{3,12}$")


# ---- node (read-only JSON-RPC to the public XEQMLabs node) ----
def node_height(host="pn-1.xeqmlabs.com", port=9232):
    """Chain height reported by a public node (get_info); None if unreachable."""
    req = urllib.request.Request(f"http://{host}:{port}/json_rpc",
                                 data=json.dumps({"jsonrpc": "2.0", "id": "0", "method": "get_info"}).encode(),
                                 headers={"Content-Type": "application/json"})
    try:
        r = json.load(urllib.request.urlopen(req, timeout=15))
        return int(r["result"]["height"])
    except Exception:
        return None


# ---- navigation ----
def go_home(cake: Cake):
    """Back out of whatever page or sheet is open (Go back / Close / Back) until the dashboard shows."""
    end = time.time() + 45
    while time.time() < end:
        if cake.on_dashboard():
            return
        home = find(cake.app, "button", "Home")
        target = home or next((n for n in walk(cake.app) if n.get_role_name() == "button"
                               and (n.get_name() or "").strip() in ("Go back", "Back", "Close")
                               and [x for x in actions(n) if x != "click"]), None)   # "click"-only = window Close
        if target is not None:
            try:
                acts = actions(target)
                act(target, "Tap" if "Tap" in acts else next(x for x in acts if x != "click"))
            except Exception:
                pass                  # the page changed under us (transition): look again
        time.sleep(1.5)
    raise CheckFailed(f"could not get back to the dashboard; on screen: {labels(cake.app)[:30]}")


def open_settings(cake: Cake):
    go_home(cake)
    tap_any(cake.app, "the Settings button", ids=("home_page_settings_button_key",), labels=("Settings",))
    wait_for(lambda: find_any(cake.app, labels=("Connections", "Nodes", "Recovery & Keys")), 20, "the settings sheet")


def open_settings_row(cake: Cake, label, testid=None):
    open_settings(cake)
    tap_any(cake.app, f"the '{label}' settings row", ids=(testid,) if testid else (), labels=(label,),
            contains=(label,))


def open_wallet_settings_row(cake: Cake, label, testid=None):
    """Rows for the open wallet's coin (Nodes, Tip XEQMApps, Accounts) live one level down,
    on the "XEQM Settings" page."""
    open_settings(cake)
    tap_any(cake.app, "the XEQM Settings row", ids=("settings_page_wallet_settings_row_key",),
            labels=("XEQM Settings",), contains=("XEQM Settings", "XEQM"))
    tap_any(cake.app, f"the '{label}' row", ids=(testid,) if testid else (), labels=(label,), contains=(label,))


def _window_control(n) -> bool:
    """True for the window's own title-bar buttons (Close next to Minimize / Maximize)."""
    try:
        p = n.get_parent()
        sibs = {(p.get_child_at_index(i).get_name() or "") for i in range(p.get_child_count())} if p else set()
        return bool(sibs & {"Minimize", "Maximize", "Restore"})
    except Exception:
        return False


def _back_button(app, order=("Back", "Go back", "Close")):
    """Cake's Back / Go back button, else a Close button inside Cake (never the window's Close)."""
    for want in order:
        for n in walk(app):
            try:
                if (n.get_name() or "").strip() == want and actions(n) and not _window_control(n):
                    return n
            except Exception:
                pass
    return None


def back(cake: Cake):
    """Leave the current screen. Never taps the Cake window's title-bar Close: that quits Cake."""
    try:
        n = wait_for(lambda: _back_button(cake.app), 10, "Back / Close")
    except TimeoutError:
        raise CheckFailed(f"could not find Back / Close; on screen: {labels(cake.app)[:40]}")
    acts = actions(n)
    act(n, "Tap" if "Tap" in acts else ("click" if "click" in acts else acts[0]))
    time.sleep(0.8)


def screen_text(cake: Cake) -> str:
    return " || ".join(labels(cake.app))


def unlock_if_asked(cake: Cake, timeout=8):
    """Cake asks for the wallet password before sensitive screens (desktop: password field)."""
    try:
        wait_for(lambda: find(cake.app, "password text"), timeout, "password prompt")
    except TimeoutError:
        return False
    step("Password prompt: unlocking")
    cake.unlock(config.password("xeqm"))
    return True


def wait_ready(cake: Cake, timeout=None):
    wait_for(lambda: "READY" in cake.sync_panel(), timeout or config.SYNC_TIMEOUT, "sync status READY", interval=3)


# ---- restart ----
def restart(cake: Cake) -> Cake:
    """Close Cake with the window's Close button, start it again and log in."""
    step("Closing Cake with the window's Close button")
    pid = cake.pid
    from .cake import WATCH, find_app
    WATCH["cake"] = False
    cake.close()
    wait_for(lambda: find_app() is None, 60, "Cake to close", interval=1)
    if pid:
        import os
        end = time.time() + 30
        while os.path.exists(f"/proc/{pid}") and time.time() < end:
            time.sleep(1)
    step("Starting Cake again")
    fresh = Cake(profile=cake.profile)
    ensure_xeqm_dashboard(fresh, wallet=getattr(cake, "wallet", None))
    fresh.wallet = getattr(cake, "wallet", None)
    return fresh


def restart_to_login(cake: Cake) -> Cake:
    """Close Cake and start it again, stopping at the login screen (no login)."""
    from .cake import WATCH, find_app
    step("Closing Cake with the window's Close button")
    WATCH["cake"] = False
    cake.close()
    wait_for(lambda: find_app() is None, 60, "Cake to close", interval=1)
    time.sleep(3)
    fresh = Cake(profile=cake.profile)
    fresh.ensure_running()
    wait_for(lambda: fresh.on_login() or fresh.on_dashboard(), 90, "the login screen")
    return fresh


# ---- rescan ----
def rescan_from(cake: Cake, height: int):
    """Settings -> Connections -> Rescan, from a block height."""
    open_settings_row(cake, "Connections", "settings_page_connection_sync_row_key")
    tap_any(cake.app, "Rescan in Connections", ids=("rescan",), labels=("Rescan",))
    field = wait_for(lambda: find_any(cake.app, contains=("Restore from blockheight", "blockheight"),
                                      role="text"), 20, "the block height field")
    set_text(field, str(height))
    # the page title is also "Rescan": take the last tappable one (the button at the bottom)
    btns = [n for n in walk(cake.app) if (n.get_name() or "").strip() == "Rescan" and "Tap" in actions(n)]
    if not btns:
        raise CheckFailed(f"no Rescan button; on screen: {labels(cake.app)[:40]}")
    act(btns[-1], "Tap")
    step(f"Rescan started from block {height}")


# ---- seed ----
def read_seed_words(app):
    """25 seed words from the screen (one phrase node, 'N word' cells, or number/word pairs)."""
    names = [(n.get_name() or "").strip() for n in walk(app)]
    for nm in names:
        ws = nm.split()
        if len(ws) == 25 and all(WORD.match(w) for w in ws):
            return ws
    numbered = {}
    for nm in names:
        m = re.match(r"^(\d{1,2})[.):\s]+([a-z]{3,12})$", nm) or re.match(r"^([a-z]{3,12})\s+(\d{1,2})$", nm)
        if m:
            a, b = m.groups()
            idx, w = (int(a), b) if a.isdigit() else (int(b), a)
            numbered[idx] = w
    if len(numbered) >= 25:
        return [numbered[i] for i in range(1, 26)]
    pairs, i = {}, 0
    while i < len(names) - 1:
        if names[i].isdigit() and WORD.match(names[i + 1]):
            pairs[int(names[i])] = names[i + 1]; i += 2
        else:
            i += 1
    if len(pairs) >= 25:
        return [pairs[k] for k in range(1, 26)]
    return None


def read_wallet_seed(cake: Cake):
    """Settings -> Recovery & Keys (password) -> the 25-word seed. Held in memory only."""
    open_settings_row(cake, "Recovery & Keys", "settings_page_show_keys_disclaimer_row_key")
    # disclaimer, then the password
    try:
        tap_any(cake.app, "the disclaimer's continue button",
                labels=("Show my Recovery Phrase & Keys", "I understand", "Continue", "Show", "OK"),
                timeout=10)
    except CheckFailed:
        pass
    unlock_if_asked(cake, 15)
    try:
        tap_any(cake.app, "the seed tab", ids=("wallet_keys_page_seed",), labels=("Seed", "Recovery Phrase"),
                timeout=10)
    except CheckFailed:
        pass
    words = wait_for(lambda: read_seed_words(cake.app), 20, "the 25 seed words")
    check(len(words) == 25, "read the 25-word seed (kept in memory, not logged)")
    return words


# ---- restore ----
def restore_xeqm_from_seed(cake: Cake, name: str, words, height: int):
    """Wallets tab -> Restore Wallet -> XEQM -> seed + height + password -> Restore."""
    pw = config.password("xeqm")
    tap_any(cake.app, "the Wallets tab", labels=("Wallets",), role="button")
    tap_any(cake.app, "Restore Wallet", ids=("wallet_list_page_restore_wallet_button_key",),
            labels=("Restore Wallet",), contains=("Restore",))
    try:   # restore options (seed vs hardware) are skipped on desktop, but tolerate them
        tap_any(cake.app, "Seed/Keys Restore", labels=("Seed/Keys Restore", "Recovery Phrase or Keys"), timeout=6)
    except CheckFailed:
        pass
    tap_any(cake.app, "XEQM in the type list", ids=("new_wallet_type_xeqm_button_key",),
            labels=("XEQM",), contains=("XEQM",))
    def find_seed_field():
        named = find_any(cake.app, contains=("enter or paste your seed", "recovery phrase"), role="text")
        if named:
            return named
        # New UI: the label "Enter your recovery phrase" is its own element and the box after it
        # has no name; use the first text field that follows the label.
        after = False
        for n in walk(cake.app):
            nm = (n.get_name() or "").strip()
            if "Enter your recovery phrase" in nm:
                after = True
            elif after and n.get_role_name() == "text":
                return n
        return None
    seed_field = wait_for(find_seed_field, 30, "the seed field")
    set_text(seed_field, " ".join(words))
    name_field = find_any(cake.app, contains=("Wallet name",), role="text")
    if name_field:
        set_text(name_field, name)
    h = wait_for(lambda: find_any(cake.app, contains=("Restore from blockheight",), role="text"), 15,
                 "the restore height field")
    set_text(h, str(height))
    pws = [n for n in walk(cake.app) if n.get_role_name() == "password text"]
    check(len(pws) >= 2, "the restore form has the wallet password fields")
    set_text(pws[0], pw)
    set_text(pws[1], pw)
    tap_any(cake.app, "Restore", ids=("wallet_restore_seed_or_key_restore_button_key",), labels=("Restore",),
            role="button")
    step(f"Restoring '{name}' from block {height}")


# ---- nodes ----
def select_node(cake: Cake, contains: str):
    open_wallet_settings_row(cake, "Nodes", "settings_page_manage_nodes_row_key")
    tap_any(cake.app, f"the node {contains}", contains=(contains,))
    try:
        tap_any(cake.app, "Change in the confirmation", labels=("Change", "OK", "Confirm"), timeout=10)
    except CheckFailed:
        pass   # already the current node: no confirmation


def add_node(cake: Cake, host: str, port: int):
    open_wallet_settings_row(cake, "Nodes", "settings_page_manage_nodes_row_key")
    tap_any(cake.app, "Add new node", labels=("Add new node", "Add New Custom Node", "New Node"),
            contains=("Add new node", "Add New"))
    addr = wait_for(lambda: find_any(cake.app, contains=("Node Address",), role="text"), 20, "the node address field")
    set_text(addr, host)
    port_f = find_any(cake.app, contains=("Node port",), role="text")
    if port_f:
        set_text(port_f, str(port))
    tap_any(cake.app, "Save", labels=("Save",), role="button")


# ---- history / details ----
def open_history_row(cake: Cake, index=0, kind=None):
    """Tap a history row on the home screen (newest first; optional 'Sent'/'Received')."""
    go_home(cake)
    rows = [n for n in walk(cake.app) if n.get_role_name() == "button"
            and re.match(r"(Received|Sent|Receiving|Sending)(\s|$)", (n.get_name() or "")) and "Tap" in actions(n)]
    # Row names hold line breaks ("Received\n02:09\n10 XEQM..."); a confirming row reads
    # "Receiving (n/m)" / "Sending (n/m)": both still count as Received / Sent.
    if kind:
        alias = {"Received": ("Received", "Receiving"), "Sent": ("Sent", "Sending")}.get(kind, (kind,))
        rows = [n for n in rows if (n.get_name() or "").startswith(alias)]
    if len(rows) <= index:
        raise CheckFailed(f"no history row #{index} ({kind or 'any'}); on screen: {labels(cake.app)[:40]}")
    act(rows[index], "Tap")
    wait_for(lambda: find_any(cake.app, contains=("Transaction ID", "Transaction")), 20, "the transaction details")
    time.sleep(1)
    return screen_text(cake)


def detail(text: str, title: str):
    """Value after 'title' in a details dump ('title | value' or 'title' then 'value')."""
    m = re.search(rf"{re.escape(title)}\s*\|\s*([^|]+?)(?:\s*\|\||$)", text)
    return m.group(1).strip() if m else None


# ---- send review ----
def open_send_review(cake: Cake, address: str, amount: str = None, use_max=False):
    """Fill the send form and stop on the review screen (nothing is sent)."""
    go_home(cake)
    if use_max:
        # Max sends the whole spendable balance: only allowed when that is within the limit
        bal = cake.balance()
        if bal is None:
            raise CheckFailed("could not read the spendable balance before using Max")
        config.check_send_limit(bal, "a Max (send all) send", config.SEND_ALL_MAX)
        act(wait_for(lambda: find(cake.app, "button", "Send"), 20, "Send button"), "Tap")
        a = wait_for(lambda: find(cake.app, "text", contains="Address or alias"), 20, "address field")
        set_text(a, address)
        tap_any(cake.app, "Max", labels=("Max", "ALL", "All"), contains=("Max",))
        tap_any(cake.app, "Continue", labels=("Continue",), role="button")
    else:
        cake.open_send_and_fill(address, amount)
    if wait_for(lambda: find(cake.app, "password text") or find(cake.app, contains="Swipe to send"), 60,
                "password or review screen") and find(cake.app, "password text"):
        cake.unlock(config.password("xeqm"))
    wait_for(lambda: find(cake.app, contains="Swipe to send"), 90, "the send review screen")
    return screen_text(cake)


def close_review(cake: Cake):
    """Close the send review without sending. Never taps the Cake window's title-bar Close."""
    try:
        n = wait_for(lambda: _back_button(cake.app, ("Close", "Cancel", "Back", "Go back")), 15, "close the review")
    except TimeoutError:
        raise CheckFailed(f"could not find close the review; on screen: {labels(cake.app)[:40]}")
    acts = actions(n)
    act(n, "Tap" if "Tap" in acts else ("click" if "click" in acts else acts[0]))
    time.sleep(1)


def tip_shown(review: str):
    """Tip amount (float) on the review, or None when there is no tip row."""
    if "Tip to XEQMApps" not in review:
        return None
    m = re.search(r"Tip to XEQMApps[^|]*\|[^0-9]*([\d.,]+)\s*XEQM", review) or \
        re.search(r"Tip to XEQMApps.*?([\d.]+)\s*XEQM", review)
    return float(m.group(1).replace(",", "")) if m else -1.0


def wait_for_swipe(cake: Cake, before):
    """Confirm the send with the swiper's tap action; older builds without it: the user swipes.
    `before` must be the home screen's history: an empty list would make any rows look new."""
    if not before:
        raise CheckFailed("internal: the history before the send is empty (read it on the home screen)")
    if not cake.confirm_send():
        step(f">>> SWIPE TO SEND NOW in the Cake window (waiting up to {config.SWIPE_TIMEOUT} s) <<<")
    def sent():
        cake.dismiss_sent_screen()
        rows = cake.history()
        return rows != before and any(k == "Sent" for k, _, _ in rows[:3])
    wait_for(sent, config.SWIPE_TIMEOUT + config.ARRIVAL_TIMEOUT, "the Sent row in Cake's history", interval=5)


# ---- tip switch ----
def set_tip(cake: Cake, on: bool):
    open_wallet_settings_row(cake, "Tip XEQMApps", "settings_page_xeqm_tip_row_key")
    sw = wait_for(lambda: find_any(cake.app, contains=("Tip XEQMApps (0.25%)",)), 20, "the tip switch")
    # the switch is the row itself or a toggle inside it
    toggles = [n for n in walk(sw) if n.get_role_name() in ("toggle button", "check box", "switch")] or [sw]
    t = toggles[0]
    state = t.get_state_set().contains(Atspi_checked()) if hasattr(t, "get_state_set") else None
    if state is None or state != on:
        acts = actions(t)
        act(t, "Tap" if "Tap" in acts else acts[0])
        time.sleep(1)
    step(f"Tip XEQMApps switched {'on' if on else 'off'}")
    back(cake)


# ---- Settings -> Privacy switches ----
def set_privacy_switch(cake: Cake, label: str, on: bool):
    """Settings -> Privacy -> the switch named [label], set to [on]. Returns its previous state
    (None if it could not be read), so the caller can put it back."""
    open_settings_row(cake, "Privacy", "dashboard_page_menu_widget_privacy_settings_button_key")
    sw = wait_for(lambda: find_any(cake.app, contains=(label,)), 20, f"the '{label}' switch")
    def switch():
        toggles = [n for n in walk(sw) if n.get_role_name() in ("toggle button", "check box", "switch")]
        return (toggles or [sw])[0]

    def is_on():
        t = switch()
        return t.get_state_set().contains(Atspi_checked()) if hasattr(t, "get_state_set") else None

    state = is_on()
    want = "on" if on else "off"
    if state == on:
        step(f"Privacy: '{label}' is already {want}")
    else:
        t = switch()
        acts = actions(t)
        act(t, "Tap" if "Tap" in acts else acts[0])
        wait_for(lambda: is_on() == on, 10, f"'{label}' to show {want}")
        step(f"Privacy: '{label}' switched {want}")
    go_home(cake)
    return state


def Atspi_checked():
    from gi.repository import Atspi
    return Atspi.StateType.CHECKED
