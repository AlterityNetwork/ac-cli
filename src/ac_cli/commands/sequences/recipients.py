"""sequence recipients commands."""

from __future__ import annotations

import json as json_lib

import typer
from rich import print as rprint

from ac_cli.commands._helpers import JSON_OPTION, set_json_mode, should_skip_confirm
from ac_cli.commands.crm import _api_request
from ac_cli.commands.sequences import _SEQUENCES
from ac_cli.formatting import print_json, print_table, styled

recipients_app = typer.Typer(help="Sequence recipient operations")


@recipients_app.command("list")
def recipients_list(
    ctx: typer.Context,
    sequence_id: str = typer.Argument(..., help="Sequence ID"),
    status: str | None = typer.Option(None, help="Filter by status"),
    step_id: str | None = typer.Option(None, "--step-id", help="Filter by step"),
    limit: int | None = typer.Option(
        None, "--limit", min=1, max=1000, help="Page size, 1 to 1000. Default: every row"
    ),
    offset: int = typer.Option(0, "--offset", min=0, help="Rows to skip"),
    json_output: bool = JSON_OPTION,
) -> None:
    """List recipients of a sequence."""
    set_json_mode(json_output)
    params: dict = {}
    if status:
        params["status_filter"] = status
    if step_id:
        params["step_id"] = step_id
    if limit is not None:
        params["limit"] = limit
    if offset:
        params["offset"] = offset

    resp = _api_request("get", f"{_SEQUENCES}/sequences/{sequence_id}/recipients", params=params)

    data = resp.json()
    if json_output:
        print_json(data)
        return

    items = data if isinstance(data, list) else data.get("data", [])
    print_table(
        items,
        [
            ("recipient_name", "Name"),
            ("recipient_email", "Email"),
            ("status", "Status"),
            ("current_step", "Current Step"),
            ("id", "ID"),
        ],
        title=f"Recipients ({len(items)})",
    )


@recipients_app.command("history")
def recipients_history(
    sequence_id: str = typer.Argument(..., help="Sequence ID"),
    recipient_id: str = typer.Argument(..., help="Recipient ID"),
    json_output: bool = JSON_OPTION,
) -> None:
    """Show every step of a sequence for one recipient, the thread of emails and LinkedIn messages, and the completed task steps."""
    set_json_mode(json_output)
    resp = _api_request(
        "get", f"{_SEQUENCES}/sequences/{sequence_id}/recipients/{recipient_id}/history"
    )
    data = resp.json()
    if json_output:
        print_json(data)
        return

    steps = data.get("steps", [])
    print_table(
        steps,
        [
            ("step_order", "Step"),
            ("type", "Type"),
            ("status", "Status"),
            ("subject", "Subject"),
            ("awaiting_approval_count", "Waiting"),
            ("skip_reason", "Reason"),
            ("connection_status", "Connection"),
            ("task_done", "Task done"),
        ],
        title=f"Steps ({len(steps)})",
    )
    messages = data.get("messages", [])
    print_table(
        messages,
        [
            ("communication_date", "Date"),
            ("direction", "Direction"),
            ("channel", "Channel"),
            ("subject", "Subject"),
        ],
        title=f"Thread ({len(messages)})",
    )
    # The Steps table names a step by its order, so a task row does too.
    order = {s.get("step_id"): s.get("step_order") for s in steps}
    tasks = [
        {**task, "step_order": order.get(task.get("step_id"))} for task in data.get("tasks", [])
    ]
    print_table(
        tasks,
        [
            ("completed_at", "Date"),
            ("step_order", "Step"),
            ("activity_type", "Type"),
            ("title", "Title"),
            ("outcome", "Outcome"),
        ],
        title=f"Tasks ({len(tasks)})",
    )


#: The most Signals people one call adds. The API holds the same limit.
_MAX_SIGNALS_PEOPLE = 10

_SIGNALS_FIELDS = [
    ("full_name", "Name"),
    ("outcome", "Outcome"),
    ("reason", "Reason"),
    ("crm_person_id", "CRM person ID"),
    ("prospect_id", "Prospect ID"),
]


def _signals_items(
    prospects: list[str], people: list[str], named: list[str]
) -> list[dict[str, object]]:
    """Builds one Signals item for each prospect, in the order given.

    Args:
        prospects: The prospects whose top person to add.
        people: The `PROSPECT_ID:PERSON_ID` pairs.
        named: The `PROSPECT_ID:SIGNAL_ID` pairs.

    Returns:
        One item for each prospect.

    Raises:
        typer.BadParameter: A pair is not two ids with a colon, a prospect is
          given both alone and with people, or the call names too many people.
    """
    chosen: dict[str, dict[str, list[str]]] = {one: {} for one in prospects}
    for pairs, field, hint, shape in (
        (people, "person_ids", "--signals-person", "PROSPECT_ID:PERSON_ID"),
        (named, "named_signal_ids", "--signals-named", "PROSPECT_ID:SIGNAL_ID"),
    ):
        for pair in pairs:
            prospect_id, colon, other_id = pair.partition(":")
            if not colon or not prospect_id or not other_id:
                raise typer.BadParameter(f"Use {shape}, not {pair}.", param_hint=hint)
            if prospect_id in prospects:
                raise typer.BadParameter(
                    f"Prospect {prospect_id} is also given with --signals-prospect. "
                    "Give it one way.",
                    param_hint=hint,
                )
            chosen.setdefault(prospect_id, {}).setdefault(field, []).append(other_id)
    total = len(prospects) + len(people) + len(named)
    if total > _MAX_SIGNALS_PEOPLE:
        raise typer.BadParameter(
            f"One call adds at most {_MAX_SIGNALS_PEOPLE} Signals people, not {total}."
        )
    return [{"prospect_id": one, **ids} for one, ids in chosen.items()]


def _add_signals(
    sequence_id: str, source: dict, reenroll: bool, yes: bool, json_output: bool
) -> None:
    """Sends one Signals request and prints one row for each person.

    It never adds a previous recipient again by itself. `AC_YES` skips the
    save prompt only, so a person reaches the sequence again only with
    `--reenroll`.
    """
    if not should_skip_confirm(yes):
        typer.confirm(
            f"Save these Signals people to the CRM, mark their prospects promoted "
            f"(this cannot be undone), and add them to sequence {sequence_id}?",
            abort=True,
        )
    data = _api_request(
        "post",
        f"{_SEQUENCES}/sequences/{sequence_id}/recipients",
        json={"source": source, "reenroll": reenroll},
    ).json()
    if json_output:
        print_json(data)
        return
    rows = data.get("signals") or []
    print_table(rows, _SIGNALS_FIELDS, title=f"Signals people ({len(rows)})")
    if any(row.get("outcome") == "requires_confirmation" for row in rows):
        rprint(
            "[yellow]Some people were in this sequence before. "
            "Run again with --reenroll to add them again.[/yellow]"
        )


@recipients_app.command("add")
def recipients_add(
    ctx: typer.Context,
    sequence_id: str = typer.Argument(..., help="Sequence ID"),
    prospect_ids: str = typer.Option(
        None,
        "--prospect-ids",
        "-p",
        help=(
            "Comma-separated CRM person IDs. For people in the Signals app, use "
            "--signals-prospect, --signals-person or --signals-named."
        ),
    ),
    crm_list_id: str | None = typer.Option(
        None, "--crm-list-id", help="CRM list ID to add members from"
    ),
    source: str | None = typer.Option(
        None, help="Raw JSON source object (advanced, overrides other options)"
    ),
    signals_prospect: list[str] = typer.Option(
        [],
        "--signals-prospect",
        help=(
            "A Signals prospect ID (the id of `ac agentic prospects list`). Adds "
            "its top person. Saves the person to the CRM and marks the prospect "
            "promoted, which cannot be undone. A repeat is safe. Repeat the option "
            "for each prospect."
        ),
    ),
    signals_person: list[str] = typer.Option(
        [],
        "--signals-person",
        help=(
            "PROSPECT_ID:PERSON_ID. The person id is the Person ID column of "
            "`ac agentic prospects people` (items[].id in --json). Saves the "
            "person to the CRM, marks the prospect promoted, then adds the person. "
            "Repeat for each person."
        ),
    ),
    signals_named: list[str] = typer.Option(
        [],
        "--signals-named",
        help=(
            "PROSPECT_ID:SIGNAL_ID for a person a signal names (items[].signal.id "
            "of `ac agentic prospects signals --json`). Saves the person to the "
            "CRM, marks the prospect promoted, then adds the person. Repeat for "
            "each signal."
        ),
    ),
    reenroll: bool = typer.Option(
        False,
        "--reenroll",
        "--force",
        help=(
            "Reactivate prospects previously removed/completed/errored in this "
            "sequence. Without this they are reported and skipped (ENG-1188)."
        ),
    ),
    yes: bool = typer.Option(
        False, "--yes", "-y", help="Skip the confirmation before a Signals save."
    ),
    json_output: bool = JSON_OPTION,
) -> None:
    """Add recipients to a sequence from CRM person IDs, a CRM list or Signals.

    Re-adding a prospect previously removed (or whose enrolment completed or
    errored) is not silent: it is reported under ``requires_confirmation`` and
    only reactivated with ``--reenroll`` (or after confirming the prompt).
    Re-adding an already-active prospect is a safe skip (ENG-1188).

    The --signals-* options save Signals people to the CRM and add them in one
    call. Each person gets one result row.
    """
    set_json_mode(json_output)

    if signals_prospect or signals_person or signals_named:
        if prospect_ids or crm_list_id or source:
            raise typer.BadParameter(
                "Give the --signals-* options alone, without --prospect-ids, "
                "--crm-list-id or --source."
            )
        items = _signals_items(signals_prospect, signals_person, signals_named)
        _add_signals(sequence_id, {"type": "signals", "items": items}, reenroll, yes, json_output)
        return

    if source:
        try:
            body = json_lib.loads(source)
        except json_lib.JSONDecodeError:
            rprint("[red]Invalid JSON for --source[/red]")
            raise typer.Exit(code=1)
        # Wrap in {"source": ...} if not already wrapped
        if "source" not in body:
            body = {"source": body}
        if isinstance(body["source"], dict) and body["source"].get("type") == "signals":
            _add_signals(sequence_id, body["source"], reenroll, yes, json_output)
            return
    elif prospect_ids:
        ids = [pid.strip() for pid in prospect_ids.split(",") if pid.strip()]
        body = {"source": {"type": "explicit", "prospect_ids": ids}}
    elif crm_list_id:
        body = {"source": {"type": "crm_list", "crm_list_id": crm_list_id}}
    else:
        rprint("[red]Provide --prospect-ids, --crm-list-id, or --source[/red]")
        raise typer.Exit(code=1)

    body["reenroll"] = reenroll

    resp = _api_request("post", f"{_SEQUENCES}/sequences/{sequence_id}/recipients", json=body)
    data = resp.json()

    if json_output:
        print_json(data)
        return

    added = data.get("added", []) if isinstance(data, dict) else []
    already_active = data.get("already_active", []) if isinstance(data, dict) else []
    needs_confirm = data.get("requires_confirmation", []) if isinstance(data, dict) else []

    # Previously-enrolled prospects: warn, then re-call with reenroll=true after
    # an explicit confirmation (honouring AC_YES) unless --reenroll was passed.
    if needs_confirm and not reenroll:
        names = ", ".join((p.get("full_name") or p.get("prospect_id", "?")) for p in needs_confirm)
        rprint(
            styled(
                "[yellow]{} prospect(s) were previously in this sequence (removed/completed/error) and were NOT re-added: {}[/yellow]",
                len(needs_confirm),
                names,
            )
        )
        rprint("[yellow]Re-adding them may send them outreach again.[/yellow]")
        proceed = should_skip_confirm(False) or typer.confirm(
            "Re-add these previously-contacted people?", default=False
        )
        if proceed:
            reenrol_ids = [p["prospect_id"] for p in needs_confirm]
            resp2 = _api_request(
                "post",
                f"{_SEQUENCES}/sequences/{sequence_id}/recipients",
                json={
                    "source": {"type": "explicit", "prospect_ids": reenrol_ids},
                    "reenroll": True,
                },
            )
            added = added + (resp2.json().get("added", []) or [])
            needs_confirm = []

    if added:
        rprint(
            styled("[green]Added {} recipient(s) to sequence {}[/green]", len(added), sequence_id)
        )
    if already_active:
        rprint(styled("[dim]{} already enrolled (skipped)[/dim]", len(already_active)))
    if needs_confirm:
        rprint(
            styled(
                "[yellow]{} previously-enrolled prospect(s) not re-added. Re-run with --reenroll to reactivate them.[/yellow]",
                len(needs_confirm),
            )
        )
    if not added and not already_active and not needs_confirm:
        rprint(styled("[yellow]No recipients added to sequence {}[/yellow]", sequence_id))


@recipients_app.command("remove")
def recipients_remove(
    sequence_id: str = typer.Argument(..., help="Sequence ID"),
    recipient_id: str = typer.Argument(..., help="Recipient ID"),
    yes: bool = typer.Option(False, "--yes", "-y", help="Skip confirmation"),
) -> None:
    """Remove a recipient from a sequence."""
    if not should_skip_confirm(yes):
        typer.confirm(f"Remove recipient {recipient_id} from sequence {sequence_id}?", abort=True)

    _api_request("delete", f"{_SEQUENCES}/sequences/{sequence_id}/recipients/{recipient_id}")

    rprint(
        styled("[green]Removed recipient {} from sequence {}[/green]", recipient_id, sequence_id)
    )
