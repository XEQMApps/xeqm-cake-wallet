"""Settings for the XEQM integration tests. Everything can be overridden with environment variables.

Passwords are never stored in files: set XEQM_TEST_PASSWORD (Cake's XEQM wallet), and optionally
XEQM_TEST_MONERO_PASSWORD and XEQM_TEST_DOM_PASSWORD (default: the same as XEQM_TEST_PASSWORD).
"""
import os
from pathlib import Path

HOME = Path.home()
REPO = Path(__file__).resolve().parents[3]

# Cake Wallet (the app under test), launched with `make cake-wallet` from MAKE_DIR
MAKE_DIR = Path(os.environ.get("XEQM_TEST_MAKE_DIR", str(HOME)))
CAKE_WALLET = os.environ.get("XEQM_TEST_CAKE_WALLET", "My XEQM Test Wallet")
CAKE_MONERO_WALLET = os.environ.get("XEQM_TEST_MONERO_WALLET", "Monero Main")
CAKE_DATA = Path(os.environ.get("XEQM_TEST_CAKE_DATA", str(HOME / ".config" / "cake_wallet")))

# dom-wallet (XEQMLabs GUI), driven over the Chrome DevTools Protocol
DOM_APPIMAGE = Path(os.environ.get(
    "XEQM_TEST_DOM_APPIMAGE", str(HOME / "Programs/XEQM/v2.3.6/XEQM-GUI-2.3.6-linux.AppImage")))
DOM_WALLET = os.environ.get("XEQM_TEST_DOM_WALLET", "DOM-Dev-Wallet")
# The XEQMApps tip wallet (holds the hardcoded tip address), also in the XEQMLabs GUI
TIP_WALLET = os.environ.get("XEQM_TEST_TIP_WALLET", "DOM-Fee-Wallet")
CDP_PORT = int(os.environ.get("XEQM_TEST_CDP_PORT", "9222"))

# Amounts (XEQM) and timeouts (seconds)
RECEIVE_AMOUNT = os.environ.get("XEQM_TEST_RECEIVE_AMOUNT", "10")  # dom-wallet -> Cake (B4 funds Cake; 10 = the limit)
SEND_AMOUNT = os.environ.get("XEQM_TEST_SEND_AMOUNT", "1")         # Cake -> dom-wallet
ARRIVAL_TIMEOUT = int(os.environ.get("XEQM_TEST_ARRIVAL_TIMEOUT", "600"))
SYNC_TIMEOUT = int(os.environ.get("XEQM_TEST_SYNC_TIMEOUT", "300"))
SWIPE_TIMEOUT = int(os.environ.get("XEQM_TEST_SWIPE_TIMEOUT", "300"))
# Confirmations to wait for after a receive: all 10, as with Monero, so the funds are spendable
WAIT_CONFIRMATIONS = int(os.environ.get("XEQM_TEST_WAIT_CONFIRMATIONS", "10"))
CONFIRM_TIMEOUT = int(os.environ.get("XEQM_TEST_CONFIRM_TIMEOUT", "3600"))   # 10 blocks ~ 20 min

# Spending estimate: amount + XEQMApps tip (0.25%, min 0.015) + network fee margin (sends here cost 0.03-0.05)
FEE_MARGIN = float(os.environ.get("XEQM_TEST_FEE_MARGIN", "0.06"))
# A sending wallet must hold at least this much spendable XEQM, or the test fails at once.
MIN_BALANCE = float(os.environ.get("XEQM_TEST_MIN_BALANCE", "5"))
# Hard limit: no test ever sends more than 10 XEQM in one transaction (user's rule, 2026-11-29).
# The environment can lower it, never raise it.
MAX_SEND = min(10.0, float(os.environ.get("XEQM_TEST_MAX_SEND", "10")))
# The one exception: the B17 clean-out (Max, send all) may empty a balance of up to 20 XEQM
# (user's decision, 2026-11-30). The environment can lower it, never raise it.
SEND_ALL_MAX = min(20.0, float(os.environ.get("XEQM_TEST_SEND_ALL_MAX", "20")))
# B13 types up to 20 XEQM to check that Cake refuses more than the balance. It never swipes,
# so nothing is sent (user's decision, 2026-12-01). Real sends keep MAX_SEND.
VALIDATION_MAX = 20.0


# Seed backups of wallets the tests create, OUTSIDE the repo (user's rule, 2026-11-30): one file per
# wallet, "<date>_<time>_<wallet name>.txt", readable by you only (folder 700, files 600).
SEED_BACKUP_DIR = Path(os.environ.get("XEQM_TEST_SEED_BACKUP_DIR", "/home/clinebox/System/tests"))


def require_seed_backup_dir():
    """Fail before creating any wallet if its seed could not be backed up."""
    try:
        SEED_BACKUP_DIR.mkdir(parents=True, exist_ok=True)
        os.chmod(SEED_BACKUP_DIR, 0o700)
        probe = SEED_BACKUP_DIR / ".write_test"
        probe.write_text("")
        probe.unlink()
    except OSError as e:
        raise SystemExit(f"setup: the seed backup folder {SEED_BACKUP_DIR} is not writable ({e.strerror}); "
                         f"create it or set XEQM_TEST_SEED_BACKUP_DIR")


def backup_seed(wallet_name, coin, words, address="", note=""):
    """Write a new wallet's seed to SEED_BACKUP_DIR. Returns the file path. Never prints the seed."""
    import re as _re
    import time as _t
    require_seed_backup_dir()
    safe = _re.sub(r"[^A-Za-z0-9 ._-]", "_", wallet_name).strip()
    f = SEED_BACKUP_DIR / f"{_t.strftime('%Y-%m-%d_%H%M%S')}_{safe}.txt"
    lines = [f"Wallet: {wallet_name}", f"Coin: {coin}", f"Created: {_t.strftime('%Y-%m-%d %H:%M:%S %Z')}",
             f"Seed ({len(words)} words): {' '.join(words)}"]
    if address:
        lines.append(f"Address: {address}")
    if note:
        lines.append(f"Note: {note}")
    fd = os.open(f, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as fh:
        fh.write("\n".join(lines) + "\n")
    return f


def check_send_limit(amount, what="send", limit=None):
    """Refuse any send above the limit (MAX_SEND unless given) before anything leaves a wallet."""
    from .report import CheckFailed
    limit = MAX_SEND if limit is None else limit
    a = float(str(amount).replace(",", "") or 0)
    if a > limit + 1e-9:
        raise CheckFailed(f"refused: {what} of {a:g} XEQM is above the {limit:g} XEQM limit for tests")


def send_cost(amount: str, tip: bool = True) -> float:
    a = float(amount)
    return a + (max(0.015, a * 0.0025) if tip else 0.0) + FEE_MARGIN


def required_balance(amount: str, tip: bool = True) -> float:
    """At least MIN_BALANCE, more if amount + tip + fee needs it."""
    return max(MIN_BALANCE, send_cost(amount, tip))


LOG_DIR = Path(os.environ.get("XEQM_TEST_LOG_DIR", str(REPO / "scripts" / "xeqm" / "logs")))

# B1-B3 run Cake in its own empty profile (CAKE_WALLET_DIR + XDG_DATA_HOME point here), so they
# start with no wallets and can never touch the real ones. B1 wipes it; B3 closes that Cake.
FRESH_PROFILE = Path(os.environ.get("XEQM_TEST_FRESH_PROFILE", str(HOME / ".cache" / "cake-xeqm-test-profile")))
FRESH_STATE = LOG_DIR / "fresh_profile_wallet.txt"     # name of the wallet B1 created there


def profile_env(profile):
    """Environment for launching Cake in `profile` (None: the normal profile)."""
    if profile is None:
        return None
    # Cake opens its database and links its settings (lib/main.dart) BEFORE it reads
    # CAKE_WALLET_DIR, from HOME/.config/cake_wallet and XDG_DATA_HOME. A separate HOME (and XDG
    # dirs inside it) keeps all of that in the profile too; CAKE_WALLET_DIR points at the same place.
    home = Path(profile) / "home"
    env = dict(os.environ)
    env["HOME"] = str(home)
    env["XDG_CONFIG_HOME"] = str(home / ".config")
    env["XDG_DATA_HOME"] = str(home / ".local" / "share")
    env["XDG_CACHE_HOME"] = str(home / ".cache")
    env["CAKE_WALLET_DIR"] = str(home / ".config" / "cake_wallet")
    if "XAUTHORITY" not in env and (HOME / ".Xauthority").exists():   # X11 display access
        env["XAUTHORITY"] = str(HOME / ".Xauthority")
    return env


def use_fresh_profile():
    """Point the file checks (CAKE_DATA) at the test profile; returns the profile path."""
    global CAKE_DATA
    CAKE_DATA = FRESH_PROFILE / "home" / ".config" / "cake_wallet"
    return FRESH_PROFILE


def password(kind: str = "xeqm") -> str:
    base = os.environ.get("XEQM_TEST_PASSWORD", "")
    value = {
        "xeqm": base,
        "monero": os.environ.get("XEQM_TEST_MONERO_PASSWORD", base),
        "dom": os.environ.get("XEQM_TEST_DOM_PASSWORD", base),
        "tip": os.environ.get("XEQM_TEST_TIP_PASSWORD") or os.environ.get("XEQM_TEST_DOM_PASSWORD", base),
    }[kind]
    if not value:
        extra = "" if kind == "xeqm" else f" (or XEQM_TEST_{kind.upper()}_PASSWORD if it differs)"
        raise SystemExit(f"setup: set XEQM_TEST_PASSWORD{extra}")
    return value


def require_passwords(*kinds):
    """Fail fast, before launching any app, if a needed password isn't set."""
    for k in kinds:
        password(k)


def cake_address() -> str:
    """Cake's primary XEQM address, read from the wallet's address file."""
    override = os.environ.get("XEQM_TEST_CAKE_ADDRESS")
    if override:
        return override
    f = CAKE_DATA / "wallets" / "xeqm" / CAKE_WALLET / f"{CAKE_WALLET}.address.txt"
    return f.read_text().strip()
