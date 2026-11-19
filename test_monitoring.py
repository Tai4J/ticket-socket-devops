
import unittest
from unittest.mock import patch
from monitoring import get_metrics


class MonitoringTests(unittest.TestCase):

    def test_success_rate(self):
        events = [
            {"feature": "seat_map_view", "flag_on": True,
             "user_id": "user1", "event_type": "success"},
            {"feature": "seat_map_view", "flag_on": True,
             "user_id": "user2", "event_type": "success"},
            {"feature": "seat_map_view", "flag_on": True,
             "user_id": "user3", "event_type": "duplicate_lock"}
        ]

        with patch("monitoring.load_events", return_value=events):
            result = get_metrics("seat_map_view", True)

        self.assertEqual(result["attempts"], 3)
        self.assertEqual(result["successful_selections"], 2)
        self.assertAlmostEqual(result["success_rate"], 66.67)
        self.assertEqual(result["duplicate_lock_errors"], 1)

    def test_max_seats_per_account(self):
        events = [
            {"feature": "queue_random", "flag_on": True,
             "user_id": "user1", "event_type": "success"},
            {"feature": "queue_random", "flag_on": True,
             "user_id": "user1", "event_type": "success"},
            {"feature": "queue_random", "flag_on": True,
             "user_id": "user2", "event_type": "success"}
        ]

        with patch("monitoring.load_events", return_value=events):
            result = get_metrics("queue_random", True)

        self.assertEqual(result["max_seats_per_account"], 2)
        self.assertAlmostEqual(
            result["max_seat_share_percent"], 66.67
        )

    def test_off_state_has_no_events(self):
        with patch("monitoring.load_events", return_value=[]):
            result = get_metrics("seat_map_view", False)

        self.assertEqual(result["attempts"], 0)
        self.assertEqual(result["successful_selections"], 0)
        self.assertEqual(result["success_rate"], 0)


if __name__ == "__main__":
    unittest.main()
