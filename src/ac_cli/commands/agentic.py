"""Agentic platform commands.

`ac agentic runs` drives the run surface of the new agentic platform, and
starts a run by definition ID or by key,
`ac agentic definitions` drives the definition lifecycle and lists the
definitions a caller starts by key,
`ac agentic tools` reads the catalogue a definition names its tools from,
`ac agentic approvals` answers a run that stopped for a person,
`ac agentic conversations` reads and writes web chat conversations,
`ac agentic prospects` reviews discovered companies,
`ac agentic saved-searches` manages repeatable search briefs,
`ac agentic outreach` reviews the email drafts of Outreach campaigns,
`ac agentic policies` writes the rules an organization governs its agents with,
`ac agentic connections` links and revokes the provider accounts its agents act
through, and `ac agentic limits` reads and writes what it may spend in a day and
how many actions each connection may take. `ac agentic people` reads what the
global people cache holds for one person. All thirteen
sit beside the live `ac agents runs` and replace none of it: the two stacks are
branch isolated until the cutover, so the alias and the deletion of the old
commands belong to Phase 7.

Every platform route sits under `/api/v1/agentic/`, so one path constant serves
every group and the parity audit resolves each call.

The endpoints are ac-docs, the file
engineering/system-design/agentic-platform/interfaces/surfaces.md, Run Explorer,
Agent Builder, Approval Inbox and The three admin surfaces.
"""

from __future__ import annotations

import json
import shlex
import uuid
from enum import Enum
from pathlib import Path
from urllib.parse import quote

import httpx
import typer
from rich import print as rprint

from ac_cli.client import get_api_client
from ac_cli.commands._helpers import (
    COMPANY_INPUT_HELP,
    JSON_OPTION,
    PEOPLE_CONTACT_INPUT_HELP,
    SIGNALS_INPUT_HELP,
    _api_request,
    _handle_connection_error,
    _handle_error,
    checked_header_key,
    checked_since,
    print_retry_key,
    refuse_local,
    set_json_mode,
    should_skip_confirm,
    upload_mapping,
)
from ac_cli.commands.conversations import app as conversations_app
from ac_cli.commands.outreach import app as outreach_app
from ac_cli.commands.prospects import app as prospects_app
from ac_cli.commands.saved_searches import app as saved_searches_app
from ac_cli.formatting import as_text, console, print_detail, print_json, print_table, styled

app = typer.Typer(help="Agentic platform")

_AGENTIC = "/api/v1/agentic"

runs_app = typer.Typer(help="Agentic run operations")


@app.callback()
def agentic_callback(ctx: typer.Context) -> None:
    ctx.ensure_object(dict)


def _parse_input(input_json: str | None) -> dict:
    """Reads the --input flag, or answers an empty body.

    Args:
        input_json: The JSON string the caller passed, or None.

    Returns:
        The parsed input.

    Raises:
        typer.Exit: Code 2, when the string is not JSON, or is JSON that is
          not an object.
    """
    if not input_json:
        return {}
    try:
        parsed = json.loads(input_json)
    except json.JSONDecodeError:
        # Name no value. A refused input is the whole flag, and it can be long.
        refuse_local("--input is not valid JSON")
    if not isinstance(parsed, dict):
        refuse_local("--input must be a JSON object")
    return parsed


# Every agentic list route is `Query(50, ge=1, le=100)`. The flag carries the
# same bounds, so a page size the API refuses never reaches it, and the hint
# repeats the size only when the caller chose one.
_PAGE_DEFAULT = 50
_PAGE_MIN = 1
_PAGE_MAX = 100

_RUN_FIELDS = [
    ("id", "Run ID"),
    ("title", "Title"),
    ("kind", "Kind"),
    ("definition_name", "Definition"),
    ("definition_key", "Key"),
    ("contract_version", "Contract version"),
    ("status", "Status"),
    ("waiting_on", "Waiting on"),
    ("source", "Source"),
    ("saved_search_name", "Saved search"),
    ("child_count", "Children"),
    ("created_at", "Created"),
    ("started_at", "Started"),
    ("ended_at", "Ended"),
]

# `Title` holds the name a person gave a Run, or its saved-search name, on any
# list. A `--key signals.search` list also titles an unnamed Run from its
# input. `Results` is the number of results the run page lists. The API counts
# a succeeded Signals, People Signals, Company Search or People Search Run, and
# the cell is blank for every other Run. Zero is a search that found nothing. A
# Signals count falls when a person dismisses or deletes a prospect. The table
# holds seven columns to stay readable at 80 characters, so the saved search of
# a Run prints on `runs get` and in `--json`.
_LIST_FIELDS = [
    ("id", "Run ID"),
    ("display_name", "Definition / Search"),
    ("title", "Title"),
    ("status", "Status"),
    ("kind", "Kind"),
    ("result_count", "Results"),
    ("created_at", "Created"),
]


class _SpanScope(str, Enum):
    """Which spans a read answers. It mirrors `SpanScope` in ac-python-api."""

    run = "run"
    tree = "tree"


# ⚠️ **`No call` is what makes the `Status` column readable.** A `tool` span
# that reads `ok` is not always a call: a call that stopped for a person and a
# call answered from the journal both close `ok` and both carry the tool name.
# The column names which, so a person counting what a run did counts the rows
# that leave it empty.
#
# It is the seventh column, and it costs width. At 80 columns `Span ID` falls
# from 13 characters of the UUID to 9. Neither length is the whole id, and 8
# hex characters still tell the spans of one run apart, so the column is worth
# the four. An eighth would take a timestamp below that bar, which is why
# `updated_at` prints on a line instead. See _print_spans_hint.
_SPAN_FIELDS = [
    ("span_id", "Span ID"),
    ("kind", "Kind"),
    ("name", "Name"),
    ("status", "Status"),
    ("no_call_reason", "No call"),
    ("duration_ms", "Duration (ms)"),
    ("started_at", "Started"),
]


def _strict_input(input_json: str) -> dict:
    """Reads a `--input` flag as a UTF-8 JSON object with finite numbers.

    Args:
        input_json: The JSON text the caller passed.

    Returns:
        The input object.

    Raises:
        typer.Exit: Code 2, with no HTTP call, for any other value. The refusal
          names no value, because a refused input is the whole flag.
    """
    try:
        value = json.loads(input_json)
        if not isinstance(value, dict):
            raise ValueError("input is not an object")
        json.dumps(value, allow_nan=False, ensure_ascii=False).encode("utf-8")
    except (ValueError, RecursionError):
        refuse_local("--input must be a UTF-8 JSON object with finite numbers")
    return value


def _start_by_key(
    key: str,
    value: dict,
    idempotency_key: str,
    title: str | None,
    saved_search_id: str | None,
    json_output: bool,
) -> None:
    """Starts the definition a key names, and prints the run."""
    body: dict = {"key": key, "input": value}
    if title is not None:
        body["title"] = title
    if saved_search_id:
        body["saved_search_id"] = saved_search_id
    print_retry_key(idempotency_key)
    resp = _api_request(
        "post", f"{_AGENTIC}/runs", json=body, headers={"Idempotency-Key": idempotency_key}
    )
    data = resp.json()
    if json_output:
        print_json(data)
        return
    print_detail(data, [("outcome", "Outcome"), *_RUN_FIELDS])


@runs_app.command("start")
def runs_start(
    ctx: typer.Context,
    definition_id: str | None = typer.Option(
        None, "--definition", help="Definition to run (agent or workflow)"
    ),
    key: str | None = typer.Option(
        None,
        "--key",
        help="Key of a startable definition, such as company.search. "
        "`ac agentic definitions startable` lists them.",
    ),
    input_json: str | None = typer.Option(
        None,
        "--input",
        help=f"Input JSON string. With --key signals.search: {SIGNALS_INPUT_HELP} "
        f"With --key company.search: {COMPANY_INPUT_HELP} "
        f"With --key people.contact: {PEOPLE_CONTACT_INPUT_HELP}",
    ),
    idempotency_key: str | None = typer.Option(
        None,
        "--idempotency-key",
        help="Delivery identity of this start. A fresh one is minted when it is not given.",
    ),
    title: str | None = typer.Option(None, "--title", help="Name of the run, up to 200 characters"),
    saved_search_id: str | None = typer.Option(
        None,
        "--saved-search-id",
        help="With --key: the saved search this start came from. The run lists under it.",
    ),
    upload_id: str | None = typer.Option(
        None,
        "--upload-id",
        help="With --key company.enrich or people.enrich: enrich the rows of a CSV upload "
        "(`ac workflows csv-parse` gives the id). Joins the input as `upload`.",
    ),
    map_: list[str] = typer.Option(
        None, "--map", help="With --upload-id: column to target as 'Header=target'. Repeatable."
    ),
    skip: list[str] = typer.Option(
        None, "--skip", help="With --upload-id: header to leave unused. Repeatable."
    ),
    json_output: bool = JSON_OPTION,
) -> None:
    """Start a run of one definition, by its ID or by its key."""
    set_json_mode(json_output)
    if upload_id is None and (map_ or skip):
        refuse_local("--map and --skip go with --upload-id")
    if upload_id is not None and key is None:
        refuse_local("--upload-id goes with --key")
    if (definition_id is None) == (key is None):
        refuse_local("name exactly one of --definition and --key")
    if key is not None and not key.strip():
        refuse_local("--key must not be empty")
    if saved_search_id and key is None:
        refuse_local("--saved-search-id goes with --key")
    # A fresh key per invocation, and never a stable one. The key names the
    # delivery, so a value derived from the command would make tomorrow's run a
    # duplicate of today's and it would never execute.
    #
    # Read the flag with `is not None`. An empty flag is a typing error.
    # Truthiness would mint a key for it and disable the duplicate guard.
    delivery = (
        checked_header_key(idempotency_key) if idempotency_key is not None else str(uuid.uuid4())
    )
    if key is not None:
        value = _strict_input(input_json) if input_json is not None else {}
        if upload_id is not None:
            value["upload"] = {"id": upload_id, "mapping": upload_mapping(map_, skip)}
        _start_by_key(key, value, delivery, title, saved_search_id, json_output)
        return
    body = {"definition_id": definition_id, "input": _parse_input(input_json)}
    if title is not None:
        body["title"] = title
    print_retry_key(delivery)
    resp = _api_request(
        "post", f"{_AGENTIC}/runs", json=body, headers={"Idempotency-Key": delivery}
    )

    data = resp.json()
    if json_output:
        print_json(data)
        return
    outcome = data.get("outcome")
    if outcome == "duplicate":
        rprint(
            "[yellow]Duplicate:[/yellow] this key already started",
            as_text(f"{data['id']} (status: {data['status']})"),
        )
        return
    rprint(
        "[green]Run started:[/green]",
        as_text(f"{data['id']} ({data['definition_name']}, status: {data['status']})"),
    )


@runs_app.command("get")
def runs_get(
    ctx: typer.Context,
    run_id: str = typer.Argument(..., help="Run ID"),
    json_output: bool = JSON_OPTION,
) -> None:
    """Get one agentic run by ID."""
    set_json_mode(json_output)
    resp = _api_request("get", f"{_AGENTIC}/runs/{run_id}")

    data = resp.json()
    if json_output:
        print_json(data)
        return

    print_detail(data, _RUN_FIELDS)
    # The key is required and it is nullable, so a read of the key is honest
    # and a `.get` default would hide a shape change. A null usage means the
    # meter did not answer. Zero is a run that spent nothing, so the two must
    # not print the same line.
    usage = data["usage"]
    if usage is None:
        rprint("[dim]Tree usage:[/dim] unknown (the meter did not answer)")
    else:
        rprint(
            "[dim]Tree usage:[/dim]",
            as_text(f"{usage['total_tokens']} tokens, {usage['cost_cents']} cents"),
        )
    if data.get("child_count"):
        rprint("[dim]Read the children:[/dim] ac agentic runs list --parent", as_text(run_id))


@runs_app.command("list")
def runs_list(
    ctx: typer.Context,
    parent: str | None = typer.Option(None, "--parent", help="Children of one run"),
    definition_id: str | None = typer.Option(None, "--definition", help="Runs of one definition"),
    key: list[str] | None = typer.Option(
        None,
        "--key",
        help="Runs of one definition key, e.g. company.search. Repeat it to name more than one.",
    ),
    status: str | None = typer.Option(None, "--status", help="Runs in one status"),
    source: str | None = typer.Option(
        None,
        "--source",
        help="Runs one entry point started: front_door, trigger, api or workflow_step. "
        "A schedule starts trigger runs.",
    ),
    saved_search_id: str | None = typer.Option(
        None,
        "--saved-search-id",
        help="Runs one saved search started: from Run now, from its schedule, or from "
        "the form after Load search.",
    ),
    every: bool = typer.Option(
        False, "--all", help="Include child runs. The default returns roots only."
    ),
    include_result: bool = typer.Option(
        False,
        "--include-result",
        help="Put the result of each run on its row. Read it with --json.",
    ),
    cursor: str | None = typer.Option(None, "--cursor", help="Page to continue"),
    limit: int = typer.Option(_PAGE_DEFAULT, "--limit", help="Page size, 1 to 100"),
    json_output: bool = JSON_OPTION,
) -> None:
    """List agentic runs. It returns the top of each tree by default."""
    set_json_mode(json_output)
    _checked_limit(limit)
    params: dict = {"limit": limit}
    # root_only is unset unless --all names it. The endpoint reads roots by
    # default and children when a parent is named, so sending it would refuse
    # the --parent case with a 400.
    if every:
        params["root_only"] = "false"
    if parent:
        params["parent_run_id"] = parent
    if definition_id:
        params["definition_id"] = definition_id
    if key:
        params["definition_key"] = key
    if status:
        params["status"] = status
    if source:
        params["source"] = source
    if saved_search_id:
        params["saved_search_id"] = saved_search_id
    if include_result:
        params["include_result"] = "true"
    if cursor:
        params["cursor"] = cursor

    resp = _api_request("get", f"{_AGENTIC}/runs", params=params)

    data = resp.json()
    if json_output:
        print_json(data)
        return

    items = data.get("items", [])
    rows = [
        {
            **item,
            "display_name": item.get("search_query") or item.get("definition_name"),
        }
        for item in items
    ]
    print_table(rows, _LIST_FIELDS, title=f"Runs ({len(items)})")
    if data.get("next_cursor"):
        _print_cursor_hint(
            data["next_cursor"],
            limit,
            filters=[
                ("--parent", parent),
                ("--definition", definition_id),
                *(("--key", one) for one in key or []),
                ("--status", status),
                ("--source", source),
                ("--saved-search-id", saved_search_id),
                ("--all", every),
                ("--include-result", include_result),
            ],
        )


def _checked_limit(limit: int) -> int:
    """Refuses a page size the API refuses, before the request.

    Every agentic list route is `Query(50, ge=1, le=100)`. A range on the
    typer.Option would refuse the same values, but Click renders that as a
    usage box on stderr, so a `--json` caller parsing stdout reads nothing.

    Args:
        limit: The page size the caller asked for.

    Returns:
        The value, unchanged.

    Raises:
        typer.Exit: The value is outside the bounds the API serves.
    """
    if not _PAGE_MIN <= limit <= _PAGE_MAX:
        refuse_local(f"--limit is not between {_PAGE_MIN} and {_PAGE_MAX}", limit)
    return limit


def _print_cursor_hint(
    next_cursor: str,
    limit: int,
    *,
    filters: list[tuple[str, object]] | None = None,
    label: str = "Next page:",
) -> None:
    """Prints the command that reads the next page.

    ⚠️ **A hint names the options and never the command, so it repeats every
    option that shaped the read.** A caller writes the command and the run id
    itself, and takes the rest of the line as it stands. A cursor is a keyset position and carries no filter, so a hint that
    named the cursor alone paged the unfiltered set from that position and
    answered 200. Page one filtered and page two not, with nothing to say so.
    A page size behaves the same way: a walk that starts at 100 rows a page and
    continues at the default reads the set in twice the requests.

    `soft_wrap` keeps the cursor one token. A cursor is about 108 characters,
    and a hard wrap at the terminal width pastes back cut in three, which
    answers `400`.

    Args:
        next_cursor: The token of the next page.
        limit: The page size the read carried.
        filters: The flags that narrowed the read, as (flag, value) pairs. A
          value of None or False is one the caller did not set.
        label: The words before the options.
    """
    parts: list[object] = [styled("[dim]{}[/dim]", label)]
    for flag, value in filters or []:
        if value is None or value is False:
            continue
        parts.append(as_text(flag))
        if value is not True:
            # shlex.quote, because the line is pasted into a shell. `crm.*`
            # unquoted dies in zsh as `no matches found`, and matches a file in
            # bash, which pages a filter the caller never named. `in progress`
            # unquoted reads as a value and a stray argument.
            parts.append(as_text(shlex.quote(str(value))))
    if limit != _PAGE_DEFAULT:
        parts += ["--limit", as_text(limit)]
    parts += ["--cursor", as_text(next_cursor)]
    console.print(*parts, soft_wrap=True)


def _print_spans_hint(
    items: list[dict],
    next_cursor: str | None,
    since: str | None,
    limit: int,
    scope: _SpanScope,
) -> None:
    """Prints the command that reads the next spans, or reconnects.

    ⚠️ **A cursor names the order it was written for.** A `--since` page is
    tagged `updated_at` and a plain page is tagged `started_at`, so the hint
    repeats `--since`. Pasted without it, the same cursor answers `400`.

    ⚠️ **It names the scope for the same reason.** `run` is the default, so a
    pasted line that drops `--scope` reads another set. The cursor carries the
    scope too and the API refuses the pair, so the drain stops with spans
    unread rather than answering a short page in silence.

    ⚠️ **The hint prints with `soft_wrap`, so the cursor stays one token.** A
    cursor is about 108 characters, and the console hard wraps a longer line at
    the terminal width. A person copying a folded line pastes a cursor cut in
    three, which answers `400`.

    ⚠️ **The reconnect value is a line and never a column.** A person builds
    the next `--since` from the newest `updated_at` of the drain. `updated_at`
    would be the eighth column of the table, and eight columns truncate every
    timestamp at 80 columns beside a span id. The line prints the one value the
    loop reads, at any width.

    The reader drains the cursor before it moves `--since`. The filter is
    `>=` and one `UPDATE` stamps every span of a batch alike, so a reader that
    moved `--since` early would re-read that group and never pass it. So the
    reconnect line prints at the end of the drain alone.

    The page is ordered on `updated_at` ascending, so the last row carries the
    newest value.

    ⚠️ **A `--since` drain always ends with the line.** An idle poll is the
    steady state of the loop, and it answers an empty page. A read against an
    API that predates `updated_at` answers no value either. In both cases the
    boundary stays where it is, so the line names the value the read carried.
    A missing line leaves a script with an empty `--since`, which answers 422
    and stops the loop the option exists for.

    ⚠️ **The hint repeats every option the read was given.** A page size the
    caller chose is one of them: a drain that starts at 200 rows a page and
    continues at the default 50 reads the same run in four times the requests,
    and nothing in the pasted line says why.

    Args:
        items: The page, ordered on the column the read selected.
        next_cursor: The token of the next page, or None at the end of it.
        since: The value this read carried, or None for a plain read.
        limit: The page size the read carried.
        scope: The set this read carried.
    """
    if next_cursor:
        page: list[object] = ["[dim]Next page:[/dim]"]
        if since is not None:
            page += ["--since", as_text(since)]
        if limit != _PAGE_DEFAULT:
            page += ["--limit", as_text(limit)]
        if scope is not _SpanScope.run:
            page += ["--scope", as_text(scope.value)]
        page += ["--cursor", as_text(next_cursor)]
        console.print(*page, soft_wrap=True)
        return
    if since is None:
        return
    # get, and not a subscript. The CLI ships to PyPI on its own cadence, so it
    # meets an API older than this field. A KeyError would print a traceback
    # under a table it already rendered.
    # A truth test, and not `is None`. `_blank_if_null` asks whether a field
    # holds a value to print, where `0` is one. This asks whether a stamp can
    # move the boundary, and neither a null nor `""` can. Both take the same
    # fallback, so both take the same warning.
    #
    # It reads the page backwards, and not the last row alone. The rows are
    # ordered, so the first usable stamp from the end is the newest one. A page
    # whose last row carries no stamp still moves the boundary as far as its
    # rows allow, where reading that row alone would send the caller back to
    # where it started and drop the progress the page held.
    newest = next((row.get("updated_at") for row in reversed(items) if row.get("updated_at")), None)
    if items and not newest:
        # Both cases below end a drain, because a page with a cursor returned
        # above. An empty one repeats the boundary because nothing moved, and
        # that is an idle poll. One that carries rows repeats it because none
        # of them names a stamp, and that poll re-reads those rows for ever.
        # The two print the same line, so say which this is.
        console.print(
            "[yellow]Warning:[/yellow] these spans carry no usable updated_at,"
            " so --since cannot advance and this poll repeats."
        )
    parts: list[object] = ["[dim]Reconnect with:[/dim] --since", as_text(newest or since)]
    if limit != _PAGE_DEFAULT:
        parts += ["--limit", as_text(limit)]
    if scope is not _SpanScope.run:
        parts += ["--scope", as_text(scope.value)]
    console.print(*parts, soft_wrap=True)


def _signal_state(part: dict, done_text: str) -> str:
    """Names the state of one enrichment or people part of a signals row."""
    state = part.get("state")
    if state == "failed":
        return f"Not found: {part.get('error') or 'unknown'}"
    if state == "done":
        return done_text or "Done"
    return "Pending"


def _signal_row(row: dict) -> dict:
    """Flattens one signals progress row into the cells of the table."""
    enrichment = row.get("enrichment") or {}
    people = row.get("people") or {}
    facts = [enrichment.get(k) for k in ("industry", "location", "employees")]
    names = ", ".join(p["name"] for p in people.get("items") or [] if p.get("name"))
    return {
        "company": (row.get("company") or {}).get("name"),
        "summary": (row.get("signal") or {}).get("summary"),
        "date": (row.get("signal") or {}).get("date"),
        "enrichment": _signal_state(enrichment, ", ".join(str(f) for f in facts if f)),
        "people": _signal_state(people, names),
    }


@runs_app.command("progress")
def runs_progress(
    ctx: typer.Context,
    run_id: str = typer.Argument(..., help="Root run ID"),
    json_output: bool = JSON_OPTION,
):
    """Show product milestones across a root run and its child agents."""
    set_json_mode(json_output)
    data = _api_request("get", f"{_AGENTIC}/runs/{run_id}/progress").json()
    if json_output:
        print_json(data)
        return
    print_detail(data, [("run_id", "Run"), ("status", "Status")])
    steps = data.get("steps")
    if steps:
        print_table(
            [{**step, "percent": f"{step.get('percent', 0)}%"} for step in steps],
            [
                ("label", "Step"),
                ("status", "Status"),
                ("percent", "Done"),
                ("activity", "Activity"),
            ],
            title="Steps",
        )
    all_rows = data.get("rows") or []
    # A file run answers one row per file row. Print the counts, not the cells:
    # `runs export` writes the whole file.
    file_rows = [r for r in all_rows if "cells" in r]
    if file_rows:
        tally: dict[str, int] = {}
        for r in file_rows:
            tally[r["status"]] = tally.get(r["status"], 0) + 1
        rprint(styled("Rows: {}", ", ".join(f"{k}: {v}" for k, v in sorted(tally.items()))))
        rprint("[dim]Write the file with:[/dim] ac agentic runs export", as_text(run_id))
    rows = [r for r in all_rows if "cells" not in r]
    if rows:
        print_table(
            [_signal_row(row) for row in rows],
            [
                ("company", "Company"),
                ("summary", "Signal"),
                ("date", "When"),
                ("enrichment", "Enrichment"),
                ("people", "People"),
            ],
            title="Signals found",
        )
    if steps:
        return
    print_table(
        data.get("stages", []),
        [("name", "Stage"), ("status", "Status"), ("updated_at", "Updated")],
        title="Search progress",
    )
    for stage in data.get("stages", []):
        if stage.get("activity"):
            print_table(
                stage["activity"],
                [("kind", "Kind"), ("name", "Activity"), ("status", "Status")],
                title=stage["name"],
            )


@runs_app.command("export")
def runs_export(
    ctx: typer.Context,
    run_id: str = typer.Argument(..., help="Root run ID of a run that enriched an uploaded CSV"),
    output: str | None = typer.Option(
        None, "--output", "-o", help="File to write. Default <run_id>.csv; '-' prints to stdout."
    ),
) -> None:
    """Download the enriched CSV of a run: your columns, the added ones and a Status."""
    set_json_mode(False)
    resp = _api_request("get", f"{_AGENTIC}/runs/{run_id}/export.csv")
    if output == "-":
        typer.echo(resp.content.decode("utf-8", errors="replace"), nl=False)
        return
    path = Path(output or f"{run_id}.csv")
    path.write_bytes(resp.content)
    rprint(styled("[green]Wrote[/green] {}", str(path)))


@runs_app.command("spans")
def runs_spans(
    ctx: typer.Context,
    run_id: str = typer.Argument(..., help="Run ID"),
    since: str | None = typer.Option(
        None,
        "--since",
        help="Read the spans that moved at or after this instant, as ISO 8601 with a time zone",
    ),
    cursor: str | None = typer.Option(None, "--cursor", help="Page to continue"),
    scope: _SpanScope = typer.Option(
        _SpanScope.run,
        "--scope",
        help="run reads this run alone, tree reads every run of its tree",
    ),
    limit: int = typer.Option(_PAGE_DEFAULT, "--limit", help="Page size, 1 to 100"),
    json_output: bool = JSON_OPTION,
) -> None:
    """List the spans of one run, or of its whole tree.

    It reads the spans of that run alone. A child run holds its own spans, so
    open the child to read them, or pass `--scope tree`.

    ⚠️ **`--scope tree` answers the tree of the root, whichever member you
    name.** A child carries the root's id and never its own, so naming a child
    answers its parent and its siblings too, not a subtree. Name a child with
    no scope to read that child alone.

    ⚠️ **A node that runs an agent starts a child run.** That child writes its
    own spans, so the default read never answers them. A company.search run
    measured in ENG-2559 answered two spans by default while the tree held
    five: the planner's run, segment and llm spans were under the child, and
    they held 3,455 ms of a 6,309 ms run. Pass `--scope tree` to see where a
    run spent its time.

    `--since` is what a client reads after a dropped stream. The run stream
    keeps no backlog, so a reconnecting reader asks for the spans that moved
    while it was away. It filters `updated_at`, so it answers a span that
    opened before the gap and closed inside it.

    ⚠️ **A cursor names the order it was written for.** `--since` orders the
    page on `updated_at` and a plain read orders it on `started_at`, so a
    cursor from one replayed against the other answers `400`. Carry both
    options together, or neither, which is why the next-page hint repeats
    `--since`.

    Start a poll at any instant you choose: the `Created` of the run reads
    every span it has, and the filter is inclusive. The first read is the one
    that needs a value of your own, because the line below names each one
    after it.

    Drain the cursor, then read the `Reconnect with:` line the last page
    prints. It names the `--since` of the next poll, and it prints on every
    `--since` read that ends a drain, including one that moved nothing. It
    names the options alone, so a poll writes the command and the run id and
    appends what the line holds.
    """
    set_json_mode(json_output)
    _checked_limit(limit)
    since = checked_since(since)
    params: dict = {"limit": limit}
    # `is not None`, and not a truth test. A reconnect loop builds this value
    # from the last page, and an empty one means the extraction failed. Sent
    # on, it answers 422; dropped, it reads the whole run unfiltered and the
    # loop re-reads it on every poll with nothing to say so.
    if since is not None:
        params["since"] = since
    if cursor:
        params["cursor"] = cursor
    # The API defaults to the run, so a default read sends nothing and the
    # request stays the one every older client wrote.
    if scope is not _SpanScope.run:
        params["scope"] = scope.value

    resp = _api_request("get", f"{_AGENTIC}/runs/{run_id}/spans", params=params)

    data = resp.json()
    if json_output:
        print_json(data)
        return

    items = data.get("items", [])
    print_table(items, _SPAN_FIELDS, title=f"Spans ({len(items)})")
    if items and not any("no_call_reason" in span for span in items):
        # An absent key, and not a null one. A null says this span was the
        # call, which is the common answer. No key at all says the API does not
        # report the fact, and the column is then blank on every row, which
        # reads as a run that gated nothing.
        console.print(
            "[yellow]Warning:[/yellow] this API does not report no_call_reason,"
            " so the No call column is blank on every row and a gated call"
            " cannot be told from a real one."
        )
    _print_spans_hint(items, data.get("next_cursor"), since, limit, scope)


@runs_app.command("span-detail")
def runs_span_detail(
    ctx: typer.Context,
    run_id: str = typer.Argument(..., help="Run ID that wrote the span"),
    span_id: str = typer.Argument(..., help="Span ID"),
    json_output: bool = JSON_OPTION,
) -> None:
    """Read the stored input and output of one span."""
    set_json_mode(json_output)
    resp = _api_request("get", f"{_AGENTIC}/runs/{run_id}/spans/{span_id}")
    data = resp.json()
    if json_output:
        print_json(data)
        return
    print_detail(
        {
            "input": json.dumps(data.get("input"), indent=2),
            "output": json.dumps(data.get("output"), indent=2),
        },
        [("input", "Input"), ("output", "Output")],
    )


@runs_app.command("items")
def runs_items(
    ctx: typer.Context,
    run_id: str = typer.Argument(..., help="Run ID"),
    cursor: str | None = typer.Option(None, "--cursor", help="Page to continue"),
    limit: int = typer.Option(_PAGE_DEFAULT, "--limit", help="Page size, 1 to 100"),
    json_output: bool = JSON_OPTION,
) -> None:
    """List the durable partial rows of one live or finished run.

    `ac agentic runs stream` keeps no backlog, so a client that just
    subscribed reads this page next, then applies whatever it buffered
    meanwhile. Each row carries the same `result_id`, `ref` and `display` the
    live `result.item_ready` event of the same row carried. A run with no
    durable row, such as an Agent run of the Run Explorer, answers an empty
    page.
    """
    set_json_mode(json_output)
    _checked_limit(limit)
    params: dict = {"limit": limit}
    if cursor:
        params["cursor"] = cursor

    resp = _api_request("get", f"{_AGENTIC}/runs/{run_id}/items", params=params)

    data = resp.json()
    if json_output:
        print_json(data)
        return

    items = data.get("items", [])
    rows = [
        {
            "result_id": item.get("result_id"),
            "ref": _ref_text(item.get("ref")),
            "name": (item.get("display") or {}).get("name"),
        }
        for item in items
    ]
    print_table(
        rows,
        [("result_id", "Result ID"), ("ref", "Ref"), ("name", "Name")],
        title=f"Items ({len(items)})",
    )
    if data.get("next_cursor"):
        _print_cursor_hint(data["next_cursor"], limit)


def _ref_text(ref: dict | None) -> str | None:
    """Renders one result's identity, such as `domain:acme.com`."""
    if not ref:
        return None
    return f"{ref.get('kind')}:{ref.get('value', ref.get('id', ''))}"


@runs_app.command("cancel")
def runs_cancel(
    ctx: typer.Context,
    run_id: str = typer.Argument(..., help="Run ID"),
    yes: bool = typer.Option(False, "--yes", "-y", help="Skip confirmation"),
    json_output: bool = JSON_OPTION,
) -> None:
    """Cancel one run and its descendants.

    Cancel is idempotent. Cancelling a finished run is still a success, and the
    answer carries the status the run produced.
    """
    set_json_mode(json_output)
    if not should_skip_confirm(yes):
        typer.confirm(f"Cancel agentic run {run_id} and its children?", abort=True)

    resp = _api_request("post", f"{_AGENTIC}/runs/{run_id}/cancel")

    data = resp.json()
    if json_output:
        print_json(data)
        return
    rprint("[green]Cancel requested:[/green]", as_text(f"{data['id']} (status: {data['status']})"))


# The API holds the same bound. A local check refuses a long name with no call.
_RUN_TITLE_MAX = 200


@runs_app.command("rename")
def runs_rename(
    ctx: typer.Context,
    run_id: str = typer.Argument(..., help="Run ID"),
    title: str | None = typer.Option(None, "--title", help="The new name, up to 200 characters"),
    clear: bool = typer.Option(
        False, "--clear", help="Remove the stored name. The derived title comes back."
    ),
    json_output: bool = JSON_OPTION,
) -> None:
    """Rename one run. It does not rename the saved search the run came from."""
    set_json_mode(json_output)
    if clear == (title is not None):
        refuse_local("Give --title or --clear, and not both")
    value = " ".join(title.split()) if title is not None else None
    if title is not None and not value:
        refuse_local("--title needs text. Use --clear to remove the name")
    if value is not None and len(value) > _RUN_TITLE_MAX:
        refuse_local(f"--title is at most {_RUN_TITLE_MAX} characters")

    resp = _api_request("patch", f"{_AGENTIC}/runs/{run_id}", json={"title": value})

    data = resp.json()
    if json_output:
        print_json(data)
        return
    rprint(
        "[green]Run renamed:[/green]", as_text(f"{data['id']} ({data.get('title') or 'no title'})")
    )


app.add_typer(runs_app, name="runs")
_ESTIMATE_FIELDS = [
    ("unit", "Unit"),
    ("units", "Units"),
    ("credits_per_unit", "Credits per unit"),
    ("credits_per_run", "Credits per run (most)"),
    ("remaining_credits", "Credits left"),
    ("units_covered", "Units the credits cover"),
    ("credits_enforced", "Credit limit enforced"),
]


def _estimate_run(
    key: str,
    units: int | None,
    input_json: str | None,
    saved_search_id: str | None,
    cron: str | None,
    timezone: str | None,
    json_output: bool,
) -> None:
    """Prices one run on the startable route and prints it."""
    set_json_mode(json_output)
    named = [one for one in (units, input_json, saved_search_id) if one is not None]
    if len(named) != 1:
        refuse_local("name one of --units, --input or --saved-search-id")
    if units is not None and units < 0:
        refuse_local("--units must be 0 or more")
    if timezone is not None and cron is None:
        refuse_local("--timezone needs --cron")
    body: dict = {}
    if units is not None:
        body["units"] = units
    if input_json is not None:
        if not input_json.strip():
            refuse_local("--input must be a JSON object")
        body["input"] = _parse_input(input_json)
    if saved_search_id is not None:
        body["saved_search_id"] = saved_search_id
    if cron is not None:
        schedule = {"cron": cron}
        if timezone is not None:
            schedule["timezone"] = timezone
        body["schedule"] = schedule
    key = quote(key, safe="")
    resp = _api_request(
        "post",
        f"{_AGENTIC}/definitions/startable/{key}/estimate",
        json=body,
    )
    data = resp.json()
    if json_output:
        print_json(data)
        return
    if not data.get("priced"):
        rprint(
            as_text(f"No price per unit. A run uses up to {data.get('credits_per_run')} credits.")
        )
        return
    print_detail(data, _ESTIMATE_FIELDS)
    plan = data.get("schedule")
    if plan:
        print_detail(
            plan,
            [("runs_per_month", "Runs in 30 days"), ("credits_per_month", "Credits in 30 days")],
        )


definitions_app = typer.Typer(help="Agentic definition lifecycle")

_DEFINITION_FIELDS = [
    ("id", "Definition ID"),
    ("kind", "Kind"),
    ("name", "Name"),
    ("origin", "Origin"),
    ("state", "State"),
    ("has_unpublished_changes", "Unpublished edits"),
    ("source_definition_id", "Forked from"),
    ("definition_key", "Key"),
    ("contract_version", "Contract version"),
    ("created_at", "Created"),
    ("published_at", "Published"),
    ("updated_at", "Token"),
]

_DEFINITION_LIST_FIELDS = [
    ("id", "Definition ID"),
    ("name", "Name"),
    ("kind", "Kind"),
    ("origin", "Origin"),
    ("state", "State"),
    ("has_unpublished_changes", "Unpublished edits"),
]


def _parse_object(raw: str | None, flag: str) -> dict:
    """Reads one JSON object flag, or answers an empty object.

    Args:
        raw: The JSON string the caller passed, or None.
        flag: The flag name, for the message.

    Returns:
        The parsed object.

    Raises:
        typer.Exit: The string is not a JSON object.
    """
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        rprint(styled("[red]Invalid JSON for {}[/red]", flag))
        raise typer.Exit(code=1) from None
    if not isinstance(parsed, dict):
        rprint(styled("[red]{} must be a JSON object[/red]", flag))
        raise typer.Exit(code=1)
    return parsed


def _report_validation(data: dict) -> None:
    """Prints what validation found, when the route ran one.

    The answer of a draft save is advisory: the draft saved whatever it says.
    The errors are what tell the author what is still missing.

    Args:
        data: The definition the endpoint answered.
    """
    validation = data.get("validation")
    if validation is None:
        return
    if validation.get("ok"):
        rprint("[green]Validation:[/green] the configuration is valid")
        return
    rprint("[yellow]Validation:[/yellow] the configuration cannot publish yet")
    for one in validation.get("issues", []):
        # The path names a JSON key the author typed, so build the line
        # part by part. Every part then prints as it is, and the code keeps
        # its dim.
        line = styled("  [dim]{}[/dim]", one["code"])
        if one.get("path"):
            line.append(" at ")
            line.append_text(as_text(one["path"]))
        line.append(": ")
        line.append_text(as_text(one["message"]))
        rprint(line)


@definitions_app.command("list")
def definitions_list(
    ctx: typer.Context,
    kind: str | None = typer.Option(None, "--kind", help="agent, workflow or skill"),
    origin: str | None = typer.Option(None, "--origin", help="platform or custom"),
    state: str | None = typer.Option(None, "--state", help="draft, active or disabled"),
    include_archived: bool = typer.Option(
        False, "--include-archived", help="Also list the archived definitions"
    ),
    cursor: str | None = typer.Option(None, "--cursor", help="Page to continue"),
    limit: int = typer.Option(_PAGE_DEFAULT, "--limit", help="Page size, 1 to 100"),
    json_output: bool = JSON_OPTION,
) -> None:
    """List the definitions this organization may see.

    The page carries your own definitions in every state, plus the platform
    templates that are active. A fork starts from a template. An archived
    definition is hidden unless you pass --include-archived.
    """
    set_json_mode(json_output)
    _checked_limit(limit)
    params: dict = {"limit": limit}
    if kind:
        params["kind"] = kind
    if origin:
        params["origin"] = origin
    if state:
        params["state"] = state
    if include_archived:
        params["include_archived"] = "true"
    if cursor:
        params["cursor"] = cursor

    resp = _api_request("get", f"{_AGENTIC}/definitions", params=params)

    data = resp.json()
    if json_output:
        print_json(data)
        return

    items = data.get("items", [])
    print_table(items, _DEFINITION_LIST_FIELDS, title=f"Definitions ({len(items)})")
    if data.get("next_cursor"):
        _print_cursor_hint(
            data["next_cursor"],
            limit,
            filters=[
                ("--kind", kind),
                ("--origin", origin),
                ("--state", state),
                ("--include-archived", include_archived),
            ],
        )


@definitions_app.command("create")
def definitions_create(
    ctx: typer.Context,
    kind: str = typer.Option(..., "--kind", help="agent, workflow or skill"),
    name: str = typer.Option(..., "--name", help="What an admin calls it"),
    config: str | None = typer.Option(
        None, "--config", help="Starting configuration, as a JSON object"
    ),
    json_output: bool = JSON_OPTION,
) -> None:
    """Create one draft.

    A new draft may be incomplete. `patch` reports what is still missing on
    every save, and `publish` runs the full validation.
    """
    set_json_mode(json_output)
    body = {"kind": kind, "name": name, "config": _parse_object(config, "--config")}

    resp = _api_request("post", f"{_AGENTIC}/definitions", json=body)

    data = resp.json()
    if json_output:
        print_json(data)
        return
    rprint(
        "[green]Draft created:[/green]", as_text(f"{data['id']} ({data['name']}, {data['kind']})")
    )


@definitions_app.command("get")
def definitions_get(
    ctx: typer.Context,
    definition_id: str = typer.Argument(..., help="Definition ID"),
    json_output: bool = JSON_OPTION,
) -> None:
    """Get one definition of this organization.

    A platform template answers 404 here. It is visible through `list` and
    through `fork`.

    Only the root workflow of a startable definition holds a start contract.
    The table shows its key and its contract version. Use `--json` to
    read the two JSON Schemas.
    """
    set_json_mode(json_output)
    resp = _api_request("get", f"{_AGENTIC}/definitions/{definition_id}")

    data = resp.json()
    if json_output:
        print_json(data)
        return

    # `print_detail` prints a nested object as a Python repr. The two scalars
    # of the binding therefore move up to the row before it prints.
    binding = data.get("definition_key_binding") or {}
    print_detail(
        {
            **data,
            "definition_key": binding.get("definition_key"),
            "contract_version": binding.get("contract_version"),
        },
        _DEFINITION_FIELDS,
    )
    if data.get("has_unpublished_changes"):
        rprint("[dim]The draft differs from what is published.[/dim]")
    if binding:
        rprint("[dim]Use --json to read the input and output schemas.[/dim]")


@definitions_app.command("patch")
def definitions_patch(
    ctx: typer.Context,
    definition_id: str = typer.Argument(..., help="Definition ID"),
    expected_updated_at: str = typer.Option(
        ...,
        "--expected-updated-at",
        help="The token the last read returned. Send it back unchanged.",
    ),
    patch: str = typer.Option(..., "--patch", help="The fields to replace, as a JSON object"),
    json_output: bool = JSON_OPTION,
) -> None:
    """Replace the named fields of one draft.

    The patch replaces each named field whole, and an explicit null clears one.
    A merge cannot remove a tool, so send the whole list when you shorten it.

    The token is opaque. Echo back the `updated_at` a read returned, and never
    a value a date type has parsed: a millisecond round trip answers stale.
    """
    set_json_mode(json_output)
    body = {
        "expected_updated_at": expected_updated_at,
        "patch": _parse_object(patch, "--patch"),
    }

    resp = _api_request("patch", f"{_AGENTIC}/definitions/{definition_id}/draft", json=body)

    data = resp.json()
    if json_output:
        print_json(data)
        return
    rprint("[green]Draft saved:[/green]", as_text(data["id"]))
    _report_validation(data)


@definitions_app.command("validate")
def definitions_validate(
    ctx: typer.Context,
    definition_id: str = typer.Argument(..., help="Definition ID"),
    json_output: bool = JSON_OPTION,
) -> None:
    """Validate one draft, and write nothing."""
    set_json_mode(json_output)
    resp = _api_request("post", f"{_AGENTIC}/definitions/{definition_id}/validate")

    data = resp.json()
    if json_output:
        print_json(data)
        return
    _report_validation(data)


@definitions_app.command("publish")
def definitions_publish(
    ctx: typer.Context,
    definition_id: str = typer.Argument(..., help="Definition ID"),
    expected_updated_at: str = typer.Option(
        ...,
        "--expected-updated-at",
        help="The token the last read returned. Send it back unchanged.",
    ),
    json_output: bool = JSON_OPTION,
) -> None:
    """Make the stored draft the runnable configuration.

    New runs use it. A run already in flight keeps its frozen snapshot.
    """
    set_json_mode(json_output)
    body = {"expected_updated_at": expected_updated_at}

    resp = _api_request("post", f"{_AGENTIC}/definitions/{definition_id}/publish", json=body)

    data = resp.json()
    if json_output:
        print_json(data)
        return
    rprint("[green]Published:[/green]", as_text(f"{data['id']} (state: {data['state']})"))


@definitions_app.command("disable")
def definitions_disable(
    ctx: typer.Context,
    definition_id: str = typer.Argument(..., help="Definition ID"),
    yes: bool = typer.Option(False, "--yes", "-y", help="Skip confirmation"),
    json_output: bool = JSON_OPTION,
) -> None:
    """Refuse new run trees of one definition.

    It is not a stop button. A workflow already running still starts its child
    runs. Cancel a run with `ac agentic runs cancel`.
    """
    set_json_mode(json_output)
    if not should_skip_confirm(yes):
        typer.confirm(f"Refuse new runs of definition {definition_id}?", abort=True)

    resp = _api_request("post", f"{_AGENTIC}/definitions/{definition_id}/disable")

    data = resp.json()
    if json_output:
        print_json(data)
        return
    rprint("[green]Disabled:[/green]", as_text(f"{data['id']} (state: {data['state']})"))


@definitions_app.command("enable")
def definitions_enable(
    ctx: typer.Context,
    definition_id: str = typer.Argument(..., help="Definition ID"),
    json_output: bool = JSON_OPTION,
) -> None:
    """Return one disabled definition to service.

    It revalidates first. A definition this one references may have been
    disabled while this one was off.
    """
    set_json_mode(json_output)
    resp = _api_request("post", f"{_AGENTIC}/definitions/{definition_id}/enable")

    data = resp.json()
    if json_output:
        print_json(data)
        return
    rprint("[green]Enabled:[/green]", as_text(f"{data['id']} (state: {data['state']})"))


@definitions_app.command("archive")
def definitions_archive(
    ctx: typer.Context,
    definition_id: str = typer.Argument(..., help="Definition ID"),
    yes: bool = typer.Option(False, "--yes", "-y", help="Skip confirmation"),
    json_output: bool = JSON_OPTION,
) -> None:
    """Hide one definition from the default list.

    A published definition is never deleted. An active one is disabled first,
    and the archive is refused while an active definition still references it.
    """
    set_json_mode(json_output)
    if not should_skip_confirm(yes):
        typer.confirm(f"Archive definition {definition_id}?", abort=True)

    resp = _api_request("post", f"{_AGENTIC}/definitions/{definition_id}/archive")

    data = resp.json()
    if json_output:
        print_json(data)
        return
    rprint("[green]Archived:[/green]", as_text(f"{data['id']} (state: {data['state']})"))


@definitions_app.command("unarchive")
def definitions_unarchive(
    ctx: typer.Context,
    definition_id: str = typer.Argument(..., help="Definition ID"),
    json_output: bool = JSON_OPTION,
) -> None:
    """Return one definition to the default list.

    A published definition stays disabled. Enable it as a separate step.
    """
    set_json_mode(json_output)
    resp = _api_request("post", f"{_AGENTIC}/definitions/{definition_id}/unarchive")

    data = resp.json()
    if json_output:
        print_json(data)
        return
    rprint("[green]Unarchived:[/green]", as_text(f"{data['id']} (state: {data['state']})"))


@definitions_app.command("fork")
def definitions_fork(
    ctx: typer.Context,
    definition_id: str = typer.Argument(..., help="Template to copy"),
    json_output: bool = JSON_OPTION,
) -> None:
    """Copy one template into this organization as a draft.

    A fork of a platform template copies everything it references, and rewrites
    every id. Two calls mint two independent copies.
    """
    set_json_mode(json_output)
    resp = _api_request("post", f"{_AGENTIC}/definitions/{definition_id}/fork")

    data = resp.json()
    if json_output:
        print_json(data)
        return
    rprint("[green]Forked:[/green]", as_text(f"{data['id']} ({data['name']}, {data['state']})"))


@definitions_app.command("delete")
def definitions_delete(
    ctx: typer.Context,
    definition_id: str = typer.Argument(..., help="Draft to remove"),
    yes: bool = typer.Option(False, "--yes", "-y", help="Skip confirmation"),
    json_output: bool = JSON_OPTION,
) -> None:
    """Remove one draft.

    A draft is the only row that deletes. A published definition is disabled,
    because a run's audit trail must not be deletable from under it.
    """
    set_json_mode(json_output)
    if not should_skip_confirm(yes):
        typer.confirm(f"Delete draft {definition_id}?", abort=True)

    _api_request("delete", f"{_AGENTIC}/definitions/{definition_id}")

    if json_output:
        print_json({"id": definition_id, "deleted": True})
        return
    rprint("[green]Draft deleted:[/green]", as_text(definition_id))


app.add_typer(definitions_app, name="definitions")


tools_app = typer.Typer(help="Agentic tool catalogue")

_TOOL_LIST_FIELDS = [
    ("name", "Tool ID"),
    ("side_effects", "Effect"),
    ("description", "Description"),
]


@tools_app.command("list")
def tools_list(
    ctx: typer.Context,
    json_output: bool = JSON_OPTION,
) -> None:
    """List every tool a definition may name in `tool_ids`.

    The catalogue belongs to the platform, so every caller reads the same rows.
    The table shows the tool id, the effect and the description. A long id
    folds over two or more lines. The table never cuts it.

    Use `--json` to read a whole row. It carries the two JSON Schemas, which no
    table renders. It also puts each tool id on one line, which a script reads.
    """
    set_json_mode(json_output)

    resp = _api_request("get", f"{_AGENTIC}/tools")

    data = resp.json()
    if json_output:
        print_json(data)
        return

    items = data.get("items", [])
    print_table(items, _TOOL_LIST_FIELDS, title=f"Tools ({len(items)})")


app.add_typer(tools_app, name="tools")


# The list table. It drops the two schemas, which no table renders, and it
# drops `required_scopes`, which is a list. `--json` and `get` answer both.
_STARTABLE_LIST_FIELDS = [
    ("definition_key", "Key"),
    ("availability", "Availability"),
    ("reason", "Reason"),
    ("name", "Name"),
]

_STARTABLE_FIELDS = [
    ("definition_key", "Key"),
    ("availability", "Availability"),
    ("reason", "Reason"),
    ("name", "Name"),
    ("description", "Description"),
    ("executor_type", "Executor"),
]


def _startable_list(show_all: bool, json_output: bool) -> None:
    """Lists the startable definitions and prints them.

    Args:
        show_all: Also read the keys this caller cannot start.
        json_output: Print the JSON the API answered.
    """
    resp = _api_request(
        "get",
        f"{_AGENTIC}/definitions/startable",
        params={"available_only": "false" if show_all else "true"},
    )
    data = resp.json()
    items = data.get("items", [])
    fields, title = _STARTABLE_LIST_FIELDS, f"Startable definitions ({len(items)})"
    if json_output:
        print_json(data)
        return
    print_table(items, fields, title=title)
    if not items and not show_all:
        rprint("[dim]Nothing you can start. Run with --all to read why.[/dim]")


def _startable_show(key: str, json_output: bool) -> None:
    """Reads one startable definition and prints it.

    The key is encoded. The vocabulary holds a dot and letters, which a path
    segment carries as they are, and a reserved character would otherwise
    change the path this reads.
    """
    key = quote(key, safe="")
    resp = _api_request("get", f"{_AGENTIC}/definitions/startable/{key}")
    data = resp.json()
    if json_output:
        print_json(data)
        return
    print_detail(data, _STARTABLE_FIELDS)
    scopes = data.get("required_scopes")
    if scopes:
        rprint("[bold]Required scopes:[/bold]", as_text(", ".join(scopes)))


_ALL_HELP = "Also show the keys you cannot start, each with a reason"


@definitions_app.command("startable")
def definitions_startable(
    ctx: typer.Context,
    show_all: bool = typer.Option(False, "--all", help=_ALL_HELP),
    json_output: bool = JSON_OPTION,
) -> None:
    """List the definitions you can start by key.

    The list is not paginated. The deploy fixes the keys, so the answer is the
    whole list and there is no cursor.

    An empty list means you can start nothing. It carries no reason, because
    the same empty list answers a caller with no run right and an organization
    that installed nothing. Use `--all` to read the reason of each.
    """
    set_json_mode(json_output)
    _startable_list(show_all, json_output)


@definitions_app.command("startable-show")
def definitions_startable_show(
    ctx: typer.Context,
    key: str = typer.Argument(
        ..., help="A definition key, such as company.search. It is case-sensitive"
    ),
    json_output: bool = JSON_OPTION,
) -> None:
    """Read one startable definition.

    A key outside the vocabulary answers 404, and one you may not start answers
    403. An installed definition you may start carries the two JSON Schemas,
    which no table renders. Use `--json` to read them.
    """
    set_json_mode(json_output)
    _startable_show(key, json_output)


@definitions_app.command("startable-estimate")
def definitions_startable_estimate(
    key: str = typer.Argument(
        ..., help="A definition key, such as signals.search. It is case-sensitive"
    ),
    units: int | None = typer.Option(
        None, "--units", help="Price this many companies or people. 0 prices a discovery run."
    ),
    input_json: str | None = typer.Option(
        None, "--input", help="Price this run input, as a JSON object"
    ),
    saved_search_id: str | None = typer.Option(
        None,
        "--saved-search-id",
        help="Price a run of this saved search, with the members its list holds now",
    ),
    cron: str | None = typer.Option(
        None, "--cron", help="Add the runs and credits of 30 days on this schedule"
    ),
    timezone: str | None = typer.Option(
        None, "--timezone", help="The IANA zone of --cron. The API reads UTC when it is not set."
    ),
    json_output: bool = JSON_OPTION,
) -> None:
    """Show the most credits one run uses, before it starts.

    Name one of --units, --input or --saved-search-id. Admission prices a
    start with the same number.
    """
    _estimate_run(key, units, input_json, saved_search_id, cron, timezone, json_output)


approvals_app = typer.Typer(help="Agentic approval inbox")

_APPROVAL_FIELDS = [
    ("id", "Approval ID"),
    ("action", "Action"),
    ("target_summary", "Target"),
    ("preview", "Proposal"),
    ("reason", "Why a person"),
    ("raised_by", "Raised by"),
    ("status", "Status"),
    ("run_id", "Run"),
    ("created_at", "Requested"),
    ("expires_at", "Expires"),
    ("resolved_by", "Decided by"),
    ("resolved_at", "Decided"),
]

_APPROVAL_LIST_FIELDS = [
    ("id", "Approval ID"),
    ("action", "Action"),
    ("target_summary", "Target"),
    ("preview", "Proposal"),
    ("status", "Status"),
    ("expires_at", "Expires"),
]


@approvals_app.command("list")
def approvals_list(
    ctx: typer.Context,
    status: str | None = typer.Option(
        None,
        "--status",
        help="pending, approved, rejected, expired or cancelled. The default is pending.",
    ),
    cursor: str | None = typer.Option(None, "--cursor", help="Page to continue"),
    limit: int = typer.Option(_PAGE_DEFAULT, "--limit", help="Page size, 1 to 100"),
    json_output: bool = JSON_OPTION,
) -> None:
    """List the approvals of your organization, soonest expiry first.

    It reads the work that waits by default. A row past its expiry is expired,
    so the pending page never offers one that nobody can answer.
    """
    set_json_mode(json_output)
    _checked_limit(limit)
    params: dict = {"limit": limit}
    # The endpoint reads pending when no status is named, so sending the
    # default would name a filter the caller did not choose.
    if status:
        params["status"] = status
    if cursor:
        params["cursor"] = cursor

    resp = _api_request("get", f"{_AGENTIC}/approvals", params=params)

    data = resp.json()
    if json_output:
        print_json(data)
        return

    items = data.get("items", [])
    print_table(items, _APPROVAL_LIST_FIELDS, title=f"Approvals ({len(items)})")
    if data.get("next_cursor"):
        _print_cursor_hint(data["next_cursor"], limit, filters=[("--status", status)])


@approvals_app.command("get")
def approvals_get(
    ctx: typer.Context,
    approval_id: str = typer.Argument(..., help="Approval ID"),
    json_output: bool = JSON_OPTION,
) -> None:
    """Read one approval, and the exact proposal it authorizes.

    The proposal is redacted on the way out, so a credential prints as
    `[redacted]`. The stored row keeps every value, because the run executes
    the approved call from it.
    """
    set_json_mode(json_output)
    resp = _api_request("get", f"{_AGENTIC}/approvals/{approval_id}")

    data = resp.json()
    if json_output:
        print_json(data)
        return

    print_detail(data, _APPROVAL_FIELDS)
    rprint("[dim]Proposal:[/dim]", as_text(json.dumps(data["proposed_arguments"])))


def _report_decision(data: dict, asked: str) -> None:
    """Prints the state the row now reads, and never the state a caller asked for.

    A repeated resolve answers 200 with the current state. So does a decision
    another surface made first, and so does a row that expired. The status is
    the whole answer, and a line that echoed the request would be wrong in all
    three cases.

    Args:
        data: The approval the endpoint answered.
        asked: The resolution this command asked for.
    """
    status = data["status"]
    if status == asked:
        rprint(styled("[green]Approval {}:[/green]", status), as_text(data["id"]))
        return
    rprint(
        "[yellow]Not written:[/yellow] this approval already reads",
        as_text(f"{status} ({data['id']})"),
    )


@approvals_app.command("approve")
def approvals_approve(
    ctx: typer.Context,
    approval_id: str = typer.Argument(..., help="Approval ID"),
    yes: bool = typer.Option(False, "--yes", "-y", help="Skip confirmation"),
    json_output: bool = JSON_OPTION,
) -> None:
    """Authorize one exact proposal.

    Read it first. Approve authorizes the arguments the row holds, and the run
    executes those and nothing else.
    """
    set_json_mode(json_output)
    if not should_skip_confirm(yes):
        typer.confirm(f"Approve {approval_id}?", abort=True)

    resp = _api_request("post", f"{_AGENTIC}/approvals/{approval_id}/approve")

    data = resp.json()
    if json_output:
        print_json(data)
        return
    _report_decision(data, "approved")


@approvals_app.command("reject")
def approvals_reject(
    ctx: typer.Context,
    approval_id: str = typer.Argument(..., help="Approval ID"),
    yes: bool = typer.Option(False, "--yes", "-y", help="Skip confirmation"),
    json_output: bool = JSON_OPTION,
) -> None:
    """Refuse one exact proposal.

    The run stops the work this approval was gating. To change the proposal,
    reject it and start the work again, so the new proposal gets its own
    decision.
    """
    set_json_mode(json_output)
    if not should_skip_confirm(yes):
        typer.confirm(f"Reject {approval_id}?", abort=True)

    resp = _api_request("post", f"{_AGENTIC}/approvals/{approval_id}/reject")

    data = resp.json()
    if json_output:
        print_json(data)
        return
    _report_decision(data, "rejected")


app.add_typer(approvals_app, name="approvals")
app.add_typer(conversations_app, name="conversations")
app.add_typer(prospects_app, name="prospects")
app.add_typer(saved_searches_app, name="saved-searches")
app.add_typer(outreach_app, name="outreach")
# The group was `ac agentic envoy` before ENG-2992. The CLI is on PyPI, so a
# script or an agent can still call the old name.
app.add_typer(outreach_app, name="envoy", hidden=True)


connections_app = typer.Typer(help="Agentic provider connections")

_CONNECTION_FIELDS = [
    ("id", "Connection ID"),
    ("provider", "Provider"),
    ("display_name", "Name"),
    ("status", "Status"),
    ("owner_user_id", "Owner"),
    ("held_until", "Held until"),
    ("hold_reason", "Hold reason"),
    ("send_window", "Send window"),
    ("created_at", "Created"),
    ("updated_at", "Updated"),
    ("revoked_at", "Revoked"),
]

_CONNECTION_LIST_FIELDS = [
    ("id", "Connection ID"),
    ("provider", "Provider"),
    ("display_name", "Name"),
    ("status", "Status"),
    ("owner_user_id", "Owner"),
    ("held_until", "Held until"),
    ("send_window", "Send window"),
    ("created_at", "Created"),
    ("revoked_at", "Revoked"),
]

# The window the API applies when a connection holds no admin window, in the
# time zone of the connection owner.
_DEFAULT_SEND_WINDOW = "07:00 to 20:00 (default)"


def _with_send_window(connection: dict) -> dict:
    """Adds one readable send window field to a connection row.

    The API answers two times, or two nulls for the default window.

    Args:
        connection: One connection the API answered.

    Returns:
        A copy of the row with a `send_window` field.
    """
    start = connection.get("send_window_start")
    end = connection.get("send_window_end")
    window = f"{start[:5]} to {end[:5]}" if start and end else _DEFAULT_SEND_WINDOW
    return {**connection, "send_window": window}


def _report_link_error(exc: httpx.HTTPStatusError, subject: str, json_output: bool) -> None:
    """Reports a failed link or reconnect request, then exits.

    A 503 tells the caller that this deploy has no link flow for the
    provider, or that its rollout gate is off. The command prints that in
    plain words and exits 1. Every other status takes the shared error path.

    Args:
        exc: The error httpx raised.
        subject: The words that name the provider in the message.
        json_output: True when the caller asked for JSON.

    Raises:
        typer.Exit: Always.
    """
    if exc.response.status_code != 503:
        _handle_error(exc)
    detail = f"{subject} is not available on this deploy."
    if json_output:
        print_json({"error": True, "status_code": 503, "detail": detail})
    else:
        rprint(styled("[red]Not available:[/red] {}", detail))
    raise typer.Exit(code=1)


def _report_link_url(data: dict, json_output: bool) -> None:
    """Prints the URL that the person opens to finish the link flow.

    Args:
        data: The body the endpoint answered.
        json_output: True when the caller asked for JSON.
    """
    if json_output:
        print_json(data)
        return
    rprint("[green]Open this URL to finish the link:[/green]")
    rprint(as_text(data["url"]))


@connections_app.command("list")
def connections_list(
    ctx: typer.Context,
    provider: str | None = typer.Option(None, "--provider", help="Read one provider only"),
    json_output: bool = JSON_OPTION,
) -> None:
    """List your own provider connections.

    An organization admin sees every connection of the organization.
    """
    set_json_mode(json_output)
    params = {"provider": provider} if provider else None

    resp = _api_request("get", f"{_AGENTIC}/connections", params=params)

    data = resp.json()
    if json_output:
        print_json(data)
        return
    items = data.get("items", [])
    if not items:
        rprint("[yellow]No connections:[/yellow] you have not connected an account")
        return
    print_table(
        [_with_send_window(item) for item in items],
        _CONNECTION_LIST_FIELDS,
        title=f"Connections ({len(items)})",
    )


_PROVIDER_FIELDS = [
    ("provider", "Provider"),
    ("available", "Available"),
]


@connections_app.command("providers")
def connections_providers(
    ctx: typer.Context,
    json_output: bool = JSON_OPTION,
) -> None:
    """List each provider, and whether you can link it on this deploy.

    A provider is available when its rollout gate is on and the deploy has
    its sign-in flow. `connections link` answers 503 for one that is not.
    """
    set_json_mode(json_output)
    resp = _api_request("get", f"{_AGENTIC}/connections/providers")

    data = resp.json()
    if json_output:
        print_json(data)
        return
    items = data.get("items", [])
    print_table(items, _PROVIDER_FIELDS, title=f"Providers ({len(items)})")


@connections_app.command("get")
def connections_get(
    ctx: typer.Context,
    connection_id: str = typer.Argument(..., help="Connection ID"),
    json_output: bool = JSON_OPTION,
) -> None:
    """Read one connection, with its day hold and its send window."""
    set_json_mode(json_output)
    resp = _api_request("get", f"{_AGENTIC}/connections/{connection_id}")

    data = resp.json()
    if json_output:
        print_json(data)
        return
    print_detail(_with_send_window(data), _CONNECTION_FIELDS)


@connections_app.command("set-window")
def connections_set_window(
    ctx: typer.Context,
    connection_id: str = typer.Argument(..., help="Connection ID"),
    start: str | None = typer.Option(None, "--start", help="The first local time, e.g. 06:00"),
    end: str | None = typer.Option(None, "--end", help="The local time it closes, e.g. 22:00"),
    clear: bool = typer.Option(False, "--clear", help="Restore the 07:00 to 20:00 default"),
    json_output: bool = JSON_OPTION,
) -> None:
    """Set or clear the send window of one connection. Admin only.

    A send runs only inside the window, in the time zone of the connection
    owner. Give both --start and --end, or give --clear. The start must come
    before the end.
    """
    set_json_mode(json_output)
    if clear == (start is not None or end is not None) or (start is None) != (end is None):
        usage = "give both --start and --end, or give --clear"
        if json_output:
            print_json({"error": True, "status_code": 422, "detail": usage})
        else:
            rprint(styled("[red]Error:[/red] {}", usage))
        raise typer.Exit(code=2)

    body = {"send_window_start": start, "send_window_end": end}
    resp = _api_request("patch", f"{_AGENTIC}/connections/{connection_id}", json=body)

    data = resp.json()
    if json_output:
        print_json(data)
        return
    print_detail(_with_send_window(data), _CONNECTION_FIELDS)


@connections_app.command("link")
def connections_link(
    ctx: typer.Context,
    provider: str = typer.Option(..., "--provider", help="The provider to link, e.g. linkedin"),
    json_output: bool = JSON_OPTION,
) -> None:
    """Start the link flow for your own account, and print its URL.

    Open the URL in a browser to finish the link. The connection appears in
    `connections list` when the provider confirms it.
    """
    set_json_mode(json_output)
    with get_api_client() as client:
        try:
            resp = client.post(f"{_AGENTIC}/connections/link", json={"provider": provider})
            resp.raise_for_status()
        except httpx.HTTPStatusError as exc:
            _report_link_error(exc, f"The {provider} provider", json_output)
        except httpx.HTTPError as exc:
            _handle_connection_error(exc)
    _report_link_url(resp.json(), json_output)


@connections_app.command("reconnect")
def connections_reconnect(
    ctx: typer.Context,
    connection_id: str = typer.Argument(..., help="Connection ID"),
    json_output: bool = JSON_OPTION,
) -> None:
    """Start the link flow again for one connection, and print its URL.

    Use it when the connection reads needs_reauth. A revoked connection
    cannot reconnect, so the API answers 409.
    """
    set_json_mode(json_output)
    with get_api_client() as client:
        try:
            resp = client.post(f"{_AGENTIC}/connections/{connection_id}/reconnect")
            resp.raise_for_status()
        except httpx.HTTPStatusError as exc:
            _report_link_error(exc, "The provider of this connection", json_output)
        except httpx.HTTPError as exc:
            _handle_connection_error(exc)
    _report_link_url(resp.json(), json_output)


@connections_app.command("revoke")
def connections_revoke(
    ctx: typer.Context,
    connection_id: str = typer.Argument(..., help="Connection ID"),
    yes: bool = typer.Option(False, "--yes", "-y", help="Skip confirmation"),
    json_output: bool = JSON_OPTION,
) -> None:
    """Revoke one connection, so no agent acts through it again.

    A revoked connection cannot reconnect. Link the account again to use it.
    """
    set_json_mode(json_output)
    if not should_skip_confirm(yes):
        typer.confirm(f"Revoke connection {connection_id}?", abort=True)

    resp = _api_request("post", f"{_AGENTIC}/connections/{connection_id}/revoke")

    data = resp.json()
    if json_output:
        print_json(data)
        return
    rprint(styled("[green]Connection {}:[/green]", data["status"]), as_text(data["id"]))


app.add_typer(connections_app, name="connections")


limits_app = typer.Typer(help="Agentic organization spend ceilings")

# The one ceiling this deploy enforces. A new kind is a database migration, so a
# typo here cannot create a ceiling that nothing enforces.
_DAILY_COST = "daily_cost"

_LIMIT_FIELDS = [
    ("kind", "Kind"),
    ("value_cents", "Value (cents)"),
    ("updated_at", "Updated"),
]


def _report_limit(data: dict) -> None:
    """Prints one ceiling, or says the organization has none.

    A null value is the no-cap state, and it is not an error. The accrual check
    reads an absent row as no cap.

    Args:
        data: The limit the endpoint answered.
    """
    if data.get("value_cents") is None:
        rprint("[green]No cap:[/green]", as_text(data["kind"]))
        return
    print_detail(data, _LIMIT_FIELDS)


@limits_app.command("get")
def limits_get(
    ctx: typer.Context,
    json_output: bool = JSON_OPTION,
) -> None:
    """Read what this organization may spend.

    An organization that set no ceiling has no cap, and the list is empty.
    """
    set_json_mode(json_output)
    resp = _api_request("get", f"{_AGENTIC}/limits")

    data = resp.json()
    if json_output:
        print_json(data)
        return
    items = data.get("items", [])
    if not items:
        rprint("[yellow]No cap:[/yellow] this organization set no ceiling")
        return
    print_table(items, _LIMIT_FIELDS, title="Limits")


@limits_app.command("set")
def limits_set(
    ctx: typer.Context,
    value_cents: int = typer.Option(
        ..., "--value-cents", min=0, help="What the organization may spend, in cents"
    ),
    kind: str = typer.Option(_DAILY_COST, "--kind", help="Which ceiling to write"),
    json_output: bool = JSON_OPTION,
) -> None:
    """Set one spend ceiling.

    Zero is a ceiling somebody set, and it stops every run: the check compares
    the day's spend against the cap with `>=`. Use `limits clear` for no cap.
    """
    set_json_mode(json_output)
    resp = _api_request(
        "put", f"{_AGENTIC}/limits", json={"kind": kind, "value_cents": value_cents}
    )

    data = resp.json()
    if json_output:
        print_json(data)
        return
    _report_limit(data)


@limits_app.command("clear")
def limits_clear(
    ctx: typer.Context,
    kind: str = typer.Option(_DAILY_COST, "--kind", help="Which ceiling to remove"),
    yes: bool = typer.Option(False, "--yes", "-y", help="Skip confirmation"),
    json_output: bool = JSON_OPTION,
) -> None:
    """Remove one spend ceiling, so the organization returns to no cap.

    It is the one path back. The value takes zero, and zero stops every run, so
    a lower number never undoes a ceiling.
    """
    set_json_mode(json_output)
    if not should_skip_confirm(yes):
        typer.confirm(f"Remove the {kind} ceiling?", abort=True)

    resp = _api_request("put", f"{_AGENTIC}/limits", json={"kind": kind, "value_cents": None})

    data = resp.json()
    if json_output:
        print_json(data)
        return
    _report_limit(data)


class _Window(str, Enum):
    """The windows a count budget runs over, in UTC."""

    day = "day"
    week = "week"


_BUDGET_FIELDS = [
    ("budget_class", "Class"),
    ("time_window", "Window"),
    ("platform_default", "Platform default"),
    ("override", "Override"),
    ("cap", "Cap"),
    ("used", "Used"),
]


@limits_app.command("budgets")
def limits_budgets(
    ctx: typer.Context,
    json_output: bool = JSON_OPTION,
) -> None:
    """Read the action budgets of each connection.

    The cap is the limit now. It is the platform default, halved while the
    connection is young, or the admin override when that is lower. Used counts
    the actions held in the current window.
    """
    set_json_mode(json_output)
    resp = _api_request("get", f"{_AGENTIC}/limits/action-budgets")

    data = resp.json()
    if json_output:
        print_json(data)
        return
    items = data.get("items", [])
    if not items:
        rprint("[yellow]No connections:[/yellow] no action budget applies")
        return
    for item in items:
        title = f"{item['provider']} {item.get('display_name') or item['connection_id']}"
        title += f" ({item['status']})"
        if item.get("half_rate_until"):
            title += f", half rate until {item['half_rate_until']}"
        print_table(item.get("budgets", []), _BUDGET_FIELDS, title=title)


@limits_app.command("set-budget")
def limits_set_budget(
    ctx: typer.Context,
    connection_id: str = typer.Option(..., "--connection", help="Connection ID"),
    budget_class: str = typer.Option(
        ..., "--class", help="The budget class, e.g. linkedin.invitations"
    ),
    window: _Window = typer.Option(..., "--window", help="day or week"),
    max_count: int | None = typer.Option(
        None, "--max", min=0, help="The override. It must not be above the platform default."
    ),
    clear: bool = typer.Option(False, "--clear", help="Remove the override"),
    json_output: bool = JSON_OPTION,
) -> None:
    """Set or remove the admin override of one action budget.

    An override can only lower the platform default. Give exactly one of
    --max and --clear.
    """
    set_json_mode(json_output)
    if (max_count is not None) == clear:
        rprint("[red]Error:[/red] give exactly one of --max and --clear")
        raise typer.Exit(code=2)

    body = {
        "connection_id": connection_id,
        "budget_class": budget_class,
        "time_window": window.value,
        "max_count": None if clear else max_count,
    }
    resp = _api_request("put", f"{_AGENTIC}/limits/action-budgets", json=body)

    data = resp.json()
    if json_output:
        print_json(data)
        return
    print_detail(data, _BUDGET_FIELDS)


app.add_typer(limits_app, name="limits")


people_app = typer.Typer(help="Read what the people cache holds for one person")

_PROFILE_FIELDS = [
    ("linkedin_url", "LinkedIn URL"),
    ("affiliations_checked_at", "Affiliations checked"),
]

_EXPERIENCE_FIELDS = [
    ("title", "Title"),
    ("company", "Company"),
    ("kind", "Kind"),
    ("start_date", "Start"),
    ("end_date", "End"),
]

_AFFILIATION_FIELDS = [
    ("kind", "Kind"),
    ("name", "Name"),
    ("role", "Role"),
    ("current", "Current"),
    ("source_url", "Source"),
]


@people_app.command("profile")
def people_profile(
    ctx: typer.Context,
    linkedin_url: str = typer.Option(
        ..., "--linkedin-url", help="The LinkedIn profile URL of the person"
    ),
    json_output: bool = JSON_OPTION,
) -> None:
    """Read the work history and the affiliations of one person.

    The read is free. It answers 404 when the cache holds no row for the URL.
    People Enrich with the `affiliations` field fills the affiliations.
    """
    set_json_mode(json_output)
    resp = _api_request("get", f"{_AGENTIC}/people/profile", params={"linkedin_url": linkedin_url})

    data = resp.json()
    if json_output:
        print_json(data)
        return
    print_detail(data, _PROFILE_FIELDS)

    experience = data.get("experience_history") or []
    if experience:
        print_table(experience, _EXPERIENCE_FIELDS, title="Experience")
    else:
        rprint("[yellow]No experience history[/yellow]")

    affiliations = [
        {**entry, "current": "yes" if entry.get("current") else "no"}
        for entry in data.get("affiliations") or []
    ]
    if affiliations:
        print_table(affiliations, _AFFILIATION_FIELDS, title="Affiliations")
    elif data.get("affiliations_checked_at"):
        rprint("[yellow]No affiliations found[/yellow]")
    else:
        # No check time means that no deep dive ran for this person.
        rprint("[yellow]Affiliations not checked yet[/yellow]")


app.add_typer(people_app, name="people")


contact_app = typer.Typer(help="Find work emails for people (People Contact lookups)")

_PEOPLE_CONTACT = "/api/v1/people-contact"

_CONTACT_STARTED_COLUMNS = [("ref", "Ref"), ("crm_person_id", "CRM person")]
_CONTACT_REFUSED_COLUMNS = [
    ("ref", "Ref"),
    ("crm_person_id", "CRM person"),
    ("reason", "Reason"),
]
_CONTACT_STATUS_COLUMNS = [
    ("ref", "Ref"),
    ("crm_person_id", "CRM person"),
    ("status", "Status"),
    ("email", "Email"),
    ("run_id", "Run"),
]


def _read_people(people_json: str | None, people_file: Path | None) -> list:
    """Returns the search-result people the flags name, or refuses them."""
    if people_json is not None and people_file is not None:
        refuse_local("name one of --people-json and --people-file, not both")
    if people_file is not None:
        try:
            people_json = people_file.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            refuse_local("--people-file must name a readable UTF-8 file")
    if people_json is None:
        return []
    try:
        people = json.loads(people_json)
    except ValueError:
        refuse_local("people must be a JSON list of objects")
    if not isinstance(people, list) or not all(isinstance(one, dict) for one in people):
        refuse_local("people must be a JSON list of objects")
    return people


def _cells(rows: list[dict]) -> list[dict]:
    """Shows an empty cell as a dash."""
    return [{key: "-" if value is None else value for key, value in row.items()} for row in rows]


@contact_app.command("start")
def contact_start(
    ctx: typer.Context,
    crm_person_ids: list[str] = typer.Option(
        None, "--crm-person-id", help="CRM person to look up. Repeatable."
    ),
    people_json: str | None = typer.Option(
        None,
        "--people-json",
        help="JSON list of search-result people. Each has a `ref`, and may have full_name, "
        "first_name, last_name, company_name, company_domain and linkedin_url. "
        "A ref is a stable ID that is unique in the organization. Do not use a row index.",
    ),
    people_file: Path | None = typer.Option(
        None, "--people-file", help="File that holds the same JSON list as --people-json."
    ),
    idempotency_key: str | None = typer.Option(
        None,
        "--idempotency-key",
        help="Delivery identity of this start. A fresh one is minted when it is not given.",
    ),
    json_output: bool = JSON_OPTION,
) -> None:
    """Start one lookup run of work emails for up to 100 people.

    A person that cannot be looked up is listed with a reason. The command still
    exits 0. Read the answers with `ac agentic contact status`.
    """
    set_json_mode(json_output)
    people = _read_people(people_json, people_file)
    ids = list(crm_person_ids or [])
    if not ids and not people:
        refuse_local("name a person with --crm-person-id, --people-json or --people-file")
    # A fresh key per call. A stable key would make a second start a duplicate.
    delivery = (
        checked_header_key(idempotency_key) if idempotency_key is not None else str(uuid.uuid4())
    )
    print_retry_key(delivery)
    resp = _api_request(
        "post",
        f"{_PEOPLE_CONTACT}/lookups",
        json={"crm_person_ids": ids, "people": people},
        headers={"Idempotency-Key": delivery},
    )
    data = resp.json()
    if json_output:
        print_json(data)
        return
    if data["run_id"] is None:
        rprint("[yellow]No run started[/yellow]")
    else:
        rprint("[green]Run started:[/green]", as_text(data["run_id"]))
    if data["started"]:
        print_table(_cells(data["started"]), _CONTACT_STARTED_COLUMNS, title="Started")
    if data["not_lookupable"]:
        print_table(
            _cells(data["not_lookupable"]), _CONTACT_REFUSED_COLUMNS, title="Not lookupable"
        )


@contact_app.command("status")
def contact_status(
    ctx: typer.Context,
    crm_person_ids: list[str] = typer.Option(
        None, "--crm-person-id", help="CRM person to read. Repeatable."
    ),
    refs: list[str] = typer.Option(
        None, "--ref", help="Ref of a search-result person to read. Repeatable."
    ),
    json_output: bool = JSON_OPTION,
) -> None:
    """Read the lookup status and the email of up to 100 people."""
    set_json_mode(json_output)
    if not crm_person_ids and not refs:
        refuse_local("name a person with --crm-person-id or --ref")
    params = [("crm_person_id", one) for one in crm_person_ids or []]
    params += [("ref", one) for one in refs or []]
    resp = _api_request("get", f"{_PEOPLE_CONTACT}/lookups", params=params)
    data = resp.json()
    if json_output:
        print_json(data)
        return
    print_table(_cells(data["items"]), _CONTACT_STATUS_COLUMNS, title="Lookups")


app.add_typer(contact_app, name="contact")


policies_app = typer.Typer(help="Agentic policy rules")

_POLICY_FIELDS = [
    ("id", "Policy ID"),
    ("name", "Name"),
    ("action", "Action"),
    ("decision", "Decision"),
    ("enabled", "Enabled"),
    ("definition_id", "Narrowed to"),
    ("approval_ttl_seconds", "Approval TTL (s)"),
    ("created_at", "Created"),
    ("updated_at", "Token"),
]

# The table holds no `updated_at`. The token is 32 characters, and a sixth
# column of that width truncates every other one to nothing. `--json` carries
# it, which is where `patch` reads it from.
_POLICY_LIST_FIELDS = [
    ("id", "Policy ID"),
    ("name", "Name"),
    ("action", "Action"),
    ("decision", "Decision"),
    ("enabled", "Enabled"),
]


def _parse_conditions(raw: str | None) -> dict | None:
    """Reads the --conditions flag, or answers None.

    A rule with no tree matches on the action alone.

    Args:
        raw: The JSON string the caller passed, or None.

    Returns:
        The parsed tree, or None.

    Raises:
        typer.Exit: The string is not a JSON object.
    """
    if raw is None:
        return None
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        rprint("[red]Invalid JSON for --conditions[/red]")
        raise typer.Exit(code=1) from None
    if not isinstance(parsed, dict):
        rprint("[red]--conditions must be a JSON object[/red]")
        raise typer.Exit(code=1)
    return parsed


@policies_app.command("list")
def policies_list(
    ctx: typer.Context,
    action: str | None = typer.Option(
        None, "--action", help="Read the rules bound to exactly this action"
    ),
    cursor: str | None = typer.Option(None, "--cursor", help="Page cursor"),
    limit: int = typer.Option(_PAGE_DEFAULT, "--limit", help="Page size, 1 to 100"),
    json_output: bool = JSON_OPTION,
) -> None:
    """List the rules of this organization.

    The page holds the disabled rules too, because `enabled` is how a rule is
    turned off rather than deleted.

    `--action` matches the column exactly. It does not answer which rules
    govern one action: a `crm.*` rule governs `crm.send` and this filter reads
    the two apart.
    """
    set_json_mode(json_output)
    _checked_limit(limit)
    params: dict = {"limit": limit}
    if action:
        params["action"] = action
    if cursor:
        params["cursor"] = cursor

    resp = _api_request("get", f"{_AGENTIC}/policies", params=params)

    data = resp.json()
    if json_output:
        print_json(data)
        return
    print_table(data.get("items", []), _POLICY_LIST_FIELDS, title="Policies")
    if data.get("next_cursor"):
        _print_cursor_hint(
            data["next_cursor"], limit, filters=[("--action", action)], label="Next cursor:"
        )


@policies_app.command("create")
def policies_create(
    ctx: typer.Context,
    name: str = typer.Option(..., "--name", help="What to call the rule"),
    action: str = typer.Option(..., "--action", help="An exact action, a domain wildcard, or *"),
    decision: str = typer.Option(..., "--decision", help="allow, deny, or require_approval"),
    definition_id: str | None = typer.Option(
        None, "--definition", help="Narrow the rule to one agent or workflow"
    ),
    conditions: str | None = typer.Option(
        None, "--conditions", help="The condition tree, as a JSON object"
    ),
    ttl: int | None = typer.Option(
        None, "--ttl", min=1, help="How long a person has to answer, in seconds"
    ),
    disabled: bool = typer.Option(False, "--disabled", help="Save the rule turned off"),
    json_output: bool = JSON_OPTION,
) -> None:
    """Write one rule.

    A rule binds to an action first. Narrowing it to one definition is the
    exception.

    `--action '*'` is the organization kill switch. One rule of that shape,
    deciding `deny`, stops every new agentic action.
    """
    set_json_mode(json_output)
    body: dict = {
        "name": name,
        "action": action,
        "decision": decision,
        "enabled": not disabled,
    }
    if definition_id:
        body["definition_id"] = definition_id
    tree = _parse_conditions(conditions)
    if tree is not None:
        body["conditions"] = tree
    if ttl is not None:
        body["approval_ttl_seconds"] = ttl

    resp = _api_request("post", f"{_AGENTIC}/policies", json=body)

    data = resp.json()
    if json_output:
        print_json(data)
        return
    rprint("[green]Policy created:[/green]", as_text(data["id"]))
    print_detail(data, _POLICY_FIELDS)


@policies_app.command("patch")
def policies_patch(
    ctx: typer.Context,
    policy_id: str = typer.Argument(..., help="Policy ID"),
    expected_updated_at: str = typer.Option(
        ...,
        "--expected-updated-at",
        help="The token the last read returned. Send it back unchanged.",
    ),
    patch: str = typer.Option(..., "--patch", help="The fields to replace, as a JSON object"),
    json_output: bool = JSON_OPTION,
) -> None:
    """Replace the named fields of one rule.

    The patch replaces each named field whole, and an explicit null clears one.
    Set `enabled` to false to turn a rule off without deleting it.

    The token is opaque. Echo back the `updated_at` that
    `ac agentic policies list --json` returned, and never a value a date type
    has parsed: a millisecond round trip answers stale.
    """
    set_json_mode(json_output)
    body = {
        "expected_updated_at": expected_updated_at,
        **_parse_object(patch, "--patch"),
    }

    resp = _api_request("patch", f"{_AGENTIC}/policies/{policy_id}", json=body)

    data = resp.json()
    if json_output:
        print_json(data)
        return
    rprint("[green]Policy saved:[/green]", as_text(data["id"]))
    print_detail(data, _POLICY_FIELDS)


@policies_app.command("delete")
def policies_delete(
    ctx: typer.Context,
    policy_id: str = typer.Argument(..., help="Policy to remove"),
    yes: bool = typer.Option(False, "--yes", "-y", help="Skip confirmation"),
    json_output: bool = JSON_OPTION,
) -> None:
    """Remove one rule.

    A rule restricts, so removing one widens what agents may do. Turn the rule
    off with `patch` when you want to keep the row.
    """
    set_json_mode(json_output)
    if not should_skip_confirm(yes):
        typer.confirm(f"Delete policy {policy_id}?", abort=True)

    _api_request("delete", f"{_AGENTIC}/policies/{policy_id}")

    if json_output:
        print_json({"id": policy_id, "deleted": True})
        return
    rprint("[green]Policy deleted:[/green]", as_text(policy_id))


app.add_typer(policies_app, name="policies")


triggers_app = typer.Typer(help="Agentic machine entry points")

_TRIGGER_FIELDS = [
    ("id", "Trigger ID"),
    ("name", "Name"),
    ("kind", "Kind"),
    ("event_type", "Event"),
    ("conditions", "Filter"),
    ("cron", "Schedule"),
    ("timezone", "Zone"),
    ("target_definition_id", "Starts"),
    ("input_builder", "Input"),
    ("input_config", "Input config"),
    ("scopes", "Scopes"),
    ("authored_by", "Author"),
    ("enabled", "Enabled"),
    ("last_outcome", "Last outcome"),
    ("last_outcome_at", "Last outcome at"),
    ("last_run_id", "Last run"),
    ("created_at", "Created"),
    ("updated_at", "Token"),
]

# The table holds no `updated_at`. The token is 32 characters, and a column of
# that width truncates every other one to nothing. `--json` carries it, which
# is where `patch` reads it from.
#
# It does hold `last_outcome`. A skip writes no Run and no span, so this column
# is the only place a person reads why nothing happened.
_TRIGGER_LIST_FIELDS = [
    ("id", "Trigger ID"),
    ("name", "Name"),
    ("kind", "Kind"),
    ("enabled", "Enabled"),
    ("last_outcome", "Last outcome"),
]


def _trigger_shape(schedule: str | None, on: str | None) -> dict:
    """Reads the two flags that decide which shape the row takes.

    Args:
        schedule: The cron expression, or None.
        on: The event type, or None.

    Returns:
        The `kind` and the half that goes with it.

    Raises:
        typer.Exit: The caller named both halves, or neither.
    """
    if schedule and on:
        rprint("[red]Name --schedule or --on, and not both[/red]")
        raise typer.Exit(code=1)
    if schedule:
        return {"kind": "schedule", "cron": schedule}
    if on:
        return {"kind": "event", "event_type": on}
    rprint("[red]Name --schedule for a cron, or --on for an event type[/red]")
    raise typer.Exit(code=1)


@triggers_app.command("list")
def triggers_list(
    ctx: typer.Context,
    enabled: bool = typer.Option(False, "--enabled", help="Read the live rows alone"),
    disabled: bool = typer.Option(False, "--disabled", help="Read the stopped rows alone"),
    cursor: str | None = typer.Option(None, "--cursor", help="Page cursor"),
    limit: int = typer.Option(_PAGE_DEFAULT, "--limit", help="Page size, 1 to 100"),
    json_output: bool = JSON_OPTION,
) -> None:
    """List the machine entry points of this organization.

    The page holds the stopped rows too, because `enabled` is how a trigger is
    turned off rather than deleted.

    `Last outcome` is what the last dispatch did. A skip writes no Run, so it
    is the one place a `budget` or a `duplicate` answer is readable.
    """
    set_json_mode(json_output)
    _checked_limit(limit)
    if enabled and disabled:
        rprint("[red]Name --enabled or --disabled, and not both[/red]")
        raise typer.Exit(code=1)
    params: dict = {"limit": limit}
    if enabled:
        params["enabled"] = "true"
    if disabled:
        params["enabled"] = "false"
    if cursor:
        params["cursor"] = cursor

    resp = _api_request("get", f"{_AGENTIC}/triggers", params=params)

    data = resp.json()
    if json_output:
        print_json(data)
        return
    print_table(data.get("items", []), _TRIGGER_LIST_FIELDS, title="Triggers")
    if data.get("next_cursor"):
        # The filters ride on the hint. A cursor is a keyset position and
        # carries none, so a hint naming the cursor alone pages the unfiltered
        # set from that position: page one filtered and page two not, with
        # nothing to say so.
        _print_cursor_hint(
            data["next_cursor"],
            limit,
            # The helper skips a False value and prints a True one as the
            # bare flag, so the two booleans go through as they are.
            filters=[("--enabled", enabled), ("--disabled", disabled)],
            label="Next cursor:",
        )


@triggers_app.command("create")
def triggers_create(
    ctx: typer.Context,
    name: str = typer.Option(..., "--name", help="What to call the trigger"),
    definition_id: str = typer.Option(
        ..., "--definition", help="The agent or workflow this trigger starts"
    ),
    scopes: list[str] = typer.Option(
        ..., "--scope", help="A tool name this trigger may use. Repeat for more."
    ),
    schedule: str | None = typer.Option(
        None, "--schedule", help="A five field cron expression, for a scheduled trigger"
    ),
    on: str | None = typer.Option(None, "--on", help="A platform event type, for an event trigger"),
    timezone: str = typer.Option("UTC", "--timezone", help="The zone the schedule is read in"),
    conditions: str | None = typer.Option(
        None, "--conditions", help="The condition tree, as a JSON object"
    ),
    input_builder: str = typer.Option(
        "static", "--input-builder", help="Which builder renders the run input"
    ),
    input_config: str | None = typer.Option(
        None, "--input-config", help="What the builder reads, as a JSON object"
    ),
    json_output: bool = JSON_OPTION,
) -> None:
    """Write one machine entry point.

    A trigger is never wider than the person who wrote it. Every `--scope` is
    checked against your own rights at save, and against the author's rights
    again at every run.

    The row is saved stopped. Read it, then `ac agentic triggers enable <id>`.

    This command does not schedule a saved search. Use
    `ac agentic saved-searches schedule set <search-id> --cron '0 9 * * 1'`.
    The API refuses a `saved_search` builder here.
    """
    set_json_mode(json_output)
    body: dict = {
        "name": name,
        **_trigger_shape(schedule, on),
        "timezone": timezone,
        "target_definition_id": definition_id,
        "input_builder": input_builder,
        "input_config": _parse_object(input_config, "--input-config") if input_config else {},
        "scopes": list(scopes),
    }
    tree = _parse_conditions(conditions)
    if tree is not None:
        body["conditions"] = tree

    resp = _api_request("post", f"{_AGENTIC}/triggers", json=body)

    data = resp.json()
    if json_output:
        print_json(data)
        return
    rprint("[green]Trigger created, and stopped:[/green]", as_text(data["id"]))
    rprint("Run [cyan]ac agentic triggers enable[/cyan]", as_text(data["id"]), "to start it")
    print_detail(data, _TRIGGER_FIELDS)


@triggers_app.command("patch")
def triggers_patch(
    ctx: typer.Context,
    trigger_id: str = typer.Argument(..., help="Trigger ID"),
    expected_updated_at: str = typer.Option(
        ...,
        "--expected-updated-at",
        help="The token the last read returned. Send it back unchanged.",
    ),
    patch: str = typer.Option(..., "--patch", help="The fields to replace, as a JSON object"),
    json_output: bool = JSON_OPTION,
) -> None:
    """Replace the named fields of one trigger.

    The patch replaces each named field whole. `kind` is not one of them: a
    schedule that became an event row would keep the name and the id of a row
    whose whole meaning changed. Write a new trigger instead.

    The token is opaque. Echo back the `updated_at` that
    `ac agentic triggers list --json` returned, and never a value a date type
    has parsed: a millisecond round trip answers stale.
    """
    set_json_mode(json_output)
    body = {
        "expected_updated_at": expected_updated_at,
        **_parse_object(patch, "--patch"),
    }

    resp = _api_request("patch", f"{_AGENTIC}/triggers/{trigger_id}", json=body)

    data = resp.json()
    if json_output:
        print_json(data)
        return
    rprint("[green]Trigger saved:[/green]", as_text(data["id"]))
    print_detail(data, _TRIGGER_FIELDS)


@triggers_app.command("enable")
def triggers_enable(
    ctx: typer.Context,
    trigger_id: str = typer.Argument(..., help="Trigger to start"),
    json_output: bool = JSON_OPTION,
) -> None:
    """Turn one trigger on.

    From here it starts Runs with no person watching. Read the row first.
    """
    set_json_mode(json_output)
    resp = _api_request("post", f"{_AGENTIC}/triggers/{trigger_id}/enable")

    data = resp.json()
    if json_output:
        print_json(data)
        return
    rprint("[green]Trigger enabled:[/green]", as_text(data["id"]))
    print_detail(data, _TRIGGER_FIELDS)


@triggers_app.command("disable")
def triggers_disable(
    ctx: typer.Context,
    trigger_id: str = typer.Argument(..., help="Trigger to stop"),
    json_output: bool = JSON_OPTION,
) -> None:
    """Turn one trigger off.

    It carries no token and it never answers stale, so it works at 02:00.

    It stops no Run the trigger already started. Cancel those with
    `ac agentic runs cancel <run-id>`.
    """
    set_json_mode(json_output)
    resp = _api_request("post", f"{_AGENTIC}/triggers/{trigger_id}/disable")

    data = resp.json()
    if json_output:
        print_json(data)
        return
    rprint("[green]Trigger disabled:[/green]", as_text(data["id"]))
    rprint("It starts nothing new. Cancel any Run it already started.")
    print_detail(data, _TRIGGER_FIELDS)


@triggers_app.command("delete")
def triggers_delete(
    ctx: typer.Context,
    trigger_id: str = typer.Argument(..., help="Trigger to remove"),
    yes: bool = typer.Option(False, "--yes", "-y", help="Skip confirmation"),
    json_output: bool = JSON_OPTION,
) -> None:
    """Remove one trigger.

    It stops no Run the trigger already started. Use `disable` when you want to
    keep the row and its record of what it last did.
    """
    set_json_mode(json_output)
    if not should_skip_confirm(yes):
        typer.confirm(f"Delete trigger {trigger_id}?", abort=True)

    _api_request("delete", f"{_AGENTIC}/triggers/{trigger_id}")

    if json_output:
        print_json({"id": trigger_id, "deleted": True})
        return
    rprint("[green]Trigger deleted:[/green]", as_text(trigger_id))


app.add_typer(triggers_app, name="triggers")
