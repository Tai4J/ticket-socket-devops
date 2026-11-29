"""Per-user rate limiting for seat-selection requests (issue #14).

A user may send at most ``max_requests`` requests within any
``window_seconds``-long period. Requests beyond that are rejected.

Algorithm: sliding window log. For each user we keep the timestamps of the
requests that were allowed and are still inside the window. On every call we
drop timestamps older than the window, then allow the request only if fewer
than ``max_requests`` remain.
"""

import math
import threading
import time
from collections import deque


class RateLimiter:
    """Sliding-window rate limiter, counted separately for each user."""

    def __init__(self, max_requests, window_seconds):
        if not isinstance(max_requests, int) or isinstance(max_requests, bool) or max_requests < 1:
            raise ValueError("max_requests must be a positive integer")
        if (
            not isinstance(window_seconds, (int, float))
            or isinstance(window_seconds, bool)
            or not math.isfinite(window_seconds)
            or window_seconds <= 0
        ):
            raise ValueError("window_seconds must be a positive finite number")
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._requests = {}  # user_id -> deque of allowed request timestamps
        self._lock = threading.Lock()

    def allow(self, user_id, now=None):
        """Return True if this request is allowed, False if it is rate limited.

        ``now`` is a timestamp in seconds. It defaults to ``time.monotonic()``;
        tests pass a fixed value so they never need ``time.sleep``.
        """
        if now is None:
            now = time.monotonic()

        with self._lock:
            timestamps = self._requests.get(user_id)
            if timestamps is None:
                timestamps = deque()
                self._requests[user_id] = timestamps

            # If the caller's clock goes backwards, never record a time earlier
            # than the last one. This keeps each deque sorted, so the oldest
            # request is always at the left and the newest at the right.
            if timestamps and now < timestamps[-1]:
                now = timestamps[-1]

            # Drop requests that are no longer inside the window.
            cutoff = now - self.window_seconds
            while timestamps and timestamps[0] <= cutoff:
                timestamps.popleft()

            if len(timestamps) < self.max_requests:
                timestamps.append(now)
                return True
            return False

    def cleanup(self, now=None):
        """Forget users whose requests have all expired. Returns how many were removed.

        Each user's deque never holds more than ``max_requests`` items, but the
        dict would otherwise keep one entry for every user ever seen. A server
        can call this periodically to keep memory bounded.
        """
        if now is None:
            now = time.monotonic()
        cutoff = now - self.window_seconds

        with self._lock:
            # Deques are kept sorted by allow(), so the last item is the newest.
            expired = [
                user_id
                for user_id, timestamps in self._requests.items()
                if not timestamps or timestamps[-1] <= cutoff
            ]
            for user_id in expired:
                del self._requests[user_id]
            return len(expired)

    def tracked_users(self):
        """Return the set of user IDs currently being tracked."""
        with self._lock:
            return set(self._requests)
