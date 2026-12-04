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

Terminal 1 (server):

```powershell
$env:TICKET_PORT=9100; python server.py
```

Terminals 2 and 3 (two clients):

```powershell
$env:TICKET_PORT=9100; python client.py
```

1. Both clients choose `2` (view seats): one shows the seat map, the other the list (seat_map_view buckets by user).
2. Both choose `3` and enter `A3` → one gets "選位成功：A3" (seat booked), the other "座位已被選走" (seat already taken).
3. Choose `2` again → A3 now shows `[X]`.
4. Enter `Z9` → "座位格式錯誤" (invalid seat format).
5. After #24: `1` to log in; an admin chooses `4` to see the sold list, a normal user gets "沒有權限" (no permission).
6. After #25: select repeatedly in a fast loop → "操作太頻繁" (too many requests).
7. `5` to quit.

Backup plan: if the live demo fails, switch to pre-recorded screenshots (same steps).

## Visual rules

- Terminal screenshots: dark background, at least 20pt font, crop everything except the terminal window.
- At most one main idea per page; use a diagram or screenshot instead of a block of text.
- Every page has its number and the team name in the bottom-right corner.
