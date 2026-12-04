"""Rate limit on SELECT in the server (#25).

Every test uses a new RateLimiter, so tests never affect each other.
No sleep: the limit is small and the window is long, so the requests
in one test always fall inside the same window.
"""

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

LIMIT = 3      # 3 SELECT ...
WINDOW = 60    # ... per 60 seconds


def use_fresh_select_limiter(test, limiter=None):
    """Give one test its own SELECT rate limiter (#25).

    server.SELECT_LIMITER is shared by all connections, so without this the
    SELECTs of earlier tests would count against later ones.
    """
    limiter = limiter or RateLimiter(1000, 60)
    patcher = mock.patch.object(server, "SELECT_LIMITER", limiter)
    patcher.start()
    test.addCleanup(patcher.stop)
    return limiter


def session_for(user):
    return {"user": user, "guest_id": f"guest@{user}", "closing": False}


class RateLimitTestBase(unittest.TestCase):
    def setUp(self):
        # Temporary users file with roles only (no passwords needed here)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = os.path.join(tmp.name, "users.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"users": {"alice": {"role": "user"},
                                 "bob": {"role": "user"}}}, f)
        env = mock.patch.dict(os.environ, {authz.USERS_FILE_ENV: path})
        env.start()
        self.addCleanup(env.stop)

        # A new limiter for every test
        self.limiter = use_fresh_select_limiter(self, RateLimiter(LIMIT, WINDOW))

        self.book = SeatBook(rows=2, cols=5)   # A1-A5, B1-B5


class SelectRateLimitTest(RateLimitTestBase):
    def select(self, user, seat):
        return handle_command(self.book, session_for(user), f"SELECT {seat}")

    def test_same_user_is_blocked_after_limit(self):
        for seat in ["A1", "A2", "A3"]:
            self.assertEqual(self.select("alice", seat), f"OK {seat}")
        self.assertEqual(self.select("alice", "A4"), "ERR rate limited")

    def test_blocked_select_does_not_book_the_seat(self):
        for seat in ["A1", "A2", "A3"]:
            self.select("alice", seat)
        self.select("alice", "A4")
        self.assertNotIn("A4", self.book.sold())

    def test_different_users_do_not_affect_each_other(self):
        for seat in ["A1", "A2", "A3"]:
            self.select("alice", seat)
        self.assertEqual(self.select("alice", "A4"), "ERR rate limited")
        self.assertEqual(self.select("bob", "B1"), "OK B1")

    def test_failed_selects_also_count(self):
        # Spamming a taken seat is still spam
        self.select("alice", "A1")
        self.assertEqual(self.select("alice", "A1"), "ERR taken")
        self.assertEqual(self.select("alice", "A1"), "ERR taken")
        self.assertEqual(self.select("alice", "A2"), "ERR rate limited")

    def test_login_is_checked_before_rate_limit(self):
        guest = {"user": None, "guest_id": "guest@x", "closing": False}
        for _ in range(LIMIT + 2):
            self.assertEqual(handle_command(self.book, guest, "SELECT A1"),
                             "ERR login required")
        self.assertEqual(self.limiter.tracked_users(), set())


class LimiterFromEnvTest(unittest.TestCase):
    def test_defaults(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            limiter = server.select_limiter_from_env()
        self.assertEqual(limiter.max_requests, server.DEFAULT_SELECT_LIMIT)
        self.assertEqual(limiter.window_seconds, server.DEFAULT_SELECT_WINDOW)

    def test_values_from_environment(self):
        env = {"TICKET_SELECT_LIMIT": "2", "TICKET_SELECT_WINDOW": "1.5"}
        with mock.patch.dict(os.environ, env, clear=True):
            limiter = server.select_limiter_from_env()
        self.assertEqual(limiter.max_requests, 2)
        self.assertEqual(limiter.window_seconds, 1.5)

    def test_bad_values_fall_back_to_defaults(self):
        for env in [{"TICKET_SELECT_LIMIT": "abc"}, {"TICKET_SELECT_LIMIT": "0"},
                    {"TICKET_SELECT_WINDOW": "abc"}, {"TICKET_SELECT_WINDOW": "-1"},
                    {"TICKET_SELECT_WINDOW": "nan"}]:
            with self.subTest(env=env), mock.patch.dict(os.environ, env, clear=True):
                with self.assertLogs("server", level="WARNING"):
                    limiter = server.select_limiter_from_env()
                self.assertEqual(limiter.max_requests, server.DEFAULT_SELECT_LIMIT)
                self.assertEqual(limiter.window_seconds, server.DEFAULT_SELECT_WINDOW)


class RateLimitOverTcpTest(RateLimitTestBase):
    """The limiter is shared by all connections: reconnecting does not reset it."""

    def setUp(self):
        super().setUp()
        self.srv = server.TicketServer(("127.0.0.1", 0), self.book)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)
        login = mock.patch.object(authz, "verify_login", return_value=True)
        login.start()
        self.addCleanup(login.stop)

    def connect_as(self, user):
        conn = socket.create_connection(self.srv.server_address, timeout=5)
        self.addCleanup(conn.close)
        f = conn.makefile("rw", encoding="utf-8", newline="\n")
        self.assertEqual(self.send(f, f"LOGIN {user} x"), f"OK {user}")
        return f

    @staticmethod
    def send(f, line):
        f.write(line + "\n")
        f.flush()
        return f.readline().strip()

    def test_limit_is_shared_across_connections(self):
        first, second = self.connect_as("alice"), self.connect_as("alice")
        self.assertEqual(self.send(first, "SELECT A1"), "OK A1")
        self.assertEqual(self.send(second, "SELECT A2"), "OK A2")
        self.assertEqual(self.send(first, "SELECT A3"), "OK A3")
        self.assertEqual(self.send(second, "SELECT A4"), "ERR rate limited")


if __name__ == "__main__":
    unittest.main()
