# Design note

This note explains how LeaveFlow is put together and how it enforces the two
rules that matter most: a request is deducted exactly once, and one employee
cannot hold overlapping leave. It is written for a reviewer reading the code.

## Architecture

The app has three layers, each with one job.

- **Routers** (`app/routers/*.py`, one file per resource) parse input, call a
  service, and return the response model. They hold no business rules.
- **Services** (`app/services/*.py`) hold the business rules and all SQL.
- **Models** (`app/models.py`) are SQLAlchemy table definitions.

`create_app(database_url=None)` in `app/main.py` builds the FastAPI app, creates
the engine and sessionmaker, and puts both on `app.state`. `get_db` in
`app/db.py` reads them from there and yields one Session per request. Each write
service does its work and commits exactly once; a raised `AppError` rolls the
session back. `app/errors.py` turns every `AppError` into the one envelope
`{"error": {"code", "message", "details"}}`, and turns FastAPI's own validation
failures into the same shape as `VALIDATION_ERROR`. The generated OpenAPI
declares the `X-Employee-Id` apiKey header scheme and uses `ErrorEnvelope` for
401, 403, 404, 409, and 422. The trade-off is that these responses are declared
app-wide, so `/health` also lists codes it never returns.

## Invariant 1: exactly-once deduction

Approval is a compare-and-set, not a read-then-write. `approve_leave_request`
in `app/services/leave_requests.py`:

1. loads the request and checks the decision-maker and the current status;
2. runs `UPDATE leave_requests SET status='APPROVED', ... WHERE id=? AND
   status='PENDING'` and requires rowcount 1;
3. runs `UPDATE leave_balances SET used = used + days WHERE ... AND
   used + days <= yearly_allowance` and requires rowcount 1;
4. commits both in the same transaction, or rolls back and returns 409.

Two concurrent approvals of the same request cannot both win step 2: the second
`UPDATE` matches zero rows, so it returns 409 `ILLEGAL_TRANSITION`. The balance
cannot go negative because step 3 only matches a row where the addition stays
within the live `yearly_allowance`. There is no `SELECT` followed by a blind
`UPDATE`, so there is no lost update and no double deduction. The `used` value
is never written from a value read earlier in the request.

## Invariant 2: no overlap

Creation is a check-then-insert, so it is guarded by `_CREATE_LOCK`, a
module-level `threading.Lock` in `app/services/leave_requests.py`. The lock
covers the balance read, the overlap query, the balance-row insert, and the
request insert and commit. The overlap predicate inside `create_leave_request`
is: same employee, status PENDING or APPROVED, and
`existing.start_date <= new.end_date AND existing.end_date >= new.start_date`.
Two concurrent creates for the same employee therefore serialise: one inserts,
the other sees it and returns 409 `OVERLAP` with the winning request's id.

This lock is process-local, so it is correct for one process only. A production
deployment would replace it with a PostgreSQL exclusion constraint on the
employee and the date range, limited to PENDING and APPROVED rows. Approval
needs no lock: its compare-and-set plus conditional update is already atomic.

## Working days

`count_working_days` in `app/services/working_days.py` is a pure function: it
walks the date range, counts Monday to Friday, and skips dates in the holiday
set. It has no database access and no clock. At creation the service reads the
holidays for the request's start year, computes `days`, and stores that number
on the request. Later holiday edits never change an existing request: `days` is
a snapshot. The same-calendar-year rule (`CROSS_YEAR`) keeps the year
unambiguous, so a range never needs holidays from two years.

## API decisions

Q1. No unauthenticated bootstrap; `scripts/seed.py` writes the first HR directly.
Q2. Employee validation: name/email/role/manager rules, duplicate email 409.
Q3. In-handler order: load target 404, then authorise 403, then state rules.
Q4. Balance year is `start_date.year`; approval date is never used.
Q5. `ALLOWANCE_BELOW_USED` checks `MAX(used)` across all years.
Q6. `decision_reason` is a separate column; the employee's reason is never overwritten.
Q7. Inactive employee is 401; inactive leave type cannot be used for new requests (404).
Q8. Duplicate holiday date is 409 `DUPLICATE`; missing holiday id is 404.
Q9. Pagination is validated at the query layer (422), never clamped; lists sort by id.
Q10. Cancel uses the UTC date and requires strictly `today < start_date`; `today` is injected for tests.
Q11. `IN_USE` counts all requests regardless of status, plus direct reports.
Q12. Balances return every leave type, with `used` 0 when no row exists.
Q13. Balances default to the current UTC year when `?year=` is absent.
Q14. The request list without `?status=` returns all statuses.
Q15. `from > to` is 422 with details `{from, to}`.
Q16. Approval authority is the employee's manager at decision time, not creation time.
Q17. Deliverables are split: B13 is seed/README/requirements, B14 is the docs and OpenAPI test.

## Web UI

`web/` holds one page: `index.html`, `styles.css`, and `app.js`. `app/main.py`
mounts it with Starlette `StaticFiles` at `/ui`, so the UI ships with the same
process and the same test run. There is no framework, no build step, and no new
dependency: the browser loads the files as written.

The UI is a client, not a second implementation. It never computes `days`,
balances, overlap or permissions; it asks the API and formats the answer.
`app.js` sends `X-Employee-Id`, parses the one error envelope into a typed
error, and renders each code as a sentence. Every string that came from the
server is written with `textContent`, so API data can never become markup.

The one judgement the UI makes is which controls to show. That is a display
filter over server fields (`role`, `is_active`, `employee_id`, `start_date`),
and it only ever *removes* a button the server would refuse; it never lets an
action succeed that the API would reject. The clearest example is the Team
section: the API authorises a decision by `owner.manager_id`, so the UI shows
Team when the pending list it may decide is non-empty, not when the role is
`manager`. Asha is HR, but she manages Maya and Rohan, so she sees their
requests and the API accepts her decisions.

## Known limitations

- Authentication is one header, `X-Employee-Id`, with no password, token, or
  signature. It is suitable for a demo, not for an untrusted network.
- Only the employee's own manager can approve or reject. HR is allowed only
  when HR is that employee's manager.
- An employee whose `manager_id` is NULL has no approver, so their requests
  cannot be approved.
- The overlap guard is a single-process lock. Running more than one process
  would need the database-level exclusion constraint described above.
