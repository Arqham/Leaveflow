# Corrections log

| # | Block | What Claude proposed | Why it was wrong | What I did |
|---|---|---|---|---|
| 1 | B1 | `.venv\Scripts\pytest` as the documented test command | repo root was not on `sys.path`, so `import app` failed | added `pytest.ini` with `pythonpath = .` (approved one-file exception) |
| 2 | B2 | models without the `date` import | `MappedAnnotationError` on import | added `date` to the SQLAlchemy imports |
| 3 | B3 | validation `details` = `jsonable_encoder(exc.errors())` (a list) | broke the one-shape rule: `details` must be a dict on every 4xx | used `details={"errors": jsonable_encoder(exc.errors())}` |