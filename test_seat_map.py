import contextlib
import io
import unittest

import seating
import toggle_demo

SEATS = ["A1", "A2", "A3", "A4", "B1", "B2", "B3", "B4"]
FLAG_ON = {"seat_map_view": {"enabled": True, "rollout": 100}}
FLAG_OFF_ROLLOUT = {"seat_map_view": {"enabled": True, "rollout": 0}}
FLAG_KILLED = {"seat_map_view": {"enabled": False, "rollout": 100}}


class SeatMapRenderTests(unittest.TestCase):
    def test_flag_on_prints_grid_with_headers_and_legend(self):
        out = seating.render_seats("alice", SEATS, sold=["A2", "B4"], flag_config=FLAG_ON)
        self.assertEqual(
            out,
            "   1   2   3   4\n"
            "A [ ] [X] [ ] [ ]\n"
            "B [ ] [ ] [ ] [X]\n"
            "\n"
            "[ ] available   [X] sold",
        )

    def test_all_seats_sold_shows_only_x(self):
        out = seating.render_seat_map(SEATS, sold=SEATS)
        grid = out.splitlines()[1:3]
        self.assertEqual(grid, ["A [X] [X] [X] [X]", "B [X] [X] [X] [X]"])

    def test_all_seats_empty_shows_no_x(self):
        out = seating.render_seat_map(SEATS, sold=[])
        grid = out.splitlines()[1:3]
        self.assertEqual(grid, ["A [ ] [ ] [ ] [ ]", "B [ ] [ ] [ ] [ ]"])

    def test_sold_seat_not_in_layout_is_rejected(self):
        with self.assertRaises(ValueError):
            seating.render_seat_map(SEATS, sold=["Z9"])

    def test_invalid_seat_id_is_rejected(self):
        with self.assertRaises(ValueError):
            seating.render_seat_map(["A1", "hello"])

    def test_special_seat_ids_are_rejected(self):
        # Column must start at 1 with no leading zero; row must be uppercase
        for bad in ["A0", "A-1", "A01", "a1", "A", "1A", " A1", "A1 ", "A1\n"]:
            with self.subTest(seat_id=bad):
                with self.assertRaises(ValueError):
                    seating.render_seat_map(["A1", bad])

    def test_valid_multi_letter_row_and_two_digit_column(self):
        out = seating.render_seat_map(["AA1", "AA12"], sold=["AA12"])
        self.assertTrue(out.splitlines()[1].startswith("AA [ ]"))
        self.assertTrue(out.splitlines()[1].endswith("[X]"))

    def test_no_seats_returns_empty_string(self):
        self.assertEqual(seating.render_seat_map([]), "")

    def test_missing_seat_leaves_gap_and_keeps_columns_aligned(self):
        out = seating.render_seat_map(["A1", "A2", "A3", "B1", "B3"])
        self.assertEqual(out.splitlines()[2], "B [ ]     [ ]")

    def test_two_digit_columns_stay_aligned(self):
        seats = [f"A{i}" for i in range(1, 11)]
        lines = seating.render_seat_map(seats, sold=["A10"]).splitlines()
        self.assertTrue(lines[0].endswith(" 10"))
        self.assertTrue(lines[1].endswith("[X]"))
        # column label "10" starts in the same column as seat A10's cell
        self.assertEqual(lines[0].index("10"), lines[1].rindex("[X]"))


class SeatListTests(unittest.TestCase):
    def test_flag_off_by_rollout_prints_original_list(self):
        out = seating.render_seats("alice", SEATS, sold=["A2"], flag_config=FLAG_OFF_ROLLOUT)
        self.assertEqual(out, "\n".join(f"Seat: {s}" for s in SEATS))

    def test_kill_switch_prints_original_list(self):
        out = seating.render_seats("alice", SEATS, sold=["A2"], flag_config=FLAG_KILLED)
        self.assertEqual(out, "\n".join(f"Seat: {s}" for s in SEATS))

    def test_demo_output_unchanged_when_flag_off(self):
        # Exact output printed by toggle_demo.show_seats(False) before this change
        expected = (
            "F1 OFF: Text Seat List\n"
            "Seat: A1\nSeat: A2\nSeat: A3\nSeat: B1\nSeat: B2\nSeat: B3\n"
        )
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            toggle_demo.show_seats(False)
        self.assertEqual(buf.getvalue(), expected)


if __name__ == "__main__":
    unittest.main()
