# LeaveFlow — frozen spec

## Stack
Python 3.12+, FastAPI, Pydantic v2, SQLAlchemy 2.x, SQLite, pytest, httpx.

## Auth
Every request sends X-Employee-Id: <int>.
Missing, unknown, or inactive employee -> 401 UNAUTHENTICATED.
Role comes from the employee row: employee | manager | hr.
No JWT, no passwords, no sessions.

## Tables
employees(id, name, email UNIQUE, role, manager_id -> employees.id NULL,
          is_active, created_at)
leave_types(id, name UNIQUE, yearly_allowance INT > 0, is_active)
holidays(id, holiday_date UNIQUE, name)
leave_balances(id, employee_id, leave_type_id, year, used INT >= 0,
               UNIQUE(employee_id, leave_type_id, year))
leave_requests(id, employee_id, leave_type_id, start_date, end_date,
               days INT > 0, status, reason, decided_by, decided_at, created_at)

Allowance is read live from leave_types. A balance row stores only used.
remaining = yearly_allowance - used (used = 0 when no row exists).
A balance row is created with used = 0 when a request is created.

## Working days
Mon-Fri, minus rows in holidays. days >= 1 or the request is refused.
start_date and end_date must be in the same calendar year; otherwise
422 CROSS_YEAR. The computed days is stored on the request as a snapshot.

## Status machine
PENDING -> APPROVED | REJECTED | CANCELLED. Nothing else.
Any other transition -> 409 ILLEGAL_TRANSITION.

## Rules
- Only the employee's manager approves or rejects. HR is not allowed
  unless HR is that employee's manager. Otherwise 403 FORBIDDEN.
- Cancel: owner only (403), PENDING only (409 ILLEGAL_TRANSITION),
  and today < start_date (409 CANCEL_WINDOW_CLOSED). No balance change.
- end_date >= start_date, else 422 INVALID_DATE_RANGE.
- No overlap with the same employee's PENDING or APPROVED leave,
  else 409 OVERLAP with details.request_id.
- days must be <= remaining at creation and again at approval,
  else 409 INSUFFICIENT_BALANCE.
- Balance can never go negative: conditional UPDATE at approval.
- Deduct exactly once: status compare-and-set plus conditional balance
  UPDATE in one transaction.
- Lowering a leave type's allowance below the highest used days for that
  year -> 409 ALLOWANCE_BELOW_USED.

Overlap means: existing.start_date <= new.end_date AND
existing.end_date >= new.start_date, same employee, status PENDING or APPROVED.

## Errors
{"error": {"code": "SNAKE_CASE", "message": "text", "details": {}}}
Codes: UNAUTHENTICATED 401, FORBIDDEN 403, NOT_FOUND 404,
VALIDATION_ERROR 422, INVALID_DATE_RANGE 422, CROSS_YEAR 422,
NO_WORKING_DAYS 422, OVERLAP 409, INSUFFICIENT_BALANCE 409,
ILLEGAL_TRANSITION 409, CANCEL_WINDOW_CLOSED 409, DUPLICATE 409,
IN_USE 409, ALLOWANCE_BELOW_USED 409.

## Endpoints
GET    /health
POST   /employees                    HR
GET    /employees                    HR    ?role=&manager_id=&page=&page_size=
GET    /employees/{id}               HR, self, their manager
PATCH  /employees/{id}               HR
DELETE /employees/{id}               HR    409 IN_USE if reports or requests

POST   /leave-types                  HR
GET    /leave-types                  any authenticated
PATCH  /leave-types/{id}             HR
DELETE /leave-types/{id}             HR    409 IN_USE if referenced

POST   /holidays                     HR
GET    /holidays                     any   ?year=
DELETE /holidays/{id}                HR

GET    /employees/{id}/balances      self, their manager, HR   ?year=

POST   /leave-requests               any   {leave_type_id,start_date,end_date,reason?}
GET    /leave-requests               scoped
       ?status=&employee_id=&from=&to=&page=&page_size=
GET    /leave-requests/{id}          owner, their manager, HR
POST   /leave-requests/{id}/approve  manager of the employee
POST   /leave-requests/{id}/reject   manager of the employee  {reason?}
POST   /leave-requests/{id}/cancel   owner

Pagination response: {"items": [...], "page": 1, "page_size": 20, "total": 0}
page_size default 20, max 100.
List scope: employee -> own; manager -> own + direct reports; HR -> all.
employee_id filter outside scope -> 403.
from/to filter by overlap with the request range.
Reject and cancel never touch the balance.

## Acceptance checks
1. Overlapping request -> 409 with a clear body.
2. Requesting more days than the balance -> rejected.
3. Non-manager approving -> 403.
4. Approving the same request twice, concurrently, deducts only once.
5. Leave spanning a weekend and a holiday counts only working days.
6. pytest passes with at least 15 meaningful tests; /docs renders.

## Approved decisions
Q1. No unauthenticated bootstrap. scripts/seed.py writes the first HR directly
    to the DB; POST /employees always requires HR; tests use session fixtures.
Q2. name 1-100; email lowercased + basic regex, unique; role enum default
    employee; manager_id optional, must be active with role manager|hr, not
    self; duplicate email 409 DUPLICATE. PATCH may change role, but moving away
    from manager|hr while having direct reports -> 409 IN_USE. No deeper cycle
    detection; scoping uses direct reports only.
Q3. In-handler precedence: load target 404 -> authorize 403 -> state rules.
    Create: type exists/active 404 -> INVALID_DATE_RANGE -> CROSS_YEAR ->
    NO_WORKING_DAYS -> INSUFFICIENT_BALANCE -> OVERLAP.
    Approve: 404 -> 403 -> ILLEGAL_TRANSITION -> INSUFFICIENT_BALANCE.
    Schema 422 is FastAPI's responsibility before the handler.
Q4. Balance year = start_date.year. Approval date is never used.
Q5. ALLOWANCE_BELOW_USED checks MAX(used) across all years for that leave type.
Q6. Add decision_reason TEXT NULL to leave_requests. Reject stores body.reason
    there; the employee's reason is never overwritten; approve leaves it NULL.
Q7. Inactive employee -> 401 at auth; existing requests and decisions still
    work. Inactive leave type cannot be used for new requests (404); GET
    /leave-types returns all with is_active.
Q8. Duplicate holiday date 409 DUPLICATE; missing holiday id 404.
Q9. page >= 1 and 1 <= page_size <= 100 validated at the query layer (422).
    No clamping. All lists sort by id ASC; total counts before pagination.
Q10. Cancel uses UTC date and strictly today < start_date. Inject
     today: date | None = None into the cancel service so tests pass a date.
Q11. IN_USE counts all requests regardless of status, plus direct reports.
Q12. Balances return all leave types, used from the row or 0.
Q13. GET /employees/{id}/balances without ?year= defaults to the current UTC year.
Q14. GET /leave-requests without ?status= returns all statuses.
Q15. from > to returns 422 VALIDATION_ERROR with details {from, to}.
Q16. Approval authority is the employee's manager at decision time, not at
     creation time. No historical manager snapshot.
Q17. Split the deliverables step into two:
     B13: README.md, scripts/seed.py, tests/test_seed.py, requirements.txt (pinned)
     B14: docs/design-note.md, docs/claude-usage.md, tests/test_openapi.py,
          docs/PLAN.md (final statuses only)
