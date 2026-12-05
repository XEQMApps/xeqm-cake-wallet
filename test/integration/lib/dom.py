"""Drives dom-wallet (the XEQMLabs Electron GUI) over the Chrome DevTools Protocol.

dom-wallet must be started with --remote-debugging-port (ensure_running() does that when it isn't
running). Text is typed with Input.insertText: setting an input's value directly would not reach
the app's Vue model. Stdlib only (no websocket package): a minimal client is included.
"""
import base64
import json
import os
import re
import socket
import struct
import subprocess
import time
import urllib.request

from . import config
from .report import CheckFailed, step


class CDP:
    def __init__(self, port=None):
        port = port or config.CDP_PORT
        pages = json.load(urllib.request.urlopen(f"http://127.0.0.1:{port}/json/list", timeout=5))
        page = next(p for p in pages if p["type"] == "page")
        self.s = self._connect(page["webSocketDebuggerUrl"])
        self.i = 0

    @staticmethod
    def _connect(url):
        host_port, path = url[len("ws://"):].split("/", 1)
        host, port = host_port.split(":")
        s = socket.create_connection((host, int(port)), timeout=30)
        key = base64.b64encode(os.urandom(16)).decode()
        s.sendall((f"GET /{path} HTTP/1.1\r\nHost: {host_port}\r\nUpgrade: websocket\r\n"
                   f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
        buf = b""
        while b"\r\n\r\n" not in buf:
            buf += s.recv(4096)
        return s

    def _send(self, text):
        data = text.encode()
        hdr = bytearray([0x81])
        n = len(data)
        if n < 126:
            hdr.append(0x80 | n)
        elif n < 65536:
            hdr.append(0x80 | 126); hdr += struct.pack(">H", n)
        else:
            hdr.append(0x80 | 127); hdr += struct.pack(">Q", n)
        mask = os.urandom(4)
        self.s.sendall(bytes(hdr) + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(data)))

    def _exact(self, n):
        out = b""
        while len(out) < n:
            c = self.s.recv(n - len(out))
            if not c:
                raise EOFError
            out += c
        return out

    def _recv(self):
        msg = b""
        while True:
            b1, b2 = self._exact(2)
            n = b2 & 0x7F
            if n == 126:
                n = struct.unpack(">H", self._exact(2))[0]
            elif n == 127:
                n = struct.unpack(">Q", self._exact(8))[0]
            msg += self._exact(n)
            if b1 & 0x80:
                return msg.decode()

    def call(self, method, **params):
        self.i += 1
        self._send(json.dumps({"id": self.i, "method": method, "params": params}))
        while True:
            m = json.loads(self._recv())
            if m.get("id") == self.i:
                if "error" in m:
                    raise RuntimeError(m["error"])
                return m["result"]

    def eval(self, expr):
        r = self.call("Runtime.evaluate", expression=expr, awaitPromise=True, returnByValue=True)
        if "exceptionDetails" in r:
            raise RuntimeError(r["exceptionDetails"])
        return r["result"].get("value")

    def type_into(self, selector_js, text):
        self.eval(f"(()=>{{const e={selector_js}; e.focus(); e.select && e.select(); return true}})()")
        self.call("Input.insertText", text=text)


def _wait(fn, timeout, what, interval=0.5, need_gui=True):
    end = time.time() + timeout
    while time.time() < end:
        if need_gui and not _cdp_up():
            raise CheckFailed("the XEQMLabs-GUI was closed")
        try:
            v = fn()
            if v:
                return v
        except (WrongPassword, CheckFailed):
            raise
        except Exception:
            pass
        time.sleep(interval)
    raise TimeoutError(what)


def _cdp_up():
    try:
        urllib.request.urlopen(f"http://127.0.0.1:{config.CDP_PORT}/json/version", timeout=2)
        return True
    except Exception:
        return False


class WrongPassword(Exception):
    pass


def ensure_running():
    if _cdp_up():
        step("dom-wallet is already running with its debugging port; attaching")
    else:
        if not config.DOM_APPIMAGE.exists():
            raise SystemExit(f"setup: dom-wallet AppImage not found at {config.DOM_APPIMAGE}")
        step("Launching dom-wallet with its debugging port")
        subprocess.Popen([str(config.DOM_APPIMAGE), "--no-sandbox",
                          f"--remote-debugging-port={config.CDP_PORT}", "--remote-debugging-address=127.0.0.1"],
                         cwd=config.DOM_APPIMAGE.parent, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         stdin=subprocess.DEVNULL, start_new_session=True)
        _wait(_cdp_up, 60, "dom-wallet debugging port", need_gui=False)
    return CDP()


def login(c: CDP, password: str):
    close_dialogs(c)
    if c.eval("location.hash").startswith("#/wallet") and not c.eval("location.hash").startswith("#/wallet-select"):
        step("dom-wallet: already logged in")
        return
    w = json.dumps(config.DOM_WALLET)
    _wait(lambda: c.eval(f'[...document.querySelectorAll(".q-item")].some(e=>e.innerText.includes({w}))'), 60, "dom-wallet wallet list")
    step(f"dom-wallet: opening {config.DOM_WALLET}")
    c.eval(f'[...document.querySelectorAll(".q-item")].find(e=>e.innerText.includes({w})).click()')
    _wait(lambda: c.eval('!!document.querySelector("input[type=password]")'), 20, "dom-wallet password dialog")
    c.type_into('document.querySelector("input[type=password]")', password)
    c.eval('[...document.querySelectorAll("button")].find(b=>b.innerText.trim()==="OPEN").click()')

    def opened():
        note = c.eval('[...document.querySelectorAll(".q-notification")].map(n=>n.innerText).join(" ")') or ""
        if "Invalid password" in note:
            raise WrongPassword()
        return c.eval("location.hash") == "#/wallet"
    try:
        _wait(opened, 60, "dom-wallet dashboard")
    except WrongPassword:
        raise CheckFailed(f"the XEQMLabs-GUI refused the password for {config.DOM_WALLET} (Invalid password)")
    step("dom-wallet: dashboard is displayed")


def address(c: CDP) -> str:
    t = c.eval("document.body.innerText")
    m = re.search(r"\b(XEQ[1-9A-HJ-NP-Za-km-z]{95})\b", t)
    return m.group(1) if m else ""


def unlocked_balance(c: CDP):
    m = re.search(r"Unlocked:\s*([\d.,]+) XEQM", c.eval("document.body.innerText"))
    return float(m.group(1).replace(",", "")) if m else None


def open_tab(c: CDP, label: str):
    c.eval(f'[...document.querySelectorAll("button")].find(b=>b.innerText.trim().startsWith({json.dumps(label)})).click()')
    time.sleep(1.2)


def send(c: CDP, to_address: str, amount: str, password: str) -> dict:
    """Sends from dom-wallet; returns {'confirm': text of the confirm dialog, 'txid': ...}."""
    config.check_send_limit(amount, "a dom-wallet send")
    open_tab(c, "SEND")
    c.eval('[...document.querySelectorAll("button")].find(b=>b.innerText.trim()==="Standard").click()')
    c.type_into('document.querySelector("input[type=number]")', amount)
    c.type_into('[...document.querySelectorAll("input[type=text]")].find(e=>e.placeholder&&e.placeholder.startsWith("X"))', to_address)
    # A click right after the form is filled can be ignored by the GUI; press SEND again if the
    # password prompt has not appeared and no dialog is open. Safe: nothing is sent before the
    # password and the confirm dialog, and SEND is never pressed again once a dialog is up.
    has_prompt = lambda: c.eval('!!document.querySelector(".q-dialog input[type=password]")')
    for attempt in range(3):
        c.eval('(()=>{const b=[...document.querySelectorAll("button")].filter(b=>b.innerText.trim()==="SEND"); b[b.length-1].click()})()')
        try:
            _wait(has_prompt, 5, "dom-wallet transfer password dialog")
            break
        except TimeoutError:
            if attempt == 2 or c.eval('document.querySelectorAll(".q-dialog").length') > 0:
                # out of attempts, or some dialog did open: never press SEND under a dialog
                _wait(has_prompt, 25, "dom-wallet transfer password dialog")
                break
            step("dom-wallet: SEND did not open the password prompt; pressing it again")
    c.type_into('document.querySelector(".q-dialog input[type=password]")', password)
    c.eval('[...document.querySelectorAll(".q-dialog button")].find(b=>b.innerText.trim()==="SEND").click()')
    confirm = _wait(lambda: (lambda t: t if "Confirm transaction" in t else "")(
        c.eval('[...document.querySelectorAll(".q-dialog")].map(x=>x.innerText).join(" || ")')), 60, "dom-wallet confirm dialog")
    result = {"confirm": " ".join(confirm.split())}
    c.eval('[...document.querySelectorAll(".q-dialog button")].find(b=>b.innerText.trim()==="SEND").click()')
    sent = _wait(lambda: (lambda t: t if ("Transaction Sent" in t or "rror" in t) else "")(
        c.eval('[...document.querySelectorAll(".q-notification, .q-dialog")].map(x=>x.innerText).join(" || ")')), 60, "dom-wallet send result")
    m = re.search(r"\b([0-9a-f]{64})\b", sent)
    result["txid"] = m.group(1) if m else ""
    result["ok"] = "Transaction Sent" in sent
    close_dialogs(c)
    return result


def close_dialogs(c: CDP):
    """Close the GUI's result dialogs ("Transaction Sent" has COPY TXID & CLOSE; Escape doesn't work)."""
    for _ in range(3):
        if not c.eval('!!document.querySelector(".q-dialog")'):
            return
        if not (_click_text(c, ".q-dialog button", "COPY TXID & CLOSE") or _click_text(c, ".q-dialog button", "CLOSE")
                or _click_text(c, ".q-dialog button", "OK")):
            c.call("Input.dispatchKeyEvent", type="keyDown", key="Escape")
        time.sleep(0.8)


def transactions(c: CDP):
    """[(direction, amount, txid, status)] from the Transactions tab, newest first."""
    open_tab(c, "TRANSACTIONS")
    t = c.eval("document.body.innerText")
    rows = []
    for m in re.finditer(r"(Received|Sent)\n([\d.,]+) XEQM\n([0-9a-f]{64})\n.*?\n(.*?)\n(Height: .*|Pending.*)", t):
        rows.append((m.group(1), m.group(2), m.group(3), m.group(5)))
    return rows


# ---- menus, seed, restore, switching (labels from XEQMLabs-GUI/src: menus/*.vue, i18n/en-us.js) ----
def _click_text(c: CDP, selector: str, text: str, exact=True):
    t = json.dumps(text)
    cond = f'e.innerText.trim()==={t}' if exact else f'e.innerText.includes({t})'
    return c.eval(f'(()=>{{const e=[...document.querySelectorAll({json.dumps(selector)})].reverse().find(e=>{cond}); '
                  f'if(!e) return false; e.click(); return true}})()')


def _dialog_password(c: CDP, password: str, ok_labels=("OK", "SHOW", "OPEN")):
    if _wait(lambda: c.eval('!!document.querySelector(".q-dialog input[type=password]")'), 10,
             "a password dialog", need_gui=True):
        c.type_into('document.querySelector(".q-dialog input[type=password]")', password)
        for lbl in ok_labels:
            if _click_text(c, ".q-dialog button", lbl):
                return True
    return False


def show_seed(c: CDP, password: str):
    """Settings -> Show Private Keys -> the 25-word mnemonic (in memory only)."""
    _click_text(c, "button", "SETTINGS", exact=False) or _click_text(c, "button", "Settings", exact=False)
    time.sleep(0.8)
    if not _click_text(c, ".q-item", "Show Private Keys"):
        raise CheckFailed("XEQMLabs-GUI: no 'Show Private Keys' menu item")
    time.sleep(0.8)
    # v2.3.6 asks for the password straight away; older builds first asked "Do you want to view
    # your private keys?". Press SHOW only for that question: pressed on the password prompt, it
    # submits an empty password and closes the dialog.
    time.sleep(0.5)
    if not c.eval('!!document.querySelector(".q-dialog input[type=password]")'):
        _click_text(c, ".q-dialog button", "SHOW")
    try:
        _dialog_password(c, password)
    except TimeoutError:
        pass                                          # wallet without a password prompt here

    def seed():
        t = c.eval('[...document.querySelectorAll(".q-dialog")].map(d=>d.innerText).join(" ")') or ""
        for m in re.finditer(r"((?:[a-z]{3,12}\s+){24}[a-z]{3,12})", t):
            return m.group(1).split()
        return None
    words = _wait(seed, 30, "the mnemonic in the private keys dialog")
    _click_text(c, ".q-dialog button", "CLOSE") or c.call("Input.dispatchKeyEvent", type="keyDown", key="Escape")
    return words


def switch_wallet(c: CDP) -> CDP:
    """Main menu -> Switch Wallet -> RESTART (OK on older GUIs): back to the wallet list.
    The GUI v2.3.6 quits on RESTART when run from the AppImage, so it is relaunched with the
    debugging port. Returns the connection to use from now on."""
    c.eval('document.querySelector("button.menu").click()')
    time.sleep(0.8)
    if not _click_text(c, ".q-item", "Switch Wallet"):
        raise CheckFailed("XEQMLabs-GUI: no 'Switch Wallet' menu item")
    time.sleep(0.8)
    if not (_click_text(c, ".q-dialog button", "RESTART") or _click_text(c, ".q-dialog button", "OK")):
        raise CheckFailed("XEQMLabs-GUI: no RESTART / OK button in the switch-wallet dialog")
    end = time.time() + 30
    while time.time() < end:                 # either the list appears or the GUI quits
        if not _cdp_up():
            break
        try:
            if c.eval("location.hash").startswith("#/wallet-select"):
                return c
        except Exception:
            pass
        time.sleep(1)
    _wait(lambda: not _cdp_up(), 30, "the XEQMLabs-GUI to close for the restart", need_gui=False)
    time.sleep(2)
    c = ensure_running()
    _wait(lambda: c.eval("location.hash").startswith("#/wallet-select"), 90, "the wallet list")
    return c


def _back_to_list(c: CDP) -> CDP:
    """Wait until the GUI shows its wallet list (relaunching it if it quit). Returns the connection."""
    end = time.time() + 60
    while time.time() < end:
        if not _cdp_up():
            _wait(lambda: not _cdp_up(), 30, "the XEQMLabs-GUI to close", need_gui=False)
            time.sleep(2)
            c = ensure_running()
            break
        try:
            if c.eval("location.hash").startswith("#/wallet-select"):
                return c
        except Exception:
            pass
        time.sleep(1)
    _wait(lambda: c.eval("location.hash").startswith("#/wallet-select"), 90, "the wallet list")
    return c


def delete_open_wallet(c: CDP, address_prefix: str, password: str) -> CDP:
    """Settings -> Delete Wallet -> DELETE -> wallet password -> DELETE, for the wallet that is
    open now. Refuses unless the open wallet's address starts with [address_prefix], so a test
    can never delete the wrong wallet. Returns the connection (back on the wallet list)."""
    _wait(lambda: c.eval("location.hash") == "#/wallet", 30, "an open wallet")
    addr = address(c) or ""
    if not address_prefix or not addr.startswith(address_prefix):
        raise CheckFailed(f"refused to delete: the open GUI wallet ({addr[:12]}…) is not the test wallet")
    close_dialogs(c)
    _click_text(c, "button", "SETTINGS", exact=False)
    time.sleep(0.8)
    if not _click_text(c, ".q-item", "Delete Wallet"):
        raise CheckFailed("XEQMLabs-GUI: no 'Delete Wallet' menu item")
    _wait(lambda: _click_text(c, ".q-dialog button", "DELETE"), 10, "the DELETE confirmation")
    if not _dialog_password(c, password, ok_labels=("DELETE",)):
        raise CheckFailed("XEQMLabs-GUI: no password step when deleting the wallet")
    return _back_to_list(c)


def delete_wallet(c: CDP, name: str, address_prefix: str, password: str) -> CDP:
    """Delete the GUI wallet [name] if it exists (opening it first), then leave the GUI on the
    wallet list. Returns the connection to use from now on."""
    h = c.eval("location.hash") or ""
    if h == "#/wallet" and (address(c) or "").startswith(address_prefix):
        return delete_open_wallet(c, address_prefix, password)
    if not h.startswith("#/wallet-select"):
        c = switch_wallet(c) if h == "#/wallet" else c
        if not c.eval("location.hash").startswith("#/wallet-select"):
            c.eval("location.hash='#/wallet-select'")
        _wait(lambda: c.eval("location.hash").startswith("#/wallet-select"), 30, "the wallet list")
    n = json.dumps(name)
    time.sleep(1)
    if not c.eval(f'[...document.querySelectorAll(".q-item")].some(e=>e.innerText.includes({n}))'):
        step(f"dom-wallet: no '{name}' to delete")
        return c
    open_wallet(c, name, password)
    c = delete_open_wallet(c, address_prefix, password)
    step(f"dom-wallet: deleted '{name}'")
    return c


def open_wallet(c: CDP, name: str, password: str):
    """From the wallet list, open `name` (as login() does for the default wallet)."""
    old = config.DOM_WALLET
    try:
        config.DOM_WALLET = name
        login(c, password)
    finally:
        config.DOM_WALLET = old


def restore_from_seed(c: CDP, name: str, words, height: int, password: str):
    """Wallet list -> restore page: name, seed, block height, password twice -> RESTORE WALLET."""
    c.eval("location.hash='#/wallet-select/restore'")
    _wait(lambda: c.eval('!!document.querySelector("textarea")'), 30, "the restore page")
    c.type_into('document.querySelector("input[type=text]")', name)
    c.type_into('document.querySelector("textarea")', " ".join(words))
    # default is restore-from-date: switch to block height
    _click_text(c, "button", "SWITCH TO HEIGHT SELECT", exact=False) or \
        _click_text(c, "button", "height", exact=False)
    time.sleep(0.5)
    c.type_into('document.querySelector("input[type=number]")', str(height))
    c.type_into('document.querySelectorAll("input[type=password]")[0]', password)
    c.type_into('document.querySelectorAll("input[type=password]")[1]', password)
    if not _click_text(c, "button", "RESTORE WALLET"):
        raise CheckFailed("XEQMLabs-GUI: no RESTORE WALLET button")
    _wait(lambda: c.eval("location.hash") in ("#/wallet", "#/wallet-select/created"), 600, "the restored wallet")
    if c.eval("location.hash") == "#/wallet-select/created":
        pause_flag = config.LOG_DIR / "pause_at_gui_seed"
        if pause_flag.exists():
            # Manual inspection: hold on the GUI's seed page until the flag file is removed.
            step(f"PAUSED on the GUI's seed page; remove {pause_flag} to continue")
            _wait(lambda: not pause_flag.exists(), 3600, "the pause flag to be removed", interval=2)
            step("Resumed")
        # v2.3.6: tick "I have saved my seed words in a safe place" to enable OPEN WALLET
        c.eval('(()=>{const e=document.querySelector(".q-checkbox"); '
               'if(e && e.getAttribute("aria-checked")!=="true") e.click()})()')
        _wait(lambda: _click_text(c, "button", "OPEN WALLET", exact=False), 10, "the OPEN WALLET button")
        _wait(lambda: c.eval("location.hash") == "#/wallet", 60, "the restored wallet's dashboard")
