"""Workflow commands: runs, presets, csv-parse, csv-parse-people, csv-check."""

from __future__ import annotations

from pathlib import Path

import httpx
import typer
from rich import print as rprint

from ac_cli.client import get_api_client
from ac_cli.commands._helpers import (
    JSON_OPTION,
    _api_request,  # noqa: F401
    _build_body,  # noqa: F401
    _handle_connection_error,
    _handle_error,
    refuse_local,
    set_json_mode,
    upload_mapping,
)
from ac_cli.formatting import print_json, print_table, styled

app = typer.Typer(help="Workflow commands")

_WORKFLOWS = "/api/v1/workflows"


@app.callback()
def workflows_callback(ctx: typer.Context) -> None:
    ctx.ensure_object(dict)


# -- Standalone commands -------------------------------------------------------


def _csv_path(file: str) -> Path:
    """Checks that the file exists and is a .csv, and answers its Path."""
    path = Path(file)
    if not path.exists():
        rprint(styled("[red]File not found:[/red] {}", file))
        raise typer.Exit(code=1)

    if not path.suffix.lower() == ".csv":
        rprint("[red]File must be a .csv file[/red]")
        raise typer.Exit(code=1)
    return path


def _print_upload(data: dict) -> None:
    """Prints the upload id, the columns and the row counts of a parse answer."""
    if data.get("upload_id"):
        rprint(styled("[bold]Upload:[/bold] {}", data["upload_id"]))
    elif "upload_id" in data:
        rprint("[yellow]The file was not stored, so it cannot start a run. Try again.[/yellow]")
    print_table(
        [{**c, "samples": ", ".join(c.get("samples") or [])} for c in data.get("columns") or []],
        [("header", "Column"), ("samples", "Samples"), ("use_as", "Use as")],
        title="Columns",
    )
    _print_counts(data)


def _print_counts(data: dict) -> None:
    counts = data.get("counts") or {}
    rprint(
        styled(
            "Ready: {}  Repeats: {}  Skipped: {}",
            counts.get("ready", 0),
            counts.get("repeats", 0),
            counts.get("skipped", 0),
        )
    )
    skipped = data.get("skipped_rows") or []
    if skipped:
        rprint(styled("Skipped rows: {}", ", ".join(str(n) for n in skipped)))


@app.command("csv-check")
def csv_check(
    ctx: typer.Context,
    upload_id: str = typer.Option(..., "--upload-id", help="Upload id from csv-parse"),
    kind: str = typer.Option(..., "--kind", help="companies or people"),
    map_: list[str] = typer.Option(
        None, "--map", help="Column to target as 'Header=target'. Repeat for each column."
    ),
    skip: list[str] = typer.Option(None, "--skip", help="Header to leave unused. Repeatable."),
    json_output: bool = JSON_OPTION,
) -> None:
    """Count the ready, repeated and skipped rows a column mapping gives."""
    set_json_mode(json_output)
    if kind not in ("companies", "people"):
        refuse_local("--kind must be companies or people")
    body = {"upload_id": upload_id, "kind": kind, "mapping": upload_mapping(map_, skip)}
    data = _api_request("post", f"{_WORKFLOWS}/csv/check", json=body).json()
    if json_output:
        print_json(data)
        return
    rprint(
        styled(
            "[bold]Checked {} rows[/bold] (truncated: {})",
            data.get("total_rows", 0),
            data.get("truncated", False),
        )
    )
    _print_counts(data)


@app.command("csv-parse")
def csv_parse(
    ctx: typer.Context,
    file: str = typer.Argument(..., help="Path to CSV file"),
    json_output: bool = JSON_OPTION,
) -> None:
    """Parse a CSV file into structured company data."""
    set_json_mode(json_output)
    path = _csv_path(file)
    # Multipart file upload — _api_request supports files= kwarg
    with open(path, "rb") as f:
        with get_api_client() as client:
            try:
                resp = client.post(
                    f"{_WORKFLOWS}/csv/parse-companies",
                    files={"file": (path.name, f, "text/csv")},
                )
                resp.raise_for_status()
            except httpx.HTTPStatusError as exc:
                _handle_error(exc)
            except httpx.HTTPError as exc:
                _handle_connection_error(exc)

    data = resp.json()
    if json_output:
        print_json(data)
        return

    companies = data.get("companies", [])
    rprint(
        styled(
            "\n[bold]Parsed {} rows[/bold] (truncated: {})\n",
            data.get("total_rows", 0),
            data.get("truncated", False),
        )
    )
    print_table(
        companies,
        [
            ("name", "Name"),
            ("website", "Website"),
            ("industry", "Industry"),
            ("location", "Location"),
            ("employee_count", "Employees"),
            ("source_type", "Source"),
        ],
        title=f"Parsed Companies ({len(companies)})",
    )
    _print_upload(data)


@app.command("csv-parse-people")
def csv_parse_people(
    ctx: typer.Context,
    file: str = typer.Argument(..., help="Path to a contacts CSV file"),
    json_output: bool = JSON_OPTION,
) -> None:
    """Parse a contacts CSV file into people rows; the API refuses a company file."""
    set_json_mode(json_output)
    path = _csv_path(file)
    with open(path, "rb") as f:
        with get_api_client() as client:
            try:
                resp = client.post(
                    f"{_WORKFLOWS}/csv/parse-people",
                    files={"file": (path.name, f, "text/csv")},
                )
                resp.raise_for_status()
            except httpx.HTTPStatusError as exc:
                _handle_error(exc)
            except httpx.HTTPError as exc:
                _handle_connection_error(exc)

    data = resp.json()
    if json_output:
        print_json(data)
        return

    people = data.get("people", [])
    rprint(
        styled(
            "\n[bold]Parsed {} rows[/bold] (truncated: {})\n",
            data.get("total_rows", 0),
            data.get("truncated", False),
        )
    )
    print_table(
        people,
        [
            ("row", "Row"),
            ("full_name", "Name"),
            ("email", "Email"),
            ("title", "Title"),
            ("company_name", "Company"),
            ("domain", "Domain"),
            ("linkedin_url", "LinkedIn"),
        ],
        title=f"Parsed People ({len(people)})",
    )
    _print_upload(data)


# -- Register sub-command groups from submodules ------------------------------

from ac_cli.commands.workflows.presets import presets_app  # noqa: E402
from ac_cli.commands.workflows.run_companies import run_companies_app  # noqa: E402
from ac_cli.commands.workflows.run_people import run_people_app  # noqa: E402
from ac_cli.commands.workflows.runs import runs_app  # noqa: E402

app.add_typer(runs_app, name="runs")
app.add_typer(presets_app, name="presets")
app.add_typer(run_companies_app, name="run-companies")
app.add_typer(run_people_app, name="run-people")
