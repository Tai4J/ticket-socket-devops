"""Web UI for the ticket-socket server (no changes to the original code).

A small bridge: the browser talks HTTP to this program, and this program
talks to server.py over the same TCP text protocol that client.py uses.
Every browser window gets its own TCP connection, so each window can log in
as a different user. Python standard library only.

Run (the ticket server must already be running):
    python web_ui.py                       # connects to 127.0.0.1:9100
    python web_ui.py --port 9000           # ticket server on another port
Then open http://127.0.0.1:8080 in the browser.
"""

import argparse
import json
import os
import socket
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
MULTI_LINE = {"LIST", "SOLD"}
TICKET_ADDR = ("127.0.0.1", 9100)

_sessions = {}            # session id -> Connection
_sessions_lock = threading.Lock()


class Connection:
    """One TCP connection to the ticket server, used by one browser window."""

    def __init__(self, addr):
        self.sock = socket.create_connection(addr, timeout=5)
        self.rfile = self.sock.makefile("r", encoding="utf-8", newline="\n")
        self.lock = threading.Lock()

    def ask(self, line):
        """Send one command and return the reply lines."""
        with self.lock:
            self.sock.sendall((line + "\n").encode("utf-8"))
            first = self.rfile.readline()
            if not first:
                raise ConnectionError("server closed the connection")
            reply = [first.rstrip("\r\n")]
            name = line.split()[0].upper() if line.split() else ""
            if name in MULTI_LINE and reply[0] == "OK":
                while True:
                    nxt = self.rfile.readline()
                    if not nxt:
                        raise ConnectionError("server closed the connection")
                    nxt = nxt.rstrip("\r\n")
                    if nxt == "END":
                        break
                    reply.append(nxt)
            return reply

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass


def get_connection(sid):
    with _sessions_lock:
        conn = _sessions.get(sid)
        if conn is None:
            conn = Connection(TICKET_ADDR)
            _sessions[sid] = conn
        return conn


def drop_connection(sid):
    with _sessions_lock:
        conn = _sessions.pop(sid, None)
    if conn:
        conn.close()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):   # keep the terminal quiet
        pass

    def _send(self, code, body, ctype="application/json; charset=utf-8"):
        data = body if isinstance(body, bytes) else body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path in ("/", "/index.html"):
            self._send(200, (HERE / "index.html").read_bytes(), "text/html; charset=utf-8")
        else:
            self._send(404, json.dumps({"error": "not found"}))

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        try:
            body = json.loads(self.rfile.read(length) or b"{}")
        except ValueError:
            return self._send(400, json.dumps({"error": "bad json"}))
        sid = str(body.get("sid", ""))[:64]
        if not sid:
            return self._send(400, json.dumps({"error": "missing sid"}))

        if self.path == "/api/close":
            drop_connection(sid)
            return self._send(200, json.dumps({"ok": True}))

        if self.path == "/api/cmd":
            line = str(body.get("line", ""))
            if "\n" in line or "\r" in line:
                return self._send(400, json.dumps({"error": "bad line"}))
            try:
                reply = get_connection(sid).ask(line)
            except (OSError, ConnectionError) as err:
                drop_connection(sid)
                return self._send(502, json.dumps({
                    "error": f"Cannot reach the ticket server at {TICKET_ADDR[0]}:{TICKET_ADDR[1]} ({err})"}))
            return self._send(200, json.dumps({"lines": reply}))

        self._send(404, json.dumps({"error": "not found"}))


def main():
    global TICKET_ADDR
    p = argparse.ArgumentParser(description="Web UI bridge for ticket-socket")
    p.add_argument("--host", default=os.environ.get("TICKET_HOST", "127.0.0.1"),
                   help="ticket server host (default 127.0.0.1)")
    p.add_argument("--port", type=int, default=int(os.environ.get("TICKET_PORT", 9100)),
                   help="ticket server port (default TICKET_PORT or 9100)")
    p.add_argument("--web-port", type=int, default=8080, help="web UI port (default 8080)")
    p.add_argument("--no-browser", action="store_true", help="do not open the browser")
    args = p.parse_args()
    TICKET_ADDR = (args.host, args.port)

    httpd = ThreadingHTTPServer(("127.0.0.1", args.web_port), Handler)
    url = f"http://127.0.0.1:{args.web_port}"
    print(f"Web UI: {url}  ->  ticket server {args.host}:{args.port}")
    print("Open the URL in two browser windows to log in as two users. Ctrl+C to stop.")
    if not args.no_browser:
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
