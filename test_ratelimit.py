import unittest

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
        for max_requests, window in [(0, 10), (-1, 10), (1.5, 10), (3, 0), (3, -5), (True, 10)]:
            with self.subTest(max_requests=max_requests, window=window):
                with self.assertRaises(ValueError):
                    RateLimiter(max_requests, window)

    def test_default_now_uses_monotonic_clock(self):
        limiter = RateLimiter(max_requests=1, window_seconds=60)
        self.assertTrue(limiter.allow("alice"))
        self.assertFalse(limiter.allow("alice"))

    def test_cleanup_removes_only_expired_users(self):
        limiter = RateLimiter(max_requests=2, window_seconds=10)
        limiter.allow("alice", now=100)
        limiter.allow("bob", now=108)
        removed = limiter.cleanup(now=111)
        self.assertEqual(removed, 1)
        self.assertNotIn("alice", limiter._requests)
        self.assertIn("bob", limiter._requests)


if __name__ == "__main__":
    unittest.main()
