"""CRM history command: activities, emails and signals in one list."""

from __future__ import annotations

import typer
from rich import print as rprint

from ac_cli.commands._helpers import JSON_OPTION, set_json_mode
from ac_cli.commands.crm import _CRM, _api_request
from ac_cli.formatting import print_json, print_table


def history(
    ctx: typer.Context,
    company_id: str | None = typer.Option(None, "--company", help="Company ID"),
    person_id: str | None = typer.Option(None, "--person", help="Person ID"),
    limit: int = typer.Option(50, help="Max results"),
    offset: int = typer.Option(0, help="Offset"),
    json_output: bool = JSON_OPTION,
) -> None:
    """Show the history of a company or a person, newest first.

    Lists activities, emails and signals together. Give exactly one of
    --company and --person.
    """
    set_json_mode(json_output)
    if bool(company_id) == bool(person_id):
        rprint("[red]Error:[/red] give exactly one of --company and --person")
        raise typer.Exit(code=2)

    params: dict = {"limit": limit, "offset": offset}
    if company_id:
        params["company_id"] = company_id
    else:
        params["person_id"] = person_id
    resp = _api_request("get", f"{_CRM}/history", params=params)

    data = resp.json()
    if json_output:
        print_json(data)
        return

    print_table(
        data.get("data", []),
        [
            ("occurred_at", "When"),
            ("kind", "Kind"),
            ("title", "Title"),
            ("id", "ID"),
        ],
        title=f"History ({data.get('total', '?')} total)",
    )
