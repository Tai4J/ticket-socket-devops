import socket
import threading
import unittest
from unittest import mock

import client
import server
from client import Connection, LineTooLong, Menu, ServerClosed, send_command
from server import SeatBook, TicketServer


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
    """Each test gets a fresh 1x3 hall (A1-A3) and its own server."""

    def setUp(self):
        self.book = SeatBook(rows=1, cols=3)
        self.running = RunningServer(self.book).__enter__()
        self.addCleanup(self.running.__exit__, None, None, None)

    def connect(self):
        conn = self.running.connect()
        self.addCleanup(conn.close)
        return conn


class SendCommandTest(ServerTestCase):
    def test_select_returns_single_line(self):
        conn = self.connect()
        self.assertEqual(send_command(conn, "SELECT A1"), ["OK A1"])
        self.assertEqual(send_command(conn, "SELECT a2"), ["OK A2"])

    def test_list_view_reads_until_end(self):
        conn = self.connect()
        send_command(conn, "SELECT A2")
        with mock.patch.object(server.flags, "is_enabled", return_value=False):
            reply = send_command(conn, "LIST")
        self.assertEqual(reply, ["OK", "Seat: A1", "Seat: A3", "END"])
        self.assertEqual(client.body_of(reply), ["Seat: A1", "Seat: A3"])

    def test_map_view_keeps_blank_line_and_legend(self):
        conn = self.connect()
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
        conn = self.connect()
        for seat in ["A1", "A2", "A3"]:
            send_command(conn, f"SELECT {seat}")
        with mock.patch.object(server.flags, "is_enabled", return_value=False):
            reply = send_command(conn, "LIST")
        self.assertEqual(reply, ["OK", "END"])
        self.assertEqual(client.body_of(reply), [])

    def test_errors_come_back_as_single_lines(self):
        conn = self.connect()
        self.assertEqual(send_command(conn, "SELECT Z9"), ["ERR invalid"])
        self.assertEqual(send_command(conn, "DANCE"), ["ERR unknown command"])
        self.assertEqual(send_command(conn, ""), ["ERR empty"])
        # ERR on a multi-line command is not followed by END.
        self.assertEqual(send_command(conn, "SOLD"), ["ERR unknown command"])
        self.assertEqual(send_command(conn, "SELECT A3"), ["OK A3"])

    def test_two_clients_same_seat_only_one_wins(self):
        alice, bob = self.connect(), self.connect()
        self.assertEqual(send_command(alice, "SELECT A1"), ["OK A1"])
        self.assertEqual(send_command(bob, "SELECT A1"), ["ERR taken"])
        self.assertEqual(list(self.book.sold()), ["A1"])

    def test_quit_then_server_closes(self):
        conn = self.connect()
        self.assertEqual(send_command(conn, "QUIT"), ["OK bye"])
        with self.assertRaises(ServerClosed):
            send_command(conn, "LIST")

    def test_line_break_is_refused_before_sending(self):
        conn = self.connect()
        for line in ["SELECT A1\nSELECT A2", "SELECT A1\r"]:
            with self.subTest(line=line):
                with self.assertRaises(ValueError):
                    send_command(conn, line)
        self.assertEqual(self.book.sold(), {})          # nothing was booked
        self.assertEqual(send_command(conn, "SELECT A1"), ["OK A1"])

    def test_too_long_line_is_refused_and_connection_survives(self):
        conn = self.connect()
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
            "ERR taken": "座位已被選走",
            "ERR invalid": "座位格式錯誤",
            "ERR login required": "請先登入",
            "ERR auth": "帳號或密碼錯誤",
            "ERR forbidden": "沒有權限",
            "ERR rate limited": "操作太頻繁",
            "ERR unknown command": "不支援",
            "ERR empty": "沒有輸入",
            "ERR line too long": "輸入太長",
            "ERR internal": "伺服器內部錯誤",
        }
        for line, phrase in expected.items():
            with self.subTest(line=line):
                self.assertIn(phrase, client.describe_error(line))

    def test_unknown_code_is_shown_as_is(self):
        self.assertIn("seat on fire", client.describe_error("ERR seat on fire"))
        self.assertIn("沒有說明", client.describe_error("ERR"))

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
    def run_menu(self, answers, conn=None):
        out = []
        menu = Menu(conn or self.connect(), input_func=scripted(answers),
                    output=out.append, password_func=lambda prompt="": "secret")
        finished = menu.run()
        return finished, "\n".join(str(o) for o in out)

    def test_see_seats_select_and_quit(self):
        with mock.patch.object(server.flags, "is_enabled", return_value=False):
            finished, text = self.run_menu(["2", "3", "a1", "2", "5"])
        self.assertTrue(finished)
        self.assertIn("Seat: A1", text)
        self.assertIn("選位成功：A1", text)
        self.assertEqual(self.book.sold(), {"A1": mock.ANY})
        self.assertIn("再見", text)

    def test_seat_already_taken_by_other_client(self):
        other = self.connect()
        send_command(other, "SELECT A2")
        _, text = self.run_menu(["3", "A2", "5"])
        self.assertIn("座位已被選走", text)

    def test_bad_input_is_handled(self):
        _, text = self.run_menu(["9", "3", "", "3", "Z9", "5"])
        self.assertIn("無效的選項", text)
        self.assertIn("請輸入座位", text)
        self.assertIn("座位格式錯誤", text)
        self.assertEqual(self.book.sold(), {})

    def test_login_before_server_supports_it(self):
        _, text = self.run_menu(["1", "alice", "5"])
        self.assertIn("伺服器還不支援", text)
        self.assertNotIn("登入成功", text)

    def test_end_of_input_quits_cleanly(self):
        finished, text = self.run_menu(["2"])         # then EOF (Ctrl+Z / Ctrl+D)
        self.assertTrue(finished)
        self.assertIn("再見", text)


class FakeServer:
    """Stands in for send_command: returns canned replies and records commands."""

    def __init__(self, replies):
        self.replies = dict(replies)
        self.sent = []

    def __call__(self, conn, line):
        self.sent.append(line)
        return self.replies.get(line.split()[0].upper(), ["ERR unknown command"])


class MenuWithFakeServerTest(unittest.TestCase):
    """Commands from #24 and #25 that the real server does not have yet."""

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
        self.assertIn("登入成功：alice", text)
        self.assertIn("目前身分：alice", text)
        self.assertEqual(menu.user, "alice")

    def test_login_wrong_password(self):
        _, text, menu = self.run_menu(["1", "alice", "5"], {"LOGIN": ["ERR auth"]})
        self.assertIn("帳號或密碼錯誤", text)
        self.assertIsNone(menu.user)

    def test_login_rejects_blank_or_spaces_without_sending(self):
        fake, text, _ = self.run_menu(["1", "", "1", "al ice", "5"], {})
        self.assertEqual(fake.sent, ["QUIT"])
        self.assertIn("不能空白", text)
        self.assertIn("不能有空白字元", text)

    def test_select_requires_login(self):
        _, text, _ = self.run_menu(["3", "A1", "5"], {"SELECT": ["ERR login required"]})
        self.assertIn("請先登入", text)

    def test_select_rate_limited(self):
        _, text, _ = self.run_menu(["3", "A1", "5"], {"SELECT": ["ERR rate limited"]})
        self.assertIn("操作太頻繁", text)

    def test_sold_for_admin(self):
        _, text, _ = self.run_menu(["4", "5"],
                                   {"SOLD": ["OK", "A1 alice", "A3 bob", "END"]})
        self.assertIn("A1 alice", text)
        self.assertIn("A3 bob", text)

    def test_sold_empty(self):
        _, text, _ = self.run_menu(["4", "5"], {"SOLD": ["OK", "END"]})
        self.assertIn("還沒有人買票", text)

    def test_reply_that_is_not_our_protocol_is_not_a_success(self):
        # e.g. another program (a web server) is listening on the port
        _, text, _ = self.run_menu(["3", "A1", "2", "5"],
                                   {"SELECT": ["HTTP/1.1 400 Bad Request"],
                                    "LIST": ["OKAY"]})
        self.assertIn("伺服器回應無法辨識", text)
        self.assertNotIn("選位成功", text)
        self.assertNotIn("目前沒有空位", text)

    def test_sold_forbidden_for_normal_user(self):
        _, text, _ = self.run_menu(["4", "5"], {"SOLD": ["ERR forbidden"]})
        self.assertIn("沒有權限", text)

    def test_quit_when_server_already_gone(self):
        def broken(conn, line):
            raise ServerClosed()
        out = []
        menu = Menu(conn=None, input_func=scripted(["5"]), output=out.append, send=broken)
        self.assertTrue(menu.run())
        self.assertIn("再見！", out)


class MainTest(unittest.TestCase):
    def free_port(self):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            return s.getsockname()[1]

    def test_server_not_running(self):
        out = []
        code = client.main(["--port", str(self.free_port())], output=out.append)
        self.assertEqual(code, 1)
        self.assertIn("連不上伺服器", out[0])

    def test_bad_port_argument(self):
        out = []
        self.assertEqual(client.main(["--port", "abc"], output=out.append), 2)
        self.assertIn("設定錯誤", out[0])

    def test_full_session_against_real_server(self):
        with RunningServer(SeatBook(rows=1, cols=3)) as running:
            host, port = running.address
            out = []
            code = client.main(["--host", host, "--port", str(port)],
                               input_func=scripted(["3", "A3", "5"]), output=out.append)
        self.assertEqual(code, 0)
        text = "\n".join(out)
        self.assertIn(f"已連線到 {host}:{port}", text)
        self.assertIn("選位成功：A3", text)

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
        self.assertIn("選位成功：A1", text)
        self.assertIn("伺服器中斷了連線", text)
        self.assertNotIn("Traceback", text)


if __name__ == "__main__":
    unittest.main()
