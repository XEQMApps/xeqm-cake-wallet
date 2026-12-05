#!/usr/bin/env python3
"""Local runner for test/test_suite.html: serves the page and runs one integration suite per click.

    python3 test/run_tests_server.py               # then open http://127.0.0.1:8765
    python3 test/run_tests_server.py --allow-spend # also allow the suites that spend real coins
    test/install_test_server.sh                    # Start/Stop from the page (systemd socket activation)

Each run starts Cake's builder image (Flutter lives only there) with the host's Wayland display
passed through, so the test app opens as a normal window you can watch, and runs
integration_test_runner.sh for that one suite with PLATFORM=linux. Inside the container the app
data lives under the container's own home folder, so the installed wallet's data
(~/.config/cake_wallet, ...) is never touched, and it is discarded when the container exits.

Safety:
  - listens on 127.0.0.1 only; runs only suites listed in test/test_suite.json (generated);
  - one run at a time;
  - spending suites need --allow-spend;
  - refuses to start unless Docker's CPU limit leaves 2 cores free (same rule as the build scripts).
Logs: scripts/xeqm/logs/test_<suite>_<time>.log (gitignored).

XEQM integration tests (test/integration/*.py) run directly on the host, not in the container;
start the runner with XEQM_TEST_PASSWORD set for them (see test/integration/README.md).
"""
import argparse
import json
import os
import signal
import socket
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PAGE = ROOT / "test" / "test_suite.html"
SUITES = ROOT / "test" / "test_suite.json"
LOGDIR = ROOT / "scripts" / "xeqm" / "logs"
IMAGE = os.environ.get(
    "CW_BUILDER_IMAGE",
    "ghcr.io/cake-tech/cake_wallet:debian13-flutter3.41.9-ndkr28-go1.24.1-ruststablenightly")
SPENDING = {"send_funds_test", "swap_funds_test", "xeqm_receive_from_gui", "xeqm_send_to_gui",
            "xeqm_tip_off", "xeqm_send_all",
            "xeqm_receive_subaddress", "xeqm_accounts"}
TELEGRAM = Path("/home/clinebox/Cloud/telegram/send.sh")
RESULTS = LOGDIR / "test_results.json"
# {"reset": bool, "results": {name: {status, time}},
#  "history_cleared": bool, "history": {name: [{status, time, log}]}}   (newest last)
LOG_NAME = __import__("re").compile(r"^test_[A-Za-z0-9_]+_\d{8}_\d{6}\.log$")

state = {"running": False, "suite": None, "exit_code": None, "log_path": None, "started": None}
RUN_PASSWORD = {"value": None, "dom": None, "tip": None}   # wallet passwords for the current run, memory only
PAUSED = {"value": False}
PROC = {"p": None, "cancelled": False, "thread": None}   # running test's process + runner thread
QUEUE = {"total": 0, "done": 0, "stop": False}   # Run all: tests run one after another
TOOL = {"p": None, "log": None, "name": None}    # "Open wallet" helper (not a test, no result recorded)        # "stopped" from the page while running without systemd (see /api/stop)
lock = threading.Lock()


def load_results():
    try:
        data = json.loads(RESULTS.read_text())
    except (OSError, ValueError):
        data = {}
    data.setdefault("reset", False)
    data.setdefault("results", {})
    data.setdefault("history_cleared", False)
    data.setdefault("history", {})
    return data


def save_results(data):
    LOGDIR.mkdir(parents=True, exist_ok=True)
    RESULTS.write_text(json.dumps(data, indent=1))


def record_result(name, status, log_path=None):
    with lock:
        data = load_results()
        now = time.strftime("%Y-%m-%d %H:%M")
        data["results"][name] = {"status": status, "time": now}
        data["history"].setdefault(name, []).append(
            {"status": status, "time": now, "log": Path(log_path).name if log_path else None})
        data["history"][name] = data["history"][name][-50:]
        save_results(data)


def cpu_limit_problem():
    try:
        allowed = Path("/sys/fs/cgroup/system.slice/cpuset.cpus.effective").read_text().strip()
        online = Path("/sys/devices/system/cpu/online").read_text().strip()
    except OSError:
        return None
    if allowed == online:
        return ("CPU limit not active (Docker may use every core). Run: sudo systemctl "
                "set-property --runtime system.slice AllowedCPUs=0-$(( $(nproc) - 3 ))")
    return None


def command_for(suite: str):
    xdg = os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
    wl = os.environ.get("WAYLAND_DISPLAY", "wayland-0")
    uid, gid = os.getuid(), os.getgid()
    inner = (
        "export PATH=$PATH:/root/flutter/bin; "
        "flutter config --enable-linux-desktop >/dev/null 2>&1; "
        "bash scripts/xeqm/compile_images.sh; "   # assets/images .svg.vec, else tests fail on load
        "./integration_test_runner.sh"
    )
    run = [
        "docker", "run", "--rm", "--name", "cake-xeqm-tests",
        "-v", f"{ROOT}:{ROOT}", "-w", str(ROOT),
        "-v", "cake-pub-cache:/root/.pub-cache",
        "-v", f"{xdg}/{wl}:/tmp/xdg/{wl}",
        "-e", "XDG_RUNTIME_DIR=/tmp/xdg", "-e", f"WAYLAND_DISPLAY={wl}", "-e", "GDK_BACKEND=wayland",
        "-e", f"SUITE_DIR={suite}", "-e", "PLATFORM=linux", "-e", "REMOVE_DESKTOP_DATA=N",
        "-e", "RETRY_COUNT=0",
        IMAGE, "bash", "-c", inner,
    ]
    # files written as root inside the container -> back to the user (same as the build scripts)
    chown = ["docker", "run", "--rm", "-v", f"{ROOT}:/w", "alpine", "sh", "-c",
             f"chown -R {uid}:{gid} /w/build /w/.dart_tool /w/pubspec.lock 2>/dev/null; true"]
    return run, chown


def run_suite(suite: str):
    with lock:
        PROC["thread"] = threading.current_thread()
    try:
        _run_suite(suite)
    finally:
        with lock:
            if state["running"] and state["suite"] == suite:   # _run_suite died part-way
                state.update(running=False, exit_code=None, cancelled=True)
                PROC.update(p=None, cancelled=False)


def _run_suite(suite: str):
    name = Path(suite).stem
    LOGDIR.mkdir(parents=True, exist_ok=True)
    log_path = LOGDIR / f"test_{name}_{time.strftime('%Y%m%d_%H%M%S')}.log"
    with lock:
        state["log_path"] = str(log_path)
    if suite.endswith(".py"):
        # XEQM integration tests: plain Python on the host, driving the release app on this desktop
        run, chown = ["python3", "-u", str(ROOT / suite)], ["true"]
    else:
        run, chown = command_for(suite)
    code = None
    with open(log_path, "w") as log:
        log.write(f"[{time.strftime('%T')}] running {suite} in {IMAGE}\n")
        log.flush()
        env = dict(os.environ)
        if RUN_PASSWORD["value"]:
            env["XEQM_TEST_PASSWORD"] = RUN_PASSWORD["value"]
        if RUN_PASSWORD["dom"]:
            env["XEQM_TEST_DOM_PASSWORD"] = RUN_PASSWORD["dom"]
        if RUN_PASSWORD["tip"]:
            env["XEQM_TEST_TIP_PASSWORD"] = RUN_PASSWORD["tip"]
        try:
            proc = subprocess.Popen(run, stdout=log, stderr=subprocess.STDOUT, cwd=ROOT, env=env,
                                    start_new_session=True)
            with lock:
                PROC.update(p=proc, cancelled=False)
            code = proc.wait()
        except Exception as e:  # docker missing, etc.
            log.write(f"failed to start: {e}\n")
            code = 127
        cancelled = PROC["cancelled"]
        if cancelled:
            log.write(f"\n[{time.strftime('%T')}] CANCELLED from the test page\n")
        subprocess.call(chown, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        log.write(f"\n[{time.strftime('%T')}] EXIT CODE: {code}\n")
    with lock:
        state.update(running=False, exit_code=code, cancelled=cancelled)
        RUN_PASSWORD.update(value=None, dom=None, tip=None)
        PROC.update(p=None, cancelled=False)
    status = "cancelled" if cancelled else ("pass" if code == 0 else ("needs-funds" if code == 3 else "fail"))
    if status == "pass" and not suite.endswith(".py"):
        # Cake's funds suites pass even when wallets were empty: they log FUNDS_RESULT|<chain>|empty|...
        empty = empty_funded_chains(log_path)
        if empty:
            status = "needs-funds"
            with open(log_path, "a") as log:
                log.write(f"NEEDS FUNDS: no spendable balance on {', '.join(empty)} (top up the funded test wallets)\n")
    record_result(name, status, log_path)
    if TELEGRAM.exists():
        result = "CANCELLED" if cancelled else ("PASSED" if code == 0 else ("NEEDS FUNDS" if code == 3 else f"FAILED (exit {code})"))
        subprocess.call([str(TELEGRAM), f"cake-xeqm test {name}: {result} at {time.strftime('%H:%M')}"],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def empty_funded_chains(log_path):
    """Chains a Cake funds suite reported as empty: lines like 'FUNDS_RESULT|monero|empty|detail'."""
    chains = set()
    try:
        for line in Path(log_path).read_text(errors="replace").splitlines():
            if "FUNDS_RESULT|" not in line:
                continue
            parts = line[line.index("FUNDS_RESULT|"):].split("|")
            if len(parts) >= 3 and parts[2] == "empty":
                chains.add(parts[1])
    except OSError:
        pass
    return sorted(chains)


def run_queue(suites, password, dom_password=None, tip_password=None):
    for i, suite in enumerate(suites):
        with lock:
            if QUEUE["stop"]:
                break
            QUEUE["done"] = i
            RUN_PASSWORD["value"] = password if suite.endswith(".py") else None
            RUN_PASSWORD["dom"] = dom_password if suite.endswith(".py") else None
            RUN_PASSWORD["tip"] = tip_password if suite.endswith(".py") else None
            state.update(running=True, suite=suite, exit_code=None, cancelled=False,
                         started=time.time(), log_path=None)
        run_suite(suite)
    with lock:
        QUEUE.update(total=0, done=0, stop=False)


def cancel_run(proc, suite):
    """Stop the running test: its whole process group, and the test container for Cake suites.
    Apps a test launched itself (Cake, dom-wallet) run in their own sessions and stay open."""
    try:
        os.killpg(proc.pid, signal.SIGTERM)
    except ProcessLookupError:
        return
    if not suite.endswith(".py"):
        subprocess.call(["docker", "stop", "-t", "5", "cake-xeqm-tests"],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(50):
        if proc.poll() is not None:
            return
        time.sleep(0.1)
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass


def clear_stale_run():
    """Reset a run whose runner thread died without finishing (state says running, nobody is
    running it). A test whose process just exited is NOT stale: its thread is still recording
    the result, and treating that gap as stale used to record a passing run as "cancelled"."""
    with lock:
        t = PROC["thread"]
        stale = state["running"] and (t is None or not t.is_alive()) and \
            time.time() - (state.get("started") or 0) > 10
        if stale:
            state.update(running=False, exit_code=None, cancelled=True)
            PROC.update(p=None, cancelled=False)
            name = Path(state["suite"]).stem if state["suite"] else None
    if stale and name:
        record_result(name, "cancelled", state.get("log_path"))
    return stale


def tool_status():
    p = TOOL["p"]
    out = {"name": TOOL["name"], "key": TOOL.get("key"), "running": bool(p and p.poll() is None),
           "exit_code": (p.poll() if p else None), "cancelled": TOOL.get("cancelled", False), "log": ""}
    if TOOL["log"] and Path(TOOL["log"]).exists():
        out["log"] = "\n".join(Path(TOOL["log"]).read_text(errors="replace").splitlines()[-20:])
    return out


def status_json():
    clear_stale_run()
    with lock:
        s = dict(state)
    tail = ""
    if s["log_path"] and Path(s["log_path"]).exists():
        lines = Path(s["log_path"]).read_text(errors="replace").splitlines()
        tail = "\n".join(lines[-400:])
    with lock:
        q = dict(QUEUE)
    return {"running": s["running"], "suite": s["suite"], "exit_code": s["exit_code"],
            "queue": {"total": q["total"], "done": q["done"]},
            "cancelled": s.get("cancelled", False),
            "log": tail, "log_path": s["log_path"], "server": "paused" if PAUSED["value"] else "up",
            "tool": tool_status(),
            "socket_activated": bool(os.environ.get("LISTEN_FDS"))}


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass

    def _body(self):
        if not hasattr(self, "_json_body"):
            try:
                n = int(self.headers.get("Content-Length", "0"))
                self._json_body = json.loads(self.rfile.read(n) or b"{}")
            except (ValueError, json.JSONDecodeError):
                self._json_body = {}
        return self._json_body

    def do_GET(self):
        if self.path in ("/", "/test_suite.html"):
            return self._send(200, PAGE.read_bytes(), "text/html; charset=utf-8")
        if self.path == "/api/status":
            return self._send(200, status_json())
        if self.path == "/api/results":
            with lock:
                return self._send(200, load_results())
        if self.path.startswith("/api/log?f="):
            fname = self.path.split("=", 1)[1]
            f = LOGDIR / fname
            if not LOG_NAME.match(fname) or not f.is_file():
                return self._send(404, {"error": "no such log"})
            return self._send(200, f.read_bytes(), "text/plain; charset=utf-8")
        self._send(404, {"error": "not found"})

    def do_POST(self):
        if self.path not in ("/api/run", "/api/run-all", "/api/reset", "/api/stop", "/api/start",
                             "/api/clear-history", "/api/cancel", "/api/open-wallet", "/api/open-wallet/cancel"):
            return self._send(404, {"error": "not found"})
        # Same-origin only: a page on another site must not be able to start runs or clear results.
        origin = self.headers.get("Origin")
        if origin and origin not in (f"http://127.0.0.1:{self.server.server_port}",
                                     f"http://localhost:{self.server.server_port}"):
            return self._send(403, {"error": "cross-origin request refused"})
        if self.path == "/api/stop":
            force = self._body().get("force") is True
            with lock:
                running, proc, suite = state["running"], PROC["p"], state["suite"]
                if running and not force:
                    return self._send(409, {"error": f"{suite} is still running", "running": True})
                if running and proc is not None:
                    PROC["cancelled"] = True
                QUEUE["stop"] = True
            if running and proc is not None:
                cancel_run(proc, suite)   # force: cancel the test first (waits up to ~5 s)
            if os.environ.get("LISTEN_FDS"):
                # systemd keeps the port and relaunches the server on the next request
                self._send(200, {"stopping": True})
                threading.Thread(target=self.server.shutdown, daemon=True).start()
            else:
                # started by hand: nothing could restart it, so only pause (the page keeps working)
                PAUSED["value"] = True
                self._send(200, {"paused": True})
            return
        if self.path == "/api/cancel":
            with lock:
                proc = PROC["p"]
                if not state["running"] or proc is None:
                    return self._send(409, {"error": "no test is running"})
                PROC["cancelled"] = True
                QUEUE["stop"] = True
                suite = state["suite"]
            threading.Thread(target=cancel_run, args=(proc, suite), daemon=True).start()
            return self._send(200, {"cancelling": suite})
        if self.path == "/api/open-wallet/cancel":
            with lock:
                p = TOOL["p"]
                if not p or p.poll() is not None:
                    return self._send(409, {"error": "nothing is opening"})
                TOOL["cancelled"] = True
            try:
                os.killpg(p.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
            return self._send(200, {"cancelled": True})
        if self.path == "/api/open-wallet":
            which = self._body().get("wallet", "cake")
            if which not in ("cake", "gui"):
                return self._send(400, {"error": "unknown wallet"})
            password = self._body().get("password") or None
            login = self._body().get("login", True) is not False
            if login and not password:
                label = "Cake Wallet" if which == "cake" else "DOM-Dev-Wallet"
                return self._send(409, {"error": f"enter the {label} password at the top of the page"})
            with lock:
                if state["running"] or QUEUE["total"]:
                    return self._send(409, {"error": "a test is running; wait for it or cancel it first"})
                if TOOL["p"] and TOOL["p"].poll() is None:
                    return self._send(409, {"error": "already opening the wallet"})
                LOGDIR.mkdir(parents=True, exist_ok=True)
                script = "open_wallet.py" if which == "cake" else "open_gui_wallet.py"
                log_path = LOGDIR / f"{script[:-3]}_{time.strftime('%Y%m%d_%H%M%S')}.log"
                env = dict(os.environ)
                if password:
                    env.update(XEQM_TEST_PASSWORD=password, XEQM_TEST_DOM_PASSWORD=password)
                args = ["python3", "-u", str(ROOT / "test" / "integration" / script)] + ([] if login else ["--no-login"])
                TOOL.update(name=which, key=f"{which}-{'login' if login else 'nologin'}", log=str(log_path),
                            cancelled=False, p=subprocess.Popen(
                    args,
                    stdout=open(log_path, "w"), stderr=subprocess.STDOUT, cwd=ROOT, env=env,
                    start_new_session=True))
            return self._send(200, {"opening": True})
        if self.path == "/api/run-all":
            if PAUSED["value"]:
                return self._send(409, {"error": "the test server is stopped; press Start server"})
            req = self._body()
            password = req.get("password") or None
            allowed = json.loads(SUITES.read_text())
            queued, skipped = [], []
            for suite in req.get("suites", []):
                if suite not in allowed:
                    skipped.append({"suite": suite, "reason": "unknown"})
                elif Path(suite).stem in SPENDING and not self.server.allow_spend:
                    skipped.append({"suite": suite, "reason": "spends real coins (runner without --allow-spend)"})
                elif suite.endswith(".py") and not (password or os.environ.get("XEQM_TEST_PASSWORD")):
                    skipped.append({"suite": suite, "reason": "needs the XEQM wallet password"})
                else:
                    queued.append(suite)
            if not queued:
                return self._send(409, {"error": "nothing to run", "skipped": skipped})
            if any(not q.endswith(".py") for q in queued):
                problem = cpu_limit_problem()
                if problem:
                    return self._send(409, {"error": problem, "skipped": skipped})
            with lock:
                if state["running"] or QUEUE["total"]:
                    return self._send(409, {"error": f"{state['suite']} is still running"})
                QUEUE.update(total=len(queued), done=0, stop=False)
            threading.Thread(target=run_queue, args=(queued, password, req.get("dom_password") or None, req.get("tip_password") or None),
                             daemon=True).start()
            time.sleep(0.3)
            out = status_json()
            out.update(queued=len(queued), skipped=skipped)
            return self._send(200, out)
        if self.path == "/api/start":
            PAUSED["value"] = False
            clear_stale_run()
            return self._send(200, status_json())
        if self.path == "/api/reset":
            ids = self._body().get("ids")
            with lock:
                data = load_results()
                if isinstance(ids, list):
                    # one section (A or B) only: mark those tests "Not run"; others and history kept
                    for i in ids:
                        if isinstance(i, str) and i:
                            data["results"][i] = {"status": "none", "time": ""}
                else:
                    data.update(reset=True, results={})   # indicators only; history is kept
                save_results(data)
            return self._send(200, data)
        if self.path == "/api/clear-history":
            with lock:
                data = load_results()
                data.update(history_cleared=True, history={})   # log files on disk are kept
                save_results(data)
            return self._send(200, data)
        try:
            req = self._body()
            suite = req.get("suite", "")
            password = req.get("password") or None
        except (ValueError, json.JSONDecodeError):
            return self._send(400, {"error": "bad request"})
        if PAUSED["value"]:
            return self._send(409, {"error": "the test server is stopped; press Start server"})
        allowed = json.loads(SUITES.read_text())
        if suite not in allowed:
            return self._send(400, {"error": "unknown suite"})
        if Path(suite).stem in SPENDING and not self.server.allow_spend:
            return self._send(403, {"error": "this suite spends real coins; restart the runner with --allow-spend"})
        problem = None if suite.endswith(".py") else cpu_limit_problem()
        if suite.endswith(".py") and not (password or os.environ.get("XEQM_TEST_PASSWORD")):
            return self._send(409, {"error": "enter the XEQM wallet password at the top of the page"})
        if problem:
            return self._send(409, {"error": problem})
        with lock:
            if state["running"] or QUEUE["total"]:
                return self._send(409, {"error": f"{state['suite']} is still running"})
            LOGDIR.mkdir(parents=True, exist_ok=True)
            RUN_PASSWORD["value"] = password if suite.endswith(".py") else None
            RUN_PASSWORD["dom"] = (req.get("dom_password") or None) if suite.endswith(".py") else None
            RUN_PASSWORD["tip"] = (req.get("tip_password") or None) if suite.endswith(".py") else None
            state.update(running=True, suite=suite, exit_code=None, started=time.time(),
                         log_path=str(LOGDIR / f"test_{Path(suite).stem}_{time.strftime('%Y%m%d_%H%M%S')}.log"))
        # run_suite writes its own log; point status at it once created
        t = threading.Thread(target=self._start, args=(suite,), daemon=True)
        t.start()
        time.sleep(0.3)
        self._send(200, status_json())

    def _start(self, suite):
        name = Path(suite).stem
        before = set(LOGDIR.glob(f"test_{name}_*.log"))
        threading.Thread(target=run_suite, args=(suite,), daemon=True).start()
        for _ in range(50):
            new = set(LOGDIR.glob(f"test_{name}_*.log")) - before
            if new:
                with lock:
                    state["log_path"] = str(max(new))
                return
            time.sleep(0.1)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--allow-spend", action="store_true", help="allow suites that spend real coins")
    args = ap.parse_args()
    if not PAGE.exists() or not SUITES.exists():
        raise SystemExit("run python3 test/gen_test_suite_page.py first")
    if os.environ.get("LISTEN_FDS") == "1" and os.environ.get("LISTEN_PID") == str(os.getpid()):
        # started by systemd socket activation (test/install_test_server.sh): use the inherited socket
        srv = ThreadingHTTPServer(("127.0.0.1", args.port), Handler, bind_and_activate=False)
        srv.socket = socket.socket(fileno=3)
        srv.server_address = srv.socket.getsockname()
        srv.server_name, srv.server_port = "127.0.0.1", srv.server_address[1]
    else:
        srv = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    srv.allow_spend = args.allow_spend or os.environ.get("CAKE_TESTS_ALLOW_SPEND") == "1"
    print(f"Test runner: http://127.0.0.1:{args.port}  (spending suites {'ALLOWED' if args.allow_spend else 'blocked'})")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
