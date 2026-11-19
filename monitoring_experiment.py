from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import monitoring
from seating import queue_order

# Simulated events for Assignment 10
# These are NOT real TCP Socket booking results.

experiments = {
    "OFF": [
        ("user1", "success"),
        ("user1", "success"),
        ("user1", "success"),
        ("user2", "success"),
        ("user3", "duplicate_lock"),
        ("user4", "failure"),
        ("user5", "failure"),
        ("user6", "failure"),
    ],
    "ON": [
        ("user1", "success"),
        ("user2", "success"),
        ("user3", "success"),
        ("user4", "success"),
        ("user5", "success"),
        ("user6", "duplicate_lock"),
        ("user7", "failure"),
        ("user8", "failure"),
    ],
}

def run_experiment():
    """Run fixed selection scenarios and model one queue entry per account."""
    feature = "queue_random"
    service_interval_seconds = 8
    print("Simulated queue only: simultaneous arrivals, one admission every 8 s.")
    with TemporaryDirectory() as directory:
        with patch.object(monitoring, "LOG_FILE", Path(directory) / "events.jsonl"):
            for state, events in experiments.items():
                flag_on = state == "ON"
                users = list(dict.fromkeys(user for user, _ in events))
                queue = queue_order(users, flag_on, seed=42)
                waits = {
                    user: index * service_interval_seconds
                    for index, user in enumerate(queue)
                }
                for user, event_type in events:
                    monitoring.record_event(
                        feature, flag_on, user, event_type,
                        wait_seconds=waits.pop(user, None),
                    )

            monitoring.print_report(features=(feature,))


if __name__ == "__main__":
    run_experiment()
