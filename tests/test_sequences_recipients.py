"""Tests for sequences recipients commands."""

import json
import re

import httpx
import pytest


def _add_response(added=None, already_active=None, requires_confirmation=None):
    """Structured POST /recipients response body (ENG-1188)."""
    return {
        "added": added or [],
        "already_active": already_active or [],
        "requires_confirmation": requires_confirmation or [],
    }


SAMPLE_RECIPIENT = {
    "id": "r1",
    "sequence_id": "seq-1",
    "recipient_name": "Jane Doe",
    "recipient_email": "jane@example.com",
    "status": "active",
    "current_step": 1,
}


def test_recipients_list(invoke, mock_api):
    mock_api.get("/api/v1/sequences/sequences/seq-1/recipients").respond(
        200, json=[SAMPLE_RECIPIENT]
    )
    result = invoke(["sequences", "recipients", "list", "seq-1"])
    assert result.exit_code == 0
    assert "Jane Doe" in result.output


def test_recipients_list_json(invoke, mock_api):
    mock_api.get("/api/v1/sequences/sequences/seq-1/recipients").respond(
        200, json=[SAMPLE_RECIPIENT]
    )
    result = invoke(["sequences", "recipients", "list", "seq-1", "--json"])
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed[0]["recipient_email"] == "jane@example.com"


def test_recipients_list_with_filters(invoke, mock_api):
    mock_api.get("/api/v1/sequences/sequences/seq-1/recipients").respond(200, json=[])
    result = invoke(
        ["sequences", "recipients", "list", "seq-1", "--status", "active", "--step-id", "step-1"]
    )
    assert result.exit_code == 0


def test_recipients_add_with_prospect_ids(invoke, mock_api):
    """Add recipients using --prospect-ids flag."""
    mock_api.post("/api/v1/sequences/sequences/seq-1/recipients").respond(
        201,
        json=_add_response(
            added=[{"id": "rec-1", "prospect_id": "p1"}, {"id": "rec-2", "prospect_id": "p2"}]
        ),
    )
    result = invoke(["sequences", "recipients", "add", "seq-1", "--prospect-ids", "p1,p2"])
    assert result.exit_code == 0
    assert "Added 2 recipient" in result.output


def test_recipients_add_with_crm_list(invoke, mock_api):
    """Add recipients using --crm-list-id flag."""
    mock_api.post("/api/v1/sequences/sequences/seq-1/recipients").respond(
        201, json=_add_response(added=[{"id": "rec-1", "prospect_id": "p1"}])
    )
    result = invoke(["sequences", "recipients", "add", "seq-1", "--crm-list-id", "list-123"])
    assert result.exit_code == 0
    assert "Added 1 recipient" in result.output


def test_recipients_add_json(invoke, mock_api):
    mock_api.post("/api/v1/sequences/sequences/seq-1/recipients").respond(
        201, json=_add_response(added=[{"id": "rec-1", "prospect_id": "p1"}])
    )
    result = invoke(["sequences", "recipients", "add", "seq-1", "--prospect-ids", "p1", "--json"])
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["added"][0]["id"] == "rec-1"
    assert parsed["requires_confirmation"] == []


def test_recipients_add_raw_source(invoke, mock_api):
    """Raw --source JSON still works for advanced usage."""
    mock_api.post("/api/v1/sequences/sequences/seq-1/recipients").respond(
        201, json=_add_response(added=[{"id": "rec-1", "prospect_id": "p1"}])
    )
    source = json.dumps({"type": "explicit", "prospect_ids": ["p1"]})
    result = invoke(["sequences", "recipients", "add", "seq-1", "--source", source])
    assert result.exit_code == 0


def test_recipients_add_invalid_json(invoke, mock_api):
    result = invoke(["sequences", "recipients", "add", "seq-1", "--source", "not json"])
    assert result.exit_code == 1
    assert "Invalid JSON" in result.output


def test_recipients_add_no_source(invoke, mock_api):
    """Error when no source is provided."""
    result = invoke(["sequences", "recipients", "add", "seq-1"])
    assert result.exit_code == 1


def test_recipients_add_partial_already_active(invoke, mock_api):
    """Some already active: added counted, already-active reported as skipped."""
    mock_api.post("/api/v1/sequences/sequences/seq-1/recipients").respond(
        201,
        json=_add_response(
            added=[{"id": "rec-1", "prospect_id": "p3", "status": "active"}],
            already_active=["p1", "p2"],
        ),
    )
    result = invoke(["sequences", "recipients", "add", "seq-1", "--prospect-ids", "p1,p2,p3"])
    assert result.exit_code == 0
    assert "Added 1 recipient" in result.output
    assert "2 already enrolled" in result.output


def test_recipients_add_422_error(invoke, mock_api):
    """API returns 422 validation error -> exit code 2."""
    mock_api.post("/api/v1/sequences/sequences/seq-1/recipients").respond(
        422, json={"detail": "The request contains invalid data."}
    )
    result = invoke(["sequences", "recipients", "add", "seq-1", "--prospect-ids", "p1"])
    assert result.exit_code == 2


def test_recipients_add_all_already_active(invoke, mock_api):
    """All already active -> info 'already enrolled', never a green 'Added'."""
    mock_api.post("/api/v1/sequences/sequences/seq-1/recipients").respond(
        201, json=_add_response(already_active=["p1", "p2"])
    )
    result = invoke(["sequences", "recipients", "add", "seq-1", "--prospect-ids", "p1,p2"])
    assert result.exit_code == 0
    assert "2 already enrolled" in result.output
    assert "Added" not in result.output


def test_recipients_add_json_structured_passthrough(invoke, mock_api):
    """JSON output returns the structured body as-is."""
    mock_api.post("/api/v1/sequences/sequences/seq-1/recipients").respond(
        201,
        json=_add_response(
            requires_confirmation=[
                {"prospect_id": "p1", "full_name": "Ada", "previous_status": "removed"}
            ]
        ),
    )
    result = invoke(["sequences", "recipients", "add", "seq-1", "--prospect-ids", "p1", "--json"])
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["requires_confirmation"][0]["previous_status"] == "removed"


def test_recipients_add_previously_enrolled_declined(invoke, mock_api):
    """ENG-1188: previously-enrolled prospect warns; declining makes no re-call."""
    route = mock_api.post("/api/v1/sequences/sequences/seq-1/recipients").respond(
        201,
        json=_add_response(
            requires_confirmation=[
                {"prospect_id": "p1", "full_name": "Ada Lovelace", "previous_status": "removed"}
            ]
        ),
    )
    result = invoke(
        ["sequences", "recipients", "add", "seq-1", "--prospect-ids", "p1"], input="n\n"
    )
    assert result.exit_code == 0
    assert "previously in this sequence" in result.output
    assert "--reenroll" in result.output
    assert route.call_count == 1  # no re-enrol re-call


def test_recipients_add_previously_enrolled_confirmed(invoke, mock_api):
    """Confirming the prompt re-calls with reenroll=true and reports the add."""
    mock_api.post("/api/v1/sequences/sequences/seq-1/recipients").mock(
        side_effect=[
            httpx.Response(
                201,
                json=_add_response(
                    requires_confirmation=[
                        {
                            "prospect_id": "p1",
                            "full_name": "Ada Lovelace",
                            "previous_status": "removed",
                        }
                    ]
                ),
            ),
            httpx.Response(201, json=_add_response(added=[{"id": "rec-1", "prospect_id": "p1"}])),
        ]
    )
    result = invoke(
        ["sequences", "recipients", "add", "seq-1", "--prospect-ids", "p1"], input="y\n"
    )
    assert result.exit_code == 0
    assert "Added 1 recipient" in result.output


def test_recipients_add_reenroll_flag_sends_reenroll(invoke, mock_api):
    """--reenroll reactivates directly on the first call (no prompt)."""
    route = mock_api.post("/api/v1/sequences/sequences/seq-1/recipients").respond(
        201, json=_add_response(added=[{"id": "rec-1", "prospect_id": "p1"}])
    )
    result = invoke(
        ["sequences", "recipients", "add", "seq-1", "--prospect-ids", "p1", "--reenroll"]
    )
    assert result.exit_code == 0
    assert "Added 1 recipient" in result.output
    assert route.call_count == 1
    body = json.loads(route.calls.last.request.content)
    assert body["reenroll"] is True


def test_recipients_remove_with_yes(invoke, mock_api):
    mock_api.delete("/api/v1/sequences/sequences/seq-1/recipients/r1").respond(204)
    result = invoke(["sequences", "recipients", "remove", "seq-1", "r1", "--yes"])
    assert result.exit_code == 0
    assert "Removed" in result.output


def test_recipients_remove_aborted(invoke, mock_api):
    result = invoke(["sequences", "recipients", "remove", "seq-1", "r1"], input="n\n")
    assert result.exit_code == 1
    assert "Aborted" in result.output


HISTORY = {
    "recipient_id": "rec-1",
    "steps": [
        {
            "step_id": "s1",
            "step_order": 1,
            "type": "message",
            "status": "sent",
            "subject": "One gap at Nuveau",
            "awaiting_approval_count": 0,
        },
        {"step_id": "s2", "step_order": 2, "type": "delay", "status": "upcoming"},
        {
            "step_id": "s5",
            "step_order": 5,
            "type": "task",
            "status": "sent",
            "connection_status": "not_accepted",
        },
        {
            "step_id": "s4",
            "step_order": 4,
            "type": "task",
            "status": "skipped",
            "skip_reason": "No phone number",
        },
        {
            "step_id": "s6",
            "step_order": 6,
            "type": "task",
            "status": "task_created",
            "task_done": False,
            "task_completed_at": None,
        },
        {
            "step_id": "s3",
            "step_order": 3,
            "type": "message",
            "status": "draft_generated",
            "awaiting_approval_count": 8,
        },
    ],
    "messages": [
        {
            "id": "c1",
            "direction": "outbound",
            "subject": "One gap at Nuveau",
            "communication_date": "2026-09-20T10:00:00Z",
        },
        {
            "id": "c2",
            "direction": "inbound",
            "subject": "Re: One gap at Nuveau",
            "communication_date": "2026-09-21T09:00:00Z",
        },
        {
            "id": "c3",
            "direction": "outbound",
            "subject": None,
            "communication_date": "2026-09-22T09:00:00Z",
            "channel": "linkedin",
        },
    ],
    "tasks": [
        {
            "id": "rs-4",
            "step_id": "s4",
            "activity_id": None,
            "activity_type": None,
            "title": None,
            "outcome": None,
            "suggested_message": None,
            "completed_at": "2026-09-19T09:00:00Z",
        },
        {
            "id": "rs-5",
            "step_id": "s5",
            "activity_id": "a1",
            "activity_type": "call",
            "title": "Call Jonah",
            "outcome": "Left a voicemail",
            "suggested_message": "Hi Jonah, a quick call.",
            "completed_at": "2026-09-24T09:00:00Z",
        },
    ],
}


def test_recipients_history(monkeypatch, invoke, mock_api):
    # The Steps table has nine columns. At 80 columns a cell folds over two
    # lines, so a word test fails. Pin a width that holds each cell on one line.
    monkeypatch.setenv("COLUMNS", "200")
    mock_api.get("/api/v1/sequences/sequences/seq-1/recipients/rec-1/history").respond(
        200, json=HISTORY
    )
    result = invoke(["sequences", "recipients", "history", "seq-1", "rec-1"])
    assert result.exit_code == 0
    assert "One gap at Nuveau" in result.output
    assert "upcoming" in result.output
    assert "Waiting" in result.output
    assert "Reason" in result.output
    assert "8" in result.output
    assert "Re: One gap at Nuveau" in result.output
    assert "Channel" in result.output
    assert "linkedin" in result.output
    assert "Connection" in result.output
    assert "Task done" in result.output
    assert "False" in result.output
    assert "Tasks (2)" in result.output
    assert "call" in result.output
    assert "Call Jonah" in result.output
    assert "Left a voicemail" in result.output


def test_recipients_history_without_tasks(invoke, mock_api):
    """A response from an API that sends no tasks prints an empty Tasks table."""
    data = {key: value for key, value in HISTORY.items() if key != "tasks"}
    mock_api.get("/api/v1/sequences/sequences/seq-1/recipients/rec-1/history").respond(
        200, json=data
    )
    result = invoke(["sequences", "recipients", "history", "seq-1", "rec-1"])
    assert result.exit_code == 0
    assert "Tasks (0)" in result.output


def test_recipients_history_json(invoke, mock_api):
    mock_api.get("/api/v1/sequences/sequences/seq-1/recipients/rec-1/history").respond(
        200, json=HISTORY
    )
    result = invoke(["sequences", "recipients", "history", "seq-1", "rec-1", "--json"])
    assert result.exit_code == 0
    assert json.loads(result.output)["messages"][1]["direction"] == "inbound"


def test_recipients_history_tasks_name_the_step_by_its_order(invoke, mock_api):
    """The Steps table shows the step order, so the Tasks table does too."""
    step_id = "9b1c2d3e-0000-4000-8000-000000000042"
    data = {
        "recipient_id": "rec-1",
        "steps": [{"step_id": step_id, "step_order": 6, "type": "task", "status": "task_created"}],
        "messages": [],
        "tasks": [
            {
                "id": "rs-6",
                "step_id": step_id,
                "activity_type": "call",
                "title": "Call Jonah",
                "outcome": None,
                "completed_at": "2026-09-24T09:00:00Z",
            }
        ],
    }
    mock_api.get("/api/v1/sequences/sequences/seq-1/recipients/rec-1/history").respond(
        200, json=data
    )
    result = invoke(["sequences", "recipients", "history", "seq-1", "rec-1"])
    assert result.exit_code == 0
    tasks_table = result.output.split("Tasks (1)", 1)[1]
    assert "9b1c2d3e" not in tasks_table
    assert "│ 6 " in tasks_table or "│ 6" in tasks_table


def test_recipients_list_pages_with_limit_and_offset(invoke, mock_api):
    """ENG-3050: the API answers one page when the CLI names it."""
    route = mock_api.get("/api/v1/sequences/sequences/seq-1/recipients").respond(200, json=[])
    result = invoke(
        ["sequences", "recipients", "list", "seq-1", "--limit", "50", "--offset", "100"]
    )
    assert result.exit_code == 0
    params = route.calls.last.request.url.params
    assert params["limit"] == "50"
    assert params["offset"] == "100"


def test_recipients_list_sends_no_limit_by_default(invoke, mock_api):
    """With no --limit the API answers every recipient."""
    route = mock_api.get("/api/v1/sequences/sequences/seq-1/recipients").respond(200, json=[])
    result = invoke(["sequences", "recipients", "list", "seq-1"])
    assert result.exit_code == 0
    assert "limit" not in route.calls.last.request.url.params


def test_recipients_list_sends_an_offset_without_a_limit(invoke, mock_api):
    """The API skips the first rows and answers the rest."""
    route = mock_api.get("/api/v1/sequences/sequences/seq-1/recipients").respond(200, json=[])
    result = invoke(["sequences", "recipients", "list", "seq-1", "--offset", "500"])
    assert result.exit_code == 0
    params = route.calls.last.request.url.params
    assert params["offset"] == "500"
    assert "limit" not in params


_ADD_URL = "/api/v1/sequences/sequences/seq-1/recipients"


def _signals_row(outcome="added", **extra):
    row = {
        "prospect_id": "p1",
        "prospect_person_id": "pp1",
        "signal_id": None,
        "crm_person_id": "crm-1",
        "full_name": "Alex Ward",
        "outcome": outcome,
        "reason": None,
    }
    row.update(extra)
    return row


def _signals_response(*rows, added=None):
    body = _add_response(added=added)
    body["signals"] = list(rows)
    return body


def _sent(route, index=0):
    return json.loads(route.calls[index].request.content)


def test_recipients_add_signals_options_build_one_item_per_prospect(invoke, mock_api):
    """Bare prospects, person pairs and named pairs make one item per prospect."""
    route = mock_api.post(_ADD_URL).respond(201, json=_signals_response(_signals_row()))
    result = invoke(
        [
            "sequences",
            "recipients",
            "add",
            "seq-1",
            "--signals-prospect",
            "p1",
            "--signals-person",
            "p2:pp2",
            "--signals-person",
            "p2:pp3",
            "--signals-named",
            "p2:sig1",
            "--yes",
        ]
    )
    assert result.exit_code == 0, result.output
    assert len(route.calls) == 1
    assert _sent(route) == {
        "source": {
            "type": "signals",
            "items": [
                {"prospect_id": "p1"},
                {"prospect_id": "p2", "person_ids": ["pp2", "pp3"], "named_signal_ids": ["sig1"]},
            ],
        },
        "reenroll": False,
    }


def test_recipients_add_signals_table_has_one_row_per_person(invoke, mock_api, table_column):
    mock_api.post(_ADD_URL).respond(
        201,
        json=_signals_response(
            _signals_row(),
            _signals_row(
                "requires_confirmation",
                full_name="Josh Lee",
                reason="This person was in the sequence before (status: removed).",
            ),
        ),
    )
    result = invoke(
        ["sequences", "recipients", "add", "seq-1", "--signals-person", "p1:pp1", "--yes"]
    )
    assert result.exit_code == 0, result.output
    assert "Alex Ward" in table_column(result.output, 0)
    assert "requires_confirmation" in table_column(result.output, 1)
    assert "--reenroll" in result.output


def test_recipients_add_signals_json_prints_the_answer(invoke, mock_api):
    body = _signals_response(_signals_row())
    mock_api.post(_ADD_URL).respond(201, json=body)
    result = invoke(
        ["sequences", "recipients", "add", "seq-1", "--signals-prospect", "p1", "--json", "--yes"]
    )
    assert result.exit_code == 0, result.output
    assert json.loads(result.output) == body


def test_recipients_add_signals_never_reenrols_under_ac_yes(invoke, mock_api, monkeypatch):
    """AC_YES skips the save prompt, and a previous recipient is not added again."""
    monkeypatch.setenv("AC_YES", "1")
    route = mock_api.post(_ADD_URL).respond(
        200, json=_signals_response(_signals_row("requires_confirmation", reason="before"))
    )
    for extra in ([], ["--json"]):
        result = invoke(
            ["sequences", "recipients", "add", "seq-1", "--signals-prospect", "p1", *extra]
        )
        assert result.exit_code == 0, result.output
    assert len(route.calls) == 2
    assert all(_sent(route, i)["reenroll"] is False for i in range(2))


def test_recipients_add_signals_source_json_never_reenrols(invoke, mock_api, monkeypatch):
    """A raw --source of type signals takes the same one-request path."""
    monkeypatch.setenv("AC_YES", "1")
    route = mock_api.post(_ADD_URL).respond(
        200, json=_signals_response(_signals_row("requires_confirmation", reason="before"))
    )
    source = json.dumps({"type": "signals", "items": [{"prospect_id": "p1"}]})
    result = invoke(["sequences", "recipients", "add", "seq-1", "--source", source])
    assert result.exit_code == 0, result.output
    assert len(route.calls) == 1
    assert _sent(route)["reenroll"] is False


def test_recipients_add_signals_reenroll_sends_true(invoke, mock_api):
    route = mock_api.post(_ADD_URL).respond(201, json=_signals_response(_signals_row()))
    result = invoke(
        [
            "sequences",
            "recipients",
            "add",
            "seq-1",
            "--signals-prospect",
            "p1",
            "--reenroll",
            "--yes",
        ]
    )
    assert result.exit_code == 0, result.output
    assert _sent(route)["reenroll"] is True


def test_recipients_add_signals_asks_before_the_save(invoke, mock_api):
    route = mock_api.post(_ADD_URL).respond(201, json=_signals_response(_signals_row()))
    result = invoke(
        ["sequences", "recipients", "add", "seq-1", "--signals-prospect", "p1"], input="n\n"
    )
    assert result.exit_code == 1
    assert "promoted" in result.output
    assert not route.called


def test_recipients_add_signals_maps_api_errors(invoke, mock_api):
    mock_api.post(_ADD_URL).respond(404, json={"detail": "Sequence not found"})
    result = invoke(
        ["sequences", "recipients", "add", "seq-1", "--signals-prospect", "p1", "--json", "--yes"]
    )
    assert result.exit_code == 3
    assert json.loads(result.output)["status_code"] == 404


@pytest.mark.parametrize(
    "args",
    [
        ["--signals-person", "p1"],
        ["--signals-person", "p1:"],
        ["--signals-named", ":sig1"],
        ["--signals-prospect", "p1", "--signals-person", "p1:pp1"],
        ["--signals-prospect", "p1", "--prospect-ids", "c1"],
        ["--signals-prospect", "p1", "--crm-list-id", "l1"],
        ["--signals-prospect", "p1", "--source", '{"type": "explicit", "prospect_ids": []}'],
        [arg for i in range(11) for arg in ("--signals-prospect", f"p{i}")],
    ],
    ids=[
        "no_colon",
        "empty_person",
        "empty_prospect",
        "bare_and_pair",
        "with_crm_ids",
        "with_crm_list",
        "with_source",
        "over_the_cap",
    ],
)
def test_recipients_add_signals_refuses_bad_input_before_any_call(invoke, mock_api, args):
    route = mock_api.post(_ADD_URL).respond(201, json=_signals_response())
    result = invoke(["sequences", "recipients", "add", "seq-1", *args, "--yes"])
    assert result.exit_code == 2, result.output
    assert not route.called


def test_recipients_add_help_names_crm_ids_and_signals_options(invoke):
    result = invoke(["sequences", "recipients", "add", "--help"])
    assert result.exit_code == 0
    text = re.sub(r"\x1b\[[0-9;]*m", "", result.output)
    text = " ".join(re.sub(r"[\u2500-\u257f]", " ", text).split())
    assert "CRM person IDs" in text
    for option in ("--signals-prospect", "--signals-person", "--signals-named"):
        assert option in text
