import unittest
from unittest import mock

from ratelimit import RateLimiter


class RateLimiterTest(unittest.TestCase):
    def test_allows_requests_within_limit(self):
        limiter = RateLimiter(max_requests=3, window_seconds=10)
        results = [limiter.allow("alice", now=100 + i) for i in range(3)]
        self.assertEqual(results, [True, True, True])

    def test_rejects_requests_over_limit(self):
        limiter = RateLimiter(max_requests=3, window_seconds=10)
        for i in range(3):
            self.assertTrue(limiter.allow("alice", now=100 + i))
        self.assertFalse(limiter.allow("alice", now=103))
        self.assertFalse(limiter.allow("alice", now=109))

    def test_rejected_requests_do_not_extend_the_block(self):
        limiter = RateLimiter(max_requests=1, window_seconds=10)
        self.assertTrue(limiter.allow("alice", now=100))
        self.assertFalse(limiter.allow("alice", now=105))  # rejected, not recorded
        self.assertTrue(limiter.allow("alice", now=110))   # first request has expired

    def test_window_resets_after_time_passes(self):
        limiter = RateLimiter(max_requests=2, window_seconds=10)
        self.assertTrue(limiter.allow("alice", now=100))
        self.assertTrue(limiter.allow("alice", now=101))
        self.assertFalse(limiter.allow("alice", now=105))
        # At t=110 the request from t=100 has left the window, freeing one slot.
        self.assertTrue(limiter.allow("alice", now=110))
        self.assertFalse(limiter.allow("alice", now=110.5))
        # After the whole window has passed, the full quota is back.
        self.assertTrue(limiter.allow("alice", now=125))
        self.assertTrue(limiter.allow("alice", now=125))

    def test_users_are_counted_separately(self):
        limiter = RateLimiter(max_requests=1, window_seconds=10)
        self.assertTrue(limiter.allow("alice", now=100))
        self.assertFalse(limiter.allow("alice", now=101))
        # Alice being blocked must not affect Bob.
        self.assertTrue(limiter.allow("bob", now=101))
        self.assertFalse(limiter.allow("bob", now=102))

    def test_limits_are_configurable(self):
        limiter = RateLimiter(max_requests=5, window_seconds=1)
        for i in range(5):
            self.assertTrue(limiter.allow("alice", now=100 + i * 0.1))
        self.assertFalse(limiter.allow("alice", now=100.5))
        self.assertTrue(limiter.allow("alice", now=101.05))

    def test_invalid_settings_raise_value_error(self):
        cases = [
            (0, 10), (-1, 10), (1.5, 10), (True, 10),
            (3, 0), (3, -5),
            (3, float("nan")), (3, float("inf")), (3, float("-inf")),
        ]
        for max_requests, window in cases:
            with self.subTest(max_requests=max_requests, window=window):
                with self.assertRaises(ValueError):
                    RateLimiter(max_requests, window)

    def test_default_now_uses_monotonic_clock(self):
        limiter = RateLimiter(max_requests=1, window_seconds=10)
        with mock.patch("ratelimit.time.monotonic", return_value=1000.0) as clock, \
                mock.patch("ratelimit.time.time", side_effect=AssertionError("must not use time.time()")):
            self.assertTrue(limiter.allow("alice"))
            self.assertFalse(limiter.allow("alice"))
            clock.return_value = 1010.0  # one full window later
            self.assertTrue(limiter.allow("alice"))
        self.assertEqual(clock.call_count, 3)

    def test_clock_going_backwards_does_not_reset_limit(self):
        limiter = RateLimiter(max_requests=1, window_seconds=10)
        self.assertTrue(limiter.allow("alice", now=110))
        # An earlier timestamp must not open a new slot.
        self.assertFalse(limiter.allow("alice", now=100))

    def test_cleanup_keeps_user_after_clock_goes_backwards(self):
        limiter = RateLimiter(max_requests=2, window_seconds=10)
        limiter.allow("alice", now=110)
        limiter.allow("alice", now=100)  # clock went backwards
        # The request at t=110 is still inside the window at t=111.
        self.assertEqual(limiter.cleanup(now=111), 0)
        self.assertIn("alice", limiter.tracked_users())

    def test_cleanup_removes_only_expired_users(self):
        limiter = RateLimiter(max_requests=2, window_seconds=10)
        limiter.allow("alice", now=100)
        limiter.allow("bob", now=108)
        removed = limiter.cleanup(now=111)
        self.assertEqual(removed, 1)
        self.assertEqual(limiter.tracked_users(), {"bob"})


if __name__ == "__main__":
    unittest.main()
