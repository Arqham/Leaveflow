# LeaveFlow — web UI plan

Status: **planned, not implemented**; §8 is the D1 design contract. This
document covers the UI blocks U1–U5. The API and `docs/SPEC.md` stay frozen; the
UI is a demo client on top of the existing 20 operations.

- Repo state when written: `master` at `350da0e`, tag `v1.1`, tree clean.
- Existing suite: 130 tests passing. It must stay green after every block.
- UI stack: plain HTML/CSS/JS served by Starlette `StaticFiles`. **No new
  dependency, no build step, no CDN.**

---

## 1. Goal

Give a reviewer a clickable client for the API: switch identity, see balances,
create and cancel leave, approve or reject as a manager, and manage master data
as HR. It is a demo, not a product: no login, no client-side business rules, no
framework.

## 2. Hard constraints

1. No new packages. `requirements.txt` is not touched.
2. No `GET /` route. The UI is mounted at `/ui`; `tests/test_openapi.py` pins
   exactly 20 operations and must keep passing.
3. No API changes: no new routes, fields, status codes or messages.
4. No client-side calculation of `days`, balances or permissions. The server is
   the only source of truth; the UI hides actions that are obviously impossible.
5. API strings are rendered with `textContent` / `createElement`, never with
   `innerHTML`. No XSS.
6. One block per session. Only the files listed for that block.
7. Every block ends with real pytest output, a diff summary, an explanation in
   plain English, a `docs/PLAN.md` row, and one commit with explicit paths.

## 3. Architecture

```
browser
  |
  |  GET /ui/  ->  web/index.html
  |  GET /ui/app.js, /ui/styles.css
  v
StaticFiles mount (Starlette)
  |
  |  fetch() with X-Employee-Id
  v
Existing FastAPI API (unchanged)
```

- `app/main.py` mounts `StaticFiles(directory=<repo>/web, html=True)` at `/ui`.
  The directory is resolved absolutely from `app/main.py`, so tests and uvicorn
  work from any cwd.
- One page, no router. Sections are toggled by a small `showSection()` helper;
  the navigation is a sidebar (see §8.1).
- `app.js` has no build step and no imports. One IIFE or plain top-level code.

## 4. Identity and roles

The API cannot list employees for a non-HR caller (`GET /employees` is HR-only),
so the picker is seeded:

| id | Name | Role |
|---|---|---|
| 1 | Asha | hr |
| 2 | Maya | manager |
| 3 | Rohan | manager |
| 4 | Priya | employee |
| 5 | Omar | employee |
| 6 | Neha | employee |

The bar has a select with those six and a free-text id field for any other row.
On change the UI calls `GET /employees/{id}` — self-read is allowed for every
role — and uses the response for name and role. A 401 clears the identity.

Role decides the sections:

| Section | Visible to | Data |
|---|---|---|
| My leave | everyone | own requests + own balances |
| Team | manager | `GET /leave-requests?status=PENDING`, own row excluded |
| All requests | hr | `GET /leave-requests`, read-only |
| Admin | hr | employees, types, holidays |

HR cannot approve unless HR is that employee's manager. The Team section is
manager-only for that reason; Asha's ability to approve Maya/Rohan is a manager
relationship, not an HR power.

## 5. Screens and API calls

| Screen | Calls |
|---|---|
| Identity | `GET /employees/{id}` |
| Balances | `GET /employees/{id}/balances?year=<current>` |
| My leave list | `GET /leave-requests?page_size=100` (scoped) |
| Create request | `GET /leave-types`, `POST /leave-requests` |
| Cancel | `POST /leave-requests/{id}/cancel` |
| Team queue | `GET /leave-requests?status=PENDING&page_size=100` |
| Approve / reject | `POST /leave-requests/{id}/approve`, `.../reject` |
| HR all requests | `GET /leave-requests?page_size=100` |
| Admin employees | `GET/POST/DELETE /employees...` |
| Admin types | `GET/POST/PATCH/DELETE /leave-types...` |
| Admin holidays | `GET/POST/DELETE /holidays...` |

Lists are capped at 100 rows in v1. If `total > 100`, the UI shows
"showing first 100" — no pagination controls. Documented limitation.

## 6. State, errors, rendering

```js
const state = {
  me: null,          // {id, name, role, manager_id}
  types: [],         // GET /leave-types
  balances: [],      // GET /employees/{me.id}/balances
  requests: [],      // GET /leave-requests (scoped)
  queue: [],         // GET /leave-requests?status=PENDING (manager)
  admin: { employees: [], types: [], holidays: [] }
};
```

- `api(path, {method, body})` adds `X-Employee-Id`, sends JSON when there is a
  body, and returns parsed JSON. On `!ok` it parses
  `{"error":{code,message,details}}` and throws a typed error.
- `204` returns `null` (delete responses have no body).
- Errors render as `code — message`, with `details` on a second line. Toasts
  are `aria-live="polite"`; form errors also appear inline next to the form.
- 401: clear `state.me`, show "not authorized", focus the identity select.
- 403: keep the session, show the envelope (for example "HR role required").
- Loading: disable the submit button and show "Working…".
- Empty states: "No requests yet", "No pending requests".

## 7. Blocks

### U1 — shell, identity, balances

**Files:** `web/index.html`, `web/styles.css`, `web/app.js`,
`app/main.py` (mount only), `tests/test_ui.py`, `docs/PLAN.md`

Deliverables:

- `StaticFiles` mount at `/ui` with `html=True`, absolute directory.
- Page skeleton: sidebar (brand, identity block with select + custom id + Use,
  section nav), main pane, toast container.
- `api()` wrapper, envelope parsing, toast, `setIdentity(id)`.
- "My leave" panel with balance cards: type name, allowance, used, remaining.
- Tabs other than "My leave" exist but are empty placeholders.
- `tests/test_ui.py`:
  - `GET /ui/` is 200 and `text/html`;
  - `GET /ui/app.js` and `/ui/styles.css` are 200;
  - `GET /openapi.json` still has exactly 20 operations;
  - no OpenAPI path starts with `/ui`.

**Acceptance:** pytest green (130 + new); choosing 4, 2 and 1 shows Priya, Maya
and Asha with the right balances.

### U2 — employee flows

**Files:** `web/index.html`, `web/app.js`, `web/styles.css`, `docs/PLAN.md`

Deliverables:

- "My leave": list of own requests, newest first for display, with type name,
  dates, `days`, status badge, reason.
- New request form: active types only, `start_date`, `end_date`, optional
  reason. `POST /leave-requests`. On success show the server's `days` in the
  toast and refresh list + balances.
- Cancel button only when the row is mine, `PENDING`, and `start_date` is after
  today (ISO string compare). `POST .../cancel` with a confirm step. Render
  `CANCEL_WINDOW_CLOSED` and `ILLEGAL_TRANSITION` visibly.
- No day arithmetic in JS.

**Acceptance:** as Priya, create `2026-01-12 → 2026-01-16` and see `days 4`;
balances stay `used 0`; cancel a 2027 request (200); cancel a past request and
see 409 `CANCEL_WINDOW_CLOSED`.

### U3 — manager approvals, HR read-only

**Files:** `web/app.js`, `web/index.html`, `web/styles.css`, `docs/PLAN.md`

Deliverables:

- Team queue from `GET /leave-requests?status=PENDING`. A manager's list is
  already scoped by the API to their reports, so only `employee_id === me.id`
  is dropped. HR's list is scoped to **all** requests, so HR filters the queue
  to employees whose `manager_id` is the caller. The section shows when
  `role === "manager"` or that decidable queue is non-empty; the filter exists
  because the API authorises a decision by relationship, not by role.
- Approve and reject buttons. Reject asks for an optional reason and sends
  `{"reason": ...}`; a blank reason sends `{}`. Refresh the queue after a
  decision.
- "All requests" section only for `role === "hr"`, read-only.
- Envelope errors are shown, including 409 `ILLEGAL_TRANSITION` and 403.

**Acceptance:** as Maya, approve Priya's pending request and see it approved
once; approve again and see 409 `ILLEGAL_TRANSITION`. As Rohan, Priya's request
is not in the queue. As Asha (HR, and manager of Maya and Rohan), Team shows
Maya's and Rohan's pending rows and she can approve them; Priya's request never
appears in her queue. All requests stays read-only with no decision controls.

### U4 — HR admin

**Files:** `web/app.js`, `web/index.html`, `web/styles.css`, `docs/PLAN.md`

Deliverables:

- "Admin" section only for `role === "hr"`.
- Employees: list (`page_size=100`), create (name, email, role, optional
  manager), delete. Show 409 `IN_USE` and 422 `details`.
- Leave types: list, create, edit `yearly_allowance` via `PATCH`, delete. Show
  409 `ALLOWANCE_BELOW_USED` and 409 `IN_USE`.
- Holidays: list with year filter, create, delete.
- Refresh the affected list after each action.

**Acceptance:** create a type, a holiday and an employee; deleting a referenced
type shows `IN_USE`; lowering an allowance below used shows
`ALLOWANCE_BELOW_USED`.

### U5 — documentation and final verification

**Files:** `README.md`, `docs/PLAN.md`, `docs/design-note.md`

Deliverables:

- README "Web UI" section: URL, seeded identities, sections, demo-only identity
  note.
- Design note: one paragraph on static files, no framework, API as the only
  source of truth.
- PLAN rows U1–U4 final.
- Full suite green; manual browser pass as Priya, Maya and Asha.

## 8. Visual design spec

Contract for `web/styles.css`; U1–U4 invent nothing outside this section.

### 8.1 App shell

- ≥900px: fixed 240px sidebar (brand, identity, section nav, demo note); content
  max 1120px, 32px gutter.
- 640–899px: same markup as a sticky top bar — brand and identity, then a
  horizontally scrolling nav row.
- <640px incl. 360px: one column, 16px gutter, stacked cards, full-width
  buttons, scrolling nav.
- Spacing 4/8/12/16/24/32/48 only; title 8px above the first card, cards 16px
  apart.

### 8.2 Tokens

- All on `:root`, light only; measured contrast in brackets.
- Surfaces `--surface #FFFFFF`, `--page #F3F5F7`; `--line #DFE3EA` hairlines
  only; `--control-border #7A8496` (3.8:1) on inputs, selects and secondary
  buttons, where the outline is how the control is found (WCAG 1.4.11).
- Text `--ink #1F2937` (15:1), `--muted #5B6475` (6.0:1 white, 5.4:1 page);
  brand `--navy #1F2A44` (14:1), `--teal #1B6E63` (6.1:1); danger
  `--danger #B42318` (6.6:1). `--teal-mark #2A9D8F` is 3.0:1 — decoration only.
- Type 12/14/16/20/26/32; body 16/1.5, headings 1.25; weights 400/600; system
  stack, no external font. Radii 6/10/999; one 1px border, no shadows.
- Focus `outline: 2px solid var(--teal); outline-offset: 2px` on
  `:focus-visible`; never remove an outline without a replacement.
- Status pills, word always present: PENDING `#FDF3E3`/`#8A5A12`, APPROVED
  `#E6F4F1`/`#1B6E63`, REJECTED `#FDECEA`/`#B42318`, CANCELLED
  `#EEF0F3`/`#4A5468`.

### 8.3 Components

- Buttons 40px (36 compact): primary navy fill/white text, secondary white with
  `--control-border`, danger white with red text/border (solid red only on the
  dialog confirm), ghost text-only for row Cancel. In flight: trigger disabled,
  form `aria-busy="true"`, label "Requesting…"/"Approving…".
- Field: visible `<label for>`, hint via `aria-describedby`, error in `--danger`
  with `role="alert"` and `aria-invalid="true"`; never clear input. Every input
  has a label; buttons are `type="button"` unless submitting.
- Card 10px radius, 1px `--line`, 16–24px padding. Request row: type and dates
  as title, `days` and pill right, reason/decision reason muted, actions
  bottom-right.
- Toast `aria-live="polite"` (success auto-dismisses, errors stay). Confirm
  dialog is native `<dialog>` + `showModal()`: browser handles Escape, focus trap
  and focus return; Cancel is first and focused. Empty state: one sentence plus
  one next action. Loading: `aria-busy` plus muted "Loading…", never a blank
  page.

### 8.4 Interaction

- One primary action per screen: "Request leave" (My leave), "Approve" per row
  (Team), the active subsection's "Add" (Admin); no competing filled button.
- Disable the trigger and its form in flight; double submit must be impossible.
- Cancel leave, reject and deletes go through the confirm dialog, naming the
  record and consequence. No `alert()`, `confirm()` or `prompt()`; no
  `innerHTML` with API data — use `textContent`/`createElement`.
- Errors focus the offending field; a closed dialog returns focus to its trigger;
  Escape closes only the dialog.
- Always render "Cancel request" **and keep it enabled** for your own PENDING
  row. When leave has started, show a muted "Leave has started" hint; the click
  still reaches the server and the real `409 CANCEL_WINDOW_CLOSED` is rendered
  inline and as a toast. A disabled control would make the §7-U2 acceptance
  step impossible to perform.

### 8.5 Microcopy

- Statuses: Pending, Approved, Rejected, Cancelled — never the raw enum.
- Errors say what happened and what to do from a code→sentence map; the API
  `message` stays beneath in muted text. CANCEL_WINDOW_CLOSED → "This leave has
  already started, so it can't be cancelled."
- Empty: "No leave requests yet. Use the form above to request your first
  leave." / "No pending requests. Your team's requests will appear here." / "No
  requests match these filters."
- Dates "Mon 12 Jan 2026"; `days` always followed by "days".

### 8.6 Accessibility

- WCAG 2.2 AA: body ≥4.5:1, large text and control outlines ≥3:1.
- `header`/`nav`/`main` landmarks; "Skip to content" first in tab order;
  `aria-current="page"` on the active nav item.
- Keyboard-only must complete: choose identity → create → reach a row → cancel
  via dialog → (manager) approve; focus ring always visible.
- `role="alert"` for field errors, `aria-live="polite"` for toasts, `aria-busy`
  for loading; controls are `<button>`, never clickable `<div>`. At 360px every
  interactive control is at least 44px tall.

### 8.7 Ten-point UX acceptance checklist

1. 1440px: sidebar visible, one primary action per screen, nothing overflows.
2. 768px: nav is a scrolling top row; content stays one readable column.
3. 360px: no horizontal scroll; buttons full width; targets at least 44px.
4. Keyboard only: Tab order identity → form → rows; focus ring always visible.
5. Create a request; the toast shows the `days` the server returned.
6. Cancel: the dialog names the request; Escape dismisses and changes nothing.
7. Cancel again and confirm: the row becomes Cancelled without a reload.
8. As a manager approve; double-click Approve — one succeeds, the other shows
   ILLEGAL_TRANSITION as a human sentence.
9. Overlapping range: error under the field, focus jumps there, text says what
   to change.
10. Throttle the network: in-flight controls are disabled and say what they are
    doing; no double submit is possible.

## 9. Verification

Per block:

```powershell
.venv\Scripts\pytest -q --tb=short
```

Manual pass with the server on 8010 and a throwaway DB:

1. As Priya (4): balances; create the holiday-spanning request; cancel a future
   one; confirm the past-cancel 409.
2. As Maya (2): see the pending queue; approve; watch balances move once;
   approve again and see the 409.
3. As Asha (1): read-only all-requests; create a type and a holiday; try to
   delete a referenced type and see `IN_USE`.

Screenshots are optional and not committed.

## 10. Non-goals

React/Vue, SSR/Jinja2, client-side routing, login, token storage, dark mode,
drag-and-drop, charts, notifications, pagination controls, i18n. None of them
serve the demo.

## 11. Risks

| Risk | Mitigation |
|---|---|
| Static mount breaks tests | absolute path; test `/ui/` and the 20-operation count |
| Root route changes OpenAPI | no `GET /`; `/ui/` is the entry point |
| XSS through API strings | `textContent` only |
| Role detection fails for custom ids | `GET /employees/{id}` self-read; 401 clears identity |
| HR sees approve buttons it cannot use | Team section is manager-only; HR gets read-only list |
| `days` drift | never computed in JS |

## 12. Execution protocol

One block per session, manual approval, no auto mode.

**Plan prompt** (after `/clear`):

```
Read docs/UI_PLAN.md. PLAN ONLY for block U1 (section 7, subsection U1). Do not create or edit any file.
List the files, the exact changes, the tests and the command you will run.
End with: WAITING FOR APPROVE.
```

**Build prompt** (after reading the plan):

```
APPROVE U1. Implement section 7, block U1 exactly as written in docs/UI_PLAN.md.
Touch only the files listed for U1. No new dependencies. Do not add a GET / route.
Run .venv\Scripts\pytest -q --tb=short and paste the real output.
Explain each file, add a U1 row to docs/PLAN.md, then commit with explicit paths:
  git add web/index.html web/styles.css web/app.js app/main.py tests/test_ui.py docs/PLAN.md
  git commit -m "U1: static UI shell with identity and balances"
Do not start U2.
```

Repeat with U2, U3, U4, U5, changing the block name and the file list in the
`git add` line. If a test fails, stop and paste:

```
Do not edit a test to make it pass. Paste the full traceback, compare the
behaviour with docs/SPEC.md, propose the smallest fix, and wait for APPROVE.
```

## 13. Status

| Block | Status |
|---|---|
| D1 UI design spec (§8) | done |
| U1 shell, identity, balances | done |
| U2 employee flows | done |
| U3 manager + HR read-only | done |
| U4 HR admin | done |
| U5 docs + verification | done (manual pass pending) |
