
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

LOG_FILE = Path(__file__).with_name("monitoring_log.jsonl")
WAIT_LIMIT_SECONDS = 30


def record_event(feature, flag_on, user_id, event_type, wait_seconds=None):
    """Record an event. Supply the elapsed wait once per queue entry."""
    event = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "feature": feature,
        "flag_on": flag_on,
        "user_id": user_id,
        "event_type": event_type
    }
    if wait_seconds is not None:
        event["wait_seconds"] = wait_seconds

    with open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(json.dumps(event) + "\n")

    return event


def load_events():
    """Read all monitoring events."""
    if not LOG_FILE.exists():
        return []

    events = []
    with open(LOG_FILE, "r", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                events.append(json.loads(line))
    return events


def get_metrics(feature, flag_on):
    """Calculate metrics for one feature state."""
    events = [
        e for e in load_events()
        if e["feature"] == feature
        and e["flag_on"] == flag_on
    ]

    attempts = sum(
        e["event_type"] in ("success", "duplicate_lock", "failure")
        for e in events
    )

    successes = [
        e for e in events
        if e["event_type"] == "success"
    ]

    duplicate_errors = sum(
        e["event_type"] == "duplicate_lock"
        for e in events
    )

    user_counts = Counter(
        e["user_id"] for e in successes
    )

    max_seats = max(user_counts.values(), default=0)
    waits = [e["wait_seconds"] for e in events if e.get("wait_seconds") is not None]

    return {
        "feature": feature,
        "flag_on": flag_on,
        "attempts": attempts,
        "successful_selections": len(successes),
        "success_rate": round(
            len(successes) / attempts * 100, 2
        ) if attempts else 0,
        "duplicate_lock_errors": duplicate_errors,
        "duplicate_lock_rate": duplicate_errors / attempts * 100 if attempts else 0,
        "avg_wait_seconds": sum(waits) / len(waits) if waits else None,
        "max_seats_per_account": max_seats,
        "max_seat_share_percent": round(
            max_seats / len(successes) * 100, 2
        ) if successes else 0
    }


def print_report(features=("seat_map_view", "queue_random")):
    """Print ON/OFF monitoring results."""
    for feature in features:
        for state in (False, True):
            metrics = get_metrics(feature, state)

            print("\n------------------------------")
            print("Feature:", feature)
            print("State:", "ON" if state else "OFF")
            print("Attempts:", metrics["attempts"])
            print(
                "Successful selections:",
                metrics["successful_selections"]
            )
            print("Success rate:", metrics["success_rate"], "%")
            print(
                "Duplicate-lock errors:",
                metrics["duplicate_lock_errors"]
            )
            print(f"Duplicate-lock error rate: {metrics['duplicate_lock_rate']:.2f}%")
            if feature == "queue_random":
                wait = metrics["avg_wait_seconds"]
                if wait is None:
                    print("Average wait time: N/A (no samples)")
                else:
                    status = "PASS" if wait <= WAIT_LIMIT_SECONDS else "FAIL"
                    print(f"Average wait time: {wait:.2f} s ({status}, <= {WAIT_LIMIT_SECONDS} s)")
            print(
                "Max seats per account:",
                metrics["max_seats_per_account"]
            )
            print(
                "Max seat share:",
                metrics["max_seat_share_percent"], "%"
            )


if __name__ == "__main__":
    print_report()
