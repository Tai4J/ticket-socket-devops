
from collections import Counter

# Simulated events for Assignment 10
# These are NOT real TCP Socket booking results.

experiments = {
    "OFF": [
        ("user1", "success"),
        ("user1", "success"),
        ("user1", "success"),
        ("user2", "success"),
        ("user3", "duplicate_lock"),
        ("user4", "failed"),
        ("user5", "failed"),
        ("user6", "failed"),
    ],
    "ON": [
        ("user1", "success"),
        ("user2", "success"),
        ("user3", "success"),
        ("user4", "success"),
        ("user5", "success"),
        ("user6", "duplicate_lock"),
        ("user7", "failed"),
        ("user8", "failed"),
    ],
}


def calculate_metrics(events):
    attempts = len(events)
    successes = [
        user for user, result in events
        if result == "success"
    ]

    duplicate_errors = sum(
        result == "duplicate_lock"
        for _, result in events
    )

    counts = Counter(successes)

    return {
        "attempts": attempts,
        "successes": len(successes),
        "success_rate": (
            len(successes) / attempts * 100
            if attempts else 0
        ),
        "duplicate_errors": duplicate_errors,
        "max_seats_per_account": max(
            counts.values(), default=0
        ),
    }


for state, events in experiments.items():
    result = calculate_metrics(events)

    print(f"\n===== Monitoring: {state} =====")
    print(f"Attempts: {result['attempts']}")
    print(f"Successful selections: {result['successes']}")
    print(f"Success rate: {result['success_rate']:.2f}%")
    print(f"Duplicate-lock errors: {result['duplicate_errors']}")
    print(
        "Max seats per account:",
        result["max_seats_per_account"]
    )
