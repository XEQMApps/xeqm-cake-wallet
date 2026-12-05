"""Drives the Cake Wallet Linux build through AT-SPI (the Linux accessibility bus).

Flutter publishes its semantics tree to AT-SPI, so screens, buttons and text fields can be found by
role and label. Text is entered with EditableText.set_text_contents (typing into the field directly
would not reach Flutter). Keep tree walks infrequent: every read is answered on Cake's UI thread.
"""
import os
from pathlib import Path
import re
import subprocess
import threading
import time
import warnings

warnings.filterwarnings("ignore", category=DeprecationWarning)
import gi  # noqa: E402

gi.require_version("Atspi", "2.0")
from gi.repository import Atspi  # noqa: E402

from . import config  # noqa: E402
from .report import CheckFailed, step  # noqa: E402

# Set once Cake is up: waits then fail fast if its window disappears.
WATCH = {"cake": False}

APP_NAME = "cake_wallet"


# ---- generic AT-SPI helpers ----
def find_app():
    d = Atspi.get_desktop(0)
    for i in range(d.get_child_count()):
        a = d.get_child_at_index(i)
        if a and APP_NAME in (a.get_name() or ""):
            return a
    return None


def walk(n):
    yield n
    for i in range(n.get_child_count()):
        c = n.get_child_at_index(i)
        if c:
            yield from walk(c)


def actions(n):
    a = n.get_action_iface()
    return [a.get_action_name(i) for i in range(a.get_n_actions())] if a else []


def act(n, action):
    a = n.get_action_iface()
    for i in range(a.get_n_actions()):
        if a.get_action_name(i) == action:
            return a.do_action(i)
    raise RuntimeError(f"no action {action} on {n.get_role_name()} {n.get_name()!r}")


def find(app, role=None, name=None, contains=None, action=None):
    for n in walk(app):
        try:
            if role and n.get_role_name() != role:
                continue
            nm = n.get_name() or ""
            if name is not None and nm != name:
                continue
            if contains is not None and contains not in nm:
                continue
            if action is not None and action not in actions(n):
                continue
            return n
        except Exception:
            pass
    return None


def labels(app):
    """All non-empty labels on screen as 'role:name' (newlines flattened)."""
    out = []
    for n in walk(app):
        try:
            nm = (n.get_name() or "").strip()
            if nm and n.get_role_name() not in ("application", "frame", "label"):
                out.append(f"{n.get_role_name()}:{nm.replace(chr(10), ' | ')}")
        except Exception:
            pass
    return out


def accessible_id(n):
    """Flutter's semantics identifier (Cake's TestId keys), if the toolkit exposes it."""
    try:
        return Atspi.Accessible.get_accessible_id(n) or ""
    except Exception:
        return ""


def find_any(app, ids=(), labels=(), contains=(), role=None, action=None):
    """First node matching an identifier, then an exact label, then a label substring."""
    nodes = []
    for n in walk(app):
        try:
            if role and n.get_role_name() != role:
                continue
            if action and action not in actions(n):
                continue
            nodes.append(n)
        except Exception:
            pass
    for want in ids:
        for n in nodes:
            if accessible_id(n) == want:
                return n
    for want in labels:
        for n in nodes:
            if (n.get_name() or "").strip() == want:
                return n
    for want in contains:
        for n in nodes:
            if want.lower() in (n.get_name() or "").lower():
                return n
    return None


def tap_any(app, what, timeout=30, **kw):
    """Wait for a control (see find_any) and activate it; on timeout, report what was on screen."""
    try:
        n = wait_for(lambda: find_any(app, **kw), timeout, what)
    except TimeoutError:
        raise CheckFailed(f"could not find {what}; on screen: {labels(app)[:40]}")
    acts = actions(n)
    act(n, "Tap" if "Tap" in acts else ("click" if "click" in acts else acts[0]))
    time.sleep(0.8)
    return n


def text_of(n):
    return Atspi.Text.get_text(n, 0, Atspi.Text.get_character_count(n))


def set_text(n, value):
    act(n, "Focus") if "Focus" in actions(n) else None
    act(n, "Tap") if "Tap" in actions(n) else None
    time.sleep(0.3)
    n.get_editable_text_iface().set_text_contents(value)
    time.sleep(0.4)


def wait_for(fn, timeout=30, what="condition", interval=1.0):
    end = time.time() + timeout
    while time.time() < end:
        if WATCH["cake"] and find_app() is None:
            raise CheckFailed("Cake Wallet was closed")
        try:
            v = fn()
            if v:
                return v
        except CheckFailed:
            raise
        except Exception:
            pass
        time.sleep(interval)
    raise TimeoutError(what)


# ---- Cake specifics ----
def running_profile(pid):
    """CAKE_WALLET_DIR of a running Cake ('' for the normal profile, None if unreadable)."""
    try:
        env = open(f"/proc/{pid}/environ", "rb").read().split(b"\0")
    except OSError:
        return None
    for kv in env:
        if kv.startswith(b"CAKE_WALLET_DIR="):
            return kv.split(b"=", 1)[1].decode()
    return ""


class Cake:
    def __init__(self, profile=None):
        """profile: a test profile folder (see config.FRESH_PROFILE), or None for the normal one."""
        self.profile = profile
        self.app = None
        self.pid = None
        self.log_path = None
        self.launched_here = False
        self._freeze = None

    # launch / attach
    def ensure_running(self):
        self.app = find_app()
        if self.app:
            self.pid = self._pid()
            want = str(Path(self.profile) / "home" / ".config" / "cake_wallet") if self.profile else ""
            have = running_profile(self.pid) if self.pid else None
            if have is not None and have != want:
                which = lambda d: f"the test profile ({d})" if d else "your normal profile"
                raise SystemExit(f"setup: Cake is open in {which(have)}, this test needs {which(want)}: close Cake first")
            step("Cake is already running; attaching")
            WATCH["cake"] = True
            return
        config.LOG_DIR.mkdir(parents=True, exist_ok=True)
        self.log_path = config.LOG_DIR / f"cake_integration_{time.strftime('%Y%m%d_%H%M%S')}.log"
        where = f" in the test profile {self.profile}" if self.profile else ""
        step(f"Launching Cake with `make cake-wallet`{where} (log: {self.log_path.name})")
        subprocess.Popen(["make", "cake-wallet"], cwd=config.MAKE_DIR, env=config.profile_env(self.profile),
                         stdout=open(self.log_path, "w"), stderr=subprocess.STDOUT,
                         stdin=subprocess.DEVNULL, start_new_session=True)
        self.launched_here = True
        self.app = wait_for(find_app, 60, "Cake window on the accessibility bus")
        self.pid = self._pid()
        WATCH["cake"] = True

    @staticmethod
    def _pid():
        out = subprocess.run(["pgrep", "-x", APP_NAME], capture_output=True, text=True).stdout.split()
        return int(out[0]) if out else None

    def close(self):
        btn = next((n for n in walk(self.app) if n.get_role_name() == "button"
                    and n.get_name() == "Close" and "click" in actions(n)), None)
        if btn:
            act(btn, "click")

    # screens
    def on_login(self):
        return find(self.app, "password text") is not None and find(self.app, "button", "Unlock") is not None

    def on_dashboard(self):
        return find(self.app, "button", "Send") is not None and find(self.app, "button", "Receive") is not None

    def current_wallet_name(self):
        for line in labels(self.app):
            if line.startswith("panel:") and ("Wallet" in line) and "|" not in line and "sync" not in line.lower():
                return line.split(":", 1)[1]
        return None

    def unlock(self, password):
        pw = wait_for(lambda: find(self.app, "password text"), 30, "password field")
        set_text(pw, password)
        act(find(self.app, "button", "Unlock"), "Tap")

    def login(self, password):
        if self.on_dashboard():
            step("Already logged in")
            return
        step("Login screen: entering the password")
        wait_for(self.on_login, 60, "login screen")
        self.unlock(password)

        def unlocked():
            refused = find(self.app, contains="Failed authentication")
            if refused:
                raise CheckFailed(f"Cake refused the password ({(refused.get_name() or '').strip()})")
            return self.on_dashboard()
        wait_for(unlocked, 60, "dashboard after login")
        step("Dashboard is displayed")

    def sync_panel(self):
        n = find(self.app, contains="XEQM sync status")
        return (n.get_name() or "") if n else ""

    def wallet_total(self):
        """(total, spendable) of the whole wallet, all accounts, from the sync panel's
        'Wallet total' line; (None, None) if it is not shown."""
        m = re.search(r"Wallet total, all accounts: ([\d.,]+) XEQM \(([\d.,]+) spendable\)", self.sync_panel())
        return (float(m.group(1).replace(",", "")), float(m.group(2).replace(",", ""))) if m else (None, None)

    def sync_heights(self):
        m = re.search(r"Wallet block (\d+) / (\d+)", self.sync_panel())
        return (int(m.group(1)), int(m.group(2))) if m else (None, None)

    def balance(self):
        for line in labels(self.app):
            m = re.match(r"panel:([\d.,]+) \| XEQM$", line)
            if m:
                return float(m.group(1).replace(",", ""))
        return None

    def history(self):
        """History rows on the home screen: [(kind, when, amount_str)], kind "Received" or "Sent".
        A transaction still confirming reads "Sending  (3/6)" / "Receiving  (n/m)"; it counts as
        Sent / Received too (see pending_rows() for the confirmation count)."""
        rows = []
        for line in labels(self.app):
            m = re.match(r"button:(Received|Sent|Receiving|Sending)\s*(?:\((\d+)/(\d+)\))?\s*\| (.+?) \| ([\d.,]+) XEQM", line)
            if m:
                kind = {"Receiving": "Received", "Sending": "Sent"}.get(m.group(1), m.group(1))
                rows.append((kind, m.group(4), m.group(5)))
        return rows

    def confirm_send(self):
        """Confirm the send on the review screen through the swiper's accessibility tap action
        (the same onConfirmed a completed swipe runs). Returns False when the build has no such
        action, so the caller can fall back to waiting for a hand swipe."""
        node = wait_for(lambda: find(self.app, contains="Swipe to send"), 30, "the Swipe to send control")
        acts = actions(node)
        if "Tap" not in acts:
            return False
        act(node, "Tap")
        step("Confirmed the send with the swiper's tap action")
        time.sleep(2)
        return True

    def dismiss_sent_screen(self):
        """After a swipe Cake shows a confirmation with "Done", which hides the history: press it,
        as a user would. Returns True if it was pressed."""
        b = find(self.app, "button", "Done")
        if b and "Tap" in actions(b):
            act(b, "Tap")
            time.sleep(2)
            return True
        return False

    def pending_rows(self):
        """Rows still confirming: [(kind, n, of, amount_str)], e.g. ("Sent", 3, 6, "1.015")."""
        out = []
        for line in labels(self.app):
            m = re.match(r"button:(Receiving|Sending)\s*\((\d+)/(\d+)\)\s*\| (.+?) \| ([\d.,]+) XEQM", line)
            if m:
                out.append(({"Receiving": "Received", "Sending": "Sent"}[m.group(1)], int(m.group(2)),
                            int(m.group(3)), m.group(5)))
        return out

    def confirming(self):
        """'n/10' from the confirming row, or None when no row is shown."""
        for line in labels(self.app):
            m = re.search(r"confirming \| · (\d+)/(\d+)", line)
            if m:
                return int(m.group(1)), int(m.group(2))
        return None

    def error_popup(self):
        return find(self.app, "panel", "Error") is not None or find(self.app, contains="Oops, we got some error") is not None

    # wallet switching
    def switch_to(self, wallet_name, password):
        step(f"Switching to {wallet_name}")
        act(wait_for(lambda: find(self.app, "button", "Wallets"), 20, "Wallets tab"), "Tap")
        item = wait_for(lambda: find(self.app, "button", contains=f"{wallet_name},"), 20, f"{wallet_name} in the wallet list")
        act(item, "Tap")
        wait_for(lambda: find(self.app, "password text"), 30, "wallet unlock screen")
        self.unlock(password)

    # send form
    def open_send_and_fill(self, address, amount, limit=None):
        """limit: only for checks that never swipe (B13 uses config.VALIDATION_MAX)."""
        if amount:
            config.check_send_limit(amount, "a Cake send", limit)
        act(wait_for(lambda: find(self.app, "button", "Send"), 20, "Send button"), "Tap")
        addr = wait_for(lambda: find(self.app, "text", contains="Address or alias"), 20, "address field")
        set_text(addr, address)
        amt = wait_for(lambda: find(self.app, "text", "0.00"), 20, "amount field")
        set_text(amt, amount)
        act(find(self.app, "button", "Continue"), "Tap")

    # log
    def log_text(self):
        try:
            return self.log_path.read_text(errors="replace") if self.log_path else ""
        except OSError:
            return ""

    # freeze monitor: the UI thread waiting on a lock (futex) for ~6 s means the app hung
    def start_freeze_monitor(self):
        self._freeze = {"stop": False, "frozen_at": None}
        pid = self.pid

        def loop():
            stuck = 0
            while not self._freeze["stop"] and pid and os.path.exists(f"/proc/{pid}"):
                try:
                    w = open(f"/proc/{pid}/wchan").read()
                except OSError:
                    break
                stuck = stuck + 1 if w == "futex_do_wait" else 0
                if stuck >= 3 and not self._freeze["frozen_at"]:
                    self._freeze["frozen_at"] = time.strftime("%T")
                time.sleep(2)

        threading.Thread(target=loop, daemon=True).start()

    def stop_freeze_monitor(self):
        if self._freeze:
            self._freeze["stop"] = True
            return self._freeze["frozen_at"]
        return None


def ensure_xeqm_dashboard(cake: Cake, wallet=None):
    """Cake running, logged in, on the XEQM test wallet's (config.CAKE_WALLET) dashboard.

    Restarts Cake when it is left on some other screen (e.g. a failed run stopped mid-flow), and
    switches wallets when another one is current: the wallet list marks it "<name>, XEQM,
    Current wallet", and Cake reopens whichever wallet was opened last."""
    cake.ensure_running()
    # A freshly launched window appears on the accessibility bus before its first screen is drawn:
    # wait until it shows either the login screen or a dashboard before deciding what to do.
    try:
        wait_for(lambda: cake.on_login() or cake.on_dashboard(), 60 if cake.launched_here else 20,
                 "login screen or dashboard")
    except TimeoutError:
        step(f"Cake is on another screen ({labels(cake.app)[3:6]}); restarting it")
        WATCH["cake"] = False
        cake.close()
        wait_for(lambda: find_app() is None, 60, "Cake to close")
        time.sleep(3)
        cake.ensure_running()
        wait_for(lambda: cake.on_login() or cake.on_dashboard(), 90, "login screen or dashboard")
    if cake.on_login():
        cake.login(config.password("xeqm"))
    wait_for(cake.on_dashboard, 60, "dashboard")
    act(wait_for(lambda: find(cake.app, "button", "Wallets"), 20, "Wallets tab"), "Tap")
    current = wait_for(lambda: find(cake.app, contains=", Current wallet"), 20, "the current wallet in the list")
    current_name = (current.get_name() or "").split(",")[0].strip()
    act(wait_for(lambda: find(cake.app, "button", "Home"), 20, "Home tab"), "Tap")
    wallet = wallet or config.CAKE_WALLET
    if current_name != wallet:
        step(f"Current wallet is '{current_name}', not {wallet}: switching")
        cake.switch_to(wallet, config.password("xeqm"))
    wait_for(lambda: cake.on_dashboard() and cake.sync_panel(), 90, "XEQM dashboard")
    step(f"On the {wallet} dashboard")
