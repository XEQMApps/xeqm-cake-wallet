"""Step logging and pass/fail for the XEQM integration tests.

Exit codes: 0 passed, 1 failed (a check did not hold, including "not enough funds for the test"),
2 setup problem (missing password, app not found).
"""
import sys
import time
import traceback


class CheckFailed(Exception):
    pass


def require_funds(have, need: float, wallet: str):
    """Fail the test at once when the sending wallet's spendable balance is below `need`."""
    if have is None:
        raise CheckFailed(f"could not read {wallet}'s spendable balance")
    if have + 1e-9 < need:
        print(f"[{time.strftime('%T')}]   NOT ENOUGH FUNDS FOR THE TEST: {wallet} has {have:g} XEQM "
              f"spendable, the test needs at least {need:g} XEQM. Top up {wallet}.", flush=True)
        raise CheckFailed(f"not enough funds for the test: {wallet} has {have:g} XEQM, needs {need:g} XEQM")
    print(f"[{time.strftime('%T')}]   CHECK ok: {wallet} has {have:g} XEQM spendable "
          f"(minimum for this test: {need:g})", flush=True)


def step(msg: str):
    print(f"[{time.strftime('%T')}] {msg}", flush=True)


def check(condition, msg: str):
    if condition:
        print(f"[{time.strftime('%T')}]   CHECK ok: {msg}", flush=True)
    else:
        print(f"[{time.strftime('%T')}]   CHECK FAILED: {msg}", flush=True)
        raise CheckFailed(msg)


def run(name: str, body):
    print(f"=== {name} ===", flush=True)
    try:
        body()
    except CheckFailed as e:
        print(f"RESULT: FAIL ({e})", flush=True)
        sys.exit(1)
    except TimeoutError as e:
        print(f"RESULT: FAIL (timed out waiting for {e})", flush=True)
        sys.exit(1)
    except SystemExit as e:
        if isinstance(e.code, str):
            print(f"RESULT: SETUP ({e.code})", flush=True)
            sys.exit(2)
        raise
    except Exception:
        traceback.print_exc()
        print("RESULT: ERROR", flush=True)
        sys.exit(2)
    print("RESULT: PASS", flush=True)
    sys.exit(0)
