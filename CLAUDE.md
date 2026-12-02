# ac-cli

Python CLI for AgencyCore. Built with Typer + httpx + Rich + Supabase auth.

## Setup

```bash
uv sync                    # Install all dependencies, dev group included (pytest, respx)
```

## Command Groups

`ac <group> <subcommand> [--json]` — all commands support `--json` for scripting.

| Group | Domain |
|-------|--------|
| `crm` | Companies, people, deals, activities, comms (incl. approvals), lists, imports |
| `sequences` | Sequences (incl. lifecycle), steps, recipients, outbox, playbooks, battlecards, inbox |
| `files` | Image upload/delete |
| `inbox` | Inbox: one row per person on email and LinkedIn, Sent, Drafts and Scheduled views, reply, new message, AI draft, done, read state, intent, counts |
| `workflows` | Runs, schedules, presets, csv-parse |
| `apps` | Organization app install/config |
| `settings` | Organization settings: the copilot approval framework, targeting, the Company dossier, your memory lines and the suggestions learned from your edits |
| `agentic` | Agentic platform: runs, definitions, tools, approvals, conversations, prospects, saved-searches, outreach, triggers, policies, connections, limits, people |
| `analytics` | Customer-facing organization analytics: the overview, and the replies by category |
| `admin` | Users, orgs, queues, demo, onboarding, copilots, app-usage, ai-usage, platform-activity, legal-docs, resources, apps, subscriptions, billing (incl. credit top-ups and credit usage), subscription-plans, entitlement-grants, credit-prices, limit-overrides (super admin) |
| `profiles` | User profile (incl. set-organization, set-password, subscription) |
| `resources` | Knowledge base resource management |
| `styles` | Writing styles |
| `nylas` | Email integration, thread sync, attachment download |
| `notifications` | In-app notifications and per-channel preferences |
| `health` | Health checks |
| `auth` | Sign in, sign out, whoami (also promoted to top level) |
| `env` | Environment switching (local, staging, production) |
| `legal-docs` | Legal document retrieval and acceptance |
| `tos` | Terms of service config, status, acceptance |
| `marketplace` | App marketplace browsing and developer listing |
| `network` | Referrals, news, Slack invites |
| `onboarding` | Managed onboarding config and completion |
| `launchpad` | Signal-feed preferences, companies cleared from the feed |

Run `ac <group> --help` for full subcommand listing.

`tests/test_agent_docs_surface.py` holds this table to the `add_typer` calls in
`main.py`. Add the row in the same commit as the group.

The table documents the branch it is read on.

## Agent-Friendly Features

- `--json` gives structured errors: `{"error": true, "status_code": ..., "detail": ...}`.
- Exit codes: `0` success, `1` general, `2` validation, `3` not found, `4` auth or permission, `5` conflict, `6` plan refusal. The map is in `.claude/rules/code-patterns.md` (Error Handling).
- `AC_YES=1` skips every `typer.confirm()` prompt.
- `--act-as <user-id>` / `AC_ACT_AS`: superadmin only. Every request adds the `X-Act-As-User` header and the API audit-logs it. It is a global option on `ac` (`main.py`).

Layout and the recipe for a new group: `.claude/rules/project-structure.md`. Other patterns: `.claude/rules/code-patterns.md`.

## Running Checks

```bash
uv run pytest                              # All tests
uv run pytest tests/test_crm_companies.py -x  # Single file
./scripts/lint.sh                          # Ruff lint + format check
./scripts/lint.sh --fix                    # Ruff auto-fix + format
uv run python scripts/check_markup.py      # No unwrapped value reaches rich markup
uv run vulture src/                        # Dead-code scan
uv run deptry src/                         # Dependency hygiene
uv run python scripts/audit_endpoints.py --strict # Diff CLI calls vs live OpenAPI
uv run python scripts/audit_endpoints.py --strict --spec-file contracts/ac-python-api.openapi.json  # Same, from the vendored spec (what CI runs)
uv run python scripts/sync_api_spec.py      # Refresh contracts/ from ../ac-python-api/openapi.json
```

Pytest defaults (`pyproject.toml`): `-n auto --dist worksteal --maxfail=1 --cov-fail-under=90`. No mypy/type-check tooling is configured.

`audit_endpoints.py` reads the spec from the API on `localhost:8008` (or
`--api-url`), or from a file with `--spec-file`. Run it before you merge a change
to a router or an `_api_request` call. It exits nonzero on stale CLI paths
(CLI-ONLY), stale `OUT_OF_SCOPE` entries and PAYLOAD findings. API-ONLY endpoints
are reported but do not fail the run.

The PAYLOAD check (`scripts/audit_payloads.py`) compares the body keys and query
parameters each call sends with the request schema of its route. FastAPI drops an
unknown key with no error, so a wrong key name makes an option do nothing. A call
whose keys the check cannot follow is listed as UNRESOLVED. Check those by hand.

The RESPONSE check (`scripts/audit_responses.py`) compares the keys each command
reads from `resp.json()` (`.get`, `[]`, `print_table`/`print_detail` columns) with
the response schema of its route. A renamed response field would otherwise print
`?` with no error. Reads of an untyped response are listed as RESPONSE-UNRESOLVED
and never fail. `scripts/audit_responses_allowlist.json` lists the reads that
existed when the check landed; fix a read, then remove its entry (a stale entry
fails `--strict`).

The `Contract audit` workflow runs all three checks with `--strict` on every PR,
against `contracts/ac-python-api.openapi.json`. The API repo is private and this
repo holds no token for it, so the spec travels as a file: after an API route or
model change merges, run `scripts/sync_api_spec.py` and commit the copy.

## TDD

Write tests first for `feat:` and `fix:` (parent `tdd.md`). A new command needs the tests in `.claude/rules/testing.md`. Watch mode: `uv run ptw -- -x -q`.

## Critical Rules

- Never hardcode a version. hatch-vcs derives it from git tags (`.claude/rules/versioning.md`).
- Use conventional commit prefixes. Auto-bump and PyPI publishing depend on them.
- Credentials live in `~/.agencycore/config.json` (mode 0600). Never commit them.
- Add dependencies with `uv add <pkg>` / `uv add --dev <pkg>` so `pyproject.toml` and `uv.lock` stay in sync.
- API↔CLI parity: follow the parent `api-cli-parity.md`. `audit_endpoints.py --strict` must report `CLI-ONLY: 0` and `METHOD-DIFF: 0`. Each API-ONLY entry gets a CLI command or an `OUT_OF_SCOPE` entry (with a comment).

## API Domains Not Exposed in CLI

`OUT_OF_SCOPE` in `scripts/audit_endpoints.py` lists them: dev-only `/test` and `/nylas/demo/*`, SSE streams, webhook handlers, public or browser endpoints, frontend-only loggers, and bare `/battlecards/*` and `/playbooks/*` duplicates. Update that set when you add an endpoint the CLI must not call.
