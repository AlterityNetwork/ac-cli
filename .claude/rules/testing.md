---
paths:
  - "tests/**/*.py"
---

# Testing

## Stack
- respx mocks httpx. `typer.testing.CliRunner` invokes commands.

## Fixtures (in `tests/conftest.py`)
- `mock_config` — patches `load_config()` to return valid auth config
- `mock_api` — respx mock router intercepting httpx calls to API base URL
- `invoke` — convenience function combining the two above with a `CliRunner`: `invoke(["crm", "companies", "list"])`
- `table_column` — helper that reads one column from a rendered table

## What to Test Per Command
- **Happy path**: correct API call made, response rendered (table or JSON)
- **`--json` flag**: output is valid JSON (parse with `json.loads`)
- **Error handling with semantic exit codes**: assert the exit code for each error status the command can return. The map is in `code-patterns.md` (Error Handling).
- **JSON error output**: with `--json`, errors return `{"error": true, "status_code": ..., "detail": ...}` — parse with `json.loads` and assert fields
- **`--yes` on delete**: skips confirmation prompt
- **Abort on delete**: `input="n\n"` → exits code 1
- **Update with no fields**: exits code 1, prints "No fields"
- **Create with /whoami**: mock `/whoami` endpoint alongside the create endpoint
- **Org-scoped commands**: test both explicit `--org-id` and auto-resolved from `/whoami`
- **Note on 401 tests**: The httpx client auto-refreshes tokens on 401, triggering a Supabase call. Use 403 instead for auth error tests, or mock the Supabase refresh endpoint. See `test_agent_features.py` for examples.

## Test File Naming
- `test_<domain>_<group>.py` for crm, sequences, workflows and admin (`test_crm_companies.py`). `test_<domain>.py` for single-file domains (`test_apps.py`).
- `test_agent_features.py` covers JSON errors, exit codes, `health --json`, `whoami --json` and `AC_YES`.

## Endpoint Audit (CI Gate)
- Run `uv run python scripts/audit_endpoints.py --strict` before you merge a new command or a router change. Rules: `CLAUDE.md` (Running Checks).
