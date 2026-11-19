
import io
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from monitoring import get_metrics, print_report, record_event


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
        self.assertAlmostEqual(result["duplicate_lock_rate"], 100 / 3)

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
        self.assertEqual(result["duplicate_lock_rate"], 0)
        self.assertIsNone(result["avg_wait_seconds"])

    def test_wait_metrics_and_guardrail(self):
        with TemporaryDirectory() as directory:
            with patch("monitoring.LOG_FILE", Path(directory) / "events.jsonl"):
                feature = "queue_random"
                record_event(feature, False, "user1", "success", wait_seconds=0)
                record_event(feature, False, "user2", "failure", wait_seconds=60)
                record_event(feature, False, "user2", "success")
                record_event(feature, True, "user3", "duplicate_lock", wait_seconds=30.01)

                self.assertEqual(get_metrics(feature, False)["avg_wait_seconds"], 30)
                self.assertEqual(get_metrics(feature, True)["avg_wait_seconds"], 30.01)
                self.assertEqual(get_metrics(feature, True)["duplicate_lock_rate"], 100)

                output = io.StringIO()
                with redirect_stdout(output):
                    print_report(features=(feature,))

        self.assertIn("30.00 s (PASS", output.getvalue())
        self.assertIn("30.01 s (FAIL", output.getvalue())

    def test_report_without_wait_samples(self):
        output = io.StringIO()
        with patch("monitoring.load_events", return_value=[]), redirect_stdout(output):
            print_report(features=("queue_random",))

        self.assertEqual(output.getvalue().count("Average wait time: N/A"), 2)


if __name__ == "__main__":
    unittest.main()
