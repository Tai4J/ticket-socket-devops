# 12/15 Demo slide layout (#26)

Ten pages, about 12 minutes including the live demo. Each page lists its content, its visual, and who presents it.
Page 10 is reserved for next week's website. The Designer owns the visual design.

| # | Page | Content | Visual | Presenter |
| --- | --- | --- | --- | --- |
| 1 | Cover | Ticket grabbing system ticket-socket, five members and their roles, 12/15 | Title + seat map ASCII art as the background | PM |
| 2 | Problem | Two people grab the same seat at a popular show: check-then-act race → one seat sold twice. Someone spamming requests slows everyone down | Two people → same seat → both see "success" (wrong) | PM |
| 3 | Architecture | client.py ↔ TCP text protocol ↔ server.py (one thread per client) → handle_command → SeatBook (lock). Side modules: flags / seating / authz / ratelimit / monitoring | Block diagram, lock highlighted | PM |
| 4 | Protocol | LIST / SELECT / LOGIN / SOLD / QUIT; every reply is OK or ERR; LIST and SOLD end with END | One request/reply table + a terminal snippet | Developer A |
| 5 | Login and permissions | LOGIN, admin-only SOLD, ERR forbidden; secrets read from the environment | Two terminals: admin sees the sold list, a normal user is refused | Developer A / B |
| 6 | DevOps flow | issue → branch → PR template → review (assigned pairs) → CI green → squash merge; main is protected | Pipeline diagram + PR screenshot (approval + green checks) | Operator/QA |
| 7 | Feature flags | seat_map_view rolled out to part of the users; kill switch shuts it off at once | Two clients side by side: one sees the map, one sees the list | Designer |
| 8 | Live Demo | 1 server + 2 clients grab A3 live (script below) | Full-screen terminals, nothing else on the slide | Designer |
| 9 | Results | Test count, 50 threads grab one seat → exactly 1 winner, rate limit, monitoring log, CI run count | 3–4 big-number cards + one log screenshot | Operator/QA |
| 10 | Next week: website | (Reserved) the web version reuses SeatBook; only the entry point changes | Left blank / placeholder box | PM |

## Live Demo script (page 8)

Port 9000 is taken by a system service on some Windows machines, so the demo uses 9100.

Terminal 1 (server). The select limit is lowered to 2 per 10 seconds so the rate limit is easy to show by hand (the default is 5):

```powershell
$env:TICKET_PORT=9100; $env:TICKET_SELECT_LIMIT=2; python server.py
```

Terminals 2 and 3 (two clients):

```powershell
$env:TICKET_PORT=9100; python client.py
```

Demo users in users.json: alice (user, sees the list), carol (user, sees the seat map), bob (admin). Get the demo passwords from the PM; they are not in the repo.

1. Client 2 chooses `3` before logging in → "請先登入" (please log in first).
2. Client 2 logs in as alice, client 3 as carol (`1`).
3. Both choose `2` (view seats): carol sees the seat map, alice the list (seat_map_view buckets by user).
4. Both choose `3` and enter `A3` → one gets "選位成功：A3" (seat booked), the other "座位已被選走" (seat already taken).
5. carol chooses `2` again → A3 now shows `[X]`.
6. Enter `Z9` → "座位格式錯誤" (invalid seat format).
7. alice chooses `3` three times within 10 seconds → by the third try she gets "操作太頻繁" (too many requests). Failed selects count too.
8. alice chooses `4` → "沒有權限" (no permission). Client 3 logs in again as bob (`1`) and chooses `4` → the sold list.
9. `5` to quit.

Backup plan: if the live demo fails, switch to pre-recorded screenshots (same steps).

## Visual rules

- Terminal screenshots: dark background, at least 20pt font, crop everything except the terminal window.
- At most one main idea per page; use a diagram or screenshot instead of a block of text.
- Every page has its number and the team name in the bottom-right corner.
