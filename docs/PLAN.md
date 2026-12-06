# LeaveFlow — implementation plan

Goal: pass docs/SPEC.md (including `## Approved decisions`) exactly. No extra features.
One block per session; each block ends with green pytest, pasted output, and commit `B<n>`.

Step map vs requested labels: **B7 = requested B6a**, **B8 = requested B6b**,
**B9 = old read step with B10 balances merged in**.
Steps 1–6 confirm: skeleton/config/DB/app factory with per-test isolation (B1),
models+constraints (B2), errors+auth (B3), employees CRUD (B4), leave types (B5),
holidays added (B6).

| Step | Files | Covers (SPEC rule / acceptance) | Tests prove | Status |
|---|---|---|---|---|
| B1 | requirements.txt, .env.example, app/{__init__,main,db}.py, tests/{conftest,test_health}.py | skeleton; create_app(database_url); DATABASE_URL env; engine+sessionmaker on app.state; per-test isolation; /health | health 200; two apps built with different temp DB URLs have different engines (no data assertions) | done |
| B2 | app/models.py, tests/test_models.py | 5 tables; decision_reason TEXT NULL (Q6); UNIQUE email/type name/holiday date/balance tuple; CHECK allowance>0, used>=0, days>0; FKs | create_all; unique & check IntegrityError; decision_reason exists | done |
| B3 | app/errors.py, app/deps.py, app/main.py (edit), tests/test_auth.py | error envelope §Errors; X-Employee-Id missing/unknown/inactive → 401; role from row | 401×4 (one message); active passes; envelope shape | done |
| B4 | app/routers/employees.py, app/services/employees.py, app/schemas/employees.py, tests/test_employees.py | Q2 validation; HR writes; self/manager/HR reads; role+manager_id filters; Q9 pagination; Q11 DELETE IN_USE | CRUD, dup email 409, bad/self manager 422, role-away-with-reports 409, 403 scopes, pagination 422, delete 409 | done |
| B5 | app/routers/leave_types.py, app/services/leave_types.py, app/schemas/leave_types.py, tests/test_leave_types.py | HR writes, any-auth GET; DUPLICATE; IN_USE; ALLOWANCE_BELOW_USED = MAX(used) all years (Q5); inactive type Q7 | 409s, 401, is_active CRUD and GET | done |
| B6 | app/routers/holidays.py, app/services/holidays.py, app/schemas/holidays.py, tests/test_holidays.py | HR POST/DELETE; any GET ?year=; duplicate date 409 DUPLICATE; missing id 404 (Q8) | create, year filter, delete, duplicate, 404, 403 | done |
| B7 | app/services/working_days.py, tests/test_working_days.py | pure count_working_days: Mon-Fri minus holidays, ≥1 (acceptance 5); tests written first, no app wiring | weekend only→0, holiday excluded, weekend+holiday span, one day, zero-day refusal input | done |
| B8 | app/services/leave_requests.py, app/routers/leave_requests.py, app/schemas/leave_requests.py, tests/test_create_request.py | create using B7 fn; Q3 precedence; days snapshot; used=0 row; OVERLAP/INSUFFICIENT_BALANCE/CROSS_YEAR/NO_WORKING_DAYS; inactive type 404 (Q7) | acceptance 1,2,5; each code; snapshot days; balance row created; inactive type 404 | done |
| B9 | app/routers/leave_requests.py (edit), app/services/leave_requests.py (edit), app/routers/balances.py, app/services/balances.py, tests/test_read_endpoints.py | list/get scope (employee/manager/HR); filters; from/to overlap; page envelope, Q9; employee_id outside scope 403; balances ?year=, Q12, Q13 | scopes, filters, pagination, 403, balances no-row=allowance | done |
| B10 | app/routers/leave_requests.py (edit), app/services/leave_requests.py (edit), tests/test_approve.py | manager-only 403; Q3 precedence; CAS rowcount PENDING→APPROVED; conditional balance UPDATE; deduct once; decided_by/at | ok deducts once; 403; second approve 409; insufficient 409; no negative; balance after approve reflects deduction | done |
| B11 | app/routers/leave_requests.py (edit), app/services/leave_requests.py (edit), tests/test_decide_request.py | reject manager-only, decision_reason (Q6), no balance; cancel owner/PENDING/UTC today<start injected (Q10), no balance | reject/cancel ok; 403; 409 illegal; 409 window; used unchanged | done |
| B12 | app/services/leave_requests.py (edit), tests/test_concurrency.py | acceptance 4; two concurrent approves deduct once; create guarded by module-level lock; SQLite busy_timeout=5000 | one 200/one 409; used == days; one 201/one 409 OVERLAP, single + single balance row; failed approve stays PENDING with null decided_by/at | done |
| B13 | README.md, scripts/seed.py, tests/test_seed.py, requirements.txt (pinned) | Q1 seed first HR direct DB; pinned deps | seed creates HR; pinned requirements install | done |
| B14 | docs/design-note.md, docs/claude-usage.md, tests/test_openapi.py, docs/PLAN.md (final statuses only) | /docs; acceptance 6; final statuses | /docs + /openapi.json 200; ≥15 tests total | done |
| B15 | app/errors.py, app/deps.py, app/main.py, tests/test_openapi.py, docs/design-note.md, docs/PLAN.md | OpenAPI: declare X-Employee-Id apiKey scheme and ErrorEnvelope for 401/403/404/409/422; no behaviour change | apiKey scheme present; 422 $ref is ErrorEnvelope; 130 tests pass | done |
| U1 | web/index.html, web/styles.css, web/app.js, app/main.py (mount only), tests/test_ui.py | Static UI at /ui: shell, identity, balances, api() envelope parsing, toast, dialog | /ui/ and assets served; OpenAPI still exactly 20 operations, no /ui path; unsafe DOM absent; only known routes called | done |
| U2 | web/index.html, web/app.js, web/styles.css | My requests list, create form (server-computed days), cancel with confirm; Cancel always rendered for own PENDING row | days come from the server; used stays 0 on create; 409 CANCEL_WINDOW_CLOSED reachable | done |
| U3 | web/app.js, web/index.html, web/styles.css | Team pending queue, approve, reject (blank reason sends {}); HR read-only All requests | Team gate is data-driven; Asha sees Maya and Rohan, not Priya; double-approve gives ILLEGAL_TRANSITION | done |
| U4 | web/app.js, web/index.html, web/styles.css | HR Admin: employees, leave types, holidays | IN_USE, ALLOWANCE_BELOW_USED and 422 details rendered | done |
| U5 | README.md, docs/design-note.md, docs/PLAN.md, docs/UI_PLAN.md | Web UI docs, design-note paragraph, status rows, §8.4 Cancel amendment | docs match behaviour; no JS test runner stated | done |

## Riskiest 3
- B8: most interacting create rules; precedence order must be exact (Q3).
- B10: exactly-once deduction needs CAS rowcount + conditional balance UPDATE on SQLite; no IntegrityError as control.
- B12: concurrency test can flake; depends on busy_timeout=5000 and separate sessions.

## Implementation clarifications
- Concurrency: CAS rowcount + conditional UPDATE rowcount. IntegrityError only for unique constraints (email, holiday date, balance tuple).
- SQLite busy_timeout=5000 kept; B12 depends on it.
- Q10 honoured: today injected into cancel_leave_request (None -> current UTC date).

## Remaining ambiguities (unresolved)
None — Q13–Q17 resolved in docs/SPEC.md §Approved decisions.
