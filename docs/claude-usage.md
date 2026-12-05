# How Claude was used

Claude Code wrote most of the code in this repository under a fixed working
agreement (`CLAUDE.md`). This note records the process, the corrections, and the
cost controls, so a reviewer can judge how much of the result is mine to explain.

## The loop

Every block followed the same loop:

1. **Plan.** Claude read `docs/SPEC.md` and `docs/PLAN.md` and wrote a short plan:
   files, per-endpoint input/validation/response/errors, test names, and open
   questions. It ended with `WAITING FOR APPROVE`.
2. **Explicit approval.** Nothing was created or edited until I approved that
   plan. Several plans came back with adjustments; the adjustment is what ran.
3. **Implement.** Claude touched only the listed files. If a change needed a file
   outside the list, it stopped and asked.
4. **pytest.** `.venv\Scripts\pytest -q --tb=short` ran, and the real output was
   pasted. "Should work" was never accepted.
5. **Diff read.** I read the diff before accepting it, not just the test result.
6. **Explain.** I had to state the change in my own words before it counted.
7. **Commit.** One commit per block, `B<n>: <summary>`.
8. **`/clear`.** A fresh session for the next block, so context from one block
   could not leak into the next.

## What I rejected, and why

These are the five rows in `docs/corrections.md`:

1. **B1 — test command.** Claude documented `.venv\Scripts\pytest`, which failed
   because the repo root was not on `sys.path`. I added `pytest.ini` with
   `pythonpath = .` as a one-file exception.
2. **B2 — missing import.** Claude's models omitted the `date` import, so the
   module raised `MappedAnnotationError` on import. I added the import.
3. **B3 — error shape.** Claude put `jsonable_encoder(exc.errors())`, a list,
   directly in `details`, breaking the rule that `details` is a dict on every
   4xx. I wrapped it as `{"errors": [...]}`.
4. **B8 — wrong error code.** My brief said `VALIDATION_ERROR` for a reversed
   date range; the SPEC names `INVALID_DATE_RANGE` for that case. Claude caught
   the mismatch and used the SPEC code.
5. **B11 — unnecessary injection.** I proposed removing the injected `today`
   argument from cancel as unused. Q10 prescribes it so tests can pass a date
   without freezing the clock. I withdrew the adjustment and kept the injection.

## Cost discipline

- **Plan mode first.** Every block started with a plan and an approval gate, so
  a wrong direction cost one message, not a rewritten file.
- **One block per session.** A block ended when its Done-when was met. No
  "while we are here" changes, no starting the next block.
- **Explicit file lists.** Each plan named at most four files and said why. This
  kept diffs small and made every change reviewable line by line.
- **Pinned dependencies.** `requirements.txt` is pinned, so the environment is
  reproducible and no surprise upgrade can change behaviour.
- **Small surface.** No Alembic, Docker, auth library, async DB, cache, queue, or
  background worker. Every added layer would have been another thing to explain.

## One thing Claude got right that I would have missed

The approval path uses a status compare-and-set plus a conditional balance
`UPDATE`, both in one transaction, and treats a rowcount of zero as the conflict
signal. I would have written `SELECT` the request, check PENDING, then `UPDATE`,
which races under concurrent approvals and can deduct twice. The compare-and-set
makes the second approval lose cleanly with 409, and the conditional update makes
a negative balance impossible. The concurrency test proves it: two concurrent
approvals produce one 200 and one 409, and `used` increases by `days` once.

## One thing I caught

The B3 error envelope. Claude's validation handler put a list in `details`,
while every other error path used a dict. A client parsing the envelope would
have needed two code paths for the same field. I caught it in the diff and had
it wrapped as `{"errors": [...]}`. The same one-shape rule is now enforced by
`tests/test_auth.py`.
