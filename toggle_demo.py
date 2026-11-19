
from flags import is_enabled
from seating import queue_order


def show_seats(flag_on):
    seats = ["A1", "A2", "A3", "B1", "B2", "B3"]

    if flag_on:
        print("F1 ON: Seat Map View")
        print("       STAGE")
        print("    [A1] [A2] [A3]")
        print("    [B1] [B2] [B3]")
    else:
        print("F1 OFF: Text Seat List")
        for seat in seats:
            print("Seat:", seat)


def show_queue(flag_on):
    users = ["user1", "user2", "user3", "user4", "user5"]

    if flag_on:
        print("F2 ON: Random Queue")
    else:
        print("F2 OFF: First-Come-First-Served")

    result = queue_order(users, flag_on, seed=42)
    print("Queue order:", result)


def run_demo():
    user_id = "demo_user"

    print("\n===== FEATURE TOGGLE DEMO =====")

    # F1 OFF
    show_seats(False)

    print("\n------------------------------")

    # F1 ON
    show_seats(True)

    print("\n------------------------------")

    # F2 OFF
    show_queue(False)

    print("\n------------------------------")

    # F2 ON
    show_queue(True)

    print("\n------------------------------")

    # Kill Switch demonstration
    print("KILL SWITCH DEMO")

    flags = {
        "seat_map_view": {
            "enabled": False,
            "rollout": 100
        },
        "queue_random": {
            "enabled": False,
            "rollout": 100
        }
    }

    f1 = is_enabled("seat_map_view", user_id, flags)
    f2 = is_enabled("queue_random", user_id, flags)

    print("Seat Map Enabled:", f1)
    print("Random Queue Enabled:", f2)

    print("Both experimental features are OFF.")


if __name__ == "__main__":
    run_demo()
