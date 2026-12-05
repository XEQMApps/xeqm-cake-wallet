#!/usr/bin/env python3
"""Generates test/test_suite.html from the integration test sources.

Reads every suite under integration_test/suites/{tier0,tier1} and integration_test/funds_suites,
and lists, per suite: its test titles, the screens it drives (robots), and the steps in order
(flow calls are expanded one level). Descriptions come from docs/INTEGRATION_TESTS.md.

Re-run after changing tests:  python3 test/gen_test_suite_page.py
"""
import html
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
IT = ROOT / "integration_test"
OUT = ROOT / "test" / "test_suite.html"

GROUPS = [
    ("tier0", IT / "suites" / "tier0", "Offline: creates wallets, navigates screens, checks local state."),
    ("tier1", IT / "suites" / "tier1", "Needs live nodes or provider APIs."),
    ("funds", IT / "funds_suites", "Uses funded test wallets. The send and swap suites spend real coins."),
]
SPENDS = {"send_funds_test", "swap_funds_test"}


def words(name: str) -> str:
    """camelCase -> 'Camel case'."""
    s = re.sub(r"(?<!^)(?=[A-Z])", " ", name).lower().strip()
    return s[:1].upper() + s[1:]


def screen_of(cls: str) -> str:
    """NewSendPageRobot -> 'Send page'."""
    base = re.sub(r"Robot$", "", cls)
    base = re.sub(r"^New(?=[A-Z])", "", base)
    return words(base)


def clean_args(args: str) -> str:
    args = " ".join(args.split())
    if len(args) > 70:
        args = args[:67] + "…"
    return args


def var_classes(src: str) -> dict:
    return {m.group(1): m.group(2) for m in re.finditer(r"final\s+(\w+)\s*=\s*(\w+(?:Robot|Flows|Launcher))\(", src)}


def body_of(src: str, start: int, skip_params: bool = True) -> str:
    """Balanced-brace body of the function whose parameter list opens just before start.
    Skips the parameter list first, so named parameters ({...}) aren't mistaken for the body."""
    depth, i = (1 if skip_params else 0), start
    while i < len(src) and depth:
        depth += {"(": 1, ")": -1}.get(src[i], 0)
        i += 1
    i = src.index("{", i)
    depth = 0
    for j in range(i, len(src)):
        if src[j] == "{":
            depth += 1
        elif src[j] == "}":
            depth -= 1
            if depth == 0:
                return src[i + 1:j]
    return src[i + 1:]


def calls(body: str, classes: dict):
    """Ordered list of (kind, target class, method, args) / ('check', reason)."""
    out = []
    pat = re.compile(r"await\s+(\w+)\.(\w+)\(([^;]*?)\)\s*[,;)]|expect\((.*?)\);", re.S)
    for m in pat.finditer(body):
        if m.group(4) is not None:
            reason = re.search(r'reason:\s*"([^"]+)"', m.group(4))
            out.append(("check", reason.group(1) if reason else None))
            continue
        var, meth, args = m.group(1), m.group(2), m.group(3)
        cls = classes.get(var)
        if cls:
            out.append(("call", cls, meth, clean_args(args)))
    return out


# --- flows: method name -> robot calls, following the flow's own helper methods ---
flow_raw = {}   # (flow class, method) -> [("robot", cls, meth, args) | ("self", meth)]
for f in (IT / "flows").glob("*.dart"):
    src = f.read_text()
    cls_m = re.search(r"class\s+(\w+Flows)", src)
    if not cls_m:
        continue
    fcls = cls_m.group(1)
    fields = {m.group(1): m.group(2) for m in re.finditer(r"(\w+)\s*=\s*(\w+Robot)\(", src)}
    fields.update({m.group(2): m.group(1) for m in re.finditer(r"(\w+Robot)\s+(\w+)\s*;", src)})
    fields.update(var_classes(src))
    for m in re.finditer(r"Future<[^>]*>\s+(\w+)\s*\(", src):
        body = body_of(src, m.end())
        seq = []
        for c in re.finditer(r"await\s+(?:(\w+)\.)?(\w+)\(([^;]*?)\)\s*[,;)]", body, re.S):
            recv, meth, args = c.group(1), c.group(2), clean_args(c.group(3))
            if recv and fields.get(recv, "").endswith("Robot"):
                seq.append(("robot", fields[recv], meth, args))
            elif recv is None:
                seq.append(("self", meth))
        flow_raw[(fcls, m.group(1))] = seq


def expand_flow(fcls, meth, depth=0):
    out = []
    for item in flow_raw.get((fcls, meth), []):
        if item[0] == "robot":
            out.append(("call", item[1], item[2], item[3]))
        elif depth < 3 and (fcls, item[1]) in flow_raw:
            out.extend(expand_flow(fcls, item[1], depth + 1))
    return out


flow_steps = {k: expand_flow(*k) for k in flow_raw}

# --- descriptions from the docs table ---
desc = {}
doc = (ROOT / "docs" / "INTEGRATION_TESTS.md").read_text()
for m in re.finditer(r"^\|\s*`(\w+)`\s*\|\s*(.+?)\s*\|\s*$", doc, re.M):
    desc[m.group(1)] = m.group(2)

suites = []
for group, d, _ in GROUPS:
    for f in sorted(d.glob("*_test.dart")):
        src = f.read_text()
        classes = var_classes(src)
        tests = []
        for m in re.finditer(r'(?:integrationTest|testWidgets)\(\s*"([^"]+)"', src):
            steps = []
            for c in calls(body_of(src, m.end(), skip_params=False), classes):
                if c[0] == "check":
                    steps.append({"kind": "check", "text": c[1] or "Check the result"})
                    continue
                _, cls, meth, args = c
                if cls.endswith("Robot"):
                    steps.append({"kind": "robot", "screen": screen_of(cls), "text": words(meth), "args": args})
                elif cls.endswith("Flows"):
                    sub = [{"screen": screen_of(s[1]), "text": words(s[2]), "args": s[3]}
                           for s in flow_steps.get((cls, meth), []) if s[1].endswith("Robot")]
                    steps.append({"kind": "flow", "flow": words(re.sub("Flows$", "", cls)), "text": words(meth),
                                  "args": args, "sub": sub})
                else:
                    steps.append({"kind": "launch", "text": words(meth)})
            tests.append({"title": m.group(1), "steps": steps})
        screens = []
        for t in tests:
            for s in t["steps"]:
                for name in ([s["screen"]] if s["kind"] == "robot" else [x["screen"] for x in s.get("sub", [])]):
                    if name not in screens:
                        screens.append(name)
        wtypes = sorted(set(re.findall(r"WalletType\.(\w+)", src)) - {"values", "none"})
        suites.append({
            "name": f.stem, "group": group, "path": str(f.relative_to(ROOT)),
            "desc": desc.get(f.stem, ""), "tests": tests, "screens": screens, "wallets": wtypes,
            "spends": f.stem in SPENDS,
            # Restores from TestWallets seeds or opens funded wallets: empty in .secrets.g.dart by default.
            "needs_seed": bool(re.search(r"restore\w*FromSeed|openFundedWallet|TestWallets\.|fundedWallet", src)),
        })

suites.sort(key=lambda s: s["name"])
e = html.escape


def render_steps(steps):
    out = []
    for s in steps:
        if s["kind"] == "launch":
            out.append(f'<li class="st launch"><span class="tag">App</span>{e(s["text"])}</li>')
        elif s["kind"] == "check":
            out.append(f'<li class="st check"><span class="tag">Check</span>{e(s["text"])}</li>')
        elif s["kind"] == "robot":
            a = f' <code>{e(s["args"])}</code>' if s["args"] else ""
            out.append(f'<li class="st"><span class="tag">{e(s["screen"])}</span>{e(s["text"])}{a}</li>')
        else:
            a = f' <code>{e(s["args"])}</code>' if s["args"] else ""
            sub = "".join(
                f'<li class="st"><span class="tag">{e(x["screen"])}</span>{e(x["text"])}'
                + (f' <code>{e(x["args"])}</code>' if x["args"] else "") + "</li>" for x in s["sub"])
            sub_html = f'<ol class="sub">{sub}</ol>' if sub else ""
            out.append(f'<li class="st flow"><span class="tag">{e(s["flow"])} flow</span>{e(s["text"])}{a}{sub_html}</li>')
    return "\n".join(out)


# Test numbers by section, in page order: A Cake suites (tier0, tier1, funds), B XEQM tests,
# C planned XEQM tests.
_n = 0
for _g, _, _ in GROUPS:
    for _s in (x for x in suites if x["group"] == _g):
        _n += 1
        _s["num"] = f"A{_n}"

suites.sort(key=lambda x: (x["num"][0], int(x["num"][1:])))
# What a suite's test wallet must already have; shown under "Wallet types".
PREREQUISITES = {
    "transaction_details_test": "The wallet needs a transaction history to run (at least one past XEQM transaction)",
    "transaction_history_test": "The wallet needs a transaction history to run (at least one past XEQM transaction)",
}
# Suites kept in the list but not run here: no Run button, left out of Run all, shown as "Omitted"
# (neither a pass nor a fail). The value is the reason shown on the row.
OMITTED = {
    "send_dry_run_test": "Covered by Cake's own funded tests, run manually before their releases. Not run here. "
                         "For XEQM, B5 xeqm_send_to_gui builds and sends a real transaction.",
    "send_funds_test": "Covered by Cake's own funded tests, run manually before their releases. Not run here. "
                       "For XEQM, B5 xeqm_send_to_gui sends a real transaction and checks that it arrives.",
    "swap_dry_run_test": "Not verified in our build. Needs a funded wallet. Cake runs its own funded swap tests on Cake's "
                         "build. A21 swap_quote_test covers getting a quote (Solana). XEQM swaps aren't available yet, "
                         "and no B test covers swaps. Users need to confirm swaps on other coins.",
    "swap_funds_test": "Not verified in our build. Spends real coins. Cake runs its own funded swap tests on Cake's build. "
                       "XEQM swaps aren't available yet, and no B test covers swaps. Users need to confirm swaps on other coins.",
}
NOT_VERIFIED = {"swap_dry_run_test", "swap_funds_test"}   # omitted, but nothing here shows they work
cards = []
for s in suites:
    group_label = {"tier0": "tier0 · offline", "tier1": "tier1 · network", "funds": "funds"}[s["group"]]
    spend = '<span class="badge spend">spends real coins</span>' if s["spends"] else ""
    if s["needs_seed"]:
        spend += '<span class="badge seed" title="Uses test seeds from lib/.secrets.g.dart (empty by default)">needs test seed</span>'
    wallets = ", ".join(s["wallets"]) if s["wallets"] else "configured types"
    prereq = (f'\n      <div><dt>Prerequisite</dt><dd>{e(PREREQUISITES[s["name"]])}</dd></div>'
              if s["name"] in PREREQUISITES else "")
    tests_html = "".join(
        f'<div class="test"><h4>{e(t["title"])}</h4><ol class="steps">{render_steps(t["steps"])}</ol></div>'
        for t in s["tests"])
    screens = "".join(f"<li>{e(x)}</li>" for x in s["screens"]) or "<li>(set up through flows only)</li>"
    omit = OMITTED.get(s["name"])
    if omit:
        spend += (f'<span class="badge omit">omitted · '
                  f'{"not verified" if s["name"] in NOT_VERIFIED else "tested by Cake"}</span>')
    omit_row = f'\n      <div><dt>Omitted</dt><dd>{e(omit)}</dd></div>' if omit else ""
    run_btn = "" if omit else (f'<button class="run" type="button" data-suite="{e(s["path"])}" '
                               f'data-spends="{str(s["spends"]).lower()}">Run</button>')
    omit_attr = ' data-omitted="yes"' if omit else ""
    cards.append(f"""
<details class="suite" id="{e(s['name'])}" data-group="{s['group']}">
  <summary>
    <span class="chev" aria-hidden="true"></span>
    <span class="shead"><span class="snum">{s['num']}</span><span class="sname">{e(s['name'])}</span>
    <span class="badge g-{s['group']}">{group_label}</span>{spend}</span>
    <span class="sdesc">{e(s['desc'])}</span>
    {run_btn}
    <span class="result" data-id="{e(s['name'])}"{omit_attr}></span>
  </summary>
  <div class="body">
    <dl class="facts">
      <div><dt>File</dt><dd><code>{e(s['path'])}</code></dd></div>
      <div><dt>Wallet types</dt><dd>{e(wallets)}</dd></div>{prereq}{omit_row}
    </dl>
    <h3>Screens it opens</h3>
    <ul class="screens">{screens}</ul>
    <h3>Steps</h3>
    {tests_html}
    <h3>Run history</h3>
    <ul class="results" data-hist="{e(s['name'])}"></ul>
  </div>
</details>""")


# ---------------- XEQM integration tests (run by hand / partly scripted, 2026-11-28/29) ----------------
# Steps are what was actually done in those sessions: Cake driven through AT-SPI (accessibility),
# dom-wallet (XEQMLabs GUI) through its Chrome DevTools port. Not yet scripts in this repo.
XEQM_TESTS = [
    {
        "name": "xeqm_create_wallet",
        "path": "test/integration/xeqm_create_wallet.py",
        "spends": False,
        "desc": "From a clean Cake (one Monero wallet only), create My XEQM Test Wallet and check it is really there",
        "how": "test/integration/xeqm_create_wallet.py: Cake through AT-SPI",
        "wallets": "Needs exactly one wallet in Cake, a Monero wallet, and no XEQM wallet; creates My XEQM Test Wallet (seed backed up to /home/clinebox/System/tests)",
        "screens": ["Login page", "Wallets tab", "Create New Wallet", "Wallet type", "New wallet page",
                    "Pre-seed page", "Seed page", "Verify seed", "Home page"],
        "steps": [
            ("check", "Cake holds exactly one wallet, a Monero wallet; otherwise FAIL: delete all wallets and leave one Monero wallet"),
            ("App", "Launch with make cake-wallet"),
            ("Login page", "Enter the wallet password; tap Unlock"),
            ("Wallets tab", "Tap Create New Wallet; choose XEQM; Create New Seed"),
            ("New wallet page", "Name My XEQM Test Wallet; password twice; tap Next"),
            ("Pre-seed page", "Tick the warnings; tap Show me my Recovery Phrase"),
            ("Seed page", "Read the 25 seed words (backed up to a file, never logged); tap Verify"),
            ("Verify seed", "Pick the requested words; tap Open wallet"),
            ("check", "Address file holds a 98-character XEQ… address"),
            ("check", "The .keys and wallet files exist on disk; UI never froze"),
            ("check", "My XEQM Test Wallet is listed as the current wallet"),
        ],
        "results": [],
    },
    {
        "name": "xeqm_delete_wallet",
        "path": "test/integration/xeqm_delete_wallet.py",
        "spends": False,
        "desc": "A brand-new wallet starts near the chain tip (never above it), and deleting it removes it",
        "how": "test/integration/xeqm_delete_wallet.py: Cake through AT-SPI; only deletes names starting \"XEQM Test \"",
        "wallets": "xeqm (My XEQM Test Wallet); creates and deletes \"XEQM Test Throwaway …\"",
        "screens": ["Home page", "Wallets tab", "New wallet", "Wallet edit page", "Password prompt", "Delete wallet dialog"],
        "steps": [
            ("Wallets tab", "The open wallet (My XEQM Test Wallet) has no Edit button, so it can't be deleted"),
            ("New wallet", "Create New Wallet → XEQM: \"XEQM Test Throwaway HHMMSS\""),
            ("check", "Its sync starts near the chain tip and never above it (was xeqm_new_wallet: the restore-height bug)"),
            ("Wallets tab", "Switch back to My XEQM Test Wallet, then tap Edit on the throwaway's row"),
            ("Wallet edit page", "Tap Delete"),
            ("Password prompt", "Enter the wallet password if asked"),
            ("Delete wallet dialog", "Tap Delete"),
            ("check", "The wallet is no longer in the wallet list"),
            ("check", "Its folder is removed from ~/.config/cake_wallet/wallets/xeqm/"),
            ("check", "My XEQM Test Wallet still opens"),
        ],
        "results": [],
    },
    {
        "name": "xeqm_login_sync",
        "path": "test/integration/xeqm_login_sync.py",
        "spends": False,
        "desc": "The XEQM wallet unlocks and syncs to the chain tip on the default node",
        "how": "test/integration/xeqm_login_sync.py: Cake through AT-SPI",
        "wallets": "xeqm (My XEQM Test Wallet)",
        "screens": ["Login page", "Home page", "XEQM sync status panel"],
        "steps": [
            ("App", "Launch with make cake-wallet"),
            ("Login page", "Wallet name shows: My XEQM Test Wallet"),
            ("Login page", "Enter the wallet password"),
            ("Login page", "Tap Unlock"),
            ("Home page", "Is displayed (Send / Receive / Swap / History buttons)"),
            ("check", "Sync panel reads READY with wallet block = chain block (100%)"),
            ("check", "Sync panel shows node pn-1.xeqmlabs.com:9232"),
            ("check", "UI thread never blocked on the wallet lock (freeze monitor)"),
        ],
        "results": [
            ("pass", "2026-11-28 23:14: READY, block 297501 / 297501"),
            ("pass", "2026-11-29 00:04: READY after the automatic restore-height repair"),
        ],
    },
    {
        "name": "xeqm_receive_from_gui",
        "path": "test/integration/xeqm_receive_from_gui.py",
        "spends": True,
        "desc": "XEQM sent from the XEQMLabs GUI (dom-wallet) arrives in Cake and confirms",
        "how": "test/integration/xeqm_receive_from_gui.py: dom-wallet over CDP sends, Cake checked through AT-SPI",
        "wallets": "xeqm; sender DOM-Dev-Wallet",
        "screens": ["dom-wallet: Send tab", "dom-wallet: Confirm dialog", "Cake: Home page", "Cake: History", "Cake: Confirming row", "Cake: Transaction details", "dom-wallet: Transactions"],
        "steps": [
            ("dom-wallet", "Launch with the debugging port; open DOM-Dev-Wallet with its password"),
            ("dom-wallet", "Open the SEND tab; choose priority Standard"),
            ("dom-wallet", "Enter the amount (e.g. 5) and Cake's address XEQML155deRb…ABWZqMyXLf"),
            ("dom-wallet", "Tap SEND, enter the wallet password"),
            ("check", "Confirm dialog shows the right address, amount and fee"),
            ("dom-wallet", "Tap SEND; note the transaction ID"),
            ("Home page", "Open Cake on the XEQM wallet"),
            ("check", "History shows Received with the amount and time"),
            ("check", "Confirming row counts 1/10 … 10/10, then disappears"),
            ("check", "Spendable balance is unchanged before 6/10 and includes the amount from 6/10 (XEQM unlocks at 6; was xeqm_unlock_at_6)"),
            ("check", "Balance increases by the amount"),
            ("Home page", "Open the Received row's details"),
            ("check", "Transaction ID, amount and block height match the GUI's; confirmations read n/10 (was xeqm_txid_matches)"),
        ],
        "results": [
            ("fail", "2026-11-28 23:22: 2 XEQM did not show. Bad restore height (1,407,492) skipped every block; fixed by the date-estimate fix and repair (rescan found it)"),
            ("pass", "2026-11-28 23:56: 5 XEQM received; confirming row counted 8/10, 9/10, then cleared"),
        ],
    },
    {
        "name": "xeqm_send_to_gui",
        "path": "test/integration/xeqm_send_to_gui.py",
        "spends": True,
        "desc": "Cake sends XEQM to the XEQMLabs GUI with the tip shown before confirming, and the tip reaches the XEQMApps tip wallet",
        "how": "test/integration/xeqm_send_to_gui.py: Cake through AT-SPI; you swipe to send when prompted (the swipe has no accessible action)",
        "wallets": "xeqm; receiver DOM-Dev-Wallet; tip wallet DOM-Fee-Wallet in the XEQMLabs GUI (DOM-Fee-Wallet password)",
        "screens": ["Home page", "Send page", "Wallet password", "Send review", "dom-wallet: Transactions", "Transaction details", "XEQMLabs GUI: tip wallet"],
        "steps": [
            ("Home page", "Tap Send"),
            ("Send page", "Enter dom-wallet's address XEQMa1woiP5g…rdNKmBFVn"),
            ("Send page", "Enter the amount (e.g. 3)"),
            ("Send page", "Tap Continue"),
            ("Wallet password", "Enter the password, tap Unlock"),
            ("check", "Review shows the amount, address, network fee and \"Tip to XEQMApps · 0.25%, min 0.015 XEQM\""),
            ("Send review", "Swipe to send (by hand)"),
            ("check", "Cake History shows Sent; balance drops by amount + fee + tip; change confirms n/10"),
            ("check", "dom-wallet Transactions shows Received with the block height"),
            ("Transaction details", "Open the Sent row; note the transaction ID"),
            ("XEQMLabs GUI", "Open the tip wallet DOM-Fee-Wallet with the DOM-Fee-Wallet password; check it holds the tip address"),
            ("check", "The tip (0.25%, min 0.015) arrives in the tip wallet in the same transaction (was xeqm_tip_arrives)"),
        ],
        "results": [
            ("pass", "2026-11-28 23:47: 1 XEQM received by dom-wallet at block 297,533"),
            ("pass", "2026-11-29 00:06: 3 XEQM sent; network fee 0.0306 XEQM"),
            ("pass", "2026-11-29: 0.5 XEQM with tip 0.01 (minimum at the time); tip output adds ~0.015 XEQM network fee"),
        ],
    },
]


# Planned XEQM tests: specified here, not yet scripts (Run shows "Not built yet").
# category: regression (bugs already found), tip, gui (XEQMLabs GUI compatibility), validation.
PLANNED = [
    {"name": "xeqm_rescan", "category": "regression", "spends": False,
     "desc": "Rescanning from a block height brings back the right balance, the app stays responsive during it, and the height survives a restart",
     "why": "The rescan height used to revert on reopen (it lives in the keys file, which store() didn't rewrite)",
     "wallets": "xeqm",
     "screens": ["Settings", "Connections", "Rescan", "Home page", "Receive", "Wallets"],
     "steps": [("Settings", "Open Connections → Rescan"),
               ("Rescan", "Enter a block height before the first transaction, tap Rescan"),
               ("check", "Sync panel leaves READY (SYNCING)"),
               ("Home page", "While it runs, open Settings, Home, Receive, Wallets and back, 3 rounds (was xeqm_responsive_during_rescan)"),
               ("check", "Each screen opens within 10 s; freeze monitor never sees the UI thread blocked for 6 s (audit X-M4)"),
               ("check", "Sync panel returns to READY"),
               ("check", "Balance and History are the same as before the rescan"),
               ("App", "Close Cake and open it again"),
               ("check", "No new rescan from block 0; balance still correct")]},
    {"name": "xeqm_wrong_password", "category": "regression", "spends": False,
     "desc": "A wrong password is refused; after the right one, balance, history and a transaction note survive the restart",
     "why": "Audit findings X-L3 (the open-wallet recovery may delete the wallet cache on any open error) and C-M4 (on Linux, encrypted local data such as notes may be lost on each restart)",
     "wallets": "xeqm",
     "screens": ["Home page", "Transaction details", "Login page"],
     "steps": [("Transaction details", "Add a note to the newest transaction, e.g. 'restart test <time>' (was xeqm_restart_keeps_data)"),
               ("App", "Note the balance, history and the size of the wallet cache file; close Cake"),
               ("Login page", "Enter a wrong password, tap Unlock"),
               ("check", "Cake shows 'Failed authentication' and stays on the login screen"),
               ("check", "The wallet cache file still exists and is unchanged"),
               ("Login page", "Enter the right password, tap Unlock"),
               ("check", "History and notes are the same as before; no rescan started"),
               ("check", "Balance unchanged; the transaction still shows the note; no 'Recovering corrupted box' in Cake's log")]},
    {"name": "xeqm_tip_amounts", "category": "tip", "spends": False,
     "desc": "The review screen shows the right tip: 0.015 at 1 and 6 XEQM, 0.02 at 8 XEQM",
     "why": "Checks the tip rule (0.25%, minimum 0.015) where it switches over",
     "wallets": "xeqm (needs at least 8.1 XEQM spendable to build the 8 XEQM review; nothing is sent)",
     "screens": ["Send page", "Send review"],
     "steps": [("Send page", "Enter dom-wallet's address and 1 XEQM, tap Continue"),
               ("check", "Tip row reads 0.015 XEQM"),
               ("Send review", "Close the review without swiping (nothing is sent)"),
               ("Send page", "Repeat with 6 XEQM"),
               ("check", "Tip row reads 0.015 XEQM"),
               ("Send page", "Repeat with 8 XEQM"),
               ("check", "Tip row reads 0.02 XEQM")]},
    {"name": "xeqm_tip_off", "category": "tip", "spends": True,
     "desc": "With Tip XEQMApps switched off, there is no tip row and only amount + fee leave the wallet",
     "why": "The opt-out must really remove the tip output",
     "wallets": "xeqm → DOM-Dev-Wallet",
     "screens": ["Settings", "Tip XEQMApps", "Send page", "Send review"],
     "steps": [("Settings", "XEQM Settings → Tip XEQMApps → switch off"),
               ("Send page", "Send 1 XEQM to dom-wallet, tap Continue"),
               ("check", "Review screen has no 'Tip to XEQMApps' row"),
               ("Send review", "Swipe to send"),
               ("check", "Balance drops by exactly amount + network fee"),
               ("Settings", "Switch the tip back on")]},
    {"name": "xeqm_send_all", "category": "tip", "spends": True,
     "desc": "Max sends everything minus fee and tip, leaving the wallet near 0 (refuses if the balance is over 20 XEQM)",
     "why": "Send-all takes the tip out of the amount, using a fee estimate",
     "wallets": "xeqm → DOM-Dev-Wallet (then sent back)",
     "screens": ["Send page", "Send review", "XEQMLabs GUI: Transactions"],
     "steps": [("Send page", "Enter dom-wallet's address, tap Max, Continue"),
               ("check", "Review shows the amount, the network fee and the tip, adding up to the balance"),
               ("Send review", "Swipe to send"),
               ("check", "Cake's spendable balance ends near 0"),
               ("check", "dom-wallet receives the amount shown on the review"),
               ("XEQMLabs GUI", "Send the funds back to Cake")]},
    {"name": "xeqm_seed_cross_restore", "category": "gui", "spends": False,
     "desc": "A Cake wallet restores in the official XEQMLabs GUI wallet with the same public keys, address and balance",
     "why": "Cake's seeds must be standard XEQM seeds, usable in the official wallet",
     "wallets": "xeqm in Cake; a restored copy in the XEQMLabs GUI (deleted at the end)",
     "screens": ["Cake: Wallet seed", "XEQMLabs GUI: Restore", "XEQMLabs GUI: Dashboard"],
     "steps": [("Cake", "Show the seed of the test wallet (needs the password)"),
               ("XEQMLabs GUI", "Restore a wallet from that seed"),
               ("check", "Same public spend key, public view key and primary address"),
               ("check", "Same balance"),
               ("XEQMLabs GUI", "Delete the restored copy (pass or fail)")]},
    {"name": "xeqm_receive_subaddress", "category": "gui", "spends": True,
     "desc": "A payment to a Cake subaddress arrives and is shown under that subaddress",
     "why": "Subaddresses are the default receive addresses in Monero-family wallets",
     "wallets": "xeqm; sender DOM-Dev-Wallet",
     "screens": ["Receive", "Home page", "Transaction details"],
     "steps": [("Receive", "Create a new subaddress and copy it"),
               ("XEQMLabs GUI", "Send 1 XEQM to the subaddress"),
               ("check", "Cake History shows the receive"),
               ("check", "Transaction details show the subaddress it went to")]},
    {"name": "xeqm_send_validation", "category": "validation", "spends": False,
     "desc": "The send screen refuses a typo'd address, a Monero address, too large an amount and an empty amount",
     "why": "Cake's validator checks XEQM addresses by pattern only (audit X-I1)",
     "wallets": "xeqm",
     "screens": ["Send page"],
     "steps": [("Send page", "Enter an XEQM address with one character changed"),
               ("check", "Refused (here or when building the transaction), nothing sent"),
               ("Send page", "Enter a Monero address"),
               ("check", "Refused"),
               ("Send page", "Enter more than the spendable balance"),
               ("check", "Refused with a not-enough-balance message"),
               ("Send page", "Leave the amount empty"),
               ("check", "Continue is not possible")]},
    {"name": "xeqm_node_switch", "category": "validation", "spends": False,
     "desc": "Switching to another public node reaches READY; an unreachable node shows OFFLINE, not a hang",
     "why": "Node failover is off by default (audit X-I3), so manual switching must work",
     "wallets": "xeqm",
     "screens": ["Settings", "Nodes", "Home page"],
     "steps": [("Nodes", "Select pn-3.xeqmlabs.com:9232"),
               ("check", "Sync panel shows pn-3 and READY"),
               ("Nodes", "Add and select an unreachable node, e.g. 127.0.0.1:1"),
               ("check", "Sync panel shows OFFLINE within a minute; the app stays responsive"),
               ("Nodes", "Switch back to pn-1")]},
]
CATEGORY_LABEL = {"regression": "regression", "tip": "tip", "gui": "GUI compatibility", "validation": "validation"}

for _t in XEQM_TESTS:
    _m = re.match(r"(\d{4}-\d{2}-\d{2}(?: \d{2}:\d{2})?)", _t["results"][-1][1]) if _t["results"] else None
    _t["last_time"] = _m.group(1) if _m else ""


def render_steps_simple(items):
    out = []
    for screen, text in items:
        if screen == "check":
            out.append(f'<li class="st check"><span class="tag">Check</span>{e(text)}</li>')
        elif screen == "App":
            out.append(f'<li class="st launch"><span class="tag">App</span>{e(text)}</li>')
        else:
            out.append(f'<li class="st"><span class="tag">{e(screen)}</span>{e(text)}</li>')
    return "".join(out)


def render_xeqm(t):
    default_hist = json.dumps([{"status": k, "note": r} for k, r in reversed(t["results"])])
    last = t["results"][-1][0] if t["results"] else ""
    screens = "".join(f"<li>{e(x)}</li>" for x in t["screens"])
    return f"""
<details class="suite" id="{e(t['name'])}" data-group="xeqm">
  <summary>
    <span class="chev" aria-hidden="true"></span>
    <span class="shead"><span class="snum">{t['num']}</span><span class="sname">{e(t['name'])}</span>
    <span class="badge g-xeqm">xeqm</span>{'<span class="badge spend">spends real XEQM</span>' if t['spends'] else ''}{'<span class="badge seed">manual swipe</span>' if t['name'] in MANUAL_SWIPE else ''}{f'<span class="badge cat">{e(t["kind"])}</span>' if t.get('kind') else ''}</span>
    <span class="sdesc">{e(t['desc'])}</span>
    <button class="run" type="button" data-suite="{e(t['path'])}" data-spends="{str(t['spends']).lower()}">Run</button>
    <span class="result" data-id="{e(t['name'])}" data-default="{last}" data-default-time="{e(t['last_time'])}"></span>
  </summary>
  <div class="body">
    <dl class="facts">
      <div><dt>How it runs</dt><dd>{e(t['how'])}</dd></div>
      <div><dt>Wallets</dt><dd>{e(t['wallets'])}</dd></div>{f"<div><dt>Why</dt><dd>{e(t['why'])}</dd></div>" if t.get('why') else ''}
    </dl>
    <h3>Screens it opens</h3>
    <ul class="screens">{screens}</ul>
    <h3>Steps</h3>
    <ol class="steps">{render_steps_simple(t['steps'])}</ol>
    <h3>Run history</h3>
    <ul class="results" data-hist="{e(t['name'])}" data-default-history="{e(default_hist)}"></ul>
  </div>
</details>"""


def render_planned(t):
    screens = "".join(f"<li>{e(x)}</li>" for x in t["screens"])
    spend = '<span class="badge spend">spends real XEQM</span>' if t["spends"] else ""
    return f"""
<details class="suite planned" id="{e(t['name'])}" data-group="xeqm">
  <summary>
    <span class="chev" aria-hidden="true"></span>
    <span class="shead"><span class="snum">{t['num']}</span><span class="sname">{e(t['name'])}</span>
    <span class="badge g-xeqm">xeqm</span><span class="badge planned-badge">planned</span><span class="badge cat">{e(CATEGORY_LABEL[t['category']])}</span>{spend}</span>
    <span class="sdesc">{e(t['desc'])}</span>
    <button class="run" type="button" disabled title="Planned: not a script yet">Not built yet</button>
    <span class="result" data-id="{e(t['name'])}"></span>
  </summary>
  <div class="body">
    <dl class="facts">
      <div><dt>Why</dt><dd>{e(t['why'])}</dd></div>
      <div><dt>Wallets</dt><dd>{e(t['wallets'])}</dd></div>
      <div><dt>Status</dt><dd>Planned. Specified here; not yet a script in <code>test/integration/</code>.</dd></div>
    </dl>
    <h3>Screens it opens</h3>
    <ul class="screens">{screens}</ul>
    <h3>Steps</h3>
    <ol class="steps">{render_steps_simple(t['steps'])}</ol>
  </div>
</details>"""


# The former planned tests are now scripts too: they join the B section after the first six
# (kept in their order, so B1-B6 keep their numbers), grouped by kind.
# B1-B6 in a fixed order (not alphabetical): create, then login/sync, then delete.
_FIRST_ORDER = ["xeqm_create_wallet", "xeqm_login_sync", "xeqm_delete_wallet",
                "xeqm_receive_from_gui", "xeqm_send_to_gui"]
XEQM_TESTS.sort(key=lambda t: (_FIRST_ORDER.index(t["name"]) if t["name"] in _FIRST_ORDER else 99, t["name"]))
for _t in (t for cat in CATEGORY_LABEL
           for t in sorted((x for x in PLANNED if x["category"] == cat), key=lambda x: x["name"])):
    XEQM_TESTS.append(dict(_t, path=f"test/integration/{_t['name']}.py",
                           how=f"test/integration/{_t['name']}.py: Cake through AT-SPI"
                               + ("; XEQMLabs GUI over CDP" if "GUI" in " ".join(s for s, _ in _t["steps"]) + _t["wallets"]
                                  or "dom-wallet" in _t["wallets"] else ""),
                           results=[], last_time="", kind=CATEGORY_LABEL[_t["category"]]))
PLANNED = []
# Added after the planned set: appended so earlier numbers never shift.
XEQM_TESTS.append({
    "name": "xeqm_accounts", "path": "test/integration/xeqm_accounts.py", "spends": True,
    "kind": "accounts",
    "desc": "A second account in the same XEQM wallet keeps its own address, history and funds, and both survive a restart",
    "why": "Cake shows XEQM history per account; nothing else checks that accounts stay apart",
    "how": "test/integration/xeqm_accounts.py: Cake through AT-SPI; XEQMLabs GUI over CDP",
    "wallets": "xeqm (My XEQM Test Wallet: primary + a new account); sender DOM-Dev-Wallet",
    "screens": ["Settings", "XEQM Settings", "Accounts", "Create Account", "Receive", "Home page", "Transaction details"],
    "steps": [
        ("Accounts", "Settings → XEQM Settings → Accounts; turn Multiple Accounts on if needed"),
        ("Create Account", "Add Account named 'Test account HHMMSS'; Continue"),
        ("check", "One more account is listed and Cake selects it"),
        ("Receive", "Read the new account's address"),
        ("check", "It differs from the primary address"),
        ("XEQMLabs GUI", "Send 1 XEQM to the new account; note the transaction ID"),
        ("check", "The new account's history has that transaction"),
        ("Home page", "Stay on the new account until 10/10 confirmations"),
        ("check", "The new account's spendable balance is 1 XEQM"),
        ("Accounts", "Select the primary account"),
        ("check", "The primary account's history does not have it; its balance is unchanged"),
        ("App", "Close Cake and open it again"),
        ("check", "Both accounts are listed; the new one still has the transaction"),
        ("Accounts", "Archive the test account: card → Menu → Archive Account → Continue"),
        ("check", "Primary account balance still unchanged"),
    ],
    "results": [], "last_time": "",
})
XEQM_TESTS.append({
    "name": "xeqm_alongside_solana", "path": "test/integration/xeqm_alongside_solana.py", "spends": False,
    "kind": "multi-coin",
    "desc": "A Solana wallet added next to XEQM works, each switch between them takes one unlock with no error, XEQM is left untouched, and both survive a restart",
    "why": "Users keep several coins in one Cake; adding one must not disturb the XEQM wallet. Also the regression test for the unlock-screen bug fixed in 8b06798 (was xeqm_switch_coin_and_back)",
    "how": "test/integration/xeqm_alongside_solana.py: Cake through AT-SPI",
    "wallets": "xeqm (My XEQM Test Wallet) + a new empty Solana wallet 'XEQM Test SOL HHMMSS' (deleted at the end)",
    "screens": ["Wallets tab", "Create New Wallet", "Wallet type", "Wallet group", "New wallet page",
                "Pre-seed page", "Seed page", "Verify seed", "Wallet unlock", "Home page", "Wallet edit page"],
    "steps": [
        ("Wallets tab", "Create New Wallet → Solana → Create New Seed"),
        ("New wallet page", "Name 'XEQM Test SOL HHMMSS'; password twice; Next"),
        ("Seed page", "Read the 12 words; verify; Open wallet"),
        ("check", "Solana dashboard: SOL shown, no XEQM sync panel; wallet folder exists"),
        ("check", "Wallet list shows both; Solana is current"),
        ("Wallets tab", "Switch back to My XEQM Test Wallet; unlock"),
        ("Wallets tab", "Switch to the Solana wallet, then back to XEQM; unlock each time"),
        ("check", "Each switch: one unlock, no second unlock screen, no \"Oops\" popup; log shows \"WalletUnlockPage.close: removing unlock route\""),
        ("check", "XEQM reaches READY; balance and history unchanged; no UI freeze"),
        ("App", "Close Cake and open it again"),
        ("check", "Both wallets listed; Cake reopens on XEQM"),
        ("Wallet edit page", "Delete the Solana test wallet (never the open one)"),
        ("check", "It is gone from the list and from disk"),
    ],
    "results": [], "last_time": "",
})
XEQM_TESTS.append({
    "name": "xeqm_switch_password_lockout", "path": "test/integration/xeqm_switch_password_lockout.py",
    "spends": False, "kind": "security",
    "desc": "Switching back to a wallet needs its real password, and three wrong tries lock the password screen for a minute",
    "why": "Regression test for the 2026-11-30 fixes: an already-opened wallet accepted any password on switch, and the desktop password screen had no brute-force limit",
    "how": "test/integration/xeqm_switch_password_lockout.py: Cake through AT-SPI",
    "wallets": "xeqm (My XEQM Test Wallet) and Monero Main",
    "screens": ["Wallets tab", "Wallet unlock", "Home page"],
    "steps": [
        ("Wallets tab", "Switch to Monero Main with its password"),
        ("Wallet unlock", "Switch back to My XEQM Test Wallet: no password → refused"),
        ("Wallet unlock", "Wrong password 1 → refused; wrong password 2 → refused (lockout starts)"),
        ("check", "Wrong password 3 → 'Too many wrong passwords'"),
        ("check", "The right password during the lockout is refused too"),
        ("Wallet unlock", "Wait for the lockout to end (about a minute); enter the right password"),
        ("check", "My XEQM Test Wallet is current again; balance, history and wallet cache unchanged"),
    ],
    "results": [], "last_time": "",
})
# Send all is the clean-out step: it empties Cake back to the test bed wallet, so it runs last.
# After the regular B tests, before send-all (B19): keeps B1-B17 numbered as before.
XEQM_TESTS.append({
    "name": "xeqm_node_outage", "category": "validation", "spends": False,
     "desc": "A silent or refusing XEQM node never freezes Cake: it stays responsive, shows OFFLINE, and recovers to READY by itself",
     "why": "2026-12-01: pn-1/pn-3 went silent and Cake froze after login (wallet lock held during node RPCs); one coin's outage must not lock users out",
     "wallets": "xeqm (node switched to the local mock node 127.0.0.1:19232, then back)",
     "screens": ["Home page", "Settings"],
     "steps": [("App", "Close Cake; start the mock node (lib/mock_node.py) passing traffic to pn-2; make it Cake's XEQM node; open the wallet"),
               ("check", "READY through the healthy mock"),
               ("Mock node", "Go silent: accept connections, never answer"),
               ("check", "For 75 s every accessibility read answers within 5 s; OFFLINE within 60 s; Settings opens and closes"),
               ("Mock node", "Refuse connections"),
               ("check", "Still OFFLINE, still responsive"),
               ("Mock node", "Healthy again"),
               ("check", "READY again within 3 minutes, no user action; the main thread was never blocked"),
               ("App", "Close Cake; switch its XEQM node back")],
    "path": "test/integration/xeqm_node_outage.py",
    "how": "test/integration/xeqm_node_outage.py: Cake through AT-SPI; lib/mock_node.py as the XEQM node",
    "kind": "validation",
    "results": [], "last_time": "",
})
XEQM_TESTS.sort(key=lambda t: t["name"] == "xeqm_send_all")
for _t in XEQM_TESTS:
    if _t["name"] == "xeqm_send_all":
        _t["desc"] = "Clean-out (last): Max sends everything back to the test bed wallet (DOM-Dev-Wallet), leaving Cake near 0; refuses if over 20 XEQM"
        _t["wallets"] = "xeqm → DOM-Dev-Wallet (nothing sent back)"
        _t["steps"] = [s_ for s_ in _t["steps"] if s_[0] != "XEQMLabs GUI"]
MANUAL_SWIPE = set()   # sends are confirmed with the swiper's tap action (no hand swipe)
for _i, _t in enumerate(XEQM_TESTS, 1):
    _t["num"] = f"B{_i}"

xeqm_html = "\n".join(render_xeqm(t) for t in XEQM_TESTS)

counts = {g: sum(1 for s in suites if s["group"] == g) for g, _, _ in GROUPS}
page = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Cake Wallet test suite</title>
<style>
  /* Layout: one centred column; each suite is a collapsible row with its Run button. */
  :root {
    --bg: #f7f8fa; --fg: #1b1f24; --muted: #5d6673; --line: #dfe3e8; --card: #ffffff; --code: #eef1f4;
    --accent: #0f7fa8; --ok: #1f7a3d; --ok-bg: #e5f4ea; --bad: #b3261e; --bad-bg: #fbe9e7;
    --t0: #2f5d8a; --t0-bg: #e6eef7; --t1: #7a4f00; --t1-bg: #fbefd9; --fd: #6a3fa0; --fd-bg: #efe8f8;
  }
  @media (prefers-color-scheme: dark) { :root:not([data-theme="light"]) {
    --bg: #14171b; --fg: #e6e9ed; --muted: #9aa4af; --line: #2a3038; --card: #1b1f25; --code: #252b33;
    --accent: #4cb8e0; --ok: #7fd49a; --ok-bg: #1c3226; --bad: #f2a49c; --bad-bg: #3a1f1d;
    --t0: #9fc3ea; --t0-bg: #1c2a3a; --t1: #f0c27a; --t1-bg: #362a14; --fd: #c9b2ee; --fd-bg: #2b2340; color-scheme: dark } }
  :root[data-theme="dark"] {
    --bg: #14171b; --fg: #e6e9ed; --muted: #9aa4af; --line: #2a3038; --card: #1b1f25; --code: #252b33;
    --accent: #4cb8e0; --ok: #7fd49a; --ok-bg: #1c3226; --bad: #f2a49c; --bad-bg: #3a1f1d;
    --t0: #9fc3ea; --t0-bg: #1c2a3a; --t1: #f0c27a; --t1-bg: #362a14; --fd: #c9b2ee; --fd-bg: #2b2340; color-scheme: dark }
  * { box-sizing: border-box; }
  body { margin: 0; background: var(--bg); color: var(--fg); font: 15px/1.55 system-ui, -apple-system, "Segoe UI", Roboto, sans-serif; }
  main { max-width: 980px; margin: 0 auto; padding-block: 36px 96px;
    padding-left: max(16px, env(safe-area-inset-left, 0px)); padding-right: max(16px, env(safe-area-inset-right, 0px)); }
  h1 { margin: 0 0 6px; font-size: 1.8rem; text-wrap: balance; }
  .lead { color: var(--muted); margin: 0 0 20px; max-width: 70ch; }
  code { font: 0.85em ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; background: var(--code); padding: 1px 5px; border-radius: 4px; word-break: break-word; }
  .panel { background: var(--card); border: 1px solid var(--line); border-radius: 10px; padding: 12px 16px; margin: 0 0 12px; display: flex; flex-wrap: wrap; gap: 8px 16px; align-items: center; }
  .panel-title { flex-basis: 100%; margin: 0; font-size: 0.78rem; text-transform: uppercase; letter-spacing: 0.06em; color: var(--muted); font-weight: 600; }
  .wallet-panel { margin-bottom: 18px; }
  .wallet-panel .note { flex-basis: 100%; margin: 0; }
  #wallet-text:empty { display: none; }
  #wallet-text { color: var(--fg); font-size: 0.88rem; }
  .runner .dot { width: 9px; height: 9px; border-radius: 50%; background: var(--muted); flex: none; }
  .runner.on .dot { background: var(--ok); }
  .runner p { margin: 0; flex: 1 1 320px; min-width: 0; }
  .runner .note, .wallet-panel .note { flex-basis: 100%; font-size: 0.8rem; color: var(--muted); }
  .wallets { flex-basis: 100%; display: grid; grid-template-columns: max-content minmax(0, 16rem) max-content max-content; gap: 8px 10px; align-items: center; }
  .openw.nologin { border-style: dashed; }
  .wallets label { font-size: 0.85rem; color: var(--muted); }
  .wallets input { width: 100%; padding: 6px 9px; border: 1px solid var(--line); border-radius: 8px; background: var(--bg); color: var(--fg); font: inherit; }
  @media (max-width: 640px) { .wallets { grid-template-columns: 1fr auto auto; } .wallets label { grid-column: 1 / 4; } }
  .runner .pw input { width: 12rem; max-width: 100%; padding: 6px 9px; border: 1px solid var(--line); border-radius: 8px; background: var(--bg); color: var(--fg); font: inherit; }
  .srv { font: inherit; font-size: 0.85rem; font-weight: 600; padding: 7px 14px; border-radius: 8px; border: 1px solid var(--ok); background: var(--ok-bg); color: var(--ok); cursor: pointer; }
  .runner.on .srv { border-color: var(--bad); background: var(--bad-bg); color: var(--bad); }
  .srv:disabled { opacity: 0.6; cursor: wait; }
  .cmd { display: flex; align-items: center; gap: 8px; margin: 6px 0; min-width: 0; }
  .cmd code { flex: 1 1 auto; min-width: 0; overflow-x: auto; white-space: nowrap; padding: 6px 9px; display: block; user-select: all; }
  .copy { flex: none; font: inherit; font-size: 0.8rem; font-weight: 600; padding: 5px 10px; border-radius: 6px; border: 1px solid var(--accent); background: transparent; color: var(--accent); cursor: pointer; }
  .runall { font: inherit; font-size: 0.85rem; font-weight: 600; padding: 7px 14px; border-radius: 8px; border: 1px solid var(--accent); background: var(--accent); color: #fff; cursor: pointer; }
  .openw { font: inherit; font-size: 0.85rem; font-weight: 600; padding: 7px 14px; border-radius: 8px; border: 1px solid var(--accent); background: transparent; color: var(--accent); cursor: pointer; }
  .openw:disabled { color: var(--muted); border-color: var(--line); cursor: not-allowed; }
  .runall:disabled { background: transparent; color: var(--muted); border-color: var(--line); cursor: not-allowed; }
  .skipped { margin: 0; padding: 8px 14px 0 32px; color: var(--muted); font-size: 0.85rem; }
  .toolbar { display: flex; flex-wrap: wrap; gap: 8px; margin: 0 0 14px; align-items: center; }
  .toolbar input { flex: 1 1 220px; min-width: 0; padding: 8px 10px; border: 1px solid var(--line); border-radius: 8px; background: var(--card); color: var(--fg); font: inherit; }
  .toolbar button, .chip { font: inherit; font-size: 0.85rem; padding: 6px 12px; border-radius: 999px; border: 1px solid var(--line); background: var(--card); color: var(--fg); cursor: pointer; }
  .chip[aria-pressed="true"] { border-color: var(--accent); color: var(--accent); font-weight: 600; }
  .suite { background: var(--card); border: 1px solid var(--line); border-radius: 10px; margin: 8px 0; }
  .suite[open] { border-color: var(--accent); }
  summary { list-style: none; cursor: pointer; display: grid; grid-template-columns: auto 1fr auto 7.5rem; gap: 4px 10px; align-items: center; padding: 12px 14px; }
  summary::-webkit-details-marker { display: none; }
  .chev { width: 8px; height: 8px; border-right: 2px solid var(--muted); border-bottom: 2px solid var(--muted); transform: rotate(-45deg); transition: transform 0.15s; }
  .suite[open] .chev { transform: rotate(45deg); }
  .shead { grid-column: 2; display: flex; flex-wrap: wrap; align-items: center; gap: 4px 10px; min-width: 0; justify-content: flex-start; text-align: left; }
  .snum { flex: 0 0 3.4em; box-sizing: border-box; font: 700 0.8rem ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; padding: 0.1em 0.35em; border-radius: 4px; text-align: left; background: var(--chip-bg, rgba(127,127,127,0.15)); }
  .sname { font: 600 0.95rem ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; }
  .sdesc { grid-column: 2; color: var(--muted); font-size: 0.9rem; min-width: 0; }
  .badge.omit { color: var(--muted); border: 1px solid var(--line); }
  .badge { font-size: 0.75rem; font-weight: 600; padding: 2px 8px; border-radius: 999px; white-space: nowrap; }
  .g-tier0 { color: var(--t0); background: var(--t0-bg); } .g-tier1 { color: var(--t1); background: var(--t1-bg); } .g-funds { color: var(--fd); background: var(--fd-bg); }
  .spend { color: var(--bad); background: var(--bad-bg); }
  .seed { color: var(--t1); background: var(--t1-bg); }
  .g-xeqm { color: var(--accent); background: var(--code); }
  .planned-badge { color: var(--muted); background: var(--code); border: 1px dashed var(--line); }
  .cat { color: var(--fd); background: var(--fd-bg); }
  .suite.planned { border-style: dashed; }
  h3.subsection { margin: 28px 0 4px; font-size: 1.1rem; }
  .res-pass { color: var(--ok); background: var(--ok-bg); } .res-fail { color: var(--bad); background: var(--bad-bg); }
  h2.section { margin: 40px 0 6px; font-size: 1.35rem; padding-top: 16px; border-top: 1px solid var(--line); }
  h2.section.first { margin-top: 8px; padding-top: 0; border-top: 0; }
  .results { margin: 0; padding-left: 18px; } .results li { margin: 4px 0; }
  .run { grid-column: 3; grid-row: 1 / 3; font: inherit; font-size: 0.85rem; font-weight: 600; padding: 7px 16px; border-radius: 8px; border: 1px solid var(--accent); background: var(--accent); color: #fff; cursor: pointer; }
  .run-msg { grid-column: 2 / 5; color: var(--bad); font-size: 0.85rem; font-weight: 600; }
  .result { grid-column: 4; grid-row: 1 / 3; font-size: 0.82rem; font-weight: 600; white-space: nowrap; display: inline-flex; align-items: center; gap: 5px; justify-content: flex-start; color: var(--muted); }
  .result.pass { color: var(--ok); } .result.fail { color: var(--bad); } .result.running { color: var(--accent); }
  .result .ic { display: inline-grid; place-items: center; width: 18px; height: 18px; border-radius: 50%; font-size: 0.75rem; border: 1px solid currentColor; }
  .result.pass .ic { background: var(--ok-bg); } .result.fail .ic { background: var(--bad-bg); }
  .toolbar .reset { color: var(--bad); border-color: var(--bad); }
  #reset-all { margin-left: auto; }
  .results .empty { color: var(--muted); list-style: none; margin-left: -18px; }
  .results a { color: var(--accent); }
  .run:disabled { background: transparent; color: var(--muted); border-color: var(--line); cursor: not-allowed; }
  .body { padding: 2px 18px 16px 36px; border-top: 1px solid var(--line); }
  .body h3 { font-size: 0.8rem; text-transform: uppercase; letter-spacing: 0.05em; color: var(--muted); margin: 16px 0 6px; }
  .facts { display: grid; gap: 4px; margin: 12px 0 0; } .facts div { display: flex; gap: 10px; flex-wrap: wrap; } .facts dt { color: var(--muted); min-width: 100px; } .facts dd { margin: 0; min-width: 0; }
  .screens { display: flex; flex-wrap: wrap; gap: 6px; padding: 0; margin: 0; list-style: none; }
  .screens li { font-size: 0.82rem; padding: 2px 9px; border: 1px solid var(--line); border-radius: 6px; }
  .test h4 { margin: 10px 0 4px; font-size: 0.95rem; }
  .steps, .sub { margin: 0; padding-left: 22px; } .st { margin: 3px 0; }
  .sub { margin-top: 4px; font-size: 0.9rem; color: var(--muted); }
  .tag { display: inline-block; font-size: 0.75rem; font-weight: 600; color: var(--accent); background: var(--code); padding: 0 7px; border-radius: 4px; margin-right: 8px; }
  .check .tag { color: var(--ok); background: var(--ok-bg); } .launch .tag { color: var(--muted); }
  .flow > .tag { color: var(--fd); background: var(--fd-bg); }
  #log { display: none; margin: 0 0 18px; background: var(--card); border: 1px solid var(--line); border-radius: 10px; }
  #log.show { display: block; } #log header { display: flex; gap: 10px; align-items: center; padding: 10px 14px; border-bottom: 1px solid var(--line); flex-wrap: wrap; }
  #log pre { margin: 0; padding: 12px 14px; max-height: 320px; overflow: auto; font: 0.8rem/1.45 ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; white-space: pre-wrap; word-break: break-word; }
  .state.ok { color: var(--ok); } .state.bad { color: var(--bad); }
  .cancel { margin-left: auto; font: inherit; font-size: 0.85rem; font-weight: 600; padding: 6px 12px; border-radius: 8px; border: 1px solid var(--bad); background: var(--bad-bg); color: var(--bad); cursor: pointer; }
  .openw.cancel-mode, .run.cancel-mode { background: var(--bad-bg); color: var(--bad); border-color: var(--bad); cursor: pointer; }
  .result.cancelled { color: var(--muted); }
  .result.needs-funds { color: var(--t1); } .result.needs-funds .ic { background: var(--t1-bg); }
  :focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
  @media (max-width: 640px) { summary { grid-template-columns: auto 1fr auto auto; } .sdesc { grid-column: 2 / 5; } .run { grid-column: 3; grid-row: 1; } .result { grid-column: 4; grid-row: 1; } .body { padding-left: 16px; } }
  @media (prefers-reduced-motion: reduce) { .chev { transition: none; } }
  .to-top {
    position: fixed; z-index: 20;
    left: calc(16px + env(safe-area-inset-left, 0px)); bottom: calc(16px + env(safe-area-inset-bottom, 0px));
    display: inline-flex; align-items: center; gap: 6px; padding: 9px 14px; border-radius: 999px;
    border: 1px solid var(--line); background: var(--card); color: var(--fg);
    font: inherit; font-size: 0.88rem; font-weight: 600; cursor: pointer; box-shadow: 0 2px 10px rgba(0, 0, 0, 0.12);
  }
  .to-top[hidden] { display: none; }
  .to-top:hover { color: var(--accent); }
  .to-top svg { width: 16px; height: 16px; }
</style>
</head>
<body>
<main>
<h1>Cake Wallet test suite</h1>

<section class="panel runner" id="runner" aria-labelledby="h-server">
  <h2 class="panel-title" id="h-server">Test server</h2>
  <span class="dot"></span><p id="runner-text">Checking for the local test runner…</p>
  <button type="button" id="server-toggle" class="srv">Start server</button>
</section>

<section class="panel wallet-panel" aria-labelledby="h-wallets">
  <h2 class="panel-title" id="h-wallets">Wallets</h2>
  <div class="wallets">
    <label for="xeqm-pw">Cake Wallet</label>
    <input id="xeqm-pw" type="password" autocomplete="off" placeholder="Password" aria-describedby="pw-note">
    <button type="button" class="openw" data-wallet="cake" data-login="yes" data-pw="xeqm-pw" data-label="Open Cake Wallet" disabled>Open Cake Wallet</button>
    <button type="button" class="openw nologin" data-wallet="cake" data-login="no" data-label="Open (no login)" title="Start Cake Wallet and stop at the login screen" disabled>Open (no login)</button>
    <label for="dom-pw">DOM-Dev-Wallet</label>
    <input id="dom-pw" type="password" autocomplete="off" placeholder="Password" aria-describedby="pw-note">
    <button type="button" class="openw" data-wallet="gui" data-login="yes" data-pw="dom-pw" data-label="Open DOM-Dev-Wallet" disabled>Open DOM-Dev-Wallet</button>
    <button type="button" class="openw nologin" data-wallet="gui" data-login="no" data-label="Open (no login)" title="Start the XEQMLabs-GUI and stop at its wallet list" disabled>Open (no login)</button>
    <label for="tip-pw">DOM-Fee-Wallet</label>
    <input id="tip-pw" type="password" autocomplete="off" placeholder="Password" aria-describedby="pw-note">
    <span></span><span></span>
  </div>
  <p class="note" id="wallet-text" role="status"></p>
  <p class="note" id="pw-note">Passwords stay in this page only and are sent with each XEQM run; they are never saved. The DOM-Dev-Wallet password is used by the send and receive tests; the DOM-Fee-Wallet password opens the XEQMApps tip wallet when B5 checks the tip arrived. An empty DOM-Dev-Wallet password uses the Cake Wallet one; an empty DOM-Fee-Wallet password uses the DOM-Dev-Wallet one.</p>
</section>

<section id="log" aria-live="polite">
  <header><strong id="log-title">Run</strong><span class="state" id="log-state"></span>
    <button type="button" class="cancel" id="log-cancel" hidden>Cancel test</button></header>
  <pre id="log-text"></pre>
</section>

<div class="toolbar">
  <input id="filter" type="search" placeholder="Filter by name, screen or step" aria-label="Filter tests">
  <button class="chip" type="button" data-g="all" aria-pressed="true">All (__ALL__)</button>
  <button class="chip" type="button" data-g="tier0" aria-pressed="false">tier0 (__T0__)</button>
  <button class="chip" type="button" data-g="tier1" aria-pressed="false">tier1 (__T1__)</button>
  <button class="chip" type="button" data-g="funds" aria-pressed="false">funds (__FD__)</button>
  <button class="chip" type="button" data-g="xeqm" aria-pressed="false">XEQM (__XQ__)</button>
  <button type="button" id="run-all" class="runall" disabled>Run all</button>
  <button type="button" id="expand">Expand all</button>
  <button type="button" class="reset" id="reset-all" title="Clear every pass/fail indicator">Reset all tests</button>
  <button type="button" class="reset reset-group" data-group="a" data-label="Reset A tests" title="Clear the pass/fail indicators of the A tests (core Cake Wallet) only">Reset A tests</button>
  <button type="button" class="reset reset-group" data-group="b" data-label="Reset B tests" title="Clear the pass/fail indicators of the B tests (XEQM) only">Reset B tests</button>
  <button type="button" class="reset" id="clear-history" title="Empty every test's run history (log files are kept)">Clear history</button>
</div>

<h2 class="section first" id="core-tests">Core Cake Wallet Tests</h2>
__CARDS__

<h2 class="section" id="xeqm-tests">XEQM integration tests</h2>
__XEQM__

</main>
<button class="to-top" id="to-top" type="button" hidden aria-label="Back to top"><svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M8 13V3M3.5 7.5 8 3l4.5 4.5"/></svg>Top</button>
<script>
(function () {
  var runnerOn = false, polling = null, lastRunning = null;
  var runner = document.getElementById('runner'), runnerText = document.getElementById('runner-text');
  var log = document.getElementById('log'), logText = document.getElementById('log-text');
  var logTitle = document.getElementById('log-title'), logState = document.getElementById('log-state');

  function visibleSuites() {
    return [].slice.call(document.querySelectorAll('.suite:not([hidden]) .run[data-suite]')).map(function (b) { return b.dataset.suite; });
  }
  function updateRunAll(busy) {
    var ra = document.getElementById('run-all'), n = visibleSuites().length;
    if (ra.dataset.armed !== 'yes') ra.textContent = 'Run all (' + n + ')';
    ra.disabled = !runnerOn || busy || n === 0;
  }
  function setButtons(busy) {
    document.querySelectorAll('.run').forEach(function (b) { b.disabled = !runnerOn || busy; });
    updateRunAll(busy);
    document.querySelectorAll('.openw').forEach(function (ow) { if (ow.dataset.busy !== 'yes') ow.disabled = !runnerOn || busy; });
  }
  function status() {
    return fetch('/api/status').then(function (r) { return r.json(); });
  }
  function showStatus(s) {
    log.classList.add('show');
    var q = s.queue || { total: 0, done: 0 };
    var busy = s.running || q.total > 0;
    logTitle.textContent = (s.suite ? s.suite : 'Run') + (q.total ? '  (test ' + (q.done + 1) + ' of ' + q.total + ')' : '');
    logText.textContent = s.log || '';
    logText.scrollTop = logText.scrollHeight;
    if (s.suite) { var id = idOf(s.suite);
      if (s.running) {
        if (lastRunning && lastRunning !== id) loadResults();   // previous queued test finished
        store.results[id] = { status: 'running', time: '' }; paint(); lastRunning = id;
      } else { loadResults(); lastRunning = null; } }
    var running = s.running ? s.suite : null;
    document.getElementById('log-cancel').hidden = !running;
    document.querySelectorAll('.run[data-suite]').forEach(function (b) {
      var mine = running && b.dataset.suite === running;
      b.classList.toggle('cancel-mode', !!mine);
      b.textContent = mine ? 'Cancel' : 'Run';
      if (mine) b.disabled = false;
    });
    if (s.running) { logState.textContent = 'running…'; logState.className = 'state'; }
    else if (s.cancelled) { logState.textContent = 'cancelled'; logState.className = 'state'; }
    else if (/NOT ENOUGH FUNDS FOR THE TEST/.test(s.log || '')) { logState.textContent = 'failed: not enough funds for the test'; logState.className = 'state bad'; }
    else if (/NEEDS FUNDS/.test(s.log || '')) { logState.textContent = 'needs funds: top up the wallet (see log)'; logState.className = 'state bad'; }
    else if (s.exit_code === 0) { logState.textContent = 'passed'; logState.className = 'state ok'; }
    else if (s.exit_code !== null && s.exit_code !== undefined) { logState.textContent = 'failed (exit ' + s.exit_code + ')'; logState.className = 'state bad'; }
    setButtons(busy);
    if (running) { var cb = document.querySelector('.run[data-suite="' + running + '"]'); if (cb) cb.disabled = false; }
    document.getElementById('log-cancel').hidden = !busy;
    document.getElementById('log-cancel').textContent = q.total ? 'Cancel run all' : 'Cancel test';
    if (!busy && polling) { clearInterval(polling); polling = null; }
  }
  function poll() {
    if (polling) return;
    polling = setInterval(function () {
      status().then(function (s) { runnerText.innerHTML = 'Test server running. <strong>Run</strong> starts one test; the app opens in its own window on your desktop.'; showStatus(s); })
        .catch(function () { runnerText.textContent = 'Lost contact with the test server; retrying…'; });
    }, 2000);
  }

  // ---- terminal commands with Copy buttons ----
  var START_CMD = 'cd __REPO__ && python3 test/run_tests_server.py';
  var INSTALL_CMD = 'cd __REPO__ && pkill -f test/run_tests_server.py; test/install_test_server.sh';
  function cmdHtml(cmd) {
    var safe = cmd.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/"/g, '&quot;');
    return '<span class="cmd"><code>' + safe + '</code><button type="button" class="copy" data-copy="' + safe + '">Copy</button></span>';
  }
  document.getElementById('runner').addEventListener('click', function (ev) {
    var b = ev.target.closest('.copy'); if (!b) return;
    var text = b.dataset.copy, code = b.previousElementSibling;
    function selectIt() { var r = document.createRange(); r.selectNodeContents(code); var sel = getSelection(); sel.removeAllRanges(); sel.addRange(r); }
    function done(label) { b.textContent = label; setTimeout(function () { b.textContent = 'Copy'; }, 2000); }
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(function () { done('Copied'); }, function () { selectIt(); done('Press Ctrl+C'); });
    } else { selectIt(); done('Press Ctrl+C'); }
  });

  // ---- server start / stop ----
  var toggle = document.getElementById('server-toggle');
  var fromFile = location.protocol === 'file:';
  var reachable = false;   // server answers but is paused
  function markOn(s) {
    reachable = true; runnerOn = true; runner.classList.add('on'); toggle.textContent = 'Stop server'; toggle.disabled = false;
    runnerText.innerHTML = 'Test server running. <strong>Run</strong> starts one test; the app opens in its own window on your desktop.';
    setButtons(s.running); loadResults();
    if (s.suite) { showStatus(s); if (s.running) poll(); }
  }
  function markOff(msg) {
    runnerOn = false; runner.classList.remove('on'); toggle.textContent = 'Start server'; toggle.disabled = false;
    runnerText.innerHTML = msg || 'Test server stopped. <strong>Start server</strong> to enable the Run buttons.';
    setButtons(false); loadResults();
  }
  function connect(retries) {
    return status().then(function (s) { if (s.server === 'paused') { reachable = true; markOff(); } else { markOn(s); } }).catch(function () {
      if (retries > 0) return new Promise(function (r) { setTimeout(r, 1000); }).then(function () { return connect(retries - 1); });
      markOff(fromFile
        ? 'This copy is opened as a file. <strong>Start server</strong> opens the page from the test server instead.'
        : 'Test server not reachable. Start it in a terminal:' + cmdHtml(START_CMD) + 'or install it once so it starts on demand:' + cmdHtml(INSTALL_CMD));
    });
  }
  toggle.addEventListener('click', function () {
    if (fromFile) {
      // Check the server answers before leaving this page (a 'no-cors' request only tells us
      // whether something is listening, which is all we need here).
      toggle.disabled = true; runnerText.textContent = 'Looking for the test server…';
      fetch('http://127.0.0.1:8765/api/status', { mode: 'no-cors', cache: 'no-store' })
        .then(function () { window.location.href = 'http://127.0.0.1:8765/'; })
        .catch(function () {
          toggle.disabled = false;
          runnerText.innerHTML = 'The test server is not running (it does not survive a reboot unless installed). '
            + 'Start it in a terminal:' + cmdHtml(START_CMD)
            + 'or install it once so it starts on demand (also after reboots):' + cmdHtml(INSTALL_CMD)
            + 'Then press <strong>Start server</strong> again.';
        });
      return;
    }
    toggle.disabled = true;
    if (runnerOn) {
      var force = toggle.dataset.force === 'yes';
      toggle.dataset.force = '';
      fetch('/api/stop', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ force: force }) })
        .then(function (r) { return r.json().then(function (j) { return { ok: r.ok, j: j }; }); })
        .then(function (res) {
          if (!res.ok && res.j.running) {
            // a test is running: offer a forced stop (cancels the test, then stops)
            toggle.disabled = false; toggle.dataset.force = 'yes'; toggle.textContent = 'Test running: click again to cancel it and stop';
            setTimeout(function () { if (toggle.dataset.force === 'yes') { toggle.dataset.force = ''; toggle.textContent = 'Stop server'; } }, 5000);
            return;
          }
          if (!res.ok) { toggle.disabled = false; runnerText.textContent = res.j.error || 'Stop refused'; return; }
          reachable = !!res.j.paused; markOff();
        })
        .catch(function () { markOff(); });
    } else if (reachable) {
      fetch('/api/start', { method: 'POST' }).then(function (r) { return r.json(); }).then(markOn).catch(function () { connect(10); });
    } else {
      runnerText.textContent = 'Starting the test server…';
      connect(10);   // systemd socket activation starts it on this first request
    }
  });
  if (fromFile) markOff('This copy is opened as a file. <strong>Start server</strong> opens the page from the test server instead.');
  else connect(0);

  function cancelRun(btn) {
    if (btn.dataset.armed !== 'yes') {
      btn.dataset.armed = 'yes'; var old = btn.textContent; btn.textContent = 'Click again to cancel';
      setTimeout(function () { if (btn.dataset.armed === 'yes') { btn.dataset.armed = ''; btn.textContent = old; } }, 4000); return;
    }
    btn.dataset.armed = ''; btn.disabled = true; btn.textContent = 'Cancelling…';
    fetch('/api/cancel', { method: 'POST' }).then(function () { poll(); }).catch(function () { btn.disabled = false; });
  }
  document.getElementById('log-cancel').addEventListener('click', function (ev) { cancelRun(ev.currentTarget); });

  // ---- Open wallet buttons: start a wallet app and unlock it (not a test) ----
  var walletText = document.getElementById('wallet-text');
  var walletPoll = null;
  function walletName(which) { return which === 'cake' ? 'Cake Wallet' : 'DOM-Dev-Wallet'; }
  function keyOf(ow) { return ow.dataset.wallet + '-' + (ow.dataset.login === 'no' ? 'nologin' : 'login'); }
  function walletBusy(key) {
    document.querySelectorAll('.openw').forEach(function (ow) {
      var mine = keyOf(ow) === key;
      ow.dataset.busy = key ? 'yes' : '';
      ow.textContent = mine ? 'Cancel' : ow.dataset.label;
      ow.classList.toggle('cancel-mode', mine);
      ow.disabled = key ? !mine : !runnerOn;
    });
  }
  function watchWallet(key) {
    var which = key.split('-')[0], login = key.split('-')[1] === 'login';
    walletBusy(key);
    walletText.textContent = login ? 'Opening ' + walletName(which) + ' and unlocking it…' : 'Starting ' + walletName(which) + ' (no login)…';
    if (walletPoll) clearInterval(walletPoll);
    walletPoll = setInterval(function () {
      status().then(function (s) {
        var tl = s.tool || {};
        if (tl.running) return;
        clearInterval(walletPoll); walletPoll = null; walletBusy(null);
        if (tl.cancelled) { walletText.textContent = 'Opening ' + walletName(which) + ' was cancelled.'; return; }
        // (no backslash escapes here: this JS sits inside a Python string)
        var lines = (tl.log || '').split(String.fromCharCode(10));
        var last = lines.filter(function (l) { return tl.exit_code === 0 ? /is open|already open|unlocked/.test(l) : /RESULT|timed out|SETUP|closed|refused/.test(l); }).pop() || '';
        if (last.charAt(0) === '[') last = last.slice(last.indexOf(']') + 1).trim();
        last = last.replace('RESULT: FAIL (', '').replace(/[)]$/, '');
        var ok = !login ? (last || walletName(which) + ' is open (not logged in).')
          : (which === 'cake' ? 'Cake Wallet is open and unlocked.' : 'The XEQMLabs-GUI wallet is open and unlocked.');
        walletText.textContent = tl.exit_code === 0 ? ok : 'Could not open ' + walletName(which) + ': ' + last;
      }).catch(function () { clearInterval(walletPoll); walletPoll = null; walletBusy(null); walletText.textContent = 'Lost contact with the test server.'; });
    }, 1500);
  }
  document.querySelectorAll('.openw').forEach(function (ow) {
    ow.addEventListener('click', function () {
      var which = ow.dataset.wallet, login = ow.dataset.login !== 'no';
      if (ow.classList.contains('cancel-mode')) {
        ow.disabled = true; ow.textContent = 'Cancelling…';
        fetch('/api/open-wallet/cancel', { method: 'POST' }).catch(function () {});
        return;
      }
      var value = '';
      if (login) {
        var pw = document.getElementById(ow.dataset.pw);
        value = pw.value || (which === 'gui' ? document.getElementById('xeqm-pw').value : '');
        if (!value) { walletText.textContent = 'Enter the password for ' + walletName(which) + ' first.'; pw.focus(); return; }
      }
      ow.disabled = true;
      fetch('/api/open-wallet', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ wallet: which, password: value, login: login }) })
        .then(function (r) { return r.json().then(function (j) { return { ok: r.ok, j: j }; }); })
        .then(function (res) {
          if (!res.ok) { walletText.textContent = res.j.error || 'Could not open ' + walletName(which); walletBusy(null); return; }
          watchWallet(keyOf(ow));
        }).catch(function () { walletText.textContent = 'Could not reach the test server.'; walletBusy(null); });
    });
  });
  // after a reload: pick up a wallet that is still opening
  status().then(function (s) { if (s.tool && s.tool.running && s.tool.key) watchWallet(s.tool.key); }).catch(function () {});

  document.getElementById('run-all').addEventListener('click', function (ev) {
    var b = ev.currentTarget, suites = visibleSuites();
    if (b.dataset.armed !== 'yes') {
      b.dataset.armed = 'yes'; b.textContent = 'Run ' + suites.length + ' tests? Click again';
      setTimeout(function () { if (b.dataset.armed === 'yes') { b.dataset.armed = ''; updateRunAll(false); } }, 5000); return;
    }
    b.dataset.armed = ''; setButtons(true);
    fetch('/api/run-all', { method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ suites: suites, password: document.getElementById('xeqm-pw').value, dom_password: document.getElementById('dom-pw').value, tip_password: document.getElementById('tip-pw').value }) })
      .then(function (r) { return r.json().then(function (j) { return { ok: r.ok, j: j }; }); })
      .then(function (res) {
        var sk = res.j.skipped || [];
        var old = document.getElementById('skipped'); if (old) old.remove();
        if (sk.length) {
          var p = document.createElement('p'); p.id = 'skipped'; p.className = 'skipped';
          p.textContent = 'Skipped ' + sk.length + ': ' + sk.map(function (x) { return idOf(x.suite) + ' (' + x.reason + ')'; }).join('; ');
          log.insertBefore(p, logText);
        }
        if (!res.ok) { log.classList.add('show'); logTitle.textContent = 'Run all'; logState.textContent = res.j.error || 'refused'; logState.className = 'state bad'; setButtons(false); return; }
        showStatus(res.j); poll();
        log.scrollIntoView({ behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth', block: 'start' });
      }).catch(function () { setButtons(false); });
  });

  // Message shown inside the test's own row (errors used to appear only in the log panel at the top).
  function rowMessage(btn, text) {
    var d = btn.closest('details'), m = d.querySelector('.run-msg');
    if (!m) { m = document.createElement('div'); m.className = 'run-msg'; m.setAttribute('role', 'status'); btn.closest('summary').appendChild(m); }
    m.textContent = text; m.hidden = !text;
    if (text && /password/i.test(text)) { var pw = document.getElementById('xeqm-pw'); pw.focus(); pw.scrollIntoView({ block: 'center' }); }
  }

  document.querySelectorAll('.run').forEach(function (b) {
    b.addEventListener('click', function (ev) {
      ev.preventDefault(); ev.stopPropagation();
      if (b.classList.contains('cancel-mode')) { cancelRun(b); return; }
      var suite = b.dataset.suite;
      if (b.dataset.spends === 'true') {
        var ok = b.dataset.armed === 'yes';
        if (!ok) { b.dataset.armed = 'yes'; b.textContent = 'Spends coins: click again'; setTimeout(function () { b.dataset.armed = ''; b.textContent = 'Run'; }, 5000); return; }
        b.dataset.armed = ''; b.textContent = 'Run';
      }
      setButtons(true);
      fetch('/api/run', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(/[.]py$/.test(suite) ? { suite: suite, password: document.getElementById('xeqm-pw').value, dom_password: document.getElementById('dom-pw').value, tip_password: document.getElementById('tip-pw').value } : { suite: suite }) })
        .then(function (r) { return r.json().then(function (j) { return { ok: r.ok, j: j }; }); })
        .then(function (res) {
          if (!res.ok) {
            log.classList.add('show'); logTitle.textContent = suite; logState.textContent = res.j.error || 'refused'; logState.className = 'state bad';
            rowMessage(b, res.j.error || 'Refused by the test server');
            setButtons(false); return;
          }
          rowMessage(b, '');
          showStatus(res.j); poll();
          log.scrollIntoView({ behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth', block: 'start' });
        }).catch(function () { rowMessage(b, 'Could not reach the test server'); setButtons(false); });
    });
  });

  // ---- pass/fail indicators ----
  var LS = 'cake-test-results';
  var store = { reset: false, results: {}, history_cleared: false, history: {} };
  function loadLocal() { try { var v = JSON.parse(localStorage.getItem(LS) || 'null'); if (v) store = v; } catch (e) {}
    store.results = store.results || {}; store.history = store.history || {}; }
  function esc(t) { var d = document.createElement('div'); d.textContent = t == null ? '' : String(t); return d.innerHTML; }
  function paintHistory() {
    document.querySelectorAll('ul[data-hist]').forEach(function (ul) {
      var id = ul.dataset.hist, items = [];
      (store.history[id] || []).slice().reverse().forEach(function (h) { items.push(h); });
      if (!store.history_cleared && ul.dataset.defaultHistory) {
        try { JSON.parse(ul.dataset.defaultHistory).forEach(function (h) { items.push(h); }); } catch (e) {}
      }
      if (!items.length) { ul.innerHTML = '<li class="empty">No runs yet.</li>'; return; }
      ul.innerHTML = items.map(function (h) {
        var cls = h.status === 'pass' ? 'res-pass' : (h.status === 'cancelled' || h.status === 'needs-funds' ? 'g-tier1' : 'res-fail');
        var label = h.status === 'pass' ? 'pass' : (h.status === 'cancelled' ? 'cancelled' : (h.status === 'needs-funds' ? 'needs funds' : (h.note ? 'found a bug' : 'fail')));
        var text = h.note ? esc(h.note) : esc(h.time || '');
        var link = h.log && runnerOn ? ' · <a href="/api/log?f=' + encodeURIComponent(h.log) + '" target="_blank" rel="noopener">log</a>' : '';
        return '<li><span class="badge ' + cls + '">' + label + '</span> ' + text + link + '</li>';
      }).join('');
    });
  }
  function saveLocal() { try { localStorage.setItem(LS, JSON.stringify(store)); } catch (e) {} }
  function idOf(path) { return path.split('/').pop().replace(/[.](dart|py)$/, ''); }
  function paint() {
    paintHistory();
    document.querySelectorAll('.result').forEach(function (el) {
      var id = el.dataset.id, r = store.results[id];
      if (!r && !store.reset && el.dataset.default) r = { status: el.dataset.default, time: el.dataset.defaultTime };
      var st = r ? r.status : 'none';
      if (el.dataset.omitted === 'yes') {
        el.className = 'result none';
        el.innerHTML = '<span class="ic" aria-hidden="true">⊘</span>Omitted';
        el.title = 'Not run here: open the row for the reason'; return;
      }
      el.className = 'result ' + st;
      var label = { pass: ['✓', 'Passed'], fail: ['✗', 'Failed'], running: ['…', 'Running'], cancelled: ['⊘', 'Cancelled'], 'needs-funds': ['⚠', 'Needs funds'], none: ['–', 'Not run'] }[st] || ['–', 'Not run'];
      el.innerHTML = '<span class="ic" aria-hidden="true">' + label[0] + '</span>' + label[1];
      el.title = r && r.time ? label[1] + ' · ' + r.time : 'Not run yet';
    });
  }
  function loadResults() {
    if (!runnerOn) { loadLocal(); paint(); return Promise.resolve(); }
    return fetch('/api/results').then(function (r) { return r.json(); }).then(function (j) { store = j; paint(); });
  }
  document.getElementById('reset-all').addEventListener('click', function (ev) {
    var b = ev.currentTarget;
    if (b.dataset.armed !== 'yes') { b.dataset.armed = 'yes'; b.textContent = 'Click again to clear all'; setTimeout(function () { b.dataset.armed = ''; b.textContent = 'Reset all tests'; }, 4000); return; }
    b.dataset.armed = ''; b.textContent = 'Reset all tests';
    store.reset = true; store.results = {};
    if (runnerOn) { fetch('/api/reset', { method: 'POST' }).then(loadResults); } else { saveLocal(); paint(); }
  });
  // Reset one section only: its tests are marked "Not run"; the other section and all history are kept.
  function groupIds(g) {
    var ids = [];
    document.querySelectorAll('details.suite').forEach(function (d) {
      var isB = d.dataset.group === 'xeqm';
      if ((g === 'b') !== isB) return;
      var el = d.querySelector('.result[data-id]');
      if (el) ids.push(el.dataset.id);
    });
    return ids;
  }
  document.querySelectorAll('.reset-group').forEach(function (b) {
    b.addEventListener('click', function () {
      var label = b.dataset.label, g = b.dataset.group;
      if (b.dataset.armed !== 'yes') { b.dataset.armed = 'yes'; b.textContent = 'Click again to clear ' + g.toUpperCase() + ' tests'; setTimeout(function () { b.dataset.armed = ''; b.textContent = label; }, 4000); return; }
      b.dataset.armed = ''; b.textContent = label;
      var ids = groupIds(g);
      ids.forEach(function (id) { store.results[id] = { status: 'none', time: '' }; });
      if (runnerOn) {
        fetch('/api/reset', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ ids: ids }) }).then(loadResults);
      } else { saveLocal(); paint(); }
    });
  });
  document.getElementById('clear-history').addEventListener('click', function (ev) {
    var b = ev.currentTarget;
    if (b.dataset.armed !== 'yes') { b.dataset.armed = 'yes'; b.textContent = 'Click again to clear history'; setTimeout(function () { b.dataset.armed = ''; b.textContent = 'Clear history'; }, 4000); return; }
    b.dataset.armed = ''; b.textContent = 'Clear history';
    store.history = {}; store.history_cleared = true;
    if (runnerOn) { fetch('/api/clear-history', { method: 'POST' }).then(loadResults); } else { saveLocal(); paint(); }
  });
  loadLocal(); paint();

  // ---- back to top ----
  var toTop = document.getElementById('to-top');
  function toTopUpdate() { toTop.hidden = window.scrollY < 400; }
  window.addEventListener('scroll', toTopUpdate, { passive: true }); toTopUpdate();
  toTop.addEventListener('click', function () {
    window.scrollTo({ top: 0, behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' });
    var h = document.querySelector('main h1'); if (h) { h.setAttribute('tabindex', '-1'); h.focus({ preventScroll: true }); }
  });

  var filter = document.getElementById('filter'), group = 'all';
  function apply() {
    var q = filter.value.trim().toLowerCase();
    document.querySelectorAll('.suite').forEach(function (d) {
      var g = group === 'all' || d.dataset.group === group;
      var t = !q || d.textContent.toLowerCase().indexOf(q) !== -1;
      d.hidden = !(g && t);
    });
    var busyNow = document.getElementById('log-cancel') && !document.getElementById('log-cancel').hidden;
    updateRunAll(busyNow);
  }
  filter.addEventListener('input', apply);
  document.querySelectorAll('.chip').forEach(function (c) {
    c.addEventListener('click', function () {
      group = c.dataset.g;
      document.querySelectorAll('.chip').forEach(function (x) { x.setAttribute('aria-pressed', String(x === c)); });
      apply();
    });
  });
  var expand = document.getElementById('expand');
  expand.addEventListener('click', function () {
    var open = expand.textContent === 'Expand all';
    document.querySelectorAll('.suite:not([hidden])').forEach(function (d) { d.open = open; });
    expand.textContent = open ? 'Collapse all' : 'Expand all';
  });
})();
</script>
</body>
</html>
"""
page = (page.replace("__REPO__", str(ROOT)).replace("__CARDS__", "\n".join(cards)).replace("__XEQM__", xeqm_html).replace("__XQ__", str(len(XEQM_TESTS) + len(PLANNED)))
        .replace("__ALL__", str(len(suites))).replace("__T0__", str(counts["tier0"]))
        .replace("__T1__", str(counts["tier1"])).replace("__FD__", str(counts["funds"])))
OUT.write_text(page)
(ROOT / "test" / "test_suite.json").write_text(json.dumps([s["path"] for s in suites] + [t["path"] for t in XEQM_TESTS], indent=1))
print(f"wrote {OUT.relative_to(ROOT)}: {len(suites)} suites "
      f"({counts['tier0']} tier0, {counts['tier1']} tier1, {counts['funds']} funds)")
