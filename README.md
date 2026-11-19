# A10: Feature Toggles and Security Demo (ticket-socket)

A minimal demo for the DevSecOps feature experiment. It shows two feature toggles
(F1 seat map view, F2 queue randomization), a server-side role check, and unit tests.
This is a standalone demo, not yet connected to the ticket-socket main program.

## Features

| Flag | Feature | Hypothesis |
|---|---|---|
| `seat_map_view` | Seat map view instead of text list | Raises successful seat selection rate |
| `queue_random` | Randomized queue order instead of first-come-first-served | Reduces max seats held by one account |

## Project structure

```
flags.json                  # flag config (enabled, rollout %)
flags.py                    # toggle logic: hash-based rollout and kill switch
authz.py                    # server-side login and admin checks
seating.py                  # seat selection and queue ordering
test_demo.py                # unit tests, mapped to TC-01 to TC-10
.github/workflows/ci.yml    # GitHub Actions: run tests on push
```

## Run locally

Requires Python 3.10 or newer. No third-party packages.

```bash
python -m unittest -v
```

Expected: 12 tests pass.

## Design notes

- **Kill switch**: setting `"enabled": false` turns a flag off for everyone, regardless of rollout.
- **Rollout**: users are assigned to a bucket (0–99) by hashing `flag name + user ID`,
  so the same user always gets the same result for the same flag.
- **Access control**: checks run on the server (`authz.py`). Hiding a button in the UI is not access control.
- **Secrets**: none are stored in code. CI injects `SESSION_SECRET` from GitHub Secrets.

## Limitations

- Users and roles are hard-coded in `authz.py`. A real system would store them in a database.
- Rate limiting and full login (OAuth/OIDC) are not implemented; they are covered in the design only.
- Flag changes are written to a local file, so they do not sync across multiple servers.

## Team

| Member | GitHub | Role | Task |
|---|---|---|---|
| 戴士傑 | Tai4J | PM | Task 1: team, goal, board |
| 柯杰辰 | jasonko0607-ux | Developer A | Task 2A: authentication, RBAC |
| 任玟旗 | Bruce950304 | Developer B | Task 2B/C: Dependabot, secrets, security diagram |
| 王丞修 | Xiu-D | Designer | Task 3: hypotheses, UI variants |
| 李羿廷 | Lee-Yi-Ting | Operator/QA | Task 3: toggles, tests, monitoring |# ticket-socket-devops
