import os
import socket
import threading
import unittest
from unittest import mock

import server
from ratelimit import RateLimiter
from server import CommandError, SeatBook, handle_command


def new_session(name="guest@test", user=None):
    return {"user": user, "guest_id": name, "closing": False}


def logged_in_session(user="alice", name="guest@test"):
    # Since #24, SELECT needs a logged-in user. alice and bob are in users.json.
    return new_session(name, user=user)


class SeatBookTest(unittest.TestCase):
    def setUp(self):
        self.book = SeatBook(rows=2, cols=3)   # A1-A3, B1-B3

    def test_layout(self):
        self.assertEqual(self.book.seats, ["A1", "A2", "A3", "B1", "B2", "B3"])

    def test_book_free_seat(self):
        self.assertEqual(self.book.book("A1", "alice"), "A1")
        self.assertEqual(self.book.sold(), {"A1": "alice"})

    def test_lower_case_and_spaces_are_normalized(self):
        self.assertEqual(self.book.book(" b2 ", "alice"), "B2")

    def test_same_seat_twice_is_taken(self):
        self.book.book("A1", "alice")
        with self.assertRaises(CommandError) as ctx:
            self.book.book("A1", "bob")
        self.assertEqual(ctx.exception.code, "taken")
        self.assertEqual(self.book.sold(), {"A1": "alice"})   # alice keeps it

    def test_invalid_seats(self):
        for raw in ["", "A0", "A01", "A4", "C1", "1A", "AA1", "A-1", "A1;B1"]:
            with self.subTest(raw=raw):
                with self.assertRaises(CommandError) as ctx:
                    self.book.book(raw, "alice")
                self.assertEqual(ctx.exception.code, "invalid")
        self.assertEqual(self.book.sold(), {})

    def test_sold_is_in_layout_order(self):
        for seat in ["B3", "A2", "B1"]:
            self.book.book(seat, "alice")
        self.assertEqual(list(self.book.sold()), ["A2", "B1", "B3"])

    def test_bad_layout_rejected(self):
        with self.assertRaises(ValueError):
            SeatBook(rows=0, cols=5)
        with self.assertRaises(ValueError):
            SeatBook(rows=27, cols=5)

    def test_many_threads_same_seat_exactly_one_wins(self):
        threads_count = 50
        start = threading.Barrier(threads_count)
        results = []
        results_lock = threading.Lock()

        def grab(user):
            start.wait()   # release every thread at the same moment
            try:
                self.book.book("A1", user)
                outcome = "OK"
            except CommandError as err:
                outcome = err.code
            with results_lock:
                results.append((user, outcome))

        threads = [threading.Thread(target=grab, args=(f"u{i}",)) for i in range(threads_count)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=5)

        winners = [user for user, outcome in results if outcome == "OK"]
        self.assertEqual(len(results), threads_count)
        self.assertEqual(len(winners), 1)
        self.assertEqual(results.count((winners[0], "OK")), 1)
        self.assertTrue(all(o == "taken" for u, o in results if u != winners[0]))
        self.assertEqual(self.book.sold(), {"A1": winners[0]})


class HandleCommandTest(unittest.TestCase):
    def setUp(self):
        self.book = SeatBook(rows=1, cols=3)   # A1-A3
        self.session = logged_in_session("alice")
        # Each test gets its own SELECT rate limiter (#25), so SELECTs in
        # earlier tests do not count against this one
        limiter = mock.patch.object(server, "SELECT_LIMITER", RateLimiter(1000, 60))
        limiter.start()
        self.addCleanup(limiter.stop)

    def run_cmd(self, line, session=None):
        return handle_command(self.book, session or self.session, line)

    def test_select_ok_then_taken(self):
        self.assertEqual(self.run_cmd("SELECT A1"), "OK A1")
        other = logged_in_session("bob", "guest@other")
        self.assertEqual(self.run_cmd("SELECT A1", other), "ERR taken")

    def test_select_uses_logged_in_user_as_owner(self):
        # Before #24 the owner was the guest ID; now it is the logged-in user
        self.run_cmd("SELECT A2")
        self.assertEqual(self.book.sold(), {"A2": "alice"})

    def test_select_bad_arguments(self):
        self.assertEqual(self.run_cmd("SELECT"), "ERR invalid")
        self.assertEqual(self.run_cmd("SELECT A1 A2"), "ERR invalid")
        self.assertEqual(self.run_cmd("SELECT Z9"), "ERR invalid")

    def test_command_name_is_case_insensitive(self):
        self.assertEqual(self.run_cmd("select a3"), "OK A3")

    def test_unknown_and_empty(self):
        self.assertEqual(self.run_cmd("DANCE"), "ERR unknown command")
        self.assertEqual(self.run_cmd("   "), "ERR empty")

    def test_quit_marks_session_closing(self):
        self.assertEqual(self.run_cmd("QUIT"), "OK bye")
        self.assertTrue(self.session["closing"])

    def test_list_map_view_shows_sold_seat(self):
        self.run_cmd("SELECT A2")
        with mock.patch.object(server.flags, "is_enabled", return_value=True):
            lines = self.run_cmd("LIST").split("\n")
        self.assertEqual(lines[0], "OK")
        self.assertEqual(lines[-1], "END")
        self.assertIn(server.seating.SOLD_CELL, "\n".join(lines))

    def test_list_text_view_shows_only_free_seats(self):
        self.run_cmd("SELECT A2")
        with mock.patch.object(server.flags, "is_enabled", return_value=False):
            lines = self.run_cmd("LIST").split("\n")
        self.assertEqual(lines, ["OK", "Seat: A1", "Seat: A3", "END"])

    def test_list_when_sold_out(self):
        for seat in ["A1", "A2", "A3"]:
            self.run_cmd(f"SELECT {seat}")
        with mock.patch.object(server.flags, "is_enabled", return_value=False):
            self.assertEqual(self.run_cmd("LIST"), "OK\nEND")


class AddressFromEnvTest(unittest.TestCase):
    def test_defaults(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(server.address_from_env(), ("127.0.0.1", 9000))

    def test_from_env(self):
        env = {"TICKET_HOST": "0.0.0.0", "TICKET_PORT": "9100"}
        with mock.patch.dict(os.environ, env, clear=True):
            self.assertEqual(server.address_from_env(), ("0.0.0.0", 9100))


class ServerSmokeTest(unittest.TestCase):
    """One real TCP round trip. Full multi-client tests are in #27."""

    def setUp(self):
        # Each test gets its own SELECT rate limiter (#25), so SELECTs in
        # earlier tests do not count against this one
        limiter = mock.patch.object(server, "SELECT_LIMITER", RateLimiter(1000, 60))
        limiter.start()
        self.addCleanup(limiter.stop)

    def test_select_and_quit_over_tcp(self):
        srv = server.TicketServer(("127.0.0.1", 0), SeatBook(rows=1, cols=2))
        thread = threading.Thread(target=srv.serve_forever, daemon=True)
        thread.start()
        try:
            with socket.create_connection(srv.server_address, timeout=5) as conn, \
                    mock.patch.object(server.authz, "verify_login", return_value=True):
                # Password checks are tested in test_login.py; here we only
                # need a logged-in connection
                f = conn.makefile("rw", encoding="utf-8", newline="\n")
                f.write("LOGIN alice x\n"); f.flush()
                self.assertEqual(f.readline().strip(), "OK alice")
                f.write("SELECT A1\n"); f.flush()
                self.assertEqual(f.readline().strip(), "OK A1")
                f.write("QUIT\n"); f.flush()
                self.assertEqual(f.readline().strip(), "OK bye")
                self.assertEqual(f.readline(), "")   # server closed the connection
        finally:
            srv.shutdown()
            srv.server_close()


if __name__ == "__main__":
    unittest.main()
