import json
import os
import tempfile
import unittest

import authz
import flags
import seating


class FlagTests(unittest.TestCase):
    def test_tc01_seat_map_on_when_rollout_full(self):  # TC-01
        f = {"seat_map_view": {"enabled": True, "rollout": 100}}
        self.assertTrue(flags.is_enabled("seat_map_view", "alice", f))

    def test_tc02_seat_map_off_when_rollout_zero(self):  # TC-02
        f = {"seat_map_view": {"enabled": True, "rollout": 0}}
        self.assertFalse(flags.is_enabled("seat_map_view", "alice", f))

    def test_tc03_kill_switch_overrides_rollout(self):  # kill switch
        f = {"seat_map_view": {"enabled": False, "rollout": 100}}
        self.assertFalse(flags.is_enabled("seat_map_view", "alice", f))

    def test_tc09_same_user_same_group(self):  # TC-09
        f = {"queue_random": {"enabled": True, "rollout": 50}}
        results = {flags.is_enabled("queue_random", "carol", f) for _ in range(20)}
        self.assertEqual(len(results), 1)

    def test_missing_flag_defaults_off(self):
        self.assertFalse(flags.is_enabled("unknown", "alice", {}))


class AuthTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "flags.json")
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump({"queue_random": {"enabled": True, "rollout": 50}}, f)

    def tearDown(self):
        self.tmp.cleanup()

    def test_tc04_user_cannot_switch_flag(self):  # TC-04
        with self.assertRaises(PermissionError):
            authz.set_flag("alice", "queue_random", False, self.path)

    def test_admin_can_switch_flag(self):
        authz.set_flag("bob", "queue_random", False, self.path)
        self.assertFalse(flags.load_flags(self.path)["queue_random"]["enabled"])

    def test_tc07_anonymous_cannot_select_seat(self):  # TC-07
        with self.assertRaises(PermissionError):
            seating.select_seat(None, "A1")

    def test_logged_in_user_can_select_seat(self):
        self.assertEqual(seating.select_seat("alice", "A1"), "alice selected A1")


class QueueTests(unittest.TestCase):
    def test_tc05_random_order_is_permutation(self):  # TC-05
        users = [f"u{i}" for i in range(20)]
        out = seating.queue_order(users, flag_on=True, seed=1)
        self.assertEqual(sorted(out), sorted(users))
        self.assertNotEqual(out, users)

    def test_tc06_fifo_when_off(self):  # TC-06
        users = ["u1", "u2", "u3"]
        self.assertEqual(seating.queue_order(users, flag_on=False), users)

    def test_tc10_kill_switch_restores_fifo(self):  # TC-10
        users = [f"u{i}" for i in range(20)]
        f = {"queue_random": {"enabled": False, "rollout": 100}}
        flag_on = flags.is_enabled("queue_random", "alice", f)
        self.assertEqual(seating.queue_order(users, flag_on, seed=1), users)


if __name__ == "__main__":
    unittest.main()
