"""Commands for the agentic saved-search surface."""

from __future__ import annotations

import json

import typer
from rich import print as rprint

from ac_cli.commands._helpers import (
    JSON_OPTION,
    SIGNALS_INPUT_HELP,
    _api_request,
    checked_header_key,
    refuse_local,
    set_json_mode,
    should_skip_confirm,
)
from ac_cli.formatting import (
    as_text,
    console,
    print_detail,
    print_json,
    print_table,
    styled,
)

app = typer.Typer(help="Manage repeatable agentic saved searches")

_SAVED_SEARCHES = "/api/v1/agentic/saved-searches"
#: Search keys that hold a saved brief. An enrich key
#: takes the rows it works on, so the API refuses a saved brief for one.
_KEYS = ("signals.search", "people.search", "company.search")
_KEY_HELP = f"Which definition key saves the brief: {', '.join(_KEYS)}"
_WATCH_LIST_HELP = (
    "CRM list of companies to watch, up to 200. Each Run checks every company on "
    "the list and does not discover companies outside the list."
)
_SOURCE_LIST_HELP = (
    "CRM list kept in sync: each Run reads its current members. A saved search "
    "keeps one CRM list kept in sync today."
)
_FIXED_LIST_HELP = (
    "CRM list kept as a fixed set: the server keeps the members the list has now. "
    "The API refuses this today, because a Run reads one synced list only."
)
_SOURCES_HELP = (
    "The whole source set as a JSON array, for CSV and manual rows. "
    'Each item has a "kind": crm_list, csv or manual. The API refuses this today '
    "for any set other than one CRM list kept in sync."
)
_PAGE_DEFAULT = 50
_PAGE_MIN = 1
_PAGE_MAX = 100

_SUMMARY_FIELDS = [
    ("id", "Saved search ID"),
    ("name", "Name"),
    ("schedule", "Schedule"),
    ("last_run_id", "Last run"),
    ("last_run_at", "Last run at"),
    ("updated_at", "Token"),
]
_MULTI_SUMMARY_FIELDS = [
    ("id", "Saved search ID"),
    ("name", "Name"),
    ("definition_key", "Type"),
    ("schedule", "Schedule"),
    ("last_run_at", "Last run at"),
    ("updated_at", "Token"),
]
_DETAIL_FIELDS = [
    ("id", "Saved search ID"),
    ("definition_key", "Key"),
    ("name", "Name"),
    ("description", "Description"),
    ("watch_list_id", "Watch list"),
    ("sources", "Sources"),
    ("last_run_id", "Last run"),
    ("last_run_at", "Last run at"),
    ("created_at", "Created"),
    ("updated_at", "Token"),
]
_DIFF_FIELDS = [
    ("prospect_id", "Prospect ID"),
    ("company_name", "Company"),
    ("company_domain", "Domain"),
    ("change_kinds", "Changes"),
    ("opportunity_score", "Score"),
    ("first_seen_at", "First seen"),
    ("last_seen_at", "Last seen"),
]


def _parse_object(raw: str, flag: str) -> dict:
    """Parse one required JSON object flag."""
    try:
        value = json.loads(raw)
    except json.JSONDecodeError:
        refuse_local(f"{flag} is not valid JSON")
    if not isinstance(value, dict):
        refuse_local(f"{flag} must be a JSON object")
    return value


def _checked_limit(limit: int) -> int:
    """Refuse a page size that the API refuses."""
    if _PAGE_MIN <= limit <= _PAGE_MAX:
        return limit
    refuse_local(f"--limit is not between {_PAGE_MIN} and {_PAGE_MAX}", limit)


def _checked_key(key: str) -> str:
    """Refuse a key that holds no saved search."""
    if key in _KEYS:
        return key
    refuse_local(f"--key must be one of: {', '.join(_KEYS)}", key)


def _page_params(limit: int, cursor: str | None) -> dict[str, object]:
    """Build one page query and preserve an explicit empty cursor."""
    params: dict[str, object] = {"limit": _checked_limit(limit)}
    if cursor is not None:
        params["cursor"] = cursor
    return params


def _print_next_page(
    next_cursor: str | None, limit: int, keys: str | list[str] | None = None
) -> None:
    """Print the options that continue the same page walk."""
    if not next_cursor:
        return
    parts: list[object] = ["[dim]Next page:[/dim]"]
    for one in [keys] if isinstance(keys, str) else keys or []:
        parts += ["--key", as_text(one)]
    if limit != _PAGE_DEFAULT:
        parts += ["--limit", as_text(limit)]
    parts += ["--cursor", as_text(next_cursor)]
    console.print(*parts, soft_wrap=True)


_PAUSED_FIELDS = [
    ("id", "Saved search ID"),
    ("name", "Name"),
    ("capability_id", "Type"),
    ("paused_at", "Paused at"),
]
_RESUMED_FIELDS = [
    ("id", "Saved search ID"),
    ("name", "Name"),
    ("capability_id", "Type"),
]
_NOT_RESUMED_FIELDS = [
    ("id", "Saved search ID"),
    ("name", "Name"),
    ("reason", "Reason"),
]
_RESUME_HINT = "Resume with: ac agentic saved-searches schedule resume"


def _schedule_text(schedule: dict | None) -> str | None:
    """Render one schedule as its cron and zone, or None when there is none.

    A paused schedule ends with "(paused)", so a list shows the pause.
    """
    if not schedule:
        return None
    text = f"{schedule['cron']} {schedule['timezone']}"
    return f"{text} (paused)" if schedule.get("paused") else text


def _date_of(value: object) -> str:
    """Return the date part of an ISO date-time, or the value as text."""
    return str(value)[:10] if value else ""


_LAST_START_WORDS = {
    "started": "started",
    "not_enough_credits": "did not start: not enough credits",
    "budget_reached": "did not start: the spend limit for the day was reached",
    "not_started": "did not start",
}


def _print_schedule(data: dict) -> None:
    """Print the schedule one read or write answered, and its last scheduled run."""
    schedule = data.get("schedule")
    text = _schedule_text(schedule)
    if text is None:
        rprint("No schedule. The saved search runs only when someone starts it.")
        return
    rprint("[bold]Schedule:[/bold]", as_text(text))
    paused = schedule.get("paused") if isinstance(schedule, dict) else None
    if paused:
        rprint(
            styled(
                "[yellow]Paused since {}:[/yellow] no recent activity in the organization.",
                _date_of(paused.get("since")),
            )
        )
        rprint(as_text(_RESUME_HINT))
    last_start = schedule.get("last_start") if isinstance(schedule, dict) else None
    if last_start:
        words = _LAST_START_WORDS.get(last_start.get("outcome"), "did not start")
        rprint(
            "[bold]Last scheduled run:[/bold]",
            as_text(f"{words} ({last_start.get('at')})"),
        )


def _source_text(source: dict) -> str:
    """Render one source as one line a person reads."""
    kind = source.get("kind")
    if kind == "crm_list":
        name = source.get("name") or source.get("list_id")
        sync = "kept in sync" if source.get("sync") else "fixed"
        return f"CRM list {name}, {sync}"
    rows = len(source.get("rows") or [])
    if kind == "csv":
        return f"CSV {source.get('name')}, {rows} rows"
    return f"Added manually, {rows} rows"


def _sources(
    sources: str | None, synced: list[str] | None, fixed: list[str] | None
) -> list[dict] | None:
    """Build the source set the flags name, or None when they name none."""
    if sources is not None and (synced or fixed):
        refuse_local("use --sources or the list flags, not both")
    if sources is not None:
        try:
            value = json.loads(sources)
        except json.JSONDecodeError:
            refuse_local("--sources is not valid JSON")
        if not isinstance(value, list):
            refuse_local("--sources must be a JSON array")
        return value
    if not synced and not fixed:
        return None
    return [{"kind": "crm_list", "list_id": one, "sync": True} for one in synced or []] + [
        {"kind": "crm_list", "list_id": one, "sync": False} for one in fixed or []
    ]


def _print_saved_search(data: dict) -> None:
    """Print one saved search and its complete brief."""
    shown = dict(data)
    if isinstance(data.get("sources"), list):
        shown["sources"] = "; ".join(_source_text(one) for one in data["sources"]) or None
    print_detail(shown, _DETAIL_FIELDS)
    rprint("[bold]Brief:[/bold]", as_text(json.dumps(data["brief"], sort_keys=True)))


@app.command("create")
def saved_searches_create(
    ctx: typer.Context,
    key: str = typer.Option(..., "--key", help=_KEY_HELP),
    name: str = typer.Option(..., "--name", help="What to call the saved search"),
    brief: str = typer.Option(
        ...,
        "--brief",
        help=f"Brief JSON in the input shape the definition publishes. {SIGNALS_INPUT_HELP}",
    ),
    watch_list_id: str | None = typer.Option(None, "--watch-list-id", help=_WATCH_LIST_HELP),
    source_list: list[str] | None = typer.Option(None, "--source-list", help=_SOURCE_LIST_HELP),
    source_list_fixed: list[str] | None = typer.Option(
        None, "--source-list-fixed", help=_FIXED_LIST_HELP
    ),
    sources: str | None = typer.Option(None, "--sources", help=_SOURCES_HELP),
    json_output: bool = JSON_OPTION,
) -> None:
    """Create one repeatable search brief for one product."""
    set_json_mode(json_output)
    source_set = _sources(sources, source_list, source_list_fixed)
    if watch_list_id is not None and source_set is not None:
        refuse_local("use --watch-list-id or the source flags, not both")
    body = {
        "definition_key": _checked_key(key),
        "name": name,
        "brief": _parse_object(brief, "--brief"),
    }
    if watch_list_id is not None:
        body["watch_list_id"] = watch_list_id
    if source_set is not None:
        body["sources"] = source_set
    data = _api_request("post", _SAVED_SEARCHES, json=body).json()
    if json_output:
        print_json(data)
        return
    _print_saved_search(data)


@app.command("list")
def saved_searches_list(
    ctx: typer.Context,
    key: list[str] = typer.Option(..., "--key", help=_KEY_HELP),
    cursor: str | None = typer.Option(None, "--cursor", help="Page to continue"),
    limit: int = typer.Option(_PAGE_DEFAULT, "--limit", help="Page size, 1 to 100"),
    json_output: bool = JSON_OPTION,
) -> None:
    """List selected products' saved-search summaries, newest first."""
    set_json_mode(json_output)
    checked = list(dict.fromkeys(_checked_key(one) for one in key))
    data = _api_request(
        "get",
        _SAVED_SEARCHES,
        params={"definition_key": checked, **_page_params(limit, cursor)},
    ).json()
    if json_output:
        print_json(data)
        return
    rows = [
        {**item, "schedule": _schedule_text(item.get("schedule"))} for item in data.get("items", [])
    ]
    print_table(
        rows,
        _MULTI_SUMMARY_FIELDS if len(checked) > 1 else _SUMMARY_FIELDS,
        title="Saved searches",
    )
    _print_next_page(data.get("next_cursor"), limit, checked)


@app.command("get")
def saved_searches_get(
    ctx: typer.Context,
    search_id: str = typer.Argument(..., help="Saved search ID"),
    json_output: bool = JSON_OPTION,
) -> None:
    """Read one saved search and its complete brief."""
    set_json_mode(json_output)
    data = _api_request("get", f"{_SAVED_SEARCHES}/{search_id}").json()
    if json_output:
        print_json(data)
        return
    _print_saved_search(data)


@app.command("patch")
def saved_searches_patch(
    ctx: typer.Context,
    search_id: str = typer.Argument(..., help="Saved search ID"),
    expected_updated_at: str = typer.Option(
        ...,
        "--expected-updated-at",
        help="The opaque token from the last read",
    ),
    name: str | None = typer.Option(None, "--name", help="Replacement name"),
    brief: str | None = typer.Option(
        None,
        "--brief",
        help=f"Full replacement brief JSON. {SIGNALS_INPUT_HELP}",
    ),
    watch_list_id: str | None = typer.Option(None, "--watch-list-id", help=_WATCH_LIST_HELP),
    clear_watch_list_id: bool = typer.Option(
        False,
        "--clear-watch-list-id",
        help="Stop watching the list. The search finds new companies again.",
    ),
    source_list: list[str] | None = typer.Option(None, "--source-list", help=_SOURCE_LIST_HELP),
    source_list_fixed: list[str] | None = typer.Option(
        None, "--source-list-fixed", help=_FIXED_LIST_HELP
    ),
    sources: str | None = typer.Option(None, "--sources", help=_SOURCES_HELP),
    clear_sources: bool = typer.Option(
        False,
        "--clear-sources",
        help="Remove every source. The search finds new companies again.",
    ),
    json_output: bool = JSON_OPTION,
) -> None:
    """Replace the name, the brief, or the sources under one write token."""
    set_json_mode(json_output)
    if watch_list_id is not None and clear_watch_list_id:
        refuse_local("use --watch-list-id or --clear-watch-list-id, not both")
    source_set = _sources(sources, source_list, source_list_fixed)
    if clear_sources:
        if source_set is not None:
            refuse_local("use --clear-sources or the source flags, not both")
        source_set = []
    if source_set is not None and (watch_list_id is not None or clear_watch_list_id):
        refuse_local("use the watch list flags or the source flags, not both")
    if (
        name is None
        and brief is None
        and watch_list_id is None
        and not clear_watch_list_id
        and source_set is None
    ):
        refuse_local(
            "provide --name, --brief, --watch-list-id, --clear-watch-list-id, "
            "a source flag or --clear-sources"
        )
    body: dict = {"expected_updated_at": expected_updated_at}
    if name is not None:
        body["name"] = name
    if brief is not None:
        body["brief"] = _parse_object(brief, "--brief")
    if watch_list_id is not None:
        body["watch_list_id"] = watch_list_id
    if clear_watch_list_id:
        body["watch_list_id"] = None
    if source_set is not None:
        body["sources"] = source_set
    data = _api_request("patch", f"{_SAVED_SEARCHES}/{search_id}", json=body).json()
    if json_output:
        print_json(data)
        return
    _print_saved_search(data)


@app.command("delete")
def saved_searches_delete(
    ctx: typer.Context,
    search_id: str = typer.Argument(..., help="Saved search ID"),
    yes: bool = typer.Option(False, "--yes", "-y", help="Skip confirmation"),
    json_output: bool = JSON_OPTION,
) -> None:
    """Delete one saved search. A Run already started keeps its input."""
    set_json_mode(json_output)
    if not should_skip_confirm(yes):
        typer.confirm(f"Delete saved search {search_id}?", abort=True)
    _api_request("delete", f"{_SAVED_SEARCHES}/{search_id}")
    if json_output:
        print_json({"id": search_id, "deleted": True})
        return
    rprint("[green]Saved search deleted:[/green]", as_text(search_id))


@app.command("start")
def saved_searches_start(
    ctx: typer.Context,
    search_id: str = typer.Argument(..., help="Saved search ID"),
    idempotency_key: str = typer.Option(
        ...,
        "--idempotency-key",
        help="Delivery identity. Reuse it only for the same saved-search request.",
    ),
    json_output: bool = JSON_OPTION,
) -> None:
    """Start one Run with the stored brief and active contract."""
    set_json_mode(json_output)
    key = checked_header_key(idempotency_key)
    data = _api_request(
        "post",
        f"{_SAVED_SEARCHES}/{search_id}/runs",
        json={},
        headers={"Idempotency-Key": key},
    ).json()
    if json_output:
        print_json(data)
        return
    if data.get("outcome") == "duplicate":
        rprint(
            "[yellow]Duplicate:[/yellow] this key already started",
            as_text(f"{data['id']} (status: {data['status']})"),
        )
        return
    rprint(
        "[green]Saved-search run started:[/green]",
        as_text(f"{data['id']} ({data['definition_name']}, status: {data['status']})"),
    )


@app.command("diff")
def saved_searches_diff(
    ctx: typer.Context,
    search_id: str = typer.Argument(..., help="Saved search ID"),
    cursor: str | None = typer.Option(None, "--cursor", help="Page to continue"),
    limit: int = typer.Option(_PAGE_DEFAULT, "--limit", help="Page size, 1 to 100"),
    json_output: bool = JSON_OPTION,
) -> None:
    """Read material changes from the latest published successful Run.

    The diff reads the Smart Feed, which only signals.search publishes. A
    saved search of another product answers 409.
    """
    set_json_mode(json_output)
    data = _api_request(
        "get",
        f"{_SAVED_SEARCHES}/{search_id}/diff",
        params=_page_params(limit, cursor),
    ).json()
    if json_output:
        print_json(data)
        return
    run_id = data.get("run_id")
    if run_id is None:
        rprint("[yellow]No published run:[/yellow] this saved search has no diff")
        return
    rprint("[dim]Run:[/dim]", as_text(run_id))
    rows = []
    for item in data.get("items", []):
        prospect = item["prospect"]
        rows.append(
            {
                "prospect_id": prospect["id"],
                "company_name": prospect.get("company_name"),
                "company_domain": prospect.get("company_domain"),
                "change_kinds": ", ".join(item["change_kinds"]),
                "opportunity_score": prospect.get("opportunity_score"),
                "first_seen_at": item["first_seen_at"],
                "last_seen_at": item["last_seen_at"],
            }
        )
    print_table(rows, _DIFF_FIELDS, title="Latest saved-search diff")
    _print_next_page(data.get("next_cursor"), limit)


schedule_app = typer.Typer(help="Run a Signals saved search on a schedule")
app.add_typer(schedule_app, name="schedule")


@schedule_app.command("get")
def saved_search_schedule_get(
    ctx: typer.Context,
    search_id: str = typer.Argument(..., help="Saved search ID"),
    json_output: bool = JSON_OPTION,
) -> None:
    """Show the schedule that starts one saved search."""
    set_json_mode(json_output)
    data = _api_request("get", f"{_SAVED_SEARCHES}/{search_id}/schedule").json()
    if json_output:
        print_json(data)
        return
    _print_schedule(data)


@schedule_app.command("set")
def saved_search_schedule_set(
    ctx: typer.Context,
    search_id: str = typer.Argument(..., help="Saved search ID"),
    cron: str = typer.Option(..., "--cron", help="Five-field cron, such as '0 9 * * 1'"),
    timezone: str = typer.Option("UTC", "--timezone", help="IANA zone the cron is read in"),
    json_output: bool = JSON_OPTION,
) -> None:
    """Start one Signals saved search on a schedule. You become its author."""
    set_json_mode(json_output)
    data = _api_request(
        "put",
        f"{_SAVED_SEARCHES}/{search_id}/schedule",
        json={"cron": cron, "timezone": timezone},
    ).json()
    if json_output:
        print_json(data)
        return
    _print_schedule(data)


@schedule_app.command("clear")
def saved_search_schedule_clear(
    ctx: typer.Context,
    search_id: str = typer.Argument(..., help="Saved search ID"),
    yes: bool = typer.Option(False, "--yes", "-y", help="Skip confirmation"),
    json_output: bool = JSON_OPTION,
) -> None:
    """Stop the schedule of one saved search. A Run already started continues."""
    set_json_mode(json_output)
    if not should_skip_confirm(yes):
        typer.confirm(f"Stop the schedule of saved search {search_id}?", abort=True)
    _api_request("delete", f"{_SAVED_SEARCHES}/{search_id}/schedule")
    if json_output:
        print_json({"id": search_id, "schedule": None})
        return
    rprint("[green]Schedule stopped:[/green]", as_text(search_id))


@schedule_app.command("paused")
def saved_search_schedule_paused(
    ctx: typer.Context,
    json_output: bool = JSON_OPTION,
) -> None:
    """List the saved searches whose schedule paused because nobody used the product."""
    set_json_mode(json_output)
    data = _api_request("get", f"{_SAVED_SEARCHES}/schedules/paused").json()
    if json_output:
        print_json(data)
        return
    searches = data.get("searches") or []
    if not searches:
        rprint("No scheduled search is paused.")
        return
    rprint(styled("[bold]Paused since:[/bold] {}", _date_of(data.get("paused_since"))))
    print_table(searches, _PAUSED_FIELDS, title="Paused scheduled searches")
    rprint(as_text(_RESUME_HINT))


@schedule_app.command("resume")
def saved_search_schedule_resume(
    ctx: typer.Context,
    yes: bool = typer.Option(False, "--yes", "-y", help="Skip confirmation"),
    json_output: bool = JSON_OPTION,
) -> None:
    """Resume every paused schedule of the organization. You become the author of each."""
    set_json_mode(json_output)
    if not should_skip_confirm(yes):
        typer.confirm(
            "Resume every paused scheduled search? You become the author of each.",
            abort=True,
        )
    data = _api_request("post", f"{_SAVED_SEARCHES}/schedules/resume").json()
    if json_output:
        print_json(data)
        return
    resumed = data.get("resumed") or []
    not_resumed = data.get("not_resumed") or []
    if not resumed and not not_resumed:
        rprint("No scheduled search was paused.")
        return
    if resumed:
        noun = "search" if len(resumed) == 1 else "searches"
        rprint(styled("[green]Resumed {} scheduled {}.[/green]", len(resumed), noun))
        print_table(resumed, _RESUMED_FIELDS, title="Resumed")
    if not_resumed:
        rprint(styled("[yellow]{} not resumed.[/yellow] Each stays paused.", len(not_resumed)))
        print_table(not_resumed, _NOT_RESUMED_FIELDS, title="Not resumed")
