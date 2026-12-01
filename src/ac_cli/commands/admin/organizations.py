"""Admin organization management commands."""

from __future__ import annotations

import json
from pathlib import Path

import typer
from rich import print as rprint

from ac_cli.commands._helpers import (
    JSON_OPTION,
    _api_request,
    _build_body,
    refuse_local,
    set_json_mode,
    should_skip_confirm,
)
from ac_cli.commands.admin import _ADMIN
from ac_cli.formatting import print_detail, print_json, print_table, styled

organizations_app = typer.Typer(help="Organization management")


def _read_icps(path: Path) -> list[dict]:
    """Reads a JSON list of ICPs before the request is sent."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        refuse_local("--icps-file must contain valid JSON")
    if not isinstance(data, list) or any(not isinstance(item, dict) for item in data):
        refuse_local("--icps-file must contain a JSON array of profile objects")
    return data


@organizations_app.command("list")
def organizations_list(
    ctx: typer.Context,
    query: str | None = typer.Option(None, "--query", "-q", help="Search query"),
    sort: str | None = typer.Option(None, help="Sort field"),
    order: str | None = typer.Option(None, help="Sort order (asc/desc)"),
    country: str | None = typer.Option(None, "--country", help="Filter by ISO country code"),
    status: str | None = typer.Option(None, "--status", help="Filter by status: demo or live"),
    limit: int = typer.Option(50, "--limit", help="Page size"),
    offset: int = typer.Option(0, "--offset", help="Row offset"),
    json_output: bool = JSON_OPTION,
) -> None:
    """List organizations."""
    set_json_mode(json_output)
    params: dict = {"limit": limit, "offset": offset}
    if query:
        params["q"] = query
    if sort:
        params["sort"] = sort
    if order:
        params["order"] = order
    if country:
        params["country"] = country
    if status:
        params["status"] = status

    resp = _api_request("get", f"{_ADMIN}/organizations", params=params)

    data = resp.json()
    if json_output:
        print_json(data)
        return

    print_table(
        data.get("data", []),
        [
            ("name", "Name"),
            ("id", "ID"),
        ],
        title=f"Organizations ({data.get('total', '?')} total)",
    )


@organizations_app.command("get")
def organizations_get(
    ctx: typer.Context,
    org_id: str = typer.Argument(..., help="Organization ID"),
    json_output: bool = JSON_OPTION,
) -> None:
    """Get an organization by ID."""
    set_json_mode(json_output)
    resp = _api_request("get", f"{_ADMIN}/organizations/{org_id}")

    data = resp.json()
    if json_output:
        print_json(data)
        return

    print_detail(
        data,
        [
            ("id", "ID"),
            ("name", "Name"),
            ("slug", "Slug"),
            ("plan", "Plan"),
            ("created_at", "Created"),
            ("scheduled_searches_paused_at", "Searches paused since"),
        ],
    )


@organizations_app.command("create")
def organizations_create(
    ctx: typer.Context,
    name: str = typer.Option(..., help="Organization name"),
    icps_file: Path | None = typer.Option(
        None, "--icps-file", help="JSON file of ideal customer profiles; [] clears the list"
    ),
    json_output: bool = JSON_OPTION,
) -> None:
    """Create a new organization."""
    set_json_mode(json_output)
    body = _build_body(name=name)

    if icps_file is not None:
        body["ideal_customer_profiles"] = _read_icps(icps_file)

    resp = _api_request("post", f"{_ADMIN}/organizations", json=body)

    data = resp.json()
    if json_output:
        print_json(data)
    else:
        rprint(styled("[green]Created org:[/green] {} ({})", data["name"], data["id"]))


@organizations_app.command("update")
def organizations_update(
    ctx: typer.Context,
    org_id: str = typer.Argument(..., help="Organization ID"),
    name: str | None = typer.Option(None, help="Organization name"),
    logo_url: str | None = typer.Option(None, "--logo-url", help="Organization logo URL"),
    target_customers: str | None = typer.Option(
        None, "--target-customers", help="Who the organization sells to, as prose"
    ),
    target_locations: str | None = typer.Option(
        None,
        "--target-locations",
        help="Comma-separated ISO 3166-1 alpha-2 country codes. An empty string clears the list",
    ),
    icps_file: Path | None = typer.Option(
        None, "--icps-file", help="JSON file of ideal customer profiles; [] clears the list"
    ),
    comped: bool | None = typer.Option(
        None,
        "--comped/--no-comped",
        help="Set or clear the comped flag: a comped organization is never billed",
    ),
    prospect_emails_per_day: int | None = typer.Option(
        None,
        "--prospect-emails-per-day",
        min=0,
        help="Prospect emails one mailbox sends per UTC day. 0 stops every prospect email",
    ),
    clear_prospect_emails_per_day: bool = typer.Option(
        False,
        "--clear-prospect-emails-per-day",
        help="Return the prospect email cap to the platform default",
    ),
    json_output: bool = JSON_OPTION,
) -> None:
    """Update an existing organization."""
    set_json_mode(json_output)
    if prospect_emails_per_day is not None and clear_prospect_emails_per_day:
        raise typer.BadParameter(
            "Use --prospect-emails-per-day or --clear-prospect-emails-per-day, not both."
        )
    body = _build_body(
        name=name,
        logo_url=logo_url,
        target_customers=target_customers,
        is_comped=comped,
    )
    if target_locations is not None:
        body["target_locations"] = [
            code.strip().upper() for code in target_locations.split(",") if code.strip()
        ]

    if icps_file is not None:
        body["ideal_customer_profiles"] = _read_icps(icps_file)

    if prospect_emails_per_day is not None:
        body["prospect_emails_per_day"] = prospect_emails_per_day
    elif clear_prospect_emails_per_day:
        # An explicit null returns the organization to the platform default.
        body["prospect_emails_per_day"] = None

    if not body:
        rprint("[yellow]No fields to update.[/yellow]")
        raise typer.Exit(code=1)

    resp = _api_request("patch", f"{_ADMIN}/organizations/{org_id}", json=body)

    data = resp.json()
    if json_output:
        print_json(data)
    else:
        rprint(styled("[green]Updated org:[/green] {} ({})", data["name"], data["id"]))


@organizations_app.command("delete")
def organizations_delete(
    org_id: str = typer.Argument(..., help="Organization ID"),
    yes: bool = typer.Option(False, "--yes", "-y", help="Skip confirmation"),
) -> None:
    """Delete an organization."""
    if not should_skip_confirm(yes):
        typer.confirm(f"Delete organization {org_id}?", abort=True)

    _api_request("delete", f"{_ADMIN}/organizations/{org_id}")

    rprint(styled("[green]Deleted organization {}[/green]", org_id))


@organizations_app.command("members")
def organizations_members(
    ctx: typer.Context,
    org_id: str = typer.Argument(..., help="Organization ID"),
    page: int = typer.Option(1, help="Page number"),
    page_size: int = typer.Option(50, "--page-size", help="Page size"),
    json_output: bool = JSON_OPTION,
) -> None:
    """List members of an organization."""
    set_json_mode(json_output)
    resp = _api_request(
        "get",
        f"{_ADMIN}/organizations/{org_id}/members",
        params={"page": page, "page_size": page_size},
    )

    data = resp.json()
    if json_output:
        print_json(data)
        return

    print_table(
        data.get("members", []),
        [
            ("profile_id", "User ID"),
            ("email", "Email"),
            ("role", "Role"),
        ],
        title=f"Members ({data.get('total', '?')} total)",
    )


@organizations_app.command("add-member")
def organizations_add_member(
    ctx: typer.Context,
    org_id: str = typer.Argument(..., help="Organization ID"),
    user_id: str = typer.Option(..., "--user-id", help="User ID to add"),
    role: str | None = typer.Option(None, help="Member role"),
    json_output: bool = JSON_OPTION,
) -> None:
    """Add a member to an organization."""
    set_json_mode(json_output)
    body = _build_body(user_id=user_id, role=role)

    resp = _api_request("post", f"{_ADMIN}/organizations/{org_id}/members", json=body)

    data = resp.json()
    if json_output:
        print_json(data)
    else:
        rprint(styled("[green]Added user {} to organization {}[/green]", user_id, org_id))


@organizations_app.command("create-user")
def organizations_create_user(
    ctx: typer.Context,
    org_id: str = typer.Argument(..., help="Organization ID"),
    email: str = typer.Option(..., "--email", help="Email of the new user"),
    first_name: str = typer.Option(..., "--first-name", help="First name"),
    last_name: str = typer.Option(..., "--last-name", help="Last name"),
    role: str | None = typer.Option(None, help="Member role. The API uses member."),
    job_title: str | None = typer.Option(None, "--job-title", help="Job title"),
    send_email: bool = typer.Option(
        True, "--send-email/--no-send-email", help="Send the welcome email"
    ),
    return_link: bool = typer.Option(
        False,
        "--return-link",
        help="Print a set-password link (valid for one hour) and send no welcome email",
    ),
    json_output: bool = JSON_OPTION,
) -> None:
    """Create a user and add them to an active organization."""
    set_json_mode(json_output)
    # The API refuses send_email and return_link together. A second link makes
    # the emailed link invalid.
    body = _build_body(
        email=email,
        first_name=first_name,
        last_name=last_name,
        role=role,
        job_title=job_title,
        send_email=False if return_link else send_email,
        return_link=True if return_link else None,
    )

    resp = _api_request("post", f"{_ADMIN}/organizations/{org_id}/users", json=body)

    data = resp.json()
    if json_output:
        print_json(data)
    else:
        rprint(
            styled(
                "[green]Created user {} in organization {}[/green]",
                data.get("user_id"),
                org_id,
            )
        )
        if return_link:
            link = data.get("sign_in_link")
            if link:
                # Plain echo, so rich does not wrap the URL.
                typer.echo(link)
            else:
                rprint(
                    "[yellow]No sign-in link was generated. "
                    "Use ac admin users reset-password.[/yellow]"
                )


@organizations_app.command("update-member")
def organizations_update_member(
    ctx: typer.Context,
    org_id: str = typer.Argument(..., help="Organization ID"),
    user_id: str = typer.Argument(..., help="User ID"),
    role: str = typer.Option(..., help="New role"),
    json_output: bool = JSON_OPTION,
) -> None:
    """Update a member's role in an organization."""
    set_json_mode(json_output)
    resp = _api_request(
        "patch",
        f"{_ADMIN}/organizations/{org_id}/members/{user_id}",
        json={"role": role},
    )

    data = resp.json()
    if json_output:
        print_json(data)
    else:
        rprint(styled("[green]Updated member {} role to {}[/green]", user_id, role))


@organizations_app.command("remove-member")
def organizations_remove_member(
    org_id: str = typer.Argument(..., help="Organization ID"),
    user_id: str = typer.Argument(..., help="User ID"),
    yes: bool = typer.Option(False, "--yes", "-y", help="Skip confirmation"),
) -> None:
    """Remove a member from an organization."""
    if not should_skip_confirm(yes):
        typer.confirm(f"Remove user {user_id} from organization {org_id}?", abort=True)

    _api_request("delete", f"{_ADMIN}/organizations/{org_id}/members/{user_id}")

    rprint(styled("[green]Removed user {} from organization {}[/green]", user_id, org_id))


@organizations_app.command("transfer-ownership")
def organizations_transfer_ownership(
    org_id: str = typer.Argument(..., help="Organization ID"),
    new_owner_id: str = typer.Option(..., "--new-owner-id", help="New owner user ID"),
    yes: bool = typer.Option(False, "--yes", "-y", help="Skip confirmation"),
) -> None:
    """Transfer organization ownership."""
    if not should_skip_confirm(yes):
        typer.confirm(
            f"Transfer ownership of organization {org_id} to {new_owner_id}?",
            abort=True,
        )

    _api_request(
        "post",
        f"{_ADMIN}/organizations/{org_id}/transfer-ownership",
        json={"new_owner_id": new_owner_id},
    )

    rprint(
        styled(
            "[green]Transferred ownership of organization {} to {}[/green]", org_id, new_owner_id
        )
    )


@organizations_app.command("suspend")
def organizations_suspend(
    org_id: str = typer.Argument(..., help="Organization ID"),
    reason: str = typer.Option(
        ..., "--reason", help="Suspension reason (trial_expired | non_payment | misconduct)"
    ),
    yes: bool = typer.Option(False, "--yes", "-y", help="Skip confirmation"),
    json_output: bool = JSON_OPTION,
) -> None:
    """Suspend an organization (blocks all members except billing)."""
    set_json_mode(json_output)
    if not should_skip_confirm(yes):
        typer.confirm(f"Suspend organization {org_id}?", abort=True)

    resp = _api_request("post", f"{_ADMIN}/organizations/{org_id}/suspend", json={"reason": reason})

    data = resp.json()
    if json_output:
        print_json(data)
    else:
        rprint(styled("[green]Suspended organization {}[/green]", org_id))


@organizations_app.command("unsuspend")
def organizations_unsuspend(
    org_id: str = typer.Argument(..., help="Organization ID"),
    json_output: bool = JSON_OPTION,
) -> None:
    """Unsuspend an organization, restoring member access."""
    set_json_mode(json_output)
    resp = _api_request("post", f"{_ADMIN}/organizations/{org_id}/unsuspend")

    data = resp.json()
    if json_output:
        print_json(data)
    else:
        rprint(styled("[green]Unsuspended organization {}[/green]", org_id))
