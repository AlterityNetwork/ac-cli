"""Shared helpers for CLI commands."""

import contextvars
import os
from datetime import datetime
from typing import Final, NoReturn

import httpx
import typer
from rich import print as rprint

from ac_cli.client import get_api_client
from ac_cli.formatting import as_text, print_json, styled

_json_output: contextvars.ContextVar[bool] = contextvars.ContextVar("json_output", default=False)

JSON_OPTION = typer.Option(False, "--json", help="Output raw JSON")

# 402 is a plan refusal: a module the plan does not hold, a lapsed
# subscription, a full seat count, or spent credits.
_EXIT_CODES = {401: 4, 402: 6, 403: 4, 404: 3, 409: 5, 422: 2}

_KEY_FLAG = "--idempotency-key"

# The Signals Search input, in the words of the API. Help text of every command
# that takes a signals.search input or brief shows it, so one edit keeps them
# the same.
SIGNALS_INPUT_HELP: Final[str] = (
    'signals.search input: {"query": "<what to find>", "about": "auto", "recency": "3m", '
    '"signal_types": ["funding_round"], "watch": [{"name"|"domain"|"linkedin_url": ...}]}. '
    "Only query is required, 1 to 2000 characters; put the country, industry, "
    "size and persona in its text. about: auto (default), company, person. "
    "recency: 1w, 1m, 3m (default), 6m, 12m. signal_types: the only types to keep, "
    "each once: funding_round, acquisition, hired_growth_role, new_marketing_leader, "
    "executive_change, product_launch, market_expansion, strategic_partnership, "
    "rebrand_or_relaunch, paid_campaign_launch, new_tech_stack, new_role, promotion, "
    "executive_appointment, conference_talk, published_work, other. "
    "watch: the subjects to check and no others, each with at least one key, up to "
    "25 for a company search and 10 for a person search."
)

# The Company Search input, in the words of the API. `ac-python-api` caps the domains at
# the Exa limit for `excludeDomains`.
COMPANY_INPUT_HELP: Final[str] = (
    'company.search input: {"natural_language_query": "<what to find>", '
    '"filters": {"country_codes": ["DE"], "exclude": {"crm_companies": true, '
    '"domains": ["acme.com"]}}, "target_count": 25}. '
    "Give a description, a filter or both. exclude leaves out the companies that "
    "you already hold in the CRM (crm_companies) and the listed domains, up to 1200."
)

# The People Contact input, in the words of the API.
PEOPLE_CONTACT_INPUT_HELP: Final[str] = (
    'people.contact input: {"people": [{"full_name": "Jane Doe", "company_domain": '
    '"acme.com"}]}. One person and a list start the same run, up to 100 people. '
    "Name each person with full_name, or first_name and last_name, and give a "
    "company_domain, a company_name or a linkedin_url. ref names the person in the result, "
    "and crm_person_id writes the email to that CRM person."
)

# The longest idempotency key a command sends. `ac-python-api` names the same
# number in `src/shared/idempotency.py`, and every route that reads the header
# refuses one character more. A smaller number here refuses a key the API
# accepts, and nothing then names which side is right.
HEADER_KEY_MAX_LENGTH: Final[int] = 255


def set_json_mode(enabled: bool) -> None:
    """Set the JSON output mode for the current context."""
    _json_output.set(enabled)


def should_skip_confirm(yes_flag: bool) -> bool:
    """Check if confirmation should be skipped via flag or AC_YES env var."""
    return yes_flag or os.environ.get("AC_YES", "").lower() in ("1", "true", "yes")


def _refusal_text(detail: object) -> object:
    """Returns one line for a refusal detail, or the detail as it is.

    A refused run start answers `detail` as a dict of `code`, `message` and
    `remedy`. The line is the message, the remedy, then the code in
    parentheses. A dict without a str message stays as it is.
    """
    if not isinstance(detail, dict) or not isinstance(detail.get("message"), str):
        return detail
    parts = [detail["message"]]
    remedy = detail.get("remedy")
    if isinstance(remedy, str) and remedy:
        parts.append(remedy)
    code = detail.get("code")
    if code:
        parts.append(f"({code})")
    return " ".join(parts)


def _handle_error(exc: httpx.HTTPStatusError) -> None:
    """Print API error detail and exit.

    The server writes the detail, and rprint reads rich markup. A detail that
    holds `[/urgent]` raises MarkupError, and the command then exits 1 with no
    reason. Print the detail through as_text, which never reaches the markup
    parser. See as_text in formatting.py.

    A 402 refusal becomes one sentence, and JSON mode forwards its dict as
    `context`. Any other dict detail stays as the API wrote it in JSON mode,
    and _refusal_text writes its line in text mode.
    """
    context = None
    try:
        body = exc.response.json()
        context = body.get("context")
        detail = body.get("detail") or body.get("message") or exc.response.text
    except (ValueError, KeyError):
        detail = exc.response.text
    if exc.response.status_code == 402:
        # A plan refusal carries a sentence and a remedy. A run start puts
        # both in `detail`; a gated route puts the remedy in `context`.
        refusal = detail if isinstance(detail, dict) else context
        if isinstance(detail, dict) and not isinstance(context, dict):
            # JSON mode forwards the refusal as context, so a script still
            # reads its code and key after the detail becomes one sentence.
            context = detail
        message = detail if isinstance(detail, str) else None
        if isinstance(refusal, dict):
            message = refusal.get("message") if isinstance(refusal.get("message"), str) else message
            remedy = refusal.get("remedy")
            if isinstance(message, str):
                detail = " ".join(part for part in (message, remedy) if isinstance(part, str))
    exit_code = _EXIT_CODES.get(exc.response.status_code, 1)
    if _json_output.get():
        error = {"error": True, "status_code": exc.response.status_code, "detail": detail}
        # The public API error contract exposes context as a JSON object.
        # Do not forward arbitrary scalar/list payloads outside that contract.
        if isinstance(context, dict):
            error["context"] = context
        print_json(error)
    else:
        rprint(
            styled("[red]Error {}:[/red]", exc.response.status_code),
            as_text(_refusal_text(detail)),
        )
    raise typer.Exit(code=exit_code)


def _handle_connection_error(exc: httpx.HTTPError) -> None:
    """Reports a request that never reached the API, then exits 1.

    A command that uploads a file or reads a stream builds its own request, so
    it does not take _api_request. Each one copied this branch. The escape then
    had to hold in six places, and ENG-2147 found five that had lost it. One
    function keeps them together.

    Args:
        exc: The error httpx raised. The text is the address and the reason.

    Raises:
        typer.Exit: Always, with code 1.
    """
    if _json_output.get():
        print_json({"error": True, "status_code": None, "detail": str(exc)})
    else:
        rprint("[red]Connection error:[/red]", as_text(exc))
    raise typer.Exit(code=1)


def _api_request(method: str, path: str, **kwargs: object) -> httpx.Response:
    """Make an authenticated API request with standard error handling."""
    with get_api_client() as client:
        try:
            resp = getattr(client, method)(path, **kwargs)
            resp.raise_for_status()
        except httpx.HTTPStatusError as exc:
            _handle_error(exc)
        except httpx.HTTPError as exc:
            _handle_connection_error(exc)
    return resp


def _resolve_entity(
    *,
    entity_id: str | None,
    entity_name: str | None,
    search_path: str,
    name_field: str = "name",
    label: str = "entity",
) -> str | None:
    """Resolve an entity ID from an explicit ID or a name-based search.

    Returns the entity ID, or ``None`` if neither *entity_id* nor
    *entity_name* was provided.  Exits with an error when a name search
    finds zero or multiple matches.
    """
    if entity_id:
        return entity_id
    if not entity_name:
        return None

    resp = _api_request("get", search_path, params={"search": entity_name, "limit": 5})
    data = resp.json()
    items = data if isinstance(data, list) else data.get("data", [])

    if not items:
        if _json_output.get():
            print_json({"error": True, "detail": f"No {label} found matching '{entity_name}'"})
        else:
            rprint(styled("[red]No {} found matching '{}'[/red]", label, entity_name))
        raise typer.Exit(code=3)

    if len(items) > 1:
        # Check for an exact match first
        exact = [i for i in items if (i.get(name_field) or "").lower() == entity_name.lower()]
        if len(exact) == 1:
            return exact[0]["id"]
        if _json_output.get():
            matches = [{"id": i["id"], name_field: i.get(name_field)} for i in items]
            print_json(
                {
                    "error": True,
                    "detail": f"Multiple {label}s match '{entity_name}'",
                    "matches": matches,
                }
            )
        else:
            rprint(styled("[yellow]Multiple {}s match '{}':[/yellow]", label, entity_name))
            for item in items:
                rprint(as_text(f"  - {item.get(name_field) or '?'} ({item['id']})"))
        raise typer.Exit(code=2)

    return items[0]["id"]


def _require_id(
    resolved_id: str | None,
    *,
    id_label: str = "ID",
    name_flag: str = "--name",
) -> str:
    """Ensure an entity ID was resolved — exit with error if not."""
    if resolved_id:
        return resolved_id
    if _json_output.get():
        print_json({"error": True, "detail": f"Provide a {id_label} or use {name_flag}"})
    else:
        rprint(styled("[red]Provide a {} or use {}[/red]", id_label, name_flag))
    raise typer.Exit(code=2)


def _resolve_company_id(
    company_id: str | None,
    company_name: str | None,
    crm_prefix: str,
) -> str | None:
    """Resolve a company ID from ``--company-id`` or ``--company-name``."""
    return _resolve_entity(
        entity_id=company_id,
        entity_name=company_name,
        search_path=f"{crm_prefix}/companies",
        name_field="name",
        label="company",
    )


def _resolve_contact_id(
    contact_id: str | None,
    contact_name: str | None,
    crm_prefix: str,
) -> str | None:
    """Resolve a contact ID from ``--contact-id`` or ``--contact-name``."""
    return _resolve_entity(
        entity_id=contact_id,
        entity_name=contact_name,
        search_path=f"{crm_prefix}/people",
        name_field="full_name",
        label="contact",
    )


def _resolve_deal_id(
    deal_id: str | None,
    deal_name: str | None,
    crm_prefix: str,
) -> str | None:
    """Resolve a deal ID from ``--deal-id`` or ``--deal-name``."""
    return _resolve_entity(
        entity_id=deal_id,
        entity_name=deal_name,
        search_path=f"{crm_prefix}/deals",
        name_field="name",
        label="deal",
    )


def _get_org_id() -> str:
    """Fetch the current user's organization ID from /whoami."""
    resp = _api_request("get", "/whoami")
    return resp.json()["organization_id"]


def _build_body(**fields: object) -> dict:
    """Build API request body from non-None fields."""
    body: dict = {}
    for key, value in fields.items():
        if value is not None:
            if key == "tags" and isinstance(value, str):
                body[key] = [t.strip() for t in value.split(",")]
            else:
                body[key] = value
    return body


def header_safe_key(key: str) -> bool:
    """Reports whether one idempotency key can travel in a request header.

    h11 raises LocalProtocolError for a newline, a carriage return, a null
    byte or outer whitespace. httpx raises UnicodeEncodeError for a non-ASCII
    value. Both raise deep in the transport, so read the key here and name the
    flag that is wrong.

    A tab and DEL travel with no error. This function refuses them too. An
    invisible character makes two keys that look equal name two deliveries.

    The bound is HEADER_KEY_MAX_LENGTH characters, and every route of the API
    that reads this header names the same number.

    Args:
        key: The key the caller supplied.

    Returns:
        True when the key holds 1 to HEADER_KEY_MAX_LENGTH printable ASCII
        characters and no outer whitespace.
    """
    return (
        bool(key)
        and key == key.strip()
        and len(key) <= HEADER_KEY_MAX_LENGTH
        and all(32 <= ord(char) < 127 for char in key)
    )


def refuse_local(detail: str, value: object | None = None) -> NoReturn:
    """Reports one local input error, and exits before any HTTP call.

    A poll drives these commands with `--json`, so the refusal answers the
    shape that caller parses. See _handle_error, which answers the same shape
    for a refusal the API wrote.

    ⚠️ **Click renders its own refusal as a usage box, never as JSON.** A range
    on a typer.Option therefore breaks the `--json` contract, so a command
    checks the bounds of a flag itself and calls this function. See
    _checked_limit in agentic.py.

    Args:
        detail: What the caller must change.
        value: What the caller typed, when the message must echo it. The
          message appends it after a colon and a space. Leave it None to name
          no value.

    Raises:
        typer.Exit: Always, with the validation code.
    """
    message = detail if value is None else f"{detail}: {value}"
    if _json_output.get():
        print_json({"error": True, "status_code": None, "detail": message})
    else:
        rprint("[red]Invalid option:[/red]", as_text(message))
    raise typer.Exit(code=2)


def print_retry_key(key: str) -> None:
    """Prints the idempotency key to stderr before the request that sends it.

    An answer can be lost after the API stored the start. A second run of the
    command without the key mints a new one and starts the work again. The
    printed key lets the person retry the same start.

    Args:
        key: The idempotency key the request sends.
    """
    typer.echo(
        f"Idempotency key {key}. To retry without a second start, run the "
        f"command again with {_KEY_FLAG} {key}.",
        err=True,
    )


def checked_header_key(key: str) -> str:
    """Returns one idempotency key, or refuses it before any HTTP call.

    Every command that starts work sends the key in a request header. A key
    the header refuses fails deep in the transport. LocalProtocolError is an
    httpx.HTTPError. _api_request catches it, and the caller then reads a
    connection error for a typing error. Refuse the key here, so all five
    senders answer one message and one exit code.

    See header_safe_key for the rule and for what each layer refuses.

    The refusal never echoes the value. A refused key holds control
    characters, and those characters move the cursor of the terminal that
    prints them.

    Args:
        key: The key the caller supplied.

    Returns:
        The key, when the header accepts it.

    Raises:
        typer.Exit: Code 2, when the header refuses the key.
    """
    if header_safe_key(key):
        return key
    refuse_local(f"{_KEY_FLAG} must contain 1–{HEADER_KEY_MAX_LENGTH} header-safe ASCII characters")


def checked_since(since: str | None) -> str | None:
    """Refuses a `--since` the API would refuse, and answers what to send.

    The API answers `400` for a stamp with no time zone: Postgres resolves a
    naive literal in the session time zone, so the boundary of the filter moves
    by that offset and no error says so. The refusal costs an authenticated
    round trip and names the flag only in prose.

    ⚠️ **It normalises a `Z` suffix, because `fromisoformat` reads one only
    from Python 3.11.** This package supports 3.10, the API writes `Z`, and the
    `Reconnect with:` line prints what the API wrote. Parsing the raw value
    would make this command refuse its own output on 3.10, and every test that
    passes `+00:00` would stay green while the loop cannot run.

    Args:
        since: What the caller typed, or None.

    Returns:
        The value to send, with a `Z` suffix written as `+00:00`. None stays
        None.

    Raises:
        typer.Exit: The value is not ISO 8601, or it carries no time zone.
    """
    if since is None:
        return None
    normalized = f"{since[:-1]}+00:00" if since.endswith(("Z", "z")) else since
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError:
        refuse_local("--since is not ISO 8601", since)
    if parsed.tzinfo is None:
        refuse_local("--since carries no time zone, so it names no instant", since)
    return normalized


def upload_mapping(maps: list[str] | None, skips: list[str] | None) -> dict[str, str | None]:
    """Builds the column mapping of a CSV upload from `--map` and `--skip` flags.

    Args:
        maps: Items of the form `Header=target`. The split is at the last `=`,
          because a header can hold one and a target cannot.
        skips: Headers that no target uses.

    Raises:
        typer.Exit: Code 2, with no HTTP call, for an item that has no `=`.
    """
    mapping: dict[str, str | None] = {}
    for item in maps or []:
        header, sep, target = item.rpartition("=")
        if not sep or not header or not target:
            refuse_local("--map must look like 'Header=target'")
        mapping[header] = target
    for header in skips or []:
        if header in mapping:
            refuse_local(f"--map and --skip both name the column '{header}'")
        mapping[header] = None
    return mapping
