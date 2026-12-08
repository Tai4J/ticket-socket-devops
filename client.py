"""Text menu client for the ticket server (#26).

Run the server first, then one client per terminal:

    python server.py
    python client.py                 # 127.0.0.1:9000
    python client.py --port 9100     # or TICKET_HOST / TICKET_PORT

The client only sends commands and shows what the server answers. The server
decides who is logged in, who may run SOLD and who gets a seat, so nothing
here can be trusted for permissions or seat state.
"""

import argparse
import getpass
import os
import socket
import sys

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 9000
DEFAULT_TIMEOUT = 5.0          # seconds to wait for a reply before giving up
MAX_LINE_BYTES = 1024          # server limit; we count the newline too, so
                               # lines fit both the old and the new server rule
END_MARKER = "END"
MULTI_LINE_COMMANDS = {"LIST", "SOLD"}   # "OK", body lines, then "END"

# Server error codes (the text after "ERR ") turned into messages for the user.
ERROR_MESSAGES = {
    "taken": "Seat already taken, please pick another seat",
    "invalid": "Invalid seat, enter a seat like A3 (A1 to E10)",
    "login required": "Please log in first (menu 1)",
    "auth": "Wrong username or password",
    "forbidden": "Permission denied: only admins can use this",
    "rate limited": "Too many requests, please wait a few seconds and try again",
    "unknown command": "The server does not support this command yet",
    "empty": "No command entered",
    "line too long": "Input too long, the server closed the connection",
    "internal": "Internal server error, please try again; if it keeps happening, tell the staff",
}

MENU = """
========== Ticket Booking ==========
  1. Log in
  2. View seats
  3. Select a seat
  4. Sold seats (admin)
  5. Quit
===================================="""


class ServerClosed(Exception):
    """The server closed the connection (or stopped answering mid-reply)."""


class LineTooLong(ValueError):
    """The command would be rejected by the server, so it was not sent."""


class Connection:
    """One TCP connection to the server, read and written line by line."""

    def __init__(self, sock):
        self.sock = sock
        self.stream = sock.makefile("rw", encoding="utf-8", newline="\n")

    @classmethod
    def open(cls, host, port, timeout=DEFAULT_TIMEOUT):
        sock = socket.create_connection((host, port), timeout=timeout)
        return cls(sock)

    def write_line(self, line):
        try:
            self.stream.write(line + "\n")
            self.stream.flush()
        except ConnectionError as err:          # reset, aborted, broken pipe
            raise ServerClosed("server closed the connection") from err

    def read_line(self):
        try:
            raw = self.stream.readline()
        except ConnectionError as err:
            raise ServerClosed("server closed the connection") from err
        if not raw:
            raise ServerClosed("server closed the connection")
        return raw.rstrip("\r\n")

    def close(self):
        for thing in (self.stream, self.sock):
            try:
                thing.close()
            except OSError:
                pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


def send_command(conn, line):
    """Send one command and return the reply as a list of lines.

    Single-line replies come back as one item, e.g. ["OK A3"] or ["ERR taken"].
    For LIST and SOLD an "OK" reply is followed by body lines and "END"; the
    whole thing is returned, e.g. ["OK", "Seat: A1", "END"]. Body lines may be
    blank (the seat map has one before the legend).

    Raises ValueError for a line with a line break (it would turn into two
    commands), LineTooLong for a line the server would reject, and
    ServerClosed if the connection ends before the reply is complete.
    """
    if "\n" in line or "\r" in line:
        raise ValueError("a command must be a single line")
    if len(line.encode("utf-8")) + 1 > MAX_LINE_BYTES:
        raise LineTooLong(f"command is longer than {MAX_LINE_BYTES - 1} bytes")

    conn.write_line(line)
    first = conn.read_line()
    lines = [first]
    command = line.split(maxsplit=1)[0].upper() if line.strip() else ""
    if first == "OK" and command in MULTI_LINE_COMMANDS:
        while True:
            body = conn.read_line()          # ServerClosed if END never comes
            lines.append(body)
            if body == END_MARKER:
                break
    return lines


def body_of(reply):
    """The lines between "OK" and "END" of a multi-line reply."""
    if len(reply) >= 2 and reply[0] == "OK" and reply[-1] == END_MARKER:
        return reply[1:-1]
    return []


def is_ok(reply_line):
    """True for 'OK' and 'OK <detail>' (but not e.g. 'OKAY')."""
    return reply_line == "OK" or reply_line.startswith("OK ")


def error_code(reply_line):
    """'ERR rate limited' -> 'rate limited'; None if the line is not an error."""
    if reply_line == "ERR":
        return ""
    if reply_line.startswith("ERR "):
        return reply_line[4:].strip()
    return None


def describe_error(reply_line):
    """Turn an 'ERR ...' line into a message for the user."""
    code = error_code(reply_line)
    if code is None:
        return f"Unrecognized server reply: {reply_line}"
    return ERROR_MESSAGES.get(code, f"Server error: {code or '(no details)'}")


def resolve_address(host=None, port=None, env=None):
    """(host, port): --host / --port win; only values not given on the
    command line come from TICKET_HOST / TICKET_PORT.

    A bad TICKET_PORT therefore does not block a valid --port.
    """
    env = os.environ if env is None else env
    host = host or env.get("TICKET_HOST", DEFAULT_HOST)
    if port is None:
        port = env.get("TICKET_PORT", str(DEFAULT_PORT))
    return host, parse_port(port)


def address_from_env(env=None):
    """(host, port) from TICKET_HOST / TICKET_PORT, same rules as server.py."""
    return resolve_address(env=env)


def parse_port(text):
    try:
        port = int(text)
    except (TypeError, ValueError):
        raise ValueError(f"port must be a number, got {text!r}") from None
    if not 1 <= port <= 65535:
        raise ValueError(f"port must be between 1 and 65535, got {port}")
    return port


def read_password(prompt):
    """Hidden typing in a terminal; plain input() when stdin is piped.

    On Windows getpass reads the keyboard directly and ignores piped stdin,
    which would hang scripted runs.
    """
    if sys.stdin is not None and sys.stdin.isatty():
        return getpass.getpass(prompt)
    return input(prompt)


class Menu:
    """The numbered menu. Input, output and sending are injectable for tests."""

    def __init__(self, conn, input_func=input, output=print,
                 password_func=read_password, send=send_command):
        self.conn = conn
        self.input = input_func
        self.output = output
        self.password = password_func
        self.send = send
        self.user = None            # only what the server confirmed, for display
        self.actions = {
            "1": self.login,
            "2": self.show_seats,
            "3": self.select_seat,
            "4": self.show_sold,
            "5": self.quit,
        }

    def run(self):
        """Loop until the user quits. Returns True if the session ended normally."""
        while True:
            self.output(MENU)
            self.output(f"Current user: {self.user or 'guest (not logged in)'}")
            try:
                choice = self.input("Choose 1-5: ").strip()
            except (EOFError, KeyboardInterrupt):
                self.output("")
                return self.quit()
            action = self.actions.get(choice)
            if action is None:
                self.output("Invalid option, enter 1 to 5")
                continue
            try:
                done = action()
            except (EOFError, KeyboardInterrupt):
                self.output("\nCancelled")
                continue
            if done:
                return True

    def ask(self, prompt):
        return self.input(prompt).strip()

    def request(self, line):
        """Send a command; show the error message and return None on ERR."""
        try:
            reply = self.send(self.conn, line)
        except LineTooLong:
            self.output("Input too long, please try again")
            return None
        if error_code(reply[0]) is not None:
            self.output(describe_error(reply[0]))
            return None
        if not is_ok(reply[0]):
            # Not our protocol: maybe another program is listening on this port.
            self.output(f"Unrecognized server reply: {reply[0][:80]} (check that this is server.py)")
            return None
        return reply

    # ----- menu items (return True to end the session) -----

    def login(self):
        user = self.ask("Username: ")
        password = self.password("Password: ")
        if not user or not password:
            self.output("Username and password cannot be blank")
            return False
        if any(ch.isspace() for ch in user + password):
            self.output("Username and password cannot contain spaces")
            return False
        reply = self.request(f"LOGIN {user} {password}")
        if reply is None:
            return False
        confirmed = reply[0][3:].strip() if reply[0].startswith("OK ") else user
        self.user = confirmed
        self.output(f"Logged in as {confirmed}")
        return False

    def show_seats(self):
        reply = self.request("LIST")
        if reply is None:
            return False
        body = body_of(reply)
        if not body:
            self.output("No seats available")
            return False
        self.output("")
        for line in body:
            self.output(line)
        return False

    def select_seat(self):
        seat = self.ask("Seat you want (e.g. A3): ")
        if not seat:
            self.output("Please enter a seat")
            return False
        reply = self.request(f"SELECT {seat}")
        if reply is None:
            return False
        got = reply[0][3:].strip() if reply[0].startswith("OK ") else seat.upper()
        self.output(f"Seat booked: {got}")
        return False

    def show_sold(self):
        reply = self.request("SOLD")
        if reply is None:
            return False
        body = body_of(reply)
        if not body:
            self.output("No tickets sold yet")
            return False
        self.output("")
        for line in body:
            self.output(line)
        return False

    def quit(self):
        try:
            self.send(self.conn, "QUIT")
        except (ServerClosed, OSError):
            pass                     # leaving anyway
        self.output("Goodbye!")
        return True


def build_parser():
    parser = argparse.ArgumentParser(description="Ticket server text client")
    parser.add_argument("--host", help=f"server host (default TICKET_HOST or {DEFAULT_HOST})")
    parser.add_argument("--port", help=f"server port (default TICKET_PORT or {DEFAULT_PORT})")
    return parser


def main(argv=None, input_func=input, output=print, password_func=read_password):
    args = build_parser().parse_args(argv)
    try:
        host, port = resolve_address(args.host, args.port)
    except ValueError as err:
        output(f"Config error: {err}")
        return 2

    try:
        conn = Connection.open(host, port)
    except OSError:
        output(f"Cannot connect to the server at {host}:{port}. Start it with python server.py, then check the host and port")
        return 1

    output(f"Connected to {host}:{port}")
    with conn:
        menu = Menu(conn, input_func=input_func, output=output, password_func=password_func)
        try:
            menu.run()
        except ServerClosed:
            output("The server closed the connection, please restart the client")
            return 1
        except OSError:
            output("Lost the connection to the server (timeout or reset), please restart the client")
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
