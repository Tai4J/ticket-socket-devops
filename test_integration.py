
"""Concurrent TCP integration tests for A12, issue #27."""

import json
import os
import socket
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest import mock

import authz
import server
from server import SeatBook
from test_login import user_entry
from test_ratelimit_server import use_fresh_select_limiter


CLIENT_COUNT = 20
TIMEOUT = 15
TEST_PASSWORD = "integration-test-pw"


class TCPIntegrationTests(unittest.TestCase):

    def setUp(self):
        # Create temporary users for real LOGIN requests.
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)

        users_path = os.path.join(tmp.name, "users.json")

        users = {
            f"qa_user_{i}": user_entry("user", TEST_PASSWORD)
            for i in range(CLIENT_COUNT)
        }

        with open(users_path, "w", encoding="utf-8") as f:
            json.dump({"users": users}, f)

        env = mock.patch.dict(
            os.environ,
            {authz.USERS_FILE_ENV: users_path}
        )
        env.start()
        self.addCleanup(env.stop)

        # Isolate the rate limiter from other tests.
        use_fresh_select_limiter(self)

        # Start a real TCP server on an available port.
        self.book = SeatBook(rows=2, cols=10)
        self.srv = server.TicketServer(
            ("127.0.0.1", 0), self.book
        )
        self.addCleanup(self.srv.server_close)

        self.server_thread = threading.Thread(
            target=self.srv.serve_forever,
            daemon=True
        )
        self.server_thread.start()
        self.addCleanup(self.stop_server)

    def stop_server(self):
        self.srv.shutdown()
        self.server_thread.join(timeout=TIMEOUT)
        self.assertFalse(self.server_thread.is_alive())

    @staticmethod
    def send(stream, command):
        stream.write(command + "\n")
        stream.flush()
        return stream.readline().strip()

    def run_clients(self, seats):
        barrier = threading.Barrier(
            len(seats), timeout=TIMEOUT
        )

        def grab(index, seat):
            user = f"qa_user_{index}"

            try:
                with socket.create_connection(
                    self.srv.server_address,
                    timeout=TIMEOUT
                ) as conn:
                    conn.settimeout(TIMEOUT)

                    with conn.makefile(
                        "rw", encoding="utf-8", newline="\n"
                    ) as stream:

                        login = self.send(
                            stream,
                            f"LOGIN {user} {TEST_PASSWORD}"
                        )
                        self.assertEqual(login, f"OK {user}")

                        # Wait until every client has logged in.
                        barrier.wait()

                        result = self.send(
                            stream, f"SELECT {seat}"
                        )

                        self.assertEqual(
                            self.send(stream, "QUIT"),
                            "OK bye"
                        )

                        return user, seat, result

            except BaseException:
                barrier.abort()
                raise

        with ThreadPoolExecutor(
            max_workers=len(seats)
        ) as executor:
            futures = [
                executor.submit(grab, i, seat)
                for i, seat in enumerate(seats)
            ]

            return [
                future.result()
                for future in futures
            ]

    def test_same_seat_exactly_one_client_wins(self):
        results = self.run_clients(["A1"] * CLIENT_COUNT)

        winners = [
            user for user, seat, result in results
            if result == "OK A1"
        ]

        taken = [
            result for user, seat, result in results
            if result == "ERR taken"
        ]

        self.assertEqual(len(results), CLIENT_COUNT)
        self.assertEqual(len(winners), 1)
        self.assertEqual(len(taken), CLIENT_COUNT - 1)
        self.assertEqual(
            self.book.sold(),
            {"A1": winners[0]}
        )

    def test_different_seats_all_clients_succeed(self):
        seats = [
            f"{row}{col}"
            for row in ("A", "B")
            for col in range(1, 11)
        ]

        results = self.run_clients(seats)

        self.assertEqual(len(results), CLIENT_COUNT)

        expected = {}

        for user, seat, result in results:
            with self.subTest(user=user, seat=seat):
                self.assertEqual(result, f"OK {seat}")
                expected[seat] = user

        self.assertEqual(self.book.sold(), expected)


if __name__ == "__main__":
    unittest.main()
