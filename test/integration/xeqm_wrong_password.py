#!/usr/bin/env python3
"""xeqm_wrong_password: a wrong password is refused and leaves the wallet cache untouched; the right
password then opens it with history intact and no rescan (audit X-L3). The close and reopen also
check that balance, history and a transaction note survive a restart, with no 'Recovering corrupted
box' in Cake's log (audit C-M4; this was xeqm_restart_keeps_data)."""
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import config, dom, flows  # noqa: E402,F401
from lib.cake import Cake, ensure_xeqm_dashboard, find, find_any, labels, set_text, text_of, walk, wait_for  # noqa: E402,F401
from lib.report import check, require_funds, run, step  # noqa: E402,F401

def note_field(cake):
    """The note field of the open transaction. Flutter names it 'Add a note' only while it is
    empty; with a note in it the name is blank, so fall back to the screen's only text field."""
    def find_field():
        named = find_any(cake.app, contains=("Add a note", "Note"), role="text")
        if named:
            return named
        fields = [n for n in walk(cake.app) if n.get_role_name() == "text"]
        return fields[0] if len(fields) == 1 else None
    return wait_for(find_field, 20, "the note field")


def body():
    config.require_passwords("xeqm")
    cake = Cake()
    ensure_xeqm_dashboard(cake)
    flows.wait_ready(cake)
    bal, hist = cake.balance(), cake.history()
    # (was xeqm_restart_keeps_data, audit C-M4) a note that must survive the close and reopen
    check(len(hist) > 0, "the wallet has at least one transaction to annotate")
    note = "restart test " + time.strftime("%H%M%S")
    flows.open_history_row(cake, 0)
    set_text(note_field(cake), note)
    flows.back(cake)
    step(f"Added the note '{note}' to the newest transaction")
    cache = config.CAKE_DATA / "wallets" / "xeqm" / config.CAKE_WALLET / config.CAKE_WALLET
    step("Closing Cake to get back to the login screen")
    from lib.cake import WATCH, find_app
    WATCH["cake"] = False
    cake.close()
    wait_for(lambda: find_app() is None, 60, "Cake to close")
    time.sleep(3)
    before = (cache.stat().st_size, cache.stat().st_mtime) if cache.exists() else None
    check(before is not None, f"the wallet cache file exists ({cache.name})")
    cake = Cake()
    cake.ensure_running()
    wait_for(cake.on_login, 90, "the login screen")
    step("Entering a wrong password")
    cake.unlock("wrong-" + time.strftime("%H%M%S"))
    wait_for(lambda: find(cake.app, contains="Failed authentication"), 60, "'Failed authentication'")
    check(cake.on_login(), "Cake shows 'Failed authentication' and stays on the login screen")
    time.sleep(3)
    after = (cache.stat().st_size, cache.stat().st_mtime) if cache.exists() else None
    check(after == before, "the wallet cache file still exists and is unchanged")
    cake.unlock(config.password("xeqm"))
    wait_for(cake.on_dashboard, 90, "the dashboard after the right password")
    if not cake.sync_panel():
        cake.switch_to(config.CAKE_WALLET, config.password("xeqm"))
    wait_for(lambda: cake.sync_panel(), 60, "the XEQM sync panel")
    time.sleep(5)
    wh, ch = cake.sync_heights()
    check(wh is not None and ch and ch - wh < 1000, f"no rescan started (wallet block {wh}, chain {ch})")
    flows.wait_ready(cake)
    check(cake.history()[:5] == hist[:5], "history is the same as before")
    check(cake.balance() == bal, f"balance unchanged after the restart ({cake.balance()} vs {bal})")
    flows.open_history_row(cake, 0)
    kept = text_of(note_field(cake))
    check(kept == note, f"the transaction still shows the note (found {kept!r})")
    flows.back(cake)
    check("Recovering corrupted box" not in cake.log_text(), "no 'Recovering corrupted box' in Cake's log")

if __name__ == "__main__":
    run("xeqm_wrong_password", body)
