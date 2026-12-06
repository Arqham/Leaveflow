# LeaveFlow

Small leave-management API: employees request leave, their manager approves or
rejects it, and yearly balances are deducted exactly once on approval.

## Setup

```powershell
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
```

## Run

```powershell
.venv\Scripts\uvicorn app.main:app --reload
```

Open http://127.0.0.1:8000/docs for the interactive API docs.
The database URL comes from `DATABASE_URL`; if unset it is
`sqlite:///./leaveflow.db`.

## Test

```powershell
.venv\Scripts\pytest -q --tb=short
```

## Seed demo data

```powershell
.venv\Scripts\python -m scripts.seed
```

This writes one HR (Asha), two managers, three employees, the leave types
`Annual` (20/year) and `Sick` (10/year), and four weekday holidays in the
current year, then prints their ids and holiday dates. It creates no balances
and no leave requests, and it refuses to run (exit code 1) if any employee
already exists. Use a fresh `DATABASE_URL` if you need to seed again.

## Authentication

Every request sends `X-Employee-Id: <int>`. The role comes from the employee
row (`employee`, `manager`, `hr`). There are no passwords or tokens.

## Endpoints

```
GET    /health
POST   /employees                    HR
GET    /employees                    HR
GET    /employees/{id}               HR, self, their manager
PATCH  /employees/{id}               HR
DELETE /employees/{id}               HR
POST   /leave-types                  HR
GET    /leave-types                  any authenticated
PATCH  /leave-types/{id}             HR
DELETE /leave-types/{id}             HR
POST   /holidays                     HR
GET    /holidays                     any    ?year=
DELETE /holidays/{id}                HR
GET    /employees/{id}/balances      self, their manager, HR   ?year=
POST   /leave-requests               any
GET    /leave-requests               scoped ?status=&employee_id=&from=&to=&page=&page_size=
GET    /leave-requests/{id}          owner, their manager, HR
POST   /leave-requests/{id}/approve  manager of the employee
POST   /leave-requests/{id}/reject   manager of the employee
POST   /leave-requests/{id}/cancel   owner
```

Lists return `{"items": [...], "page": 1, "page_size": 20, "total": 0}`.
An employee sees their own requests, a manager sees their own plus their direct
reports' requests, and HR sees all of them.

## Demo

1. Seed a fresh database and note the ids from the printout: HR is 1, managers
   are 2 and 3, employees are 4, 5 and 6, `Annual` is the first leave type.
2. Start the server and open `/docs`.
3. As employee 4, create a leave request that spans a Mon-Fri week containing
   one of the printed holiday dates. The stored `days` counts only working
   days, so the holiday and the weekend are excluded.

   ```powershell
   curl.exe -H "X-Employee-Id: 4" -H "Content-Type: application/json" -d '{"leave_type_id":1,"start_date":"YYYY-MM-DD","end_date":"YYYY-MM-DD"}' http://127.0.0.1:8000/leave-requests
   ```

4. As that employee's manager (2 or 3, per the printout), approve the request
   (`POST /leave-requests/{id}/approve`).
5. Check `GET /employees/4/balances` to see `used` increase by `days`, and
   `GET /leave-requests?status=APPROVED` to see the decision.

## Web UI

The demo client is plain HTML, CSS and JavaScript served by the same FastAPI
app at **`/ui/`** — no framework, no build step, no CDN.

Start the server and open `http://127.0.0.1:8000/ui/`.

Switch identity with the select in the sidebar, or type any employee id
(digits only, up to 18). The six seeded identities are:

| id | Name | Role |
|---|---|---|
| 1 | Asha | hr |
| 2 | Maya | manager |
| 3 | Rohan | manager |
| 4 | Priya | employee |
| 5 | Omar | employee |
| 6 | Neha | employee |

The sidebar shows the sections that identity can use:

| Section | Shown to | What it does |
|---|---|---|
| My leave | everyone | Balances, own requests, create and cancel |
| Your team - pending | anyone with decididable requests | Approve or reject |
| All requests | HR | Every request, read-only |
| Admin | HR | Employees, leave types, holidays |

Two things are worth knowing when you demo this:

- **The identity is a header, not a login.** `X-Employee-Id` is a demo
  convenience with no password or token. Do not expose it on an untrusted
  network.
- **Your team - pending is decided by data, not by role.** A decision is
  authorised by the manager relationship, so the section appears for a manager,
  and for HR when HR is the manager of someone with a pending request (in the
  seed, Asha manages Maya and Rohan). It never lists requests you cannot decide.

The UI has **no automated JavaScript tests**: there is no JS test runner and no
new dependency is allowed. `tests/test_ui.py` checks that the files are served,
that the OpenAPI contract still has exactly 20 operations, and that `app.js`
uses no unsafe DOM APIs and calls only the known routes. Behaviour is verified
by the manual pass in `docs/UI_PLAN.md` §8.7.

## Known limitations

- Only the employee's own manager can approve or reject; HR is allowed only when
  HR is that employee's manager.
- An employee with `manager_id` NULL has no approver, so their requests cannot
  be approved.
- The concurrency guard on request creation is a process-local lock, so it is
  single-process only.
