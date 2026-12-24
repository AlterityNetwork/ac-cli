"""Tests for the CRM history command."""

import json

HISTORY = {
    "data": [
        {
            "kind": "communication",
            "id": "c-1",
            "occurred_at": "2026-12-04T09:00:00Z",
            "title": "Intro email",
            "activity": None,
            "communication": {"id": "c-1"},
            "signal": None,
        },
        {
            "kind": "signal",
            "id": "s-1",
            "occurred_at": "2026-12-01T00:00:00Z",
            "title": "Series B raised",
            "activity": None,
            "communication": None,
            "signal": {"id": "s-1"},
        },
    ],
    "total": 2,
    "limit": 50,
    "offset": 0,
    "has_more": False,
}


def test_history_of_a_company(invoke, mock_api, table_column):
    route = mock_api.get("/api/v1/crm/history").respond(200, json=HISTORY)

    result = invoke(["crm", "history", "--company", "co-1"])

    assert result.exit_code == 0
    params = route.calls.last.request.url.params
    assert params["company_id"] == "co-1"
    assert "person_id" not in params
    assert params["limit"] == "50"
    assert params["offset"] == "0"
    assert table_column(result.output, 1) == "communicationsignal"
    assert "Intro email" in result.output
    assert "2 total" in result.output


def test_history_of_a_person_with_paging(invoke, mock_api):
    route = mock_api.get("/api/v1/crm/history").respond(
        200, json={**HISTORY, "limit": 10, "offset": 20}
    )

    result = invoke(["crm", "history", "--person", "p-1", "--limit", "10", "--offset", "20"])

    assert result.exit_code == 0
    params = route.calls.last.request.url.params
    assert params["person_id"] == "p-1"
    assert "company_id" not in params
    assert params["limit"] == "10"
    assert params["offset"] == "20"


def test_history_json(invoke, mock_api):
    mock_api.get("/api/v1/crm/history").respond(200, json=HISTORY)

    result = invoke(["crm", "history", "--company", "co-1", "--json"])

    assert result.exit_code == 0
    assert json.loads(result.output) == HISTORY


def test_history_needs_exactly_one_subject(invoke, mock_api):
    route = mock_api.get("/api/v1/crm/history").respond(200, json=HISTORY)

    neither = invoke(["crm", "history"])
    both = invoke(["crm", "history", "--company", "co-1", "--person", "p-1"])

    assert neither.exit_code == 2
    assert both.exit_code == 2
    assert "Invalid option: give exactly one of --company and --person" in neither.output
    assert not route.called


def test_history_subject_refusal_answers_json(invoke, mock_api):
    route = mock_api.get("/api/v1/crm/history").respond(200, json=HISTORY)

    result = invoke(["crm", "history", "--json"])

    assert result.exit_code == 2
    assert json.loads(result.output) == {
        "error": True,
        "status_code": None,
        "detail": "give exactly one of --company and --person",
    }
    assert not route.called


def test_history_empty(invoke, mock_api):
    mock_api.get("/api/v1/crm/history").respond(
        200, json={"data": [], "total": 0, "limit": 50, "offset": 0, "has_more": False}
    )

    result = invoke(["crm", "history", "--person", "p-1"])

    assert result.exit_code == 0
    assert "0 total" in result.output


def test_history_validation_error_exit_code(invoke, mock_api):
    mock_api.get("/api/v1/crm/history").respond(422, json={"detail": "bad"})

    result = invoke(["crm", "history", "--company", "co-1", "--json"])

    assert result.exit_code == 2
    body = json.loads(result.output)
    assert body["error"] is True
    assert body["status_code"] == 422


def test_history_permission_error_exit_code(invoke, mock_api):
    mock_api.get("/api/v1/crm/history").respond(403, json={"detail": "nope"})

    result = invoke(["crm", "history", "--company", "co-1"])

    assert result.exit_code == 4
