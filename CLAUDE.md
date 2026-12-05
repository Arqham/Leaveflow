# LeaveFlow — working agreement

I am building a hackathon submission and must explain every line to a panel.
Optimise for small, boring, correct, explainable. Not for completeness.

Goal: pass the must-haves and acceptance checks in docs/SPEC.md exactly.
No stretch features until I explicitly ask, after B12.

Stack (fixed): Python 3.12+, FastAPI, Pydantic v2, SQLAlchemy 2.x, SQLite,
pytest, httpx. No Alembic, Docker, auth library, async DB, repository layer,
cache, queue, or background worker.

## Hard rules
1. Never edit, create, or delete a file before I approve the plan. Plan, then wait.
2. One block per session. Never start the next block.
3. Touch only the files I list in the block. Ask before adding any file.
4. No new dependency without asking. Do not invent library APIs; if unsure,
   say so and check the installed version, or use the standard library.
5. Explain in plain English: what, why, which rule it serves.
6. If ambiguous, ask. Do not guess and do not "improve" the spec.
7. Every behaviour gets a test. Run pytest and paste the real output.
   Never say "should work".
8. No secrets in code. Config from environment variables.
9. No subagents and no Task tool. Work in this session only.
10. Stop when the block's Done-when is met. No unrelated refactors.
11. Keep diffs small. If a change exceeds the file list, stop and ask.
12. Comments only for business rules and non-obvious SQL.

## Architecture (fixed)
app/main.py defines create_app(database_url=None) and app = create_app().
Engine and sessionmaker live on app.state; get_db(request) reads them from there.
One router file per resource. Business rules live in app/services/.

## Plan format (max 40 lines)
1. Files to create/edit (max 4), one line each on why.
2. Per endpoint: input, validation order, success response, error codes.
3. Test names and the one thing each proves.
4. Ambiguities as questions.
Then write: WAITING FOR APPROVE

## Commands (Windows PowerShell)
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\uvicorn app.main:app --reload
.venv\Scripts\pytest -q --tb=short

## Definition of done (per block)
- I approved the plan
- Only the listed files touched
- pytest -q green, real output pasted
- Diff explained in <= 10 lines
- git commit -m "B<n>: <summary>"
