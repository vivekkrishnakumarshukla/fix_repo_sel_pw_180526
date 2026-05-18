# Syntax / Doctor Fix Release

This release fixes the reported import failure:

```text
FAIL import spw_migrator.migrator: SyntaxError: unmatched ')' (java_extractors.py, line 36)
Doctor failed
```

## Fixes

- Rewrote `playwright_locator_expr()` in `src/spw_migrator/java_extractors.py` to avoid nested backslashes inside f-string expressions.
- Kept the `name` locator conversion Python 3.10 compatible.
- Revalidated import health using `spw doctor --verbose`.
- Revalidated `spw analyze`, `spw migrate-main`, `spw migrate-tests --folder payment`, and `spw verify` on the included sample project.
- Removed compiled `__pycache__` / `.pyc` files from the ZIP.

## Required user action

Delete the old virtual environment before reinstalling, because old editable installs and generated `venv/bin/spw` or `venv/Scripts/spw.exe` launchers may still point to the previous broken checkout.
