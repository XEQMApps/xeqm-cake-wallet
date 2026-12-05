# XEQM integration tests

End-to-end tests of the XEQM support in this Cake Wallet build, against real XEQM on the public
nodes. They drive the **release** Linux app as a user would:

- **Cake Wallet** through AT-SPI, the Linux accessibility interface (`lib/cake.py`);
- **dom-wallet**, the XEQMLabs GUI, through its Chrome DevTools port (`lib/dom.py`), as the other
  side of sends and receives.

| Test | What it proves | Spends XEQM |
|---|---|---|
| `xeqm_login_sync.py` | The XEQM wallet unlocks and syncs to the chain tip on the default node | no |
| `xeqm_receive_from_gui.py` | XEQM sent from dom-wallet arrives in Cake, confirms (n/10), unlocks at 6, and its details match the GUI | yes, from dom-wallet |
| `xeqm_send_to_gui.py` | Cake sends XEQM to dom-wallet, showing the tip on the review screen, and the tip reaches the tip wallet | yes, from Cake |
| `xeqm_alongside_solana.py` | A Solana wallet works next to XEQM; each switch takes one unlock, with no error | no |

## Running

From `test/test_suite.html` (Run buttons) via the local runner, or directly:

```bash
export XEQM_TEST_PASSWORD='…'          # Cake's XEQM test wallet (also used for the others by default)
python3 test/integration/xeqm_login_sync.py
```

Requirements: the release build (`make cake-wallet` must start it), `python3-gi` with AT-SPI
(already on GNOME), and for the send/receive tests the dom-wallet AppImage. A test attaches to
Cake or dom-wallet if they are already open, and launches them otherwise.

- **Exit codes:** 0 passed, 1 failed, 2 setup problem.
- **Funds check:** before sending, the send and receive tests read the sending wallet's spendable
  balance. Below 5 XEQM (`XEQM_TEST_MIN_BALANCE`), or below amount + tip + fee if that is more, the
  test fails at once and the log says **NOT ENOUGH FUNDS FOR THE TEST**.
- **Logs:** Cake launched by a test logs to `scripts/xeqm/logs/cake_integration_*.log`.
- **Freeze monitor:** a test fails if Cake's UI thread stays blocked on the wallet lock for ~6 s.
- **The swipe is manual:** `xeqm_send_to_gui.py` fills the form and checks the review screen, then
  waits for **you** to swipe to send. Cake's swipe control has no accessibility action.

`open_wallet.py` is not a test: it starts Cake and unlocks it with the XEQM wallet password (the
**Open wallet** button on the test page uses it, with the password entered on that page).

## Settings (environment variables, see `lib/config.py`)

| Variable | Default |
|---|---|
| `XEQM_TEST_PASSWORD` | required |
| `XEQM_TEST_MONERO_PASSWORD`, `XEQM_TEST_DOM_PASSWORD` | same as `XEQM_TEST_PASSWORD` |
| `XEQM_TEST_CAKE_WALLET` / `XEQM_TEST_MONERO_WALLET` | `My XEQM Test Wallet` / `My Monero Test Wallet` |
| `XEQM_TEST_DOM_WALLET` | `DOM-Dev-Wallet` |
| `XEQM_TEST_RECEIVE_AMOUNT` / `XEQM_TEST_SEND_AMOUNT` | `1` / `1` (XEQM) |
| `XEQM_TEST_MIN_BALANCE` | `5` XEQM: a sending wallet with less fails the test at once |
| `XEQM_TEST_FEE_MARGIN` | `0.06` XEQM, added to amount + tip in the funds check |
| `XEQM_TEST_WAIT_CONFIRMATIONS` | `10` (Cake shows n/10; funds unlock at 6; below 10 skips the unlock-at-6 check in xeqm_receive_from_gui) |
| `XEQM_TEST_ARRIVAL_TIMEOUT`, `XEQM_TEST_SYNC_TIMEOUT`, `XEQM_TEST_SWIPE_TIMEOUT` | 600, 300, 300 s |
| `XEQM_TEST_MAKE_DIR` | your home folder (where the Makefile with `cake-wallet` lives) |
| `XEQM_TEST_DOM_APPIMAGE` | `~/Programs/XEQM/v2.3.6/XEQM-GUI-2.3.6-linux.AppImage` |

Passwords are read from the environment only and never written to files or logs.

## Added 2026-11-29 (not yet run)

Sixteen more tests, B7–B22 on the page. Shared steps (settings, rescan, restart, seed, restore,
nodes, send review, tip switch) are in `lib/flows.py`. The XEQMLabs GUI menus, seed, restore and
wallet switching are in `lib/dom.py`. The labels come from the Cake and XEQMLabs-GUI sources and
haven't been checked on screen yet. A wrong label fails the run with a list of what was on screen.

- **Spend real XEQM** (runner needs `--allow-spend`): `xeqm_tip_off`, `xeqm_send_all`,
  `xeqm_receive_subaddress`, plus B4/B5 `xeqm_receive_from_gui`/`xeqm_send_to_gui` and `xeqm_accounts`.
- **Need a hand swipe**: `xeqm_send_to_gui`, `xeqm_tip_off`, `xeqm_send_all`.
- **`xeqm_send_to_gui`** checks the tip arrives, so it needs a view-only copy of the tip wallet in the
  XEQMLabs GUI. Set `XEQM_TEST_TIP_WALLET` (and `XEQM_TEST_TIP_PASSWORD` if it differs from
  dom-wallet's). Without it, the tip-arrival check fails.
- **Restore and rescan heights**: `XEQM_TEST_RESTORE_HEIGHT` and `XEQM_TEST_RESCAN_HEIGHT`
  (default 298900) must come before the test wallet's first transaction.
- **Leftover wallets**: `xeqm_seed_cross_restore` leaves an "XEQM Test Cross …" wallet behind in
  both apps. `xeqm_delete_wallet` creates and deletes its own throwaway wallet.
- **Merged tests** (their checks live on in the test named): `xeqm_unlock_at_6` → `xeqm_receive_from_gui`,
  `xeqm_responsive_during_rescan` → `xeqm_rescan`, `xeqm_tip_arrives` → `xeqm_send_to_gui`,
  `xeqm_new_wallet` → `xeqm_delete_wallet`, `xeqm_restore_from_seed` → `xeqm_seed_cross_restore`,
  `xeqm_txid_matches` → `xeqm_receive_from_gui`, `xeqm_restart_keeps_data` → `xeqm_wrong_password`,
  `xeqm_switch_coin_and_back` → `xeqm_alongside_solana` (no Monero test wallet needed any more).
- **Seeds**: held in memory only, never printed or written.
