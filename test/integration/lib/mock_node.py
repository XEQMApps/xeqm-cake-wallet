"""A mock XEQM node for testing how Cake behaves when its node misbehaves.

Cake connects to it like any XEQM node (e.g. 127.0.0.1:19232). It passes traffic through to a real
node, or fails in a chosen way, and the mode can be switched while Cake is connected:

  proxy    pass everything through to the upstream node (a healthy node)
  silent   accept connections, never answer (a frozen node, or a firewall dropping packets)
  refuse   no listener: connections are refused at once (a crashed node)
  slow     pass through, but hold each answer for --delay seconds (an overloaded node)
  flaky    each connection at random: passed through, silent, or cut (an unstable link)

Switching to silent also freezes connections already open, as a real outage does.

Run it as a background process with an HTTP control port:
    python3 -m lib.mock_node --port 19232 --control 19233 --upstream pn-2.xeqmlabs.com:9232 --mode proxy
    curl 127.0.0.1:19233/mode/silent      # switch mode
    curl 127.0.0.1:19233/status           # {"mode": ..., "connections": ..., ...}
or in-process from a test:  node = MockNode(...); node.start(); node.set_mode("silent"); node.stop()
"""
import argparse
import json
import random
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

MODES = ("proxy", "silent", "refuse", "slow", "flaky")


class MockNode:
    def __init__(self, port=19232, upstream="pn-2.xeqmlabs.com:9232", mode="proxy", delay=20.0,
                 host="127.0.0.1"):
        self.host, self.port = host, port
        uh, up = upstream.rsplit(":", 1)
        self.upstream = (uh, int(up))
        self.mode = mode
        self.delay = delay
        self._lock = threading.Lock()
        self._listener = None
        self._stop = threading.Event()
        self._conns = set()          # open (client, upstream) socket pairs
        self.stats = {"accepted": 0, "proxied": 0, "silenced": 0, "cut": 0}

    # ---- control ----
    def start(self):
        if self.mode != "refuse":
            self._listen()
        return self

    def stop(self):
        self._stop.set()
        self._close_listener()
        self._close_all()

    def set_mode(self, mode):
        if mode not in MODES:
            raise ValueError(f"mode must be one of {MODES}")
        with self._lock:
            old, self.mode = self.mode, mode
        if mode == "refuse":
            self._close_listener()
            self._close_all()            # a crashed node drops its connections too
        elif self._listener is None:
            self._listen()
        if mode == "silent" and old != "silent":
            self._close_all(abort=False)  # freeze open connections: stop relaying, keep them open
        return old

    def status(self):
        return {"mode": self.mode, "port": self.port, "upstream": "%s:%d" % self.upstream,
                "listening": self._listener is not None, "open_connections": len(self._conns),
                **self.stats}

    # ---- listener ----
    def _listen(self):
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind((self.host, self.port))
        s.listen(64)
        self._listener = s
        threading.Thread(target=self._accept_loop, args=(s,), daemon=True).start()

    def _close_listener(self):
        s, self._listener = self._listener, None
        if s:
            # shutdown() first: close() alone neither wakes the thread blocked in accept() nor
            # stops the kernel accepting, so connections would still succeed.
            for f in (lambda: s.shutdown(socket.SHUT_RDWR), s.close):
                try:
                    f()
                except OSError:
                    pass

    def _accept_loop(self, s):
        while not self._stop.is_set() and self._listener is s:
            try:
                client, _ = s.accept()
            except OSError:
                return
            self.stats["accepted"] += 1
            threading.Thread(target=self._handle, args=(client,), daemon=True).start()

    # ---- connections ----
    def _handle(self, client):
        mode = self.mode
        if mode == "flaky":
            mode = random.choice(("proxy", "proxy", "silent", "cut"))
        if mode == "cut":
            self.stats["cut"] += 1
            client.close()
            return
        if mode == "silent":
            self._hold(client)
            return
        try:
            upstream = socket.create_connection(self.upstream, timeout=10)
            upstream.settimeout(None)
        except OSError:
            self._hold(client)           # upstream unreachable: behave like a silent node
            return
        self.stats["proxied"] += 1
        pair = (client, upstream)
        self._conns.add(pair)
        delay = self.delay if mode == "slow" else 0.0
        threading.Thread(target=self._relay, args=(client, upstream, pair, 0.0), daemon=True).start()
        threading.Thread(target=self._relay, args=(upstream, client, pair, delay), daemon=True).start()

    def _hold(self, client):
        """Silent: read and discard whatever comes, never answer, until the client gives up."""
        self.stats["silenced"] += 1
        try:
            client.settimeout(1.0)
            while not self._stop.is_set():
                try:
                    if not client.recv(65536):
                        break
                except socket.timeout:
                    continue
        except OSError:
            pass
        finally:
            try:
                client.close()
            except OSError:
                pass

    def _relay(self, src, dst, pair, delay):
        try:
            while not self._stop.is_set():
                data = src.recv(65536)
                if not data:
                    break
                if delay:
                    time.sleep(delay)
                # Gone silent meanwhile: swallow instead of relaying (connection stays open)
                while self.mode == "silent" and not self._stop.is_set():
                    time.sleep(0.5)
                if self._stop.is_set():
                    break
                dst.sendall(data)
        except OSError:
            pass
        finally:
            if self.mode != "silent":
                self._close_pair(pair)

    def _close_pair(self, pair):
        self._conns.discard(pair)
        for sock in pair:
            try:
                sock.close()
            except OSError:
                pass

    def _close_all(self, abort=True):
        if not abort:
            return                       # silent: relays block in _relay until the mode changes
        for pair in list(self._conns):
            self._close_pair(pair)


CAKE_DIR = "/home/clinebox/.config/cake_wallet"
XEQM_TYPE_RAW = 20
PREF_KEY = "flutter.current_node_id_xeqm"


def point_cake_at(uri, backup_dir=None):
    """Make `uri` Cake's current XEQM node. Cake must be closed (it holds both files open).
    Adds a Node row if there is none for `uri`. Backs up cake.db and the preferences first.
    Returns the previous node id, for restore_cake_node()."""
    import os
    import shutil
    import sqlite3
    import subprocess
    if subprocess.run(["pgrep", "-x", "cake_wallet"], capture_output=True).returncode == 0:
        raise RuntimeError("close Cake first: it keeps cake.db and its preferences open")
    prefs = os.path.join(CAKE_DIR, "_local_share", "shared_preferences.json")
    if backup_dir:
        os.makedirs(backup_dir, exist_ok=True)
        stamp = time.strftime("%Y%m%d_%H%M%S")
        shutil.copy2(os.path.join(CAKE_DIR, "cake.db"), os.path.join(backup_dir, f"cake.db.{stamp}"))
        shutil.copy2(prefs, os.path.join(backup_dir, f"shared_preferences.json.{stamp}"))
    con = sqlite3.connect(os.path.join(CAKE_DIR, "cake.db"))
    row = con.execute("select NodeId from Node where typeRaw=? and uri=?", (XEQM_TYPE_RAW, uri)).fetchone()
    if row:
        node_id = row[0]
    else:
        cur = con.execute("insert into Node (uri, path, isPow, useSSL, typeRaw, trusted, label) "
                          "values (?, '', 0, 0, ?, 0, 'Mock node (tests)')", (uri, XEQM_TYPE_RAW))
        node_id = cur.lastrowid
        con.commit()
    con.close()
    with open(prefs) as fh:
        data = json.load(fh)
    previous = data.get(PREF_KEY)
    data[PREF_KEY] = node_id
    with open(prefs + ".tmp", "w") as fh:
        json.dump(data, fh)
    os.replace(prefs + ".tmp", prefs)
    return previous


def restore_cake_node(previous_id):
    """Undo point_cake_at(): select the previous XEQM node again (Cake must be closed)."""
    import os
    prefs = os.path.join(CAKE_DIR, "_local_share", "shared_preferences.json")
    with open(prefs) as fh:
        data = json.load(fh)
    data[PREF_KEY] = previous_id
    with open(prefs + ".tmp", "w") as fh:
        json.dump(data, fh)
    os.replace(prefs + ".tmp", prefs)


def serve_control(node, port):
    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            parts = self.path.strip("/").split("/")
            try:
                if parts[0] == "mode" and len(parts) == 2:
                    old = node.set_mode(parts[1])
                    body = {"ok": True, "from": old, **node.status()}
                elif parts[0] == "status":
                    body = node.status()
                else:
                    raise ValueError("use /status or /mode/<%s>" % "|".join(MODES))
                code = 200
            except Exception as e:  # noqa: BLE001
                body, code = {"ok": False, "error": str(e)}, 400
            data = json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *_):
            pass
    srv = ThreadingHTTPServer(("127.0.0.1", port), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", type=int, default=19232)
    ap.add_argument("--control", type=int, default=19233)
    ap.add_argument("--upstream", default="pn-2.xeqmlabs.com:9232")
    ap.add_argument("--mode", choices=MODES, default="proxy")
    ap.add_argument("--delay", type=float, default=20.0, help="seconds per answer in slow mode")
    a = ap.parse_args()
    node = MockNode(a.port, a.upstream, a.mode, a.delay).start()
    serve_control(node, a.control)
    print(f"mock XEQM node on 127.0.0.1:{a.port} ({a.mode}, upstream {a.upstream}); "
          f"control on 127.0.0.1:{a.control}", flush=True)
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        node.stop()


if __name__ == "__main__":
    main()
