"""CRM deals commands."""

from __future__ import annotations

import typer
from rich import print as rprint

from ac_cli.commands._helpers import (
    JSON_OPTION,
    _get_org_id,
    _require_id,
    _resolve_company_id,
    _resolve_contact_id,
    _resolve_deal_id,
    set_json_mode,
    should_skip_confirm,
)
from ac_cli.commands.crm import _CRM, _api_request, _build_body
from ac_cli.formatting import print_detail, print_json, print_table, styled

deals_app = typer.Typer(help="Deal operations")


@deals_app.command("list")
def deals_list(
    ctx: typer.Context,
    stage: str | None = typer.Option(None, help="Filter by stage"),
    company_id: str | None = typer.Option(None, "--company-id", help="Filter by company"),
    owner_id: str | None = typer.Option(None, "--owner-id", help="Filter by owner"),
    sort_by: str | None = typer.Option(
        None,
        "--sort-by",
        help=(
            "Sort column: value (amount), amount, expected_close_date, "
            "close_date, created_at, updated_at."
        ),
    ),
    order: str | None = typer.Option(
        None, "--order", help="Sort direction: asc or desc (default desc)."
    ),
    close_after: str | None = typer.Option(
        None,
        "--close-after",
        help="Filter deals with expected_close_date >= this ISO date (YYYY-MM-DD).",
    ),
    close_before: str | None = typer.Option(
        None,
        "--close-before",
        help="Filter deals with expected_close_date <= this ISO date (YYYY-MM-DD).",
    ),
    query: str | None = typer.Option(
        None,
        "--query",
        "-q",
        help="ENG-1113: case-insensitive ILIKE filter over deal name + description.",
    ),
    min_amount: float | None = typer.Option(
        None,
        "--min-amount",
        help="ENG-1113: include only deals with amount >= this value.",
    ),
    max_amount: float | None = typer.Option(
        None,
        "--max-amount",
        help="ENG-1113: include only deals with amount <= this value.",
    ),
    no_company: bool = typer.Option(
        False, "--no-company", help="List only deals that have no company."
    ),
    limit: int = typer.Option(100, help="Max results"),
    offset: int = typer.Option(0, help="Offset"),
    json_output: bool = JSON_OPTION,
) -> None:
    """List deals."""
    set_json_mode(json_output)
    params: dict = {"limit": limit, "offset": offset}
    if stage:
        params["stage"] = stage
    if company_id:
        params["company_id"] = company_id
    if owner_id:
        params["owner_user_id"] = owner_id
    if sort_by:
        params["sort_by"] = sort_by
    if order:
        params["order"] = order
    if close_after:
        params["close_after"] = close_after
    if close_before:
        params["close_before"] = close_before
    if query:
        params["q"] = query
    if min_amount is not None:
        params["min_amount"] = min_amount
    if max_amount is not None:
        params["max_amount"] = max_amount
    if no_company:
        params["has_company"] = "false"

    resp = _api_request("get", f"{_CRM}/deals", params=params)

    data = resp.json()
    if json_output:
        print_json(data)
        return

    # Paginated envelope: {data, total, limit, offset, has_more}. Keep the
    # bare-list fallback for safety, but show the server total so a paged
    # result makes the full count visible (ENG-1145).
    items = data if isinstance(data, list) else data.get("data", [])
    total = len(items) if isinstance(data, list) else data.get("total", len(items))
    print_table(
        items,
        [
            ("name", "Name"),
            ("stage", "Stage"),
            ("amount", "Amount"),
            ("expected_close_date", "Close Date"),
            ("id", "ID"),
        ],
        title=f"Deals ({total} total)",
    )


@deals_app.command("pipeline-stats")
def deals_pipeline_stats(
    ctx: typer.Context,
    json_output: bool = JSON_OPTION,
) -> None:
    """Show pipeline totals (count/value/weighted) per currency, overall and
    per stage, computed server-side over every deal (not just a loaded page)."""
    set_json_mode(json_output)
    resp = _api_request("get", f"{_CRM}/deals/pipeline-stats")

    data = resp.json()
    if json_output:
        print_json(data)
        return

    print_table(
        data.get("by_currency", []),
        [
            ("currency", "Currency"),
            ("total_deals", "Deals"),
            ("total_value", "Value"),
            ("total_weighted", "Weighted"),
        ],
        title="Pipeline totals by currency",
    )
    print_table(
        data.get("by_stage", []),
        [
            ("stage", "Stage"),
            ("currency", "Currency"),
            ("deal_count", "Deals"),
            ("total_amount", "Value"),
            ("weighted_amount", "Weighted"),
        ],
        title="Pipeline by stage",
    )


@deals_app.command("get")
def deals_get(
    ctx: typer.Context,
    deal_id: str | None = typer.Argument(None, help="Deal ID"),
    deal_name: str | None = typer.Option(
        None, "--deal-name", help="Deal name (auto-resolves to ID)"
    ),
    json_output: bool = JSON_OPTION,
) -> None:
    """Get a deal by ID or name."""
    set_json_mode(json_output)
    resolved = _require_id(
        _resolve_deal_id(deal_id, deal_name, _CRM),
        id_label="deal ID",
        name_flag="--deal-name",
    )
    resp = _api_request("get", f"{_CRM}/deals/{resolved}")

    data = resp.json()
    if json_output:
        print_json(data)
        return

    print_detail(
        data,
        [
            ("id", "ID"),
            ("name", "Name"),
            ("stage", "Stage"),
            ("amount", "Amount"),
            ("currency", "Currency"),
            ("probability", "Probability"),
            ("expected_close_date", "Expected Close"),
            ("actual_close_date", "Actual Close"),
            ("company_id", "Company ID"),
            ("primary_contact_id", "Contact ID"),
            ("owner_user_id", "Owner ID"),
            ("tags", "Tags"),
            ("next_steps", "Next Steps"),
            ("next_step_due_date", "Next Step Due"),
            ("next_step_type", "Next Step Type"),
            ("tracker_group", "Tracker Group"),
            ("lost_reason", "Lost Reason"),
            ("created_at", "Created"),
            ("updated_at", "Updated"),
        ],
    )


@deals_app.command("create")
def deals_create(
    ctx: typer.Context,
    name: str = typer.Option(..., help="Deal name"),
    stage: str | None = typer.Option(None, help="Deal stage"),
    amount: float | None = typer.Option(None, help="Deal amount"),
    currency: str | None = typer.Option(None, help="Currency code"),
    company_id: str | None = typer.Option(None, "--company-id", help="Company ID"),
    company_name: str | None = typer.Option(
        None, "--company-name", help="Company name (auto-resolves to ID)"
    ),
    contact_id: str | None = typer.Option(None, "--contact-id", help="Primary contact ID"),
    contact_name: str | None = typer.Option(
        None, "--contact-name", help="Contact name (auto-resolves to ID)"
    ),
    expected_close_date: str | None = typer.Option(None, "--expected-close-date", help="ISO date"),
    tags: str | None = typer.Option(None, help="Comma-separated tags"),
    next_steps: str | None = typer.Option(None, "--next-steps", help="Next steps"),
    next_step_due_date: str | None = typer.Option(
        None, "--next-step-due-date", help="Due date of the next step (ISO date)"
    ),
    next_step_type: str | None = typer.Option(
        None, "--next-step-type", help="Next step type: action, waiting or meeting"
    ),
    json_output: bool = JSON_OPTION,
) -> None:
    """Create a new deal."""
    set_json_mode(json_output)
    resolved_company = _resolve_company_id(company_id, company_name, _CRM)
    resolved_contact = _resolve_contact_id(contact_id, contact_name, _CRM)
    body = _build_body(
        name=name,
        stage=stage,
        amount=amount,
        currency=currency,
        company_id=resolved_company,
        expected_close_date=expected_close_date,
        tags=tags,
        next_steps=next_steps,
        next_step_due_date=next_step_due_date,
        next_step_type=next_step_type,
    )
    if resolved_contact is not None:
        body["primary_contact_id"] = resolved_contact

    body["organization_id"] = _get_org_id()

    resp = _api_request("post", f"{_CRM}/deals", json=body)

    data = resp.json()
    if json_output:
        print_json(data)
    else:
        rprint(styled("[green]Created deal:[/green] {} ({})", data["name"], data["id"]))


@deals_app.command("update")
def deals_update(
    ctx: typer.Context,
    deal_id: str | None = typer.Argument(None, help="Deal ID"),
    deal_name: str | None = typer.Option(
        None, "--deal-name", help="Deal name (auto-resolves to ID)"
    ),
    name: str | None = typer.Option(None, help="New deal name"),
    stage: str | None = typer.Option(None, help="Deal stage"),
    amount: float | None = typer.Option(None, help="Deal amount"),
    currency: str | None = typer.Option(None, help="Currency code"),
    company_id: str | None = typer.Option(None, "--company-id", help="Company ID"),
    company_name: str | None = typer.Option(
        None, "--company-name", help="Company name (auto-resolves to ID)"
    ),
    contact_id: str | None = typer.Option(None, "--contact-id", help="Primary contact ID"),
    contact_name: str | None = typer.Option(
        None, "--contact-name", help="Contact name (auto-resolves to ID)"
    ),
    expected_close_date: str | None = typer.Option(None, "--expected-close-date", help="ISO date"),
    tags: str | None = typer.Option(None, help="Comma-separated tags"),
    next_steps: str | None = typer.Option(None, "--next-steps", help="Next steps"),
    next_step_due_date: str | None = typer.Option(
        None, "--next-step-due-date", help="Due date of the next step (ISO date)"
    ),
    next_step_type: str | None = typer.Option(
        None, "--next-step-type", help="Next step type: action, waiting or meeting"
    ),
    clear_next_step_due_date: bool = typer.Option(
        False,
        "--clear-next-step-due-date",
        help="Remove the due date of the next step (sets it to null)",
    ),
    json_output: bool = JSON_OPTION,
) -> None:
    """Update an existing deal."""
    set_json_mode(json_output)
    resolved = _require_id(
        _resolve_deal_id(deal_id, deal_name, _CRM),
        id_label="deal ID",
        name_flag="--deal-name",
    )
    if clear_next_step_due_date and next_step_due_date is not None:
        raise typer.BadParameter(
            "Cannot use --next-step-due-date with --clear-next-step-due-date",
            param_hint="--clear-next-step-due-date",
        )
    resolved_company = _resolve_company_id(company_id, company_name, _CRM)
    resolved_contact = _resolve_contact_id(contact_id, contact_name, _CRM)
    body = _build_body(
        name=name,
        stage=stage,
        amount=amount,
        currency=currency,
        company_id=resolved_company,
        expected_close_date=expected_close_date,
        tags=tags,
        next_steps=next_steps,
        next_step_due_date=next_step_due_date,
        next_step_type=next_step_type,
    )
    if clear_next_step_due_date:
        body["next_step_due_date"] = None
    if resolved_contact is not None:
        body["primary_contact_id"] = resolved_contact

    if not body:
        rprint("[yellow]No fields to update.[/yellow]")
        raise typer.Exit(code=1)

    resp = _api_request("patch", f"{_CRM}/deals/{resolved}", json=body)

    data = resp.json()
    if json_output:
        print_json(data)
    else:
        rprint(styled("[green]Updated deal:[/green] {} ({})", data["name"], data["id"]))


@deals_app.command("move")
def deals_move(
    ctx: typer.Context,
    deal_id: str | None = typer.Argument(None, help="Deal ID"),
    deal_name: str | None = typer.Option(
        None, "--deal-name", help="Deal name (auto-resolves to ID)"
    ),
    stage: str = typer.Option(..., help="New stage"),
    json_output: bool = JSON_OPTION,
) -> None:
    """Move a deal to a new stage."""
    set_json_mode(json_output)
    resolved = _require_id(
        _resolve_deal_id(deal_id, deal_name, _CRM),
        id_label="deal ID",
        name_flag="--deal-name",
    )
    resp = _api_request("patch", f"{_CRM}/deals/{resolved}/stage", json={"stage": stage})

    data = resp.json()
    if json_output:
        print_json(data)
    else:
        rprint(
            styled(
                "[green]Moved deal to {}:[/green] {} ({})", data["stage"], data["name"], data["id"]
            )
        )


@deals_app.command("order")
def deals_order(
    ctx: typer.Context,
    stage: str = typer.Option(..., help="Stage to reorder deals in"),
    deal_ids: str = typer.Option(..., "--deal-ids", help="Comma-separated ordered deal IDs"),
    json_output: bool = JSON_OPTION,
) -> None:
    """Set the display order of deals within a stage."""
    set_json_mode(json_output)
    ids_list = [d.strip() for d in deal_ids.split(",")]
    body = {
        "organization_id": _get_org_id(),
        "stage": stage,
        "deal_ids": ids_list,
    }
    resp = _api_request("post", f"{_CRM}/deals/order", json=body)

    data = resp.json()
    if json_output:
        print_json(data)
    else:
        rprint(styled("[green]Reordered {} deals in stage '{}'[/green]", len(ids_list), stage))


@deals_app.command("delete")
def deals_delete(
    deal_id: str | None = typer.Argument(None, help="Deal ID"),
    deal_name: str | None = typer.Option(
        None, "--deal-name", help="Deal name (auto-resolves to ID)"
    ),
    yes: bool = typer.Option(False, "--yes", "-y", help="Skip confirmation"),
    json_output: bool = JSON_OPTION,
) -> None:
    """Delete a deal."""
    set_json_mode(json_output)
    resolved = _require_id(
        _resolve_deal_id(deal_id, deal_name, _CRM),
        id_label="deal ID",
        name_flag="--deal-name",
    )
    if not should_skip_confirm(yes):
        typer.confirm(f"Delete deal {resolved}?", abort=True)

    _api_request("delete", f"{_CRM}/deals/{resolved}")

    if json_output:
        print_json({"ok": True, "id": resolved, "action": "delete"})
    else:
        rprint(styled("[green]Deleted deal {}[/green]", resolved))
