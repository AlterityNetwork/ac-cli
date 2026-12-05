---
paths:
  - "src/ac_cli/main.py"
  - "src/ac_cli/commands/**"
---

# Project Structure

## Adding a New Command Group

1. Create `commands/<group>.py`, or a package `commands/<group>/__init__.py` with submodules.
2. Define `app = typer.Typer(help="...")` and a prefix constant (for example `_FILES = "/api/v1/files"`). Register the constant in `code-patterns.md` (API Route Prefix) and in `PATH_CONSTANTS` in `scripts/audit_endpoints.py`.
3. Add a callback for context initialization only:
   ```python
   @app.callback()
   def callback(ctx: typer.Context) -> None:
       ctx.ensure_object(dict)
   ```
4. Every command takes `JSON_OPTION` and calls `set_json_mode(json_output)` first (`code-patterns.md`, Output). Destructive commands use `should_skip_confirm(yes)`.
5. Register in `main.py`: `from ac_cli.commands import <group>` + `app.add_typer(<group>.app, name="<group>")`. Add the row to the Command Groups table in `CLAUDE.md`.
6. A sub-group within a package (for example `files/images.py`): define `<sub>_app = typer.Typer(help="...")`, then register it in the package's `__init__.py` with `app.add_typer(<sub>_app, name="<sub>")`.
7. Add `tests/test_<domain>_<group>.py` (`testing.md`).
