"""Tests for the PR #28 review fixes: ERR internal and the line-length limit."""

import socket
import threading
import unittest
from unittest import mock

import server
from server import SeatBook, handle_command


class ErrInternalTest(unittest.TestCase):
    def test_unexpected_error_returns_err_internal(self):
        # e.g. flags.json without "rollout" used to raise KeyError (#22)
        session = {"user": None, "guest_id": "guest@test", "closing": False}
        with mock.patch.object(server.flags, "is_enabled", side_effect=KeyError("rollout")), \
                self.assertLogs(server.logger, level="ERROR"):
            self.assertEqual(handle_command(SeatBook(rows=1, cols=1), session, "LIST"),
                             "ERR internal")


class LineLimitTest(unittest.TestCase):
    def setUp(self):
        self.srv = server.TicketServer(("127.0.0.1", 0), SeatBook(rows=1, cols=1))
        thread = threading.Thread(target=self.srv.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)

    def ask(self, payload):
        with socket.create_connection(self.srv.server_address, timeout=5) as conn:
            conn.sendall(payload)
            return conn.makefile("r", encoding="utf-8").readline().strip()

    def test_line_at_limit_is_accepted(self):
        line = "X" * server.MAX_LINE_BYTES
        self.assertEqual(self.ask((line + "\r\n").encode()), "ERR unknown command")

    def test_line_over_limit_is_rejected(self):
        line = "X" * (server.MAX_LINE_BYTES + 1)
        self.assertEqual(self.ask((line + "\n").encode()), "ERR line too long")


if __name__ == "__main__":
    unittest.main()
