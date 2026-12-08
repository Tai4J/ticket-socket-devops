import json
import os
import socket
import tempfile
import threading
import unittest
from unittest import mock

import authz
import client
import server
from client import Connection, LineTooLong, Menu, ServerClosed, send_command
from ratelimit import RateLimiter
from server import SeatBook, TicketServer
from test_ratelimit_server import use_fresh_select_limiter

# Test-only passwords. They exist only in the temporary users.json made by
# use_test_users(), never in the real users.json.
PASSWORDS = {"alice": "alice-test-pw", "bob": "bob-test-pw"}
ROLES = {"alice": "user", "bob": "admin"}


def use_test_users(test):
    """Point the server at a temporary users.json (alice = user, bob = admin)."""
    # Fewer hash rounds in tests only, so each LOGIN is fast. Real logins
    # still use authz.ITERATIONS; test_login.py covers the real setting.
    rounds = mock.patch.object(authz, "ITERATIONS", 1_000)
    rounds.start()
    test.addCleanup(rounds.stop)
    tmp = tempfile.TemporaryDirectory()
    test.addCleanup(tmp.cleanup)
    users = {}
    for name, role in ROLES.items():
        salt, password_hash = authz.hash_password(PASSWORDS[name])
        users[name] = {"role": role, "salt": salt, "password_hash": password_hash}
    path = os.path.join(tmp.name, "users.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"users": users}, f)
    patcher = mock.patch.dict(os.environ, {authz.USERS_FILE_ENV: path})
    patcher.start()
    test.addCleanup(patcher.stop)


def password_for(user):
    """A password_func for Menu that answers with the user's test password."""
    return lambda prompt="": PASSWORDS[user]


class RunningServer:
    """A real TicketServer on a free port, served from a background thread."""

    def __init__(self, book):
        self.server = TicketServer(("127.0.0.1", 0), book)
        self.thread = threading.Thread(
            target=self.server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.server.shutdown()
        self.server.server_close()

    @property
    def address(self):
        return self.server.server_address[:2]

    def connect(self):
        return Connection.open(*self.address)


class ServerTestCase(unittest.TestCase):
    """Each test gets a fresh 1x3 hall (A1-A3), its own server, test users
    and its own SELECT rate limiter."""

    def setUp(self):
        use_test_users(self)
        use_fresh_select_limiter(self)
        self.book = SeatBook(rows=1, cols=3)
        self.running = RunningServer(self.book).__enter__()
        self.addCleanup(self.running.__exit__, None, None, None)

    def connect(self, user=None):
        """Open a connection; if user is given, log in as that user first."""
        conn = self.running.connect()
        self.addCleanup(conn.close)
        if user is not None:
            self.assertEqual(send_command(conn, f"LOGIN {user} {PASSWORDS[user]}"),
                             [f"OK {user}"])
        return conn


class SendCommandTest(ServerTestCase):
    def test_select_returns_single_line(self):
        conn = self.connect("alice")
        self.assertEqual(send_command(conn, "SELECT A1"), ["OK A1"])
        self.assertEqual(send_command(conn, "SELECT a2"), ["OK A2"])

    def test_select_as_guest_needs_login(self):
        conn = self.connect()
        self.assertEqual(send_command(conn, "SELECT A1"), ["ERR login required"])
        self.assertEqual(self.book.sold(), {})

    def test_wrong_password(self):
        conn = self.connect()
        self.assertEqual(send_command(conn, "LOGIN alice nope"), ["ERR auth"])
        self.assertEqual(send_command(conn, "SELECT A1"), ["ERR login required"])

    def test_list_view_reads_until_end(self):
        conn = self.connect("alice")
        send_command(conn, "SELECT A2")
        with mock.patch.object(server.flags, "is_enabled", return_value=False):
            reply = send_command(conn, "LIST")
        self.assertEqual(reply, ["OK", "Seat: A1", "Seat: A3", "END"])
        self.assertEqual(client.body_of(reply), ["Seat: A1", "Seat: A3"])

    def test_map_view_keeps_blank_line_and_legend(self):
        conn = self.connect("alice")
        send_command(conn, "SELECT A2")
        with mock.patch.object(server.flags, "is_enabled", return_value=True):
            reply = send_command(conn, "LIST")
        self.assertEqual(reply[0], "OK")
        self.assertEqual(reply[-1], "END")
        body = client.body_of(reply)
        self.assertIn("", body)                       # blank line before the legend
        self.assertIn(server.seating.SOLD_CELL, "\n".join(body))
        # The next command still lines up with its own reply.
        self.assertEqual(send_command(conn, "SELECT A1"), ["OK A1"])

    def test_list_when_sold_out_has_empty_body(self):
        conn = self.connect("alice")
        for seat in ["A1", "A2", "A3"]:
            send_command(conn, f"SELECT {seat}")
        with mock.patch.object(server.flags, "is_enabled", return_value=False):
            reply = send_command(conn, "LIST")
        self.assertEqual(reply, ["OK", "END"])
        self.assertEqual(client.body_of(reply), [])

    def test_errors_come_back_as_single_lines(self):
        conn = self.connect("alice")
        self.assertEqual(send_command(conn, "SELECT Z9"), ["ERR invalid"])
        self.assertEqual(send_command(conn, "DANCE"), ["ERR unknown command"])
        self.assertEqual(send_command(conn, ""), ["ERR empty"])
        # ERR on a multi-line command is not followed by END.
        self.assertEqual(send_command(conn, "SOLD"), ["ERR forbidden"])
        self.assertEqual(send_command(conn, "SELECT A3"), ["OK A3"])

    def test_sold_for_admin_reads_until_end(self):
        send_command(self.connect("alice"), "SELECT A1")
        admin = self.connect("bob")
        send_command(admin, "SELECT A3")
        self.assertEqual(send_command(admin, "SOLD"), ["OK", "A1 alice", "A3 bob", "END"])
        # The next command still lines up with its own reply.
        self.assertEqual(send_command(admin, "SELECT A2"), ["OK A2"])

    def test_rate_limited_select_books_nothing(self):
        use_fresh_select_limiter(self, RateLimiter(2, 60))
        conn = self.connect("alice")
        self.assertEqual(send_command(conn, "SELECT A1"), ["OK A1"])
        self.assertEqual(send_command(conn, "SELECT A2"), ["OK A2"])
        self.assertEqual(send_command(conn, "SELECT A3"), ["ERR rate limited"])
        self.assertNotIn("A3", self.book.sold())

    def test_two_clients_same_seat_only_one_wins(self):
        alice, bob = self.connect("alice"), self.connect("bob")
        self.assertEqual(send_command(alice, "SELECT A1"), ["OK A1"])
        self.assertEqual(send_command(bob, "SELECT A1"), ["ERR taken"])
        self.assertEqual(self.book.sold(), {"A1": "alice"})

    def test_quit_then_server_closes(self):
        conn = self.connect()
        self.assertEqual(send_command(conn, "QUIT"), ["OK bye"])
        with self.assertRaises(ServerClosed):
            send_command(conn, "LIST")

    def test_line_break_is_refused_before_sending(self):
        conn = self.connect("alice")
        for line in ["SELECT A1\nSELECT A2", "SELECT A1\r"]:
            with self.subTest(line=line):
                with self.assertRaises(ValueError):
                    send_command(conn, line)
        self.assertEqual(self.book.sold(), {})          # nothing was booked
        self.assertEqual(send_command(conn, "SELECT A1"), ["OK A1"])

    def test_too_long_line_is_refused_and_connection_survives(self):
        conn = self.connect("alice")
        with self.assertRaises(LineTooLong):
            send_command(conn, "SELECT " + "A" * client.MAX_LINE_BYTES)
        self.assertEqual(send_command(conn, "SELECT A1"), ["OK A1"])

    def test_longest_allowed_line_reaches_server(self):
        conn = self.connect()
        line = "X" * (client.MAX_LINE_BYTES - 1)          # plus "\n" = exactly the limit
        self.assertEqual(send_command(conn, line), ["ERR unknown command"])


class ServerClosesMidReplyTest(unittest.TestCase):
    """A fake server on a socketpair, so we control exactly what is sent."""

    def setUp(self):
        self.client_sock, self.server_sock = socket.socketpair()
        self.conn = Connection(self.client_sock)
        self.addCleanup(self.conn.close)
        self.addCleanup(self.server_sock.close)

    def test_closed_before_end(self):
        self.server_sock.sendall(b"OK\nSeat: A1\n")
        self.server_sock.close()
        with self.assertRaises(ServerClosed):
            send_command(self.conn, "LIST")

    def test_closed_before_any_reply(self):
        self.server_sock.close()
        with self.assertRaises(ServerClosed):
            send_command(self.conn, "SELECT A1")


class ErrorMessageTest(unittest.TestCase):
    def test_every_known_code_is_translated(self):
        expected = {
            "ERR taken": "Seat already taken",
            "ERR invalid": "Invalid seat",
            "ERR login required": "Please log in first",
            "ERR auth": "Wrong username or password",
            "ERR forbidden": "Permission denied",
            "ERR rate limited": "Too many requests",
            "ERR unknown command": "does not support",
            "ERR empty": "No command entered",
            "ERR line too long": "Input too long",
            "ERR internal": "Internal server error",
        }
        for line, phrase in expected.items():
            with self.subTest(line=line):
                self.assertIn(phrase, client.describe_error(line))

    def test_unknown_code_is_shown_as_is(self):
        self.assertIn("seat on fire", client.describe_error("ERR seat on fire"))
        self.assertIn("no details", client.describe_error("ERR"))

    def test_is_ok(self):
        self.assertTrue(client.is_ok("OK"))
        self.assertTrue(client.is_ok("OK A1"))
        self.assertFalse(client.is_ok("OKAY"))
        self.assertFalse(client.is_ok("ERR taken"))
        self.assertFalse(client.is_ok("HTTP/1.1 400 Bad Request"))

    def test_error_code(self):
        self.assertEqual(client.error_code("ERR rate limited"), "rate limited")
        self.assertIsNone(client.error_code("OK A1"))
        self.assertIsNone(client.error_code("ERRATA"))


class AddressTest(unittest.TestCase):
    def test_defaults(self):
        self.assertEqual(client.address_from_env({}), ("127.0.0.1", 9000))

    def test_from_env(self):
        env = {"TICKET_HOST": "10.0.0.5", "TICKET_PORT": "9100"}
        self.assertEqual(client.address_from_env(env), ("10.0.0.5", 9100))

    def test_bad_port(self):
        for port in ["abc", "0", "70000", ""]:
            with self.subTest(port=port):
                with self.assertRaises(ValueError):
                    client.address_from_env({"TICKET_PORT": port})

    def test_command_line_wins_over_bad_env(self):
        # Review of #30: a bad TICKET_PORT must not block a valid --port
        env = {"TICKET_HOST": "10.0.0.5", "TICKET_PORT": "abc"}
        self.assertEqual(client.resolve_address("127.0.0.1", "9100", env),
                         ("127.0.0.1", 9100))
        self.assertEqual(client.resolve_address(None, "9100", env), ("10.0.0.5", 9100))

    def test_bad_command_line_port_is_still_an_error(self):
        for port in ["abc", "0", "70000", ""]:
            with self.subTest(port=port):
                with self.assertRaises(ValueError):
                    client.resolve_address(None, port, {"TICKET_PORT": "9100"})


def scripted(answers):
    """An input() replacement that returns the answers in order."""
    it = iter(answers)

    def fake_input(prompt=""):
        try:
            return next(it)
        except StopIteration:
            raise EOFError from None
    return fake_input


class MenuWithServerTest(ServerTestCase):
    def run_menu(self, answers, user="alice"):
        out = []
        menu = Menu(self.connect(), input_func=scripted(answers),
                    output=out.append, password_func=password_for(user))
        finished = menu.run()
        return finished, "\n".join(str(o) for o in out)

    def test_login_see_seats_select_and_quit(self):
        with mock.patch.object(server.flags, "is_enabled", return_value=False):
            finished, text = self.run_menu(["1", "alice", "2", "3", "a1", "2", "5"])
        self.assertTrue(finished)
        self.assertIn("Logged in as alice", text)
        self.assertIn("Seat: A1", text)
        self.assertIn("Seat booked: A1", text)
        self.assertEqual(self.book.sold(), {"A1": "alice"})
        self.assertIn("Goodbye", text)

    def test_select_before_login_asks_to_log_in(self):
        _, text = self.run_menu(["3", "A1", "5"])
        self.assertIn("Please log in first", text)
        self.assertEqual(self.book.sold(), {})

    def test_wrong_password(self):
        out = []
        menu = Menu(self.connect(), input_func=scripted(["1", "alice", "5"]),
                    output=out.append, password_func=lambda prompt="": "nope")
        menu.run()
        self.assertIn("Wrong username or password", "\n".join(out))
        self.assertIsNone(menu.user)

    def test_seat_already_taken_by_other_client(self):
        send_command(self.connect("bob"), "SELECT A2")
        _, text = self.run_menu(["1", "alice", "3", "A2", "5"])
        self.assertIn("Seat already taken", text)

    def test_bad_input_is_handled(self):
        _, text = self.run_menu(["1", "alice", "9", "3", "", "3", "Z9", "5"])
        self.assertIn("Invalid option", text)
        self.assertIn("Please enter a seat", text)
        self.assertIn("Invalid seat", text)
        self.assertEqual(self.book.sold(), {})

    def test_sold_list_for_admin_only(self):
        send_command(self.connect("alice"), "SELECT A1")
        _, admin_text = self.run_menu(["1", "bob", "4", "5"], user="bob")
        self.assertIn("A1 alice", admin_text)
        _, user_text = self.run_menu(["1", "alice", "4", "5"])
        self.assertIn("Permission denied", user_text)

    def test_selecting_too_fast_is_rate_limited(self):
        use_fresh_select_limiter(self, RateLimiter(1, 60))
        _, text = self.run_menu(["1", "alice", "3", "A1", "3", "A2", "5"])
        self.assertIn("Seat booked: A1", text)
        self.assertIn("Too many requests", text)
        self.assertEqual(self.book.sold(), {"A1": "alice"})

    def test_end_of_input_quits_cleanly(self):
        finished, text = self.run_menu(["2"])         # then EOF (Ctrl+Z / Ctrl+D)
        self.assertTrue(finished)
        self.assertIn("Goodbye", text)


class FakeServer:
    """Stands in for send_command: returns canned replies and records commands."""

    def __init__(self, replies):
        self.replies = dict(replies)
        self.sent = []

    def __call__(self, conn, line):
        self.sent.append(line)
        return self.replies.get(line.split()[0].upper(), ["ERR unknown command"])


class MenuWithFakeServerTest(unittest.TestCase):
    """Canned replies, so each reply shape is tested exactly, including ones
    the real server is hard to make send (e.g. a non-protocol reply)."""

    def run_menu(self, answers, replies, password="secret"):
        fake = FakeServer(replies)
        out = []
        menu = Menu(conn=None, input_func=scripted(answers), output=out.append,
                    password_func=lambda prompt="": password, send=fake)
        menu.run()
        return fake, "\n".join(str(o) for o in out), menu

    def test_login_ok_shows_user(self):
        fake, text, menu = self.run_menu(["1", "alice", "5"],
                                         {"LOGIN": ["OK alice"], "QUIT": ["OK bye"]})
        self.assertEqual(fake.sent[0], "LOGIN alice secret")
        self.assertIn("Logged in as alice", text)
        self.assertIn("Current user: alice", text)
        self.assertEqual(menu.user, "alice")

    def test_login_wrong_password(self):
        _, text, menu = self.run_menu(["1", "alice", "5"], {"LOGIN": ["ERR auth"]})
        self.assertIn("Wrong username or password", text)
        self.assertIsNone(menu.user)

    def test_login_rejects_blank_or_spaces_without_sending(self):
        fake, text, _ = self.run_menu(["1", "", "1", "al ice", "5"], {})
        self.assertEqual(fake.sent, ["QUIT"])
        self.assertIn("cannot be blank", text)
        self.assertIn("cannot contain spaces", text)

    def test_select_requires_login(self):
        _, text, _ = self.run_menu(["3", "A1", "5"], {"SELECT": ["ERR login required"]})
        self.assertIn("Please log in first", text)

    def test_select_rate_limited(self):
        _, text, _ = self.run_menu(["3", "A1", "5"], {"SELECT": ["ERR rate limited"]})
        self.assertIn("Too many requests", text)

    def test_sold_for_admin(self):
        _, text, _ = self.run_menu(["4", "5"],
                                   {"SOLD": ["OK", "A1 alice", "A3 bob", "END"]})
        self.assertIn("A1 alice", text)
        self.assertIn("A3 bob", text)

    def test_sold_empty(self):
        _, text, _ = self.run_menu(["4", "5"], {"SOLD": ["OK", "END"]})
        self.assertIn("No tickets sold yet", text)

    def test_reply_that_is_not_our_protocol_is_not_a_success(self):
        # e.g. another program (a web server) is listening on the port
        _, text, _ = self.run_menu(["3", "A1", "2", "5"],
                                   {"SELECT": ["HTTP/1.1 400 Bad Request"],
                                    "LIST": ["OKAY"]})
        self.assertIn("Unrecognized server reply", text)
        self.assertNotIn("Seat booked", text)
        self.assertNotIn("No seats available", text)

    def test_sold_forbidden_for_normal_user(self):
        _, text, _ = self.run_menu(["4", "5"], {"SOLD": ["ERR forbidden"]})
        self.assertIn("Permission denied", text)

    def test_quit_when_server_already_gone(self):
        def broken(conn, line):
            raise ServerClosed()
        out = []
        menu = Menu(conn=None, input_func=scripted(["5"]), output=out.append, send=broken)
        self.assertTrue(menu.run())
        self.assertIn("Goodbye!", out)


class MainTest(unittest.TestCase):
    def free_port(self):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            return s.getsockname()[1]

    def test_server_not_running(self):
        out = []
        code = client.main(["--port", str(self.free_port())], output=out.append)
        self.assertEqual(code, 1)
        self.assertIn("Cannot connect to the server", out[0])

    def test_bad_port_argument(self):
        out = []
        self.assertEqual(client.main(["--port", "abc"], output=out.append), 2)
        self.assertIn("Config error", out[0])

    def test_port_argument_overrides_bad_env(self):
        out = []
        with mock.patch.dict(os.environ, {"TICKET_PORT": "abc"}):
            code = client.main(["--port", str(self.free_port())], output=out.append)
        # It got past the config check and tried to connect
        self.assertEqual(code, 1)
        self.assertIn("Cannot connect to the server", out[0])

    def test_full_session_against_real_server(self):
        use_test_users(self)
        use_fresh_select_limiter(self)
        with RunningServer(SeatBook(rows=1, cols=3)) as running:
            host, port = running.address
            out = []
            code = client.main(["--host", host, "--port", str(port)],
                               input_func=scripted(["1", "alice", "3", "A3", "5"]),
                               output=out.append, password_func=password_for("alice"))
        self.assertEqual(code, 0)
        text = "\n".join(out)
        self.assertIn(f"Connected to {host}:{port}", text)
        self.assertIn("Logged in as alice", text)
        self.assertIn("Seat booked: A3", text)

    def test_server_stops_during_session(self):
        # A tiny stand-in server: answers the first command, then goes away.
        listener = socket.create_server(("127.0.0.1", 0))
        self.addCleanup(listener.close)
        host, port = listener.getsockname()[:2]

        def one_reply_then_close():
            conn, _ = listener.accept()
            with conn, conn.makefile("rb") as reader:
                reader.readline()                     # SELECT A1
                conn.sendall(b"OK A1\n")

        thread = threading.Thread(target=one_reply_then_close, daemon=True)
        thread.start()
        out = []
        code = client.main(["--host", host, "--port", str(port)],
                           input_func=scripted(["3", "A1", "2", "5"]), output=out.append)
        thread.join(timeout=5)
        text = "\n".join(out)
        self.assertEqual(code, 1)
        self.assertIn("Seat booked: A1", text)
        self.assertIn("The server closed the connection", text)
        self.assertNotIn("Traceback", text)


if __name__ == "__main__":
    unittest.main()
