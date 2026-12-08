---
paths:
  - "src/**/*.py"
---

# Code Patterns

## Environment Selection
- `ENVIRONMENTS` in `config.py` defines `production` (default), `staging` and `local`. `ac env use <name>` switches.
- `--dev` is a hidden deprecated alias for `--env local`.
- `load_config()` / `save_config()` return and accept flat dicts for the active env, so command modules ignore the multi-env file format.

## Command Structure
- Each command group is a `typer.Typer()` sub-app registered via `app.add_typer()` in `main.py`
- All commands use `_api_request()` helper from `commands/_helpers.py` for HTTP calls with built-in error handling
- Use `_build_body()` helper from `commands/_helpers.py` to construct request bodies from non-None fields (handles tags splitting)
- Package-based domains (crm, sequences, workflows, admin) have their own `__init__.py` with prefix constant and a simple callback for context initialization
- Standalone domains (writing_styles, apps, nylas, notifications) are single-file modules with their own prefix constant and callback
- IDs are positional `typer.Argument()`, optional fields are `typer.Option(None, ...)`
- Tags: accept comma-separated string on CLI, `_build_body` splits to list automatically
- Dates: ISO format strings (`2026-03-15`)
- Standalone commands (not sub-apps) are registered via `app.command("name")(function)` — see `dashboard_command` in sequences

## API Route Prefix
- Each domain defines its own prefix constant in its `__init__.py` or module file:
  - `_ADMIN = "/api/v1/admin"` in `admin/__init__.py`
  - `_AGENTIC = "/api/v1/agentic"` in `agentic.py`
  - `_ANALYTICS = "/api/v1/analytics"` in `analytics.py`
  - `_APPS = "/api/v1/orgs"` in `apps.py`
  - `_BASE = f"{_ADMIN}/searches"` in `admin/searches.py`
  - `_BATTLECARDS = "/api/v1/battlecards"` in `sequences/battlecards.py` (top-level since ENG-592)
  - `_CONVERSATIONS = "/api/v1/agentic/conversations"` in `conversations/__init__.py`
  - `_COPILOTS = f"{_ADMIN}/copilots"` in `admin/copilots.py`
  - `_CRM = "/api/v1/crm"` in `crm/__init__.py`
  - `_SEQUENCES = "/api/v1/sequences"` in `sequences/__init__.py`
  - `_FILES = "/api/v1/files"` in `files/__init__.py`
  - `_IMPERSONATION = "/api/v1/impersonation"` in `admin/users.py`
  - `_INBOX = "/api/v1/inbox"` in `inbox.py`
  - `_INTEL = f"{_ADMIN}/intelligence"` in `admin/intelligence/__init__.py`
  - `_LAUNCHPAD = "/api/v1/launchpad"` in `launchpad/__init__.py`
  - `_LEGAL = "/api/v1/legal-documents"` in `legal_documents.py`
  - `_MERGE = f"{_CRM}/companies/merge"` in `crm/merge.py`
  - `_MKT = "/api/v1/marketplace"` in `marketplace.py`
  - `_NET = "/api/v1/network"` in `network.py`
  - `_NOTIFICATIONS = "/api/v1/notifications"` in `notifications.py`
  - `_NYLAS = "/api/v1/nylas"` in `nylas.py`
  - `_ONBOARD = "/api/v1/managed-onboarding"` in `managed_onboarding.py`
  - `_ONBOARDING = f"{_ADMIN}/onboarding"` in `admin/onboarding.py`
  - `_OUTREACH = "/api/v1/agentic/outreach"` in `outreach/__init__.py`
  - `_PLAYBOOKS = "/api/v1/playbooks"` in `sequences/playbooks.py` (top-level since ENG-592)
  - `_PEOPLE_CONTACT = "/api/v1/people-contact"` in `agentic.py`
  - `_PROFILES = "/api/v1/profiles"` in `profiles.py`
  - `_PROSPECTS = "/api/v1/agentic/prospects"` in `prospects/__init__.py`
  - `_RESOURCES = "/api/v1/resources"` in `resources.py`
  - `_SAVED_SEARCHES = "/api/v1/agentic/saved-searches"` in `saved_searches/__init__.py`
  - `_SETTINGS = "/api/v1/settings"` in `settings.py`
  - `_STYLES = "/api/v1/writing-styles"` in `writing_styles.py`
  - `_TOS = "/api/v1/tos"` in `tos.py`
  - `_WORKFLOWS = "/api/v1/workflows"` in `workflows/__init__.py`
- Non-versioned routes (`/whoami`, `/health`) use root paths directly
- No trailing slashes on API paths
- When adding a new path constant, also register it in `PATH_CONSTANTS` inside
  `scripts/audit_endpoints.py` so the audit script can resolve f-string CLI calls,
  and add the row above. `tests/test_agent_docs_surface.py` holds this list to the
  constants that `commands/` defines

## Error Handling
- `_api_request()` catches both `httpx.HTTPStatusError` (API errors) and `httpx.HTTPError` (connection errors)
- `_handle_error()` extracts detail from API error responses. It checks both `"detail"` (FastAPI HTTPException format) and `"message"` (domain error format) fields
- When JSON mode is active (`_json_output` context var), errors emit structured JSON: `{"error": true, "status_code": <int>, "detail": <str>}`. Otherwise, errors print Rich-formatted text.
- A refused run start answers `detail` as a dict of `code`, `message` and `remedy`. A 402 (`credits_exhausted` and the plan refusals) prints `Error 402: <message> <remedy>`, and JSON mode puts the sentence in `detail` and the dict in `context`. A 429 `day_cap_exhausted` prints `Error 429: <message> <remedy> (<code>)`, and JSON mode keeps the dict as `detail`.
- Semantic exit codes (meanings in `CLAUDE.md`) come from `_EXIT_CODES`: `{401: 4, 402: 6, 403: 4, 404: 3, 409: 5, 422: 2}`. Unmapped status codes and connection errors exit with code 1.
- Auth and health commands handle errors directly in the command function — use the same `body.get("detail") or body.get("message")` pattern, and should also respect JSON mode and semantic exit codes
- `httpx.Client.delete()` does not support `json` kwarg — for DELETE requests with a JSON body, use `client.request("DELETE", url, json=...)` directly (see `sequences/inbox.py` remove-tags)

## Output
- Rich output by default via `formatting.py` helpers (`print_table`, `print_detail`)
- A print never gives the markup parser text the CLI did not write: a CRM name or mail body that holds `[/beta]` raises `MarkupError`, and `[urgent]` silently vanishes. Wrap a value with `as_text`, or print a template with `styled("[green]Created:[/green] {}", name)` (both from `ac_cli.formatting`). Never use `rich.markup.escape`: it is not idempotent and adds a second backslash to a value that ends in one. `as_text` also replaces control bytes, so an API value cannot repaint the terminal. `scripts/check_markup.py` fails on a new unwrapped value, and `scripts/lint.sh` runs it.
- `--json` is a subcommand-level option on every command, not on the group callback. Use `JSON_OPTION` and call `set_json_mode(json_output)` first, so `_handle_error()` and `_api_request()` emit JSON errors.

## List Commands & Pagination
- List endpoints return `{"data": [...], "total": N, "limit": N, "offset": N, "has_more": bool}`. Commands accept `--limit` (default 50 unless the route documents another) and `--offset` (default 0) and always send both. Show the server total in table titles.
- Legacy endpoints (communications list, thread, recipients) return raw lists. Use `items = data if isinstance(data, list) else data.get("data", [])`.

## Delete Commands and Non-Interactive Mode
- Every delete needs `--yes` / `-y` or an interactive `typer.confirm()` prompt.
- Every `typer.confirm()` call site uses `if not should_skip_confirm(yes): typer.confirm(...)`. The helper returns `True` for the `--yes` flag or `AC_YES` set to `1`, `true` or `yes`. Never write `if not yes:`.

## Create and Org-Scoped Commands
- A create command fetches `organization_id` from `/whoami` first (`_get_org_id()`).
- `apps` commands take an optional `--org-id` and fall back to `/whoami` through `_resolve_org_id()` in `apps.py`.

## Workflow Commands
- All workflow subcommands take `workflow_id` as their first positional argument
- `runs create` returns 202 (async) — print run ID and status
