# ticket-socket-devops

DevOps course project at NTUST for **ticket-socket**, a TCP socket seat-booking (ticket rush) system.
Each course assignment adds a new practice to this repo. Assignment notes live in `docs/`.

台科大 DevOps 課程專題，對象是 ticket-socket（TCP Socket 選位搶票系統）。每次作業的說明放在 `docs/`。

## Assignments

| Assignment | Topic | Notes |
|---|---|---|
| A10 | Feature toggles and security demo | [docs/A10.md](docs/A10.md) · [code at tag `a10`](https://github.com/Tai4J/ticket-socket-devops/tree/a10) |
| A11 | Pull requests and code reviews | [docs/A11.md](docs/A11.md) |
| A12 | Term project progress: TCP server | [docs/A12.md](docs/A12.md) |

## Quick start

Requires Python 3.10 or newer. No third-party packages.

```
python -m unittest -v
```

## Project structure

```
flags.json / flags.py      # feature flags: hash-based rollout and kill switch
authz.py                   # server-side login and admin checks
seating.py                 # seat selection and queue ordering
server.py                  # TCP server: SeatBook, commands, one thread per client
monitoring.py              # guardrail metrics for queue experiments
test_*.py                  # unit tests
docs/                      # notes for each assignment
.github/                   # CI workflow, Dependabot, PR template, CODEOWNERS
```

## Team

| Member | GitHub | Role |
|---|---|---|
| 戴士傑 | [@Tai4J](https://github.com/Tai4J) | PM |
| 柯杰辰 | [@jasonko0607-ux](https://github.com/jasonko0607-ux) | Developer A |
| 任玟旗 | [@Bruce950304](https://github.com/Bruce950304) | Developer B |
| 王丞修 | [@Xiu-D](https://github.com/Xiu-D) | Designer |
| 李羿廷 | [@Lee-Yi-Ting](https://github.com/Lee-Yi-Ting) | Operator/QA |

## Contributing

`main` is protected: every change goes through a pull request with 1 approval and a passing `test` check.
See [CONTRIBUTING.md](CONTRIBUTING.md).
