import random
import re

import authz
import flags

SEAT_MAP_FLAG = "seat_map_view"
# Row = uppercase letters, column = positive integer without leading zeros
# ("A1", "B12"). Rejects "A0", "A01", "A-1", "a1" so every seat maps to
# exactly one grid cell.
SEAT_ID_PATTERN = re.compile(r"^([A-Z]+)([1-9]\d*)$")
EMPTY_CELL = "[ ]"
SOLD_CELL = "[X]"
LEGEND = f"{EMPTY_CELL} available   {SOLD_CELL} sold"


def select_seat(user, seat_id):
    authz.require_login(user)
    return f"{user} selected {seat_id}"


def queue_order(user_ids, flag_on, seed=0):
    users = list(user_ids)
    if flag_on:  # F2 ON: randomize; OFF: keep first-come-first-served
        random.Random(seed).shuffle(users)
    return users


def render_seat_list(seats):
    # F1 OFF: the original text list, one "Seat: A1" line per seat
    return "\n".join(f"Seat: {seat}" for seat in seats)


def _parse_seat_id(seat_id):
    match = SEAT_ID_PATTERN.fullmatch(seat_id)  # also rejects "A1\n"
    if not match:
        raise ValueError(f"invalid seat id: {seat_id!r} (expected row letters + column from 1, e.g. 'A1')")
    return match.group(1), int(match.group(2))


def render_seat_map(seats, sold=()):
    # F1 ON: text grid with column numbers on top, row letters on the left
    # and a legend at the bottom. "A1" means row A, column 1.
    if not seats:
        return ""

    parsed = [_parse_seat_id(seat) for seat in seats]
    sold = set(sold)
    unknown = sold - set(seats)
    if unknown:
        raise ValueError(f"sold seats not in layout: {sorted(unknown)}")

    rows = list(dict.fromkeys(row for row, _ in parsed))  # keep input order
    max_col = max(col for _, col in parsed)
    existing = set(seats)
    label_width = max(len(row) for row in rows)
    cell_width = max(len(EMPTY_CELL), len(str(max_col)))

    header = " " * label_width + " " + " ".join(
        f"{col:^{cell_width}}" for col in range(1, max_col + 1)
    )
    lines = [header.rstrip()]
    for row in rows:
        cells = []
        for col in range(1, max_col + 1):
            seat_id = f"{row}{col}"
            if seat_id not in existing:
                cell = ""  # gap in the layout (e.g. an aisle)
            elif seat_id in sold:
                cell = SOLD_CELL
            else:
                cell = EMPTY_CELL
            cells.append(f"{cell:^{cell_width}}")
        lines.append((f"{row:<{label_width}} " + " ".join(cells)).rstrip())

    lines.append("")
    lines.append(LEGEND)
    return "\n".join(lines)


def render_seats(user_id, seats, sold=(), flag_config=None):
    # The flag decides the view; flags.is_enabled loads flags.json when
    # flag_config is None, so this module never reads the file itself.
    if flags.is_enabled(SEAT_MAP_FLAG, user_id, flag_config):
        return render_seat_map(seats, sold)
    return render_seat_list(seats)
