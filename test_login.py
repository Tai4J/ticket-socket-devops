import json
import os
import socket
import tempfile
import threading
import unittest
from unittest import mock

import authz
import server
from ratelimit import RateLimiter
from server import SeatBook, handle_command

# Test-only passwords. They exist only in the temporary users.json below,
# never in the real users.json.
ALICE_PW = "alice-test-pw"
BOB_PW = "bob-test-pw"


def user_entry(role, password=None):
    entry = {"role": role}
    if password is not None:
        entry["salt"], entry["password_hash"] = authz.hash_password(password)
    return entry


class UsersFileMixin:
    """Point authz at a temporary users file through TICKET_USERS_FILE.

    Hashes are made here from test-only passwords, so no test (and no CI run)
    needs the real demo passwords.
    """

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.users_path = os.path.join(self.tmp.name, "users.json")
        users = {
            "alice": user_entry("user", ALICE_PW),
            "bob": user_entry("admin", BOB_PW),
            "carol": user_entry("user"),            # no password set
        }
        with open(self.users_path, "w", encoding="utf-8") as f:
            json.dump({"users": users}, f)
        patcher = mock.patch.dict(os.environ, {authz.USERS_FILE_ENV: self.users_path})
        patcher.start()
        self.addCleanup(patcher.stop)
        # Each test gets its own SELECT rate limiter (#25), so SELECTs in
        # earlier tests do not count against this one
        limiter = mock.patch.object(server, "SELECT_LIMITER", RateLimiter(1000, 60))
        limiter.start()
        self.addCleanup(limiter.stop)

    def tearDown(self):
        self.tmp.cleanup()


class PasswordHashTests(UsersFileMixin, unittest.TestCase):
    def test_same_password_gets_different_salt_and_hash(self):
        first = authz.hash_password("same")
        second = authz.hash_password("same")
        self.assertNotEqual(first, second)

    def test_users_file_has_no_plain_password(self):
        with open(self.users_path, encoding="utf-8") as f:
            text = f.read()
        self.assertNotIn(ALICE_PW, text)
        self.assertNotIn(BOB_PW, text)

    def test_verify_login(self):
        self.assertTrue(authz.verify_login("alice", ALICE_PW))
        self.assertFalse(authz.verify_login("alice", BOB_PW))
        self.assertFalse(authz.verify_login("mallory", ALICE_PW))

    def test_env_var_chooses_users_file(self):
        self.assertEqual(str(authz.users_file()), self.users_path)
        with mock.patch.dict(os.environ):
            del os.environ[authz.USERS_FILE_ENV]
            self.assertEqual(authz.users_file(), authz.USERS_FILE)   # default

    def test_broken_hash_rejects_and_logs(self):
        with open(self.users_path, "w", encoding="utf-8") as f:
            json.dump({"users": {"bob": {"role": "admin", "salt": "zz",
                                         "password_hash": "zz"}}}, f)
        with self.assertLogs("authz", level="WARNING"):
            self.assertFalse(authz.verify_login("bob", BOB_PW))


class LoginCommandTests(UsersFileMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.book = SeatBook(rows=2, cols=2)    # A1, A2, B1, B2
        self.session = {"user": None, "guest_id": "guest@test", "closing": False}

    def run_cmd(self, line, session=None):
        return handle_command(self.book, session or self.session, line)

    def login(self, user, password, session=None):
        return self.run_cmd(f"LOGIN {user} {password}", session)

    # LOGIN
    def test_login_success(self):
        self.assertEqual(self.login("alice", ALICE_PW), "OK alice")
        self.assertEqual(self.session["user"], "alice")

    def test_wrong_password(self):
        self.assertEqual(self.login("alice", "wrong"), "ERR auth")
        self.assertIsNone(self.session["user"])

    def test_unknown_user_gets_same_error(self):
        self.assertEqual(self.login("mallory", ALICE_PW), "ERR auth")

    def test_user_without_password_cannot_log_in(self):
        with self.assertLogs("authz", level="WARNING"):
            self.assertEqual(self.login("carol", "anything"), "ERR auth")

    def test_login_wrong_number_of_arguments(self):
        for line in ["LOGIN", "LOGIN alice", f"LOGIN alice {ALICE_PW} extra"]:
            with self.subTest(line=line):
                self.assertEqual(self.run_cmd(line), "ERR invalid")

    # SELECT needs login
    def test_select_without_login_is_rejected(self):
        self.assertEqual(self.run_cmd("SELECT A1"), "ERR login required")
        self.assertEqual(self.book.sold(), {})

    def test_select_after_login_books_for_user(self):
        self.login("alice", ALICE_PW)
        self.assertEqual(self.run_cmd("SELECT A1"), "OK A1")
        self.assertEqual(self.book.sold(), {"A1": "alice"})

    # SOLD is admin only
    def test_sold_without_login_is_rejected(self):
        self.assertEqual(self.run_cmd("SOLD"), "ERR login required")

    def test_normal_user_cannot_run_sold(self):
        self.login("alice", ALICE_PW)
        self.assertEqual(self.run_cmd("SOLD"), "ERR forbidden")

    def test_admin_sold_lists_seats_and_buyers(self):
        self.login("alice", ALICE_PW)
        self.run_cmd("SELECT B2")
        admin = {"user": None, "guest_id": "guest@admin", "closing": False}
        self.login("bob", BOB_PW, admin)
        self.run_cmd("SELECT A1", admin)
        self.assertEqual(self.run_cmd("SOLD", admin).split("\n"),
                         ["OK", "A1 bob", "B2 alice", "END"])

    def test_admin_sold_when_nothing_sold(self):
        self.login("bob", BOB_PW)
        self.assertEqual(self.run_cmd("SOLD"), "OK\nEND")


class LoginOverTcpTest(UsersFileMixin, unittest.TestCase):
    """Login state belongs to one connection, not to the whole server."""

    def setUp(self):
        super().setUp()
        self.srv = server.TicketServer(("127.0.0.1", 0), SeatBook(rows=1, cols=2))
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)

    def connect(self):
        conn = socket.create_connection(self.srv.server_address, timeout=5)
        self.addCleanup(conn.close)
        return conn.makefile("rw", encoding="utf-8", newline="\n")

    @staticmethod
    def send(f, line):
        f.write(line + "\n")
        f.flush()
        return f.readline().strip()

    def test_login_is_per_connection(self):
        alice, other = self.connect(), self.connect()
        self.assertEqual(self.send(alice, f"LOGIN alice {ALICE_PW}"), "OK alice")
        self.assertEqual(self.send(other, "SELECT A1"), "ERR login required")
        self.assertEqual(self.send(alice, "SELECT A1"), "OK A1")


if __name__ == "__main__":
    unittest.main()
