# Corrections log

| # | Block | What Claude proposed | Why it was wrong | What I did |
|---|---|---|---|---|
| 1 | B1 | `.venv\Scripts\pytest` as the documented test command | repo root was not on `sys.path`, so `import app` failed | added `pytest.ini` with `pythonpath = .` (approved one-file exception) |
| 2 | B2 | models without the `date` import | `MappedAnnotationError` on import | added `date` to the SQLAlchemy imports |