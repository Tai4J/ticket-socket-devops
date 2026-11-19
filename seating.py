import random

import authz


def select_seat(user, seat_id):
    authz.require_login(user)
    return f"{user} selected {seat_id}"


def queue_order(user_ids, flag_on, seed=0):
    users = list(user_ids)
    if flag_on:  # F2 ON: randomize; OFF: keep first-come-first-served
        random.Random(seed).shuffle(users)
    return users
