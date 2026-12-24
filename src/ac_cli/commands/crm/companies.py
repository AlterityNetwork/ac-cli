"""CRM companies commands."""

from __future__ import annotations

from enum import Enum

import typer
from rich import print as rprint

from ac_cli.commands._helpers import (
    JSON_OPTION,
    _get_org_id,
    _require_id,
    _resolve_company_id,
    set_json_mode,
    should_skip_confirm,
)
from ac_cli.commands.crm import _CRM, _api_request, _build_body
from ac_cli.commands.crm.merge import merge_app
from ac_cli.formatting import print_detail, print_json, print_table, styled


class CompaniesListView(str, Enum):
    """Projection mode for ``ac crm companies list`` (ENG-933).

    ``full`` (default) returns the wide list payload used by the CRM table.
    ``options`` switches to the slim selector / picker / hover-card shape.
    """

    full = "full"
    options = "options"


class EnrichmentProvider(str, Enum):
    """Selectable enrichment providers for ``ac crm companies enrich`` (ENG-1060)."""

    hunter = "hunter"
    fullenrich = "fullenrich"


companies_app = typer.Typer(help="Company operations")

# Duplicate detection + merge. Mounted here so the CLI path mirrors the API's
# `/crm/companies/merge/...`.
companies_app.add_typer(merge_app, name="merge")


@companies_app.command("list")
def companies_list(
    ctx: typer.Context,
    limit: int = typer.Option(100, help="Max results"),
    offset: int = typer.Option(0, help="Offset"),
    query: str | None = typer.Option(
        None,
        "--query",
        "--search",
        help="Search company names. Sends the API's canonical `q` query parameter.",
    ),
    approved: bool | None = typer.Option(
        None,
        "--approved/--unapproved",
        help="Filter by approval state (--approved = human-vetted, "
        "--unapproved = not yet approved)",
    ),
    added_by_type: str | None = typer.Option(
        None, "--added-by-type", help="Filter by who added: 'user' or 'agent'"
    ),
    added_by_user: str | None = typer.Option(
        None, "--added-by-user", help="Filter to records added by a specific user ID"
    ),
    lead_score_min: int | None = typer.Option(
        None,
        "--lead-score-min",
        min=1,
        max=10,
        help="Minimum lead score (1-10); returns companies with "
        "lead_score >= value. Omit to include all companies",
    ),
    signal_type: str | None = typer.Option(
        None,
        "--signal-type",
        help="Filter to companies with at least one live signal of this "
        "type (e.g. 'hiring', 'funding')",
    ),
    employee_band: str | None = typer.Option(
        None,
        "--employee-band",
        help="Canonical employee-count band (e.g. '51-200', '10001+'); "
        "sent as `employee_count_band`",
    ),
    source: str | None = typer.Option(
        None,
        "--source",
        help="Filter by acquisition source (matches the `sources` array, "
        "e.g. 'sonar_v1', 'csv_import')",
    ),
    section: str | None = typer.Option(
        None,
        "--section",
        help="Filter by section: 'relationships' or 'prospects'",
    ),
    has_open_opportunity: bool | None = typer.Option(
        None,
        "--has-open-opportunity/--no-open-opportunity",
        help="Filter by open deals (a deal outside the won and lost stages)",
    ),
    view: CompaniesListView = typer.Option(
        CompaniesListView.full,
        "--view",
        case_sensitive=False,
        help="Projection mode: 'full' (default, wide CRM table shape) or "
        "'options' (slim selector / picker / hover-card payload — ENG-933).",
    ),
    lean: bool = typer.Option(
        False,
        "--lean",
        help="Shortcut for --view options (ENG-933).",
    ),
    json_output: bool = JSON_OPTION,
) -> None:
    """List companies."""
    set_json_mode(json_output)
    effective_view = CompaniesListView.options if lean else view
    params: dict[str, object] = {
        "limit": limit,
        "offset": offset,
        "view": effective_view.value,
    }
    if approved is not None:
        params["approved"] = approved
    if query:
        params["q"] = query
    if added_by_type:
        params["added_by_type"] = added_by_type
    if added_by_user:
        params["added_by_user_id"] = added_by_user
    if lead_score_min is not None:
        params["lead_score_min"] = lead_score_min
    if signal_type:
        params["signal_type"] = signal_type
    if employee_band:
        params["employee_count_band"] = employee_band
    if source:
        params["source"] = source
    if section:
        params["section"] = section
    if has_open_opportunity is not None:
        params["has_open_opportunity"] = has_open_opportunity
    resp = _api_request("get", f"{_CRM}/companies", params=params)

    data = resp.json()
    if json_output:
        print_json(data)
        return

    print_table(
        data.get("data", []),
        [
            ("name", "Name"),
            ("industry", "Industry"),
            ("lifecycle_stage", "Stage"),
            ("section", "Section"),
            ("location", "Location"),
            ("id", "ID"),
        ],
        title=f"Companies ({data.get('total', '?')} total)",
    )


@companies_app.command("get")
def companies_get(
    ctx: typer.Context,
    company_id: str | None = typer.Argument(None, help="Company ID"),
    company_name: str | None = typer.Option(
        None, "--company-name", help="Company name (auto-resolves to ID)"
    ),
    view: str = typer.Option(
        "full",
        "--view",
        help="Response projection: 'full' (default) or 'compact' (header-row subset, ENG-1115)",
    ),
    include_deleted: bool = typer.Option(
        False,
        "--include-deleted",
        help="Return the company even when soft-deleted",
    ),
    json_output: bool = JSON_OPTION,
) -> None:
    """Get a company by ID or name."""
    set_json_mode(json_output)
    resolved = _require_id(
        _resolve_company_id(company_id, company_name, _CRM),
        id_label="company ID",
        name_flag="--company-name",
    )
    params: dict[str, str] = {}
    if view and view != "full":
        params["view"] = view
    if include_deleted:
        params["include_deleted"] = "true"
    resp = _api_request("get", f"{_CRM}/companies/{resolved}", params=params or None)

    data = resp.json()
    if json_output:
        print_json(data)
        return

    print_detail(
        data,
        [
            ("id", "ID"),
            ("name", "Name"),
            ("website", "Website"),
            ("industry", "Industry"),
            ("lifecycle_stage", "Stage"),
            ("section", "Section"),
            ("location", "Location"),
            ("address", "Address"),
            ("country", "Country"),
            ("employee_count_band", "Size"),
            ("funding_round", "Funding round"),
            ("funding_total", "Total funding"),
            ("funding_date", "Funding date"),
            ("tags", "Tags"),
            ("description", "Description"),
            ("created_at", "Created"),
            ("updated_at", "Updated"),
            ("created_by_user_id", "Added By (user)"),
            ("approved_by", "Approved By"),
            ("approved_at", "Approved At"),
        ],
    )


@companies_app.command("create")
def companies_create(
    ctx: typer.Context,
    name: str = typer.Option(..., help="Company name"),
    website: str | None = typer.Option(None, help="Website URL"),
    industry: str | None = typer.Option(None, help="Industry"),
    lifecycle_stage: str | None = typer.Option(None, "--lifecycle-stage", help="Lifecycle stage"),
    tags: str | None = typer.Option(None, help="Comma-separated tags"),
    location: str | None = typer.Option(None, help="Location"),
    country: str | None = typer.Option(None, help="Country"),
    description: str | None = typer.Option(None, help="Description"),
    json_output: bool = JSON_OPTION,
) -> None:
    """Create a new company."""
    set_json_mode(json_output)
    body = _build_body(
        name=name,
        website=website,
        industry=industry,
        lifecycle_stage=lifecycle_stage,
        tags=tags,
        location=location,
        country=country,
        description=description,
    )

    body["organization_id"] = _get_org_id()

    resp = _api_request("post", f"{_CRM}/companies", json=body)

    data = resp.json()
    if json_output:
        print_json(data)
    else:
        rprint(styled("[green]Created company:[/green] {} ({})", data["name"], data["id"]))


@companies_app.command("update")
def companies_update(
    ctx: typer.Context,
    company_id: str | None = typer.Argument(None, help="Company ID"),
    company_name: str | None = typer.Option(
        None, "--company-name", help="Company name (auto-resolves to ID)"
    ),
    name: str | None = typer.Option(None, help="New company name"),
    website: str | None = typer.Option(None, help="Website URL"),
    industry: str | None = typer.Option(None, help="Industry"),
    lifecycle_stage: str | None = typer.Option(None, "--lifecycle-stage", help="Lifecycle stage"),
    tags: str | None = typer.Option(None, help="Comma-separated tags"),
    location: str | None = typer.Option(None, help="Location"),
    country: str | None = typer.Option(None, help="Country"),
    description: str | None = typer.Option(None, help="Description"),
    lead_score: int | None = typer.Option(
        None,
        "--lead-score",
        min=0,
        max=10,
        help="Lead score override on the 0-10 scale",
    ),
    lead_reason: str | None = typer.Option(None, "--lead-reason", help="Lead score reason"),
    reset_lead_score_to_auto: bool = typer.Option(
        False,
        "--reset-lead-score-to-auto",
        help="Clear the manual lead score lock so automatic scoring can update it",
    ),
    linkedin_url: str | None = typer.Option(None, "--linkedin-url", help="LinkedIn company page"),
    clear_linkedin_url: bool = typer.Option(
        False,
        "--clear-linkedin-url",
        help="Drop the LinkedIn page from this company (sets it to null)",
    ),
    json_output: bool = JSON_OPTION,
) -> None:
    """Update an existing company."""
    set_json_mode(json_output)
    resolved = _require_id(
        _resolve_company_id(company_id, company_name, _CRM),
        id_label="company ID",
        name_flag="--company-name",
    )
    if reset_lead_score_to_auto and (lead_score is not None or lead_reason is not None):
        raise typer.BadParameter(
            "Cannot use --lead-score or --lead-reason with --reset-lead-score-to-auto",
            param_hint="--reset-lead-score-to-auto",
        )
    if clear_linkedin_url and linkedin_url is not None:
        raise typer.BadParameter(
            "Cannot use --linkedin-url with --clear-linkedin-url",
            param_hint="--clear-linkedin-url",
        )
    body = _build_body(
        name=name,
        website=website,
        industry=industry,
        lifecycle_stage=lifecycle_stage,
        tags=tags,
        location=location,
        country=country,
        description=description,
        lead_score=lead_score,
        lead_reason=lead_reason,
        reset_lead_score_to_auto=reset_lead_score_to_auto if reset_lead_score_to_auto else None,
        linkedin_url=linkedin_url,
    )

    # `_build_body` drops None, so the null has to be written after it. The API
    # PATCH uses `exclude_unset`, which is what makes an explicit null a clear
    # rather than a no-op.
    if clear_linkedin_url:
        body["linkedin_url"] = None

    if not body:
        rprint("[yellow]No fields to update.[/yellow]")
        raise typer.Exit(code=1)

    resp = _api_request("patch", f"{_CRM}/companies/{resolved}", json=body)

    data = resp.json()
    if json_output:
        print_json(data)
    else:
        rprint(styled("[green]Updated company:[/green] {} ({})", data["name"], data["id"]))


@companies_app.command("delete")
def companies_delete(
    company_id: str | None = typer.Argument(None, help="Company ID"),
    company_name: str | None = typer.Option(
        None, "--company-name", help="Company name (auto-resolves to ID)"
    ),
    delete_people: bool = typer.Option(
        False,
        "--delete-people",
        help="Also soft-delete the people attached to this company",
    ),
    yes: bool = typer.Option(False, "--yes", "-y", help="Skip confirmation"),
    json_output: bool = JSON_OPTION,
) -> None:
    """Delete a company."""
    set_json_mode(json_output)
    resolved = _require_id(
        _resolve_company_id(company_id, company_name, _CRM),
        id_label="company ID",
        name_flag="--company-name",
    )
    if not should_skip_confirm(yes):
        prompt = f"Delete company {resolved}?"
        if delete_people:
            prompt = f"Delete company {resolved} and its attached people?"
        typer.confirm(prompt, abort=True)

    params = {"delete_people": "true"} if delete_people else None
    _api_request("delete", f"{_CRM}/companies/{resolved}", params=params)

    if json_output:
        payload: dict[str, object] = {"ok": True, "id": resolved, "action": "delete"}
        if delete_people:
            payload["delete_people"] = True
        print_json(payload)
    else:
        rprint(styled("[green]Deleted company {}[/green]", resolved))


@companies_app.command("bulk-delete")
def companies_bulk_delete(
    ids: str = typer.Option(..., "--ids", help="Comma-separated company IDs"),
    delete_people: bool = typer.Option(
        False,
        "--delete-people",
        help="Also soft-delete the people attached to the deleted companies",
    ),
    yes: bool = typer.Option(False, "--yes", "-y", help="Skip confirmation"),
    json_output: bool = JSON_OPTION,
) -> None:
    """Bulk delete companies by ID list."""
    set_json_mode(json_output)
    id_list = [i.strip() for i in ids.split(",") if i.strip()]
    if not id_list:
        rprint("[red]No IDs provided[/red]")
        raise typer.Exit(code=1)

    if not should_skip_confirm(yes):
        prompt = f"Delete {len(id_list)} companies?"
        if delete_people:
            prompt = f"Delete {len(id_list)} companies and their attached people?"
        typer.confirm(prompt, abort=True)

    body: dict[str, object] = {"ids": id_list}
    if delete_people:
        body["delete_people"] = True
    resp = _api_request("post", f"{_CRM}/companies/bulk-delete", json=body)

    deleted_people_count = 0
    if delete_people:
        try:
            deleted_people_count = int((resp.json() or {}).get("deleted_people_count", 0))
        except (ValueError, TypeError, AttributeError):
            deleted_people_count = 0

    if json_output:
        payload = {
            "ok": True,
            "ids": id_list,
            "count": len(id_list),
            "action": "bulk-delete",
        }
        if delete_people:
            payload["delete_people"] = True
            payload["deleted_people_count"] = deleted_people_count
        print_json(payload)
    else:
        message = f"Deleted {len(id_list)} companies"
        if delete_people:
            message += f" and {deleted_people_count} attached people"
        rprint(styled("[green]{}[/green]", message))


@companies_app.command("by-ids")
def companies_by_ids(
    ids: str = typer.Option(..., "--ids", help="Comma-separated company IDs (max 200)"),
    include_deleted: bool = typer.Option(
        False,
        "--include-deleted",
        help="Include soft-deleted companies (for resolving an existing reference)",
    ),
    json_output: bool = JSON_OPTION,
) -> None:
    """Batch-fetch companies by ID list in a single request (ENG-924).

    Replaces N parallel ``GET /crm/companies/{id}`` calls when hydrating linked
    companies for multiple rows. Returns the same paginated shape as ``list``;
    unknown / cross-org ids are silently dropped, and soft-deleted ones too
    unless ``--include-deleted`` is passed.
    """
    set_json_mode(json_output)
    id_list = _split_ids(ids)

    resp = _api_request(
        "post",
        f"{_CRM}/companies/by-ids",
        json={"ids": id_list, "include_deleted": include_deleted},
    )
    data = resp.json()

    if json_output:
        print_json(data)
    else:
        rprint(styled("[green]Fetched {} companies[/green]", data.get("total", 0)))


def _split_ids(ids: str) -> list[str]:
    id_list = [i.strip() for i in ids.split(",") if i.strip()]
    if not id_list:
        rprint("[red]No IDs provided[/red]")
        raise typer.Exit(code=1)
    return id_list


@companies_app.command("approve")
def companies_approve(
    ids: str = typer.Option(..., "--ids", help="Comma-separated company IDs"),
    json_output: bool = JSON_OPTION,
) -> None:
    """Mark companies as human-approved (ENG-819)."""
    set_json_mode(json_output)
    id_list = _split_ids(ids)
    resp = _api_request(
        "post", f"{_CRM}/companies/approve", json={"ids": id_list, "approved": True}
    )
    data = resp.json()
    if json_output:
        print_json(data)
    else:
        rprint(styled("[green]Approved {} companies[/green]", data.get("updated_count", 0)))


@companies_app.command("unapprove")
def companies_unapprove(
    ids: str = typer.Option(..., "--ids", help="Comma-separated company IDs"),
    json_output: bool = JSON_OPTION,
) -> None:
    """Clear human approval on companies (ENG-819)."""
    set_json_mode(json_output)
    id_list = _split_ids(ids)
    resp = _api_request(
        "post", f"{_CRM}/companies/approve", json={"ids": id_list, "approved": False}
    )
    data = resp.json()
    if json_output:
        print_json(data)
    else:
        rprint(styled("[yellow]Unapproved {} companies[/yellow]", data.get("updated_count", 0)))


@companies_app.command("mark-actioned")
def companies_mark_actioned(
    ids: str = typer.Option(..., "--ids", help="Comma-separated company IDs"),
    note: str | None = typer.Option(
        None,
        "--note",
        help="Optional free-text note. Saved as a CRM activity per company.",
    ),
    json_output: bool = JSON_OPTION,
) -> None:
    """Mark companies as actioned (ENG-912).

    Stamps approved_by / approved_at on each company; with --note, also
    writes a crm_activities row (type=note, source_app=manual) per company.
    Backs the Actioned button in Company Search.
    """
    set_json_mode(json_output)
    id_list = _split_ids(ids)
    resp = _api_request(
        "post",
        f"{_CRM}/companies/mark-actioned",
        json={"ids": id_list, "note": note},
    )
    data = resp.json()
    if json_output:
        print_json(data)
    else:
        rprint(styled("[green]Marked {} companies actioned[/green]", data.get("updated_count", 0)))


@companies_app.command("enrich")
def companies_enrich(
    url: str = typer.Argument(..., help="Company website URL or bare domain"),
    provider: EnrichmentProvider | None = typer.Option(
        None,
        "--provider",
        help="Override the configured enrichment provider (hunter | fullenrich). Default: hunter.",
    ),
    json_output: bool = JSON_OPTION,
) -> None:
    """Run provider-agnostic company autofill against a URL (ENG-1060).

    Returns the enriched OrganizationExtract together with the ``source`` that
    produced it (the picked provider, or ``scrape`` when the provider missed
    and the terminal homepage-scrape fallback ran).
    """
    set_json_mode(json_output)
    body: dict[str, str] = {"url": url}
    if provider is not None:
        body["provider"] = provider.value
    resp = _api_request("post", f"{_CRM}/companies/enrich", json=body)
    data = resp.json()
    if json_output:
        print_json(data)
    else:
        source = data.get("source", "unknown")
        record = data.get("data") or {}
        rprint(styled("[green]Enriched via {}[/green]", source))
        print_detail(
            record,
            [
                ("company_name", "Name"),
                ("website_url", "Website"),
                ("industry", "Industry"),
                ("description", "Description"),
                ("employee_count", "Employees"),
                ("revenue_band", "Revenue band"),
                ("country", "Country"),
                ("city", "City"),
                ("region", "Region"),
                ("postal_code", "Postal code"),
                ("street", "Street"),
                ("linkedin", "LinkedIn"),
                ("logo_url", "Logo"),
            ],
        )
