"""CRM lists commands."""

from __future__ import annotations

import typer
from rich import print as rprint

from ac_cli.commands._helpers import JSON_OPTION, _get_org_id, set_json_mode, should_skip_confirm
from ac_cli.commands.crm import _CRM, _api_request, _build_body
from ac_cli.formatting import print_detail, print_json, print_table, styled

lists_app = typer.Typer(help="List management operations")


@lists_app.command("list")
def lists_list(
    ctx: typer.Context,
    limit: int = typer.Option(100, help="Max results"),
    offset: int = typer.Option(0, help="Offset"),
    json_output: bool = JSON_OPTION,
) -> None:
    """List all CRM lists."""
    set_json_mode(json_output)
    resp = _api_request("get", f"{_CRM}/lists", params={"limit": limit, "offset": offset})

    data = resp.json()
    if json_output:
        print_json(data)
        return

    print_table(
        data.get("data", []),
        [
            ("name", "Name"),
            ("type", "Type"),
            ("member_count", "Members"),
            ("person_count", "People"),
            ("company_count", "Companies"),
            ("id", "ID"),
        ],
        title=f"Lists ({data.get('total', '?')} total)",
    )


@lists_app.command("get")
def lists_get(
    ctx: typer.Context,
    list_id: str = typer.Argument(..., help="List ID"),
    json_output: bool = JSON_OPTION,
) -> None:
    """Get a list by ID."""
    set_json_mode(json_output)
    resp = _api_request("get", f"{_CRM}/lists/{list_id}")

    data = resp.json()
    if json_output:
        print_json(data)
        return

    print_detail(
        data,
        [
            ("id", "ID"),
            ("name", "Name"),
            ("description", "Description"),
            ("type", "Type"),
            ("member_count", "Members"),
            ("person_count", "People"),
            ("company_count", "Companies"),
            ("relationship_type", "Relationship"),
            ("created_at", "Created"),
            ("updated_at", "Updated"),
        ],
    )


@lists_app.command("mark-relationship")
def lists_mark_relationship(
    ctx: typer.Context,
    list_id: str = typer.Argument(..., help="List ID"),
    relationship_type: str = typer.Option(
        ...,
        "--type",
        help="How you know the people: client, former_client, lost_pitch, "
        "partner, former_colleague, other",
    ),
    json_output: bool = JSON_OPTION,
) -> None:
    """Mark a list as a relationships list. Unmarked people on it take the type."""
    set_json_mode(json_output)
    resp = _api_request(
        "post",
        f"{_CRM}/lists/{list_id}/relationship",
        json={"relationship_type": relationship_type},
    )

    data = resp.json()
    if json_output:
        print_json(data)
    else:
        rprint(
            styled(
                "[green]Marked list {} as {}[/green] ({} people newly marked)",
                data["name"],
                data.get("relationship_type"),
                data.get("marked_people_count", 0),
            )
        )


@lists_app.command("unmark-relationship")
def lists_unmark_relationship(
    ctx: typer.Context,
    list_id: str = typer.Argument(..., help="List ID"),
    json_output: bool = JSON_OPTION,
) -> None:
    """Clear the relationship type of a list. People on it keep their marks."""
    set_json_mode(json_output)
    resp = _api_request("delete", f"{_CRM}/lists/{list_id}/relationship")

    data = resp.json()
    if json_output:
        print_json(data)
    else:
        rprint(styled("[green]Unmarked list {}[/green]", data["name"]))


@lists_app.command("create")
def lists_create(
    ctx: typer.Context,
    name: str = typer.Option(..., help="List name"),
    description: str | None = typer.Option(None, help="Description"),
    list_type: str = typer.Option("static", "--type", help="static or dynamic"),
    json_output: bool = JSON_OPTION,
) -> None:
    """Create a new list. Every list holds people and companies."""
    set_json_mode(json_output)
    body = _build_body(
        name=name,
        type=list_type,
        description=description,
    )

    body["organization_id"] = _get_org_id()

    resp = _api_request("post", f"{_CRM}/lists", json=body)

    data = resp.json()
    if json_output:
        print_json(data)
    else:
        rprint(styled("[green]Created list:[/green] {} ({})", data["name"], data["id"]))


@lists_app.command("update")
def lists_update(
    ctx: typer.Context,
    list_id: str = typer.Argument(..., help="List ID"),
    name: str | None = typer.Option(None, help="List name"),
    description: str | None = typer.Option(None, help="Description"),
    clear_description: bool = typer.Option(
        False, "--clear-description", help="Remove the description"
    ),
    list_type: str | None = typer.Option(None, "--type", help="static or dynamic"),
    json_output: bool = JSON_OPTION,
) -> None:
    """Update an existing list."""
    set_json_mode(json_output)
    if description is not None and clear_description:
        rprint("[red]Use --description or --clear-description, not both[/red]")
        raise typer.Exit(code=1)

    body = _build_body(
        name=name,
        description=description,
        type=list_type,
    )
    if clear_description:
        body["description"] = None

    if not body:
        rprint("[yellow]No fields to update.[/yellow]")
        raise typer.Exit(code=1)

    resp = _api_request("patch", f"{_CRM}/lists/{list_id}", json=body)

    data = resp.json()
    if json_output:
        print_json(data)
    else:
        rprint(styled("[green]Updated list:[/green] {} ({})", data["name"], data["id"]))


@lists_app.command("members")
def lists_members(
    ctx: typer.Context,
    list_id: str = typer.Argument(..., help="List ID"),
    limit: int = typer.Option(100, help="Max results"),
    offset: int = typer.Option(0, help="Offset"),
    member_type: str | None = typer.Option(
        None, "--member-type", help="person or company. Omit to list both kinds."
    ),
    include_company_details: bool = typer.Option(
        False,
        "--include-company-details",
        help="Add the company row. With --member-type person, the employer.",
    ),
    include_person_details: bool = typer.Option(
        False, "--include-person-details", help="Add the person row"
    ),
    json_output: bool = JSON_OPTION,
) -> None:
    """List members of a list. A list holds people and companies."""
    set_json_mode(json_output)
    if member_type is not None and member_type not in ("person", "company"):
        rprint("[red]--member-type must be 'person' or 'company'[/red]")
        raise typer.Exit(code=1)

    params: dict[str, str | int] = {"limit": limit, "offset": offset}
    if member_type is not None:
        params["member_type"] = member_type
    if include_company_details:
        params["include_company_details"] = "true"
    if include_person_details:
        params["include_person_details"] = "true"
    resp = _api_request("get", f"{_CRM}/lists/{list_id}/members", params=params)

    data = resp.json()
    if json_output:
        print_json(data)
        return

    print_table(
        data.get("data", []),
        [
            ("person_id", "Person ID"),
            ("company_id", "Company ID"),
            ("added_at", "Added At"),
            ("position", "Position"),
        ],
        title=f"Members ({data.get('total', '?')} total)",
    )


@lists_app.command("lists-for-member")
def lists_for_member(
    ctx: typer.Context,
    person_id: str | None = typer.Option(None, "--person-id", help="Person ID"),
    company_id: str | None = typer.Option(None, "--company-id", help="Company ID"),
    limit: int | None = typer.Option(
        None, "--limit", min=1, max=1000, help="Page size, 1 to 1000. Default: every row"
    ),
    offset: int = typer.Option(0, "--offset", min=0, help="Rows to skip"),
    json_output: bool = JSON_OPTION,
) -> None:
    """List CRM lists that contain the given person or company."""
    set_json_mode(json_output)
    if person_id:
        member_type, member_id = "person", person_id
    elif company_id:
        member_type, member_id = "company", company_id
    else:
        rprint("[red]Must specify --person-id or --company-id[/red]")
        raise typer.Exit(code=1)

    params: dict = {}
    if limit is not None:
        params["limit"] = limit
    if offset:
        params["offset"] = offset
    resp = _api_request("get", f"{_CRM}/members/{member_type}/{member_id}/lists", params=params)
    data = resp.json()
    if json_output:
        print_json(data)
        return

    print_table(
        data,
        [
            ("id", "ID"),
            ("name", "Name"),
            ("type", "Type"),
            ("member_type", "Member Type"),
        ],
        title=f"Lists for {member_type} {member_id} ({len(data)} total)",
    )


@lists_app.command("add-member")
def lists_add_member(
    ctx: typer.Context,
    list_id: str = typer.Argument(..., help="List ID"),
    person_id: str | None = typer.Option(None, "--person-id", help="Person ID"),
    company_id: str | None = typer.Option(None, "--company-id", help="Company ID"),
    json_output: bool = JSON_OPTION,
) -> None:
    """Add a member to a list."""
    set_json_mode(json_output)
    if not person_id and not company_id:
        rprint("[red]Must specify --person-id or --company-id[/red]")
        raise typer.Exit(code=1)

    body = _build_body(person_id=person_id, company_id=company_id)

    resp = _api_request("post", f"{_CRM}/lists/{list_id}/members", json=body)

    data = resp.json()
    if json_output:
        print_json(data)
    else:
        member_label = person_id or company_id
        rprint(styled("[green]Added {} to list {}[/green]", member_label, list_id))


@lists_app.command("remove-member")
def lists_remove_member(
    list_id: str = typer.Argument(..., help="List ID"),
    person_id: str | None = typer.Option(None, "--person-id", help="Person ID"),
    company_id: str | None = typer.Option(None, "--company-id", help="Company ID"),
    yes: bool = typer.Option(False, "--yes", "-y", help="Skip confirmation"),
    json_output: bool = JSON_OPTION,
) -> None:
    """Remove a member from a list."""
    set_json_mode(json_output)
    if person_id:
        member_type = "person"
        member_id = person_id
    elif company_id:
        member_type = "company"
        member_id = company_id
    else:
        rprint("[red]Must specify --person-id or --company-id[/red]")
        raise typer.Exit(code=1)

    if not should_skip_confirm(yes):
        typer.confirm(f"Remove {member_type} {member_id} from list {list_id}?", abort=True)

    _api_request("delete", f"{_CRM}/lists/{list_id}/members/{member_type}/{member_id}")

    if json_output:
        print_json(
            {
                "ok": True,
                "list_id": list_id,
                "member_type": member_type,
                "member_id": member_id,
                "action": "remove-member",
            }
        )
    else:
        rprint(styled("[green]Removed {} {} from list {}[/green]", member_type, member_id, list_id))


@lists_app.command("add-members")
def lists_add_members(
    list_id: str = typer.Argument(..., help="List ID"),
    member_type: str = typer.Option(..., "--member-type", help="person or company"),
    ids: str = typer.Option(..., "--ids", help="Comma-separated member IDs"),
    json_output: bool = JSON_OPTION,
) -> None:
    """Bulk-add members (person or company) to a list with server-side dedup."""
    set_json_mode(json_output)
    if member_type not in ("person", "company"):
        rprint("[red]--member-type must be 'person' or 'company'[/red]")
        raise typer.Exit(code=1)

    id_list = [i.strip() for i in ids.split(",") if i.strip()]
    if not id_list:
        rprint("[red]No IDs provided[/red]")
        raise typer.Exit(code=1)

    resp = _api_request(
        "post",
        f"{_CRM}/lists/{list_id}/members/bulk-add",
        json={"member_type": member_type, "member_ids": id_list},
    )
    body = resp.json() if resp.content else {}
    added = int(body.get("added_count", 0))
    duplicates = int(body.get("duplicate_count", 0))

    if json_output:
        print_json(
            {
                "ok": True,
                "list_id": list_id,
                "member_type": member_type,
                "member_ids": id_list,
                "added_count": added,
                "duplicate_count": duplicates,
                "action": "add-members",
            }
        )
        return

    if duplicates:
        rprint(
            styled(
                "[green]Added {} {}(s) to list {}[/green] [dim]({} already on the list)[/dim]",
                added,
                member_type,
                list_id,
                duplicates,
            )
        )
    else:
        rprint(styled("[green]Added {} {}(s) to list {}[/green]", added, member_type, list_id))


@lists_app.command("bulk-remove-members")
def lists_bulk_remove_members(
    list_id: str = typer.Argument(..., help="List ID"),
    member_type: str = typer.Option(..., "--member-type", help="person or company"),
    ids: str = typer.Option(..., "--ids", help="Comma-separated member IDs"),
    yes: bool = typer.Option(False, "--yes", "-y", help="Skip confirmation"),
    json_output: bool = JSON_OPTION,
) -> None:
    """Bulk remove members (person or company) from a list."""
    set_json_mode(json_output)
    if member_type not in ("person", "company"):
        rprint("[red]--member-type must be 'person' or 'company'[/red]")
        raise typer.Exit(code=1)

    id_list = [i.strip() for i in ids.split(",") if i.strip()]
    if not id_list:
        rprint("[red]No IDs provided[/red]")
        raise typer.Exit(code=1)

    if not should_skip_confirm(yes):
        typer.confirm(f"Remove {len(id_list)} {member_type}(s) from list {list_id}?", abort=True)

    resp = _api_request(
        "post",
        f"{_CRM}/lists/{list_id}/members/bulk-remove",
        json={"member_type": member_type, "member_ids": id_list},
    )
    # An id that is not on the list removes nothing, so report the server count.
    removed = int((resp.json() if resp.content else {}).get("removed_count", 0))

    if json_output:
        print_json(
            {
                "ok": True,
                "list_id": list_id,
                "member_type": member_type,
                "member_ids": id_list,
                "count": removed,
                "requested_count": len(id_list),
                "action": "bulk-remove-members",
            }
        )
    elif removed == len(id_list):
        rprint(
            styled("[green]Removed {} {}(s) from list {}[/green]", removed, member_type, list_id)
        )
    else:
        rprint(
            styled(
                "[green]Removed {} of {} {}(s) from list {}[/green]",
                removed,
                len(id_list),
                member_type,
                list_id,
            )
        )


@lists_app.command("bulk-move-members")
def lists_bulk_move_members(
    list_id: str = typer.Argument(..., help="Source list ID"),
    target_list_id: str = typer.Option(..., "--target-list-id", help="Destination list ID"),
    member_type: str = typer.Option(..., "--member-type", help="person or company"),
    ids: str = typer.Option(..., "--ids", help="Comma-separated member IDs"),
    yes: bool = typer.Option(False, "--yes", "-y", help="Skip confirmation"),
    json_output: bool = JSON_OPTION,
) -> None:
    """Move members (person or company) from one list to another.

    Adds to the target with server-side dedup, then removes from the source.
    Members already on the target are reported as duplicates and still
    removed from the source.
    """
    set_json_mode(json_output)
    if member_type not in ("person", "company"):
        rprint("[red]--member-type must be 'person' or 'company'[/red]")
        raise typer.Exit(code=1)

    id_list = [i.strip() for i in ids.split(",") if i.strip()]
    if not id_list:
        rprint("[red]No IDs provided[/red]")
        raise typer.Exit(code=1)

    if not should_skip_confirm(yes):
        typer.confirm(
            f"Move {len(id_list)} {member_type}(s) from list {list_id} to list {target_list_id}?",
            abort=True,
        )

    resp = _api_request(
        "post",
        f"{_CRM}/lists/{list_id}/members/bulk-move",
        json={
            "target_list_id": target_list_id,
            "member_type": member_type,
            "member_ids": id_list,
        },
    )
    body = resp.json() if resp.content else {}
    moved = int(body.get("moved_count", 0))
    duplicates = int(body.get("duplicate_count", 0))

    if json_output:
        print_json(
            {
                "ok": True,
                "list_id": list_id,
                "target_list_id": target_list_id,
                "member_type": member_type,
                "member_ids": id_list,
                "moved_count": moved,
                "duplicate_count": duplicates,
                "action": "bulk-move-members",
            }
        )
        return

    if duplicates:
        rprint(
            styled(
                "[green]Moved {} {}(s) from list {} to list {}[/green] [dim]({} already on the target, removed from source)[/dim]",
                moved,
                member_type,
                list_id,
                target_list_id,
                duplicates,
            )
        )
    else:
        rprint(
            styled(
                "[green]Moved {} {}(s) from list {} to list {}[/green]",
                moved,
                member_type,
                list_id,
                target_list_id,
            )
        )


@lists_app.command("delete")
def lists_delete(
    list_id: str = typer.Argument(..., help="List ID"),
    yes: bool = typer.Option(False, "--yes", "-y", help="Skip confirmation"),
    json_output: bool = JSON_OPTION,
) -> None:
    """Delete a list."""
    set_json_mode(json_output)
    if not should_skip_confirm(yes):
        typer.confirm(f"Delete list {list_id}?", abort=True)

    _api_request("delete", f"{_CRM}/lists/{list_id}")

    if json_output:
        print_json({"ok": True, "id": list_id, "action": "delete"})
    else:
        rprint(styled("[green]Deleted list {}[/green]", list_id))
