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
- **H2 guardrail**: average wait time must stay under 30 seconds.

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
| 李羿廷 | Lee-Yi-Ting | Operator/QA | Task 3: toggles, tests, monitoring |

---

# A10：功能開關與安全示範（ticket-socket）

這是 DevSecOps 功能實驗的最小示範，包含兩個功能開關（F1 座位圖視覺化、F2 排隊隨機化）、伺服器端的權限檢查，以及單元測試。這是獨立的示範，尚未接上 ticket-socket 主程式。

## 功能

| 開關 | 功能 | 假設 |
|---|---|---|
| `seat_map_view` | 座位圖取代文字列表 | 提高成功選位率 |
| `queue_random` | 隨機排隊順序取代先到先得 | 降低單一帳號的最大佔座數 |

## 專案結構

```
flags.json                  # 開關設定（enabled、rollout 百分比）
flags.py                    # 開關邏輯：雜湊分組與 kill switch
authz.py                    # 伺服器端的登入與管理員檢查
seating.py                  # 選位與排隊順序
test_demo.py                # 單元測試，對應 TC-01 到 TC-10
.github/workflows/ci.yml    # GitHub Actions：push 時執行測試
```

## 本機執行

需要 Python 3.10 以上，不需要第三方套件。

```bash
python -m unittest -v
```

預期結果：12 個測試通過。

## 設計說明

- **Kill switch**：把 `"enabled": false` 設成關閉，無論 rollout 為多少，所有人都會關閉。
- **Rollout**：使用者會以「flag 名稱加使用者 ID」做雜湊，分到 0 到 99 的桶子中，同一使用者對同一個 flag 的結果永遠一致。
- **權限控管**：檢查在伺服器端（`authz.py`）執行。在前端隱藏按鈕不算權限控管。
- **密鑰**：程式碼中不存放任何密鑰，CI 會從 GitHub Secrets 注入 `SESSION_SECRET`。

## 限制

- 使用者與角色寫死在 `authz.py`，真實系統應改存資料庫。
- 未實作頻率限制與完整登入（OAuth/OIDC），僅在設計中說明。
- 開關變更寫入本機檔案，無法在多台伺服器間同步。

## 團隊

| 成員 | GitHub | 角色 | 任務 |
|---|---|---|---|
| 戴士傑 | Tai4J | PM | Task 1：團隊、目標、看板 |
| 柯杰辰 | jasonko0607-ux | Developer A | Task 2A：身分驗證與 RBAC |
| 任玟旗 | Bruce950304 | Developer B | Task 2B/C：Dependabot、密鑰、安全圖 |
| 王丞修 | Xiu-D | Designer | Task 3：假設與 UI 變體 |
| 李羿廷 | Lee-Yi-Ting | Operator/QA | Task 3：開關、測試、監控 |
