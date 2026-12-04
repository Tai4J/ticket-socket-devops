"""TCP server for the seat-booking system (A12, issue #23).

Run:  python server.py
      TICKET_HOST=0.0.0.0 TICKET_PORT=9000 python server.py

Protocol (one command per line, UTF-8; see docs/A12.md):
    LIST            -> OK, seat lines, then END
    SELECT <seat>   -> OK <seat> | ERR taken | ERR invalid
    QUIT            -> OK bye, then the server closes the connection

The design follows the Java version from the Information Networks project
(jacky1046202/information-networks-final-ticket-socket):
    SeatBook        ~ SeatStore          (seat state + lock, no networking)
    handle_command  ~ Dispatcher.handle  (one line in, one response out)
    session dict    ~ Session            (per-connection state)
    Handler         ~ ConnectionHandler  (one thread per client)

How to add a command (for #24, #25 and later work):
    1. write   def cmd_xxx(book, session, args): ... return "OK ..."
    2. add it to COMMANDS below.
    Raise CommandError("code") to send "ERR code" back.
"""

import logging
import os
import re
import socketserver
import string
import threading

import flags
import seating

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 9000
MAX_LINE_BYTES = 1024  # longer lines are rejected, so one client cannot eat memory
END_MARKER = "END"     # ends a multi-line response (LIST)

log = logging.getLogger("ticket.server")


class CommandError(Exception):
    """Raised by a command to send 'ERR <code>' back to the client."""

    def __init__(self, code):
        super().__init__(code)
        self.code = code


# --------------------------------------------------------------------------
# Seat state. No sockets here, so a future web entry point can reuse it.
# --------------------------------------------------------------------------

class SeatBook:
    """Seats for one show, kept in memory. Thread-safe.

    Rows are letters from A, columns are numbers from 1 ("A1" .. "E10").
    """

    SEAT_PATTERN = re.compile(r"^([A-Z])([1-9]\d*)$")

    def __init__(self, rows=5, cols=10):
        if not 1 <= rows <= 26 or cols < 1:
            raise ValueError("rows must be 1-26 and cols at least 1")
        self.seats = [f"{row}{col}"
                      for row in string.ascii_uppercase[:rows]
                      for col in range(1, cols + 1)]
        self._valid = set(self.seats)
        self._owner = {}               # seat -> user; only touch while holding _lock
        self._lock = threading.Lock()

    def normalize(self, raw):
        """Return the seat ID in upper case, or raise CommandError('invalid')."""
        seat = raw.strip().upper()
        if not self.SEAT_PATTERN.match(seat) or seat not in self._valid:
            raise CommandError("invalid")
        return seat

    def book(self, seat_raw, user):
        """Book one seat for user. Exactly one caller wins each seat.

        Checking "is it free?" and writing the owner happen inside the same
        lock. Otherwise two threads could both see the seat as free and both
        think they got it (check-then-act race).
        """
        seat = self.normalize(seat_raw)
        with self._lock:
            if seat in self._owner:
                raise CommandError("taken")
            self._owner[seat] = user
        return seat

    def sold(self):
        """Snapshot of sold seats in layout order, as {seat: user}."""
        with self._lock:
            owners = dict(self._owner)
        return {seat: owners[seat] for seat in self.seats if seat in owners}


# --------------------------------------------------------------------------
# Commands. Each one gets (book, session, args) and returns the response text.
# --------------------------------------------------------------------------

def current_user(session):
    """Who is sending this command. Until LOGIN exists (#24) every connection
    is a guest named after its address, so the lock can still be tested."""
    return session.get("user") or session["guest_id"]


def cmd_list(book, session, args):
    user = current_user(session)
    sold = book.sold()
    if flags.is_enabled(seating.SEAT_MAP_FLAG, user, session.get("flag_config")):
        body = seating.render_seat_map(book.seats, sold)
    else:
        # The list view has no "sold" marker, so show only free seats.
        free = [seat for seat in book.seats if seat not in sold]
        body = seating.render_seat_list(free)
    return "\n".join(["OK", body, END_MARKER]) if body else "\n".join(["OK", END_MARKER])


def cmd_select(book, session, args):
    # Order of checks (agreed in PR #28 review):
    #   1. login required (#24)  2. rate limit (#25)  3. arguments  4. booking
    if len(args) != 1:
        raise CommandError("invalid")
    seat = book.book(args[0], current_user(session))
    return f"OK {seat}"


def cmd_quit(book, session, args):
    session["closing"] = True
    return "OK bye"


COMMANDS = {
    "LIST": cmd_list,
    "SELECT": cmd_select,
    "QUIT": cmd_quit,
}


def handle_command(book, session, line):
    """Handle one request line and return the response (no trailing newline)."""
    parts = line.split()
    if not parts:
        return "ERR empty"
    name, args = parts[0].upper(), parts[1:]
    command = COMMANDS.get(name)
    if command is None:
        return "ERR unknown command"
    try:
        return command(book, session, args)
    except CommandError as err:
        return f"ERR {err.code}"
    except Exception:
        # A bug in one command must not kill the connection without a reply.
        # The client gets ERR internal; the traceback goes to the server log.
        log.exception("command %s failed", name)
        return "ERR internal"


# --------------------------------------------------------------------------
# Networking. One thread per client (socketserver.ThreadingTCPServer).
# --------------------------------------------------------------------------

class Handler(socketserver.StreamRequestHandler):
    def handle(self):
        host, port = self.client_address[:2]
        session = {"user": None, "guest_id": f"guest@{host}:{port}", "closing": False}
        while not session["closing"]:
            # Read one byte more than allowed (plus room for \r\n), so we can
            # tell "exactly at the limit" from "too long".
            raw = self.rfile.readline(MAX_LINE_BYTES + 3)
            if not raw:
                break                                   # client disconnected
            if len(raw.rstrip(b"\r\n")) > MAX_LINE_BYTES:
                self.send("ERR line too long")
                break
            line = raw.decode("utf-8", errors="replace").strip()
            self.send(handle_command(self.server.book, session, line))

    def send(self, text):
        try:
            self.wfile.write((text + "\n").encode("utf-8"))
        except OSError:
            pass                                        # client already gone


class TicketServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True     # Ctrl+C does not wait for open connections

    def __init__(self, address, book=None):
        super().__init__(address, Handler)
        self.book = book or SeatBook()


def address_from_env():
    host = os.environ.get("TICKET_HOST", DEFAULT_HOST)
    port = int(os.environ.get("TICKET_PORT", DEFAULT_PORT))
    return host, port


def main():
    address = address_from_env()
    with TicketServer(address) as server:
        print(f"Ticket server listening on {address[0]}:{address[1]} (Ctrl+C to stop)")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print("\nServer stopped")


if __name__ == "__main__":
    main()
