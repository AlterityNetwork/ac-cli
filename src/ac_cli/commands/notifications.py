"""Notifications commands."""

from __future__ import annotations

import typer
from rich import print as rprint
from rich.pretty import Pretty

from ac_cli.commands._helpers import (
    JSON_OPTION,
    _api_request,
    set_json_mode,
    should_skip_confirm,
)
from ac_cli.formatting import print_json, print_table, styled

app = typer.Typer(help="In-app notifications")

_NOTIFICATIONS = "/api/v1/notifications"
_MAX_BULK_PREFERENCES = 100


@app.callback()
def notifications_callback(ctx: typer.Context) -> None:
    ctx.ensure_object(dict)


@app.command("list")
def notifications_list(
    ctx: typer.Context,
    limit: int = typer.Option(50, help="Max results"),
    offset: int = typer.Option(0, help="Offset"),
    unread_only: bool = typer.Option(False, "--unread-only", help="Only return unread"),
    json_output: bool = JSON_OPTION,
) -> None:
    """List notifications."""
    set_json_mode(json_output)
    params: dict = {"limit": limit, "offset": offset, "unread_only": unread_only}
    resp = _api_request("get", _NOTIFICATIONS, params=params)

    data = resp.json()
    if json_output:
        print_json(data)
        return

    items = data.get("data", []) if isinstance(data, dict) else data
    print_table(
        items,
        [
            ("type", "Type"),
            ("title", "Title"),
            ("is_read", "Read"),
            ("created_at", "Created"),
            ("id", "ID"),
        ],
        title=f"Notifications ({data.get('total', len(items)) if isinstance(data, dict) else len(items)} total)",
    )


@app.command("unread-count")
def notifications_unread_count(
    ctx: typer.Context,
    json_output: bool = JSON_OPTION,
) -> None:
    """Show unread notification count."""
    set_json_mode(json_output)
    resp = _api_request("get", f"{_NOTIFICATIONS}/unread-count")

    data = resp.json()
    if json_output:
        print_json(data)
    else:
        count = data.get("count", data) if isinstance(data, dict) else data
        rprint(styled("[bold]Unread:[/bold] {}", count))


@app.command("read")
def notifications_read(
    ctx: typer.Context,
    notification_id: str = typer.Argument(..., help="Notification ID"),
    json_output: bool = JSON_OPTION,
) -> None:
    """Mark a notification as read."""
    set_json_mode(json_output)
    _api_request("post", f"{_NOTIFICATIONS}/{notification_id}/read")

    if json_output:
        print_json({"ok": True, "id": notification_id, "action": "read"})
    else:
        rprint(styled("[green]Marked notification {} read[/green]", notification_id))


@app.command("read-all")
def notifications_read_all(
    ctx: typer.Context,
    json_output: bool = JSON_OPTION,
) -> None:
    """Mark all notifications as read."""
    set_json_mode(json_output)
    resp = _api_request("post", f"{_NOTIFICATIONS}/read-all")

    data = resp.json() if resp.content else {}
    if json_output:
        print_json(data or {"ok": True, "action": "read-all"})
    else:
        rprint("[green]Marked all notifications read[/green]")


@app.command("delete")
def notifications_delete(
    ctx: typer.Context,
    notification_id: str = typer.Argument(..., help="Notification ID"),
    yes: bool = typer.Option(False, "--yes", "-y", help="Skip confirmation"),
    json_output: bool = JSON_OPTION,
) -> None:
    """Delete a notification."""
    set_json_mode(json_output)
    if not should_skip_confirm(yes):
        typer.confirm(
            f"Delete notification {notification_id}?",
            abort=True,
        )
    _api_request("delete", f"{_NOTIFICATIONS}/{notification_id}")

    if json_output:
        print_json({"ok": True, "id": notification_id, "action": "delete"})
    else:
        rprint(styled("[green]Deleted notification {}[/green]", notification_id))


@app.command("preferences")
def notifications_preferences(
    ctx: typer.Context,
    json_output: bool = JSON_OPTION,
) -> None:
    """Get notification preferences."""
    set_json_mode(json_output)
    resp = _api_request("get", f"{_NOTIFICATIONS}/preferences")

    data = resp.json()
    if json_output:
        print_json(data)
        return

    items = data.get("preferences", data) if isinstance(data, dict) else data
    if isinstance(items, list):
        print_table(
            items,
            [("type", "Type"), ("channel", "Channel"), ("enabled", "Enabled")],
            title="Notification Preferences",
        )
    else:
        rprint(Pretty(items))


@app.command("set-preference")
def notifications_set_preference(
    ctx: typer.Context,
    type_: str = typer.Option(..., "--type", help="Notification type"),
    channel: str = typer.Option(..., "--channel", help="in_app or email"),
    enabled: bool = typer.Option(..., "--enabled/--disabled", help="Enable/disable channel"),
    json_output: bool = JSON_OPTION,
) -> None:
    """Set a notification preference (type+channel)."""
    set_json_mode(json_output)
    body = {"type": type_, "channel": channel, "enabled": enabled}
    resp = _api_request("put", f"{_NOTIFICATIONS}/preferences", json=body)

    if json_output:
        print_json(resp.json() if resp.content else {"ok": True})
    else:
        state = "enabled" if enabled else "disabled"
        rprint(styled("[green]Preference {}/{} {}[/green]", type_, channel, state))


@app.command("set-preferences")
def notifications_set_preferences(
    ctx: typer.Context,
    types: list[str] = typer.Option(..., "--type", help="Notification type (repeat for more)"),
    channels: list[str] = typer.Option(
        ["in_app", "email"],
        "--channel",
        help="in_app or email (repeat for both; default both)",
    ),
    enabled: bool = typer.Option(..., "--enabled/--disabled", help="Enable/disable channels"),
    json_output: bool = JSON_OPTION,
) -> None:
    """Set many notification preferences (types x channels) in one request."""
    set_json_mode(json_output)
    pairs = [
        {"type": type_, "channel": channel, "enabled": enabled}
        for type_ in dict.fromkeys(types)
        for channel in dict.fromkeys(channels)
    ]
    if len(pairs) > _MAX_BULK_PREFERENCES:
        raise typer.BadParameter(
            f"{len(pairs)} type and channel pairs is too many; the limit is "
            f"{_MAX_BULK_PREFERENCES} per request. Use fewer --type values."
        )
    body = {"preferences": pairs}
    resp = _api_request("put", f"{_NOTIFICATIONS}/preferences/bulk", json=body)

    if json_output:
        print_json(resp.json() if resp.content else {"ok": True})
    else:
        state = "enabled" if enabled else "disabled"
        rprint(styled("[green]{} preferences {}[/green]", len(body["preferences"]), state))


@app.command("reset-preferences")
def notifications_reset_preferences(
    ctx: typer.Context,
    yes: bool = typer.Option(False, "--yes", "-y", help="Skip confirmation"),
    json_output: bool = JSON_OPTION,
) -> None:
    """Reset all notification preferences to defaults (opt-in)."""
    set_json_mode(json_output)
    if not should_skip_confirm(yes):
        typer.confirm(
            "Reset all notification preferences to defaults?",
            abort=True,
        )
    _api_request("delete", f"{_NOTIFICATIONS}/preferences")
    if json_output:
        print_json({"ok": True, "action": "reset-preferences"})
    else:
        rprint("[green]Reset notification preferences[/green]")


@app.command("signals-settings")
def notifications_signals_settings(
    ctx: typer.Context,
    json_output: bool = JSON_OPTION,
) -> None:
    """Get your Signals notification settings: minimum score and saved searches."""
    set_json_mode(json_output)
    resp = _api_request("get", f"{_NOTIFICATIONS}/signals-settings")

    data = resp.json()
    if json_output:
        print_json(data)
        return
    _print_signals_settings(data)


@app.command("set-signals-settings")
def notifications_set_signals_settings(
    ctx: typer.Context,
    min_score: int | None = typer.Option(
        None,
        "--min-score",
        min=0,
        max=100,
        help="Lowest prospect score (0-100) that notifies you. 50 shows as 5/10.",
    ),
    mute_search: list[str] = typer.Option(
        [], "--mute-search", help="Saved search id to stop notifying on (repeatable)"
    ),
    unmute_search: list[str] = typer.Option(
        [], "--unmute-search", help="Saved search id to notify on again (repeatable)"
    ),
    json_output: bool = JSON_OPTION,
) -> None:
    """Set your Signals notification settings."""
    set_json_mode(json_output)
    body: dict[str, object] = {}
    if min_score is not None:
        body["min_score"] = min_score
    searches = [{"saved_search_id": s, "enabled": False} for s in mute_search] + [
        {"saved_search_id": s, "enabled": True} for s in unmute_search
    ]
    if searches:
        body["searches"] = searches
    if not body:
        rprint("[yellow]No fields to update.[/yellow]")
        raise typer.Exit(code=1)

    resp = _api_request("put", f"{_NOTIFICATIONS}/signals-settings", json=body)

    data = resp.json()
    if json_output:
        print_json(data)
        return
    _print_signals_settings(data)


def _print_signals_settings(data: dict) -> None:
    score = int(data.get("min_score", 0))
    # Half up, as the app rounds a prospect score for display.
    rprint(styled("Minimum score: {}/10 ({})", int(score / 10 + 0.5), score))
    print_table(
        data.get("searches", []),
        [("name", "Saved search"), ("saved_search_id", "ID"), ("enabled", "Notify")],
        title="Signals saved searches",
    )
