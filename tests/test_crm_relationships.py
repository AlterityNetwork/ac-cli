"""Tests for relationship marking and section filters (ENG-3821)."""

import json

PERSON = {
    "id": "p1",
    "full_name": "Jane Smith",
    "email": "jane@acme.com",
    "lifecycle_stage": "prospect",
    "relationship_type": "client",
    "section": "relationships",
}
LIST = {
    "id": "l1",
    "name": "Old clients",
    "type": "static",
    "relationship_type": "client",
    "marked_people_count": 3,
}
EMPTY = {"data": [], "total": 0, "limit": 100, "offset": 0, "has_more": False}


def test_people_mark_relationship(invoke, mock_api):
    route = mock_api.post("/api/v1/crm/people/p1/relationship").respond(200, json=PERSON)
    result = invoke(["crm", "people", "mark-relationship", "p1", "--type", "client"])
    assert result.exit_code == 0
    assert json.loads(route.calls.last.request.content) == {"relationship_type": "client"}
    assert "Marked Jane Smith as client" in result.output
    assert "relationships" in result.output


def test_people_mark_relationship_json(invoke, mock_api):
    mock_api.post("/api/v1/crm/people/p1/relationship").respond(200, json=PERSON)
    result = invoke(["crm", "people", "mark-relationship", "p1", "--type", "partner", "--json"])
    assert result.exit_code == 0
    assert json.loads(result.output)["section"] == "relationships"


def test_people_mark_relationship_needs_a_type(invoke, mock_api):
    result = invoke(["crm", "people", "mark-relationship", "p1"])
    assert result.exit_code == 2


def test_people_mark_relationship_not_found(invoke, mock_api):
    mock_api.post("/api/v1/crm/people/p1/relationship").respond(
        404, json={"detail": "Person not found"}
    )
    result = invoke(["crm", "people", "mark-relationship", "p1", "--type", "client"])
    assert result.exit_code == 3


def test_people_unmark_relationship(invoke, mock_api):
    mock_api.delete("/api/v1/crm/people/p1/relationship").respond(
        200, json={**PERSON, "relationship_type": None, "section": "prospects"}
    )
    result = invoke(["crm", "people", "unmark-relationship", "p1"])
    assert result.exit_code == 0
    assert "Unmarked Jane Smith" in result.output
    assert "prospects" in result.output


def test_people_unmark_relationship_json(invoke, mock_api):
    mock_api.delete("/api/v1/crm/people/p1/relationship").respond(
        200, json={**PERSON, "relationship_type": None, "section": "prospects"}
    )
    result = invoke(["crm", "people", "unmark-relationship", "p1", "--json"])
    assert result.exit_code == 0
    assert json.loads(result.output)["relationship_type"] is None


def test_lists_mark_relationship(invoke, mock_api):
    route = mock_api.post("/api/v1/crm/lists/l1/relationship").respond(200, json=LIST)
    result = invoke(["crm", "lists", "mark-relationship", "l1", "--type", "client"])
    assert result.exit_code == 0
    assert json.loads(route.calls.last.request.content) == {"relationship_type": "client"}
    assert "3 people newly marked" in result.output


def test_lists_mark_relationship_json(invoke, mock_api):
    mock_api.post("/api/v1/crm/lists/l1/relationship").respond(200, json=LIST)
    result = invoke(["crm", "lists", "mark-relationship", "l1", "--type", "client", "--json"])
    assert result.exit_code == 0
    assert json.loads(result.output)["marked_people_count"] == 3


def test_lists_unmark_relationship(invoke, mock_api):
    route = mock_api.delete("/api/v1/crm/lists/l1/relationship").respond(
        200, json={**LIST, "relationship_type": None}
    )
    result = invoke(["crm", "lists", "unmark-relationship", "l1"])
    assert result.exit_code == 0
    assert route.called
    assert "Unmarked list Old clients" in result.output


def test_lists_unmark_relationship_json(invoke, mock_api):
    mock_api.delete("/api/v1/crm/lists/l1/relationship").respond(
        200, json={**LIST, "relationship_type": None}
    )
    result = invoke(["crm", "lists", "unmark-relationship", "l1", "--json"])
    assert result.exit_code == 0
    assert json.loads(result.output)["relationship_type"] is None


def test_people_list_section_filter_and_column(invoke, mock_api):
    route = mock_api.get("/api/v1/crm/people").respond(
        200, json={**EMPTY, "data": [PERSON], "total": 1}
    )
    result = invoke(["crm", "people", "list", "--section", "relationships"])
    assert result.exit_code == 0
    assert route.calls.last.request.url.params["section"] == "relationships"
    assert "Section" in result.output


def test_companies_list_filters(invoke, mock_api):
    route = mock_api.get("/api/v1/crm/companies").respond(200, json=EMPTY)
    result = invoke(
        ["crm", "companies", "list", "--section", "prospects", "--has-open-opportunity"]
    )
    assert result.exit_code == 0
    params = route.calls.last.request.url.params
    assert params["section"] == "prospects"
    assert params["has_open_opportunity"] == "true"


def test_companies_list_no_open_opportunity(invoke, mock_api):
    route = mock_api.get("/api/v1/crm/companies").respond(200, json=EMPTY)
    result = invoke(["crm", "companies", "list", "--no-open-opportunity"])
    assert result.exit_code == 0
    assert route.calls.last.request.url.params["has_open_opportunity"] == "false"


def test_companies_list_without_filters_sends_neither(invoke, mock_api):
    route = mock_api.get("/api/v1/crm/companies").respond(200, json=EMPTY)
    invoke(["crm", "companies", "list"])
    params = route.calls.last.request.url.params
    assert "section" not in params
    assert "has_open_opportunity" not in params


def test_signals_list_section_filter(invoke, mock_api):
    route = mock_api.get("/api/v1/crm/signals").respond(200, json=EMPTY)
    result = invoke(["crm", "signals", "list", "--section", "relationships"])
    assert result.exit_code == 0
    assert route.calls.last.request.url.params["section"] == "relationships"


def test_people_mark_relationship_bad_type_is_a_validation_error(invoke, mock_api):
    mock_api.post("/api/v1/crm/people/p1/relationship").respond(
        422, json={"detail": "relationship_type must be one of client, partner"}
    )
    result = invoke(["crm", "people", "mark-relationship", "p1", "--type", "enemy"])
    assert result.exit_code == 2


def test_people_mark_relationship_bad_type_json_envelope(invoke, mock_api):
    mock_api.post("/api/v1/crm/people/p1/relationship").respond(
        422, json={"detail": "relationship_type must be one of client, partner"}
    )
    result = invoke(["crm", "people", "mark-relationship", "p1", "--type", "enemy", "--json"])
    assert result.exit_code == 2
    body = json.loads(result.output)
    assert body["error"] is True
    assert body["status_code"] == 422
    assert "relationship_type" in body["detail"]


def test_lists_mark_relationship_bad_type_is_a_validation_error(invoke, mock_api):
    mock_api.post("/api/v1/crm/lists/l1/relationship").respond(422, json={"detail": "bad type"})
    result = invoke(["crm", "lists", "mark-relationship", "l1", "--type", "enemy", "--json"])
    assert result.exit_code == 2
    assert json.loads(result.output)["status_code"] == 422


def test_people_mark_relationship_by_name(invoke, mock_api):
    search = mock_api.get("/api/v1/crm/people").respond(
        200, json={"data": [{"id": "p1", "full_name": "Jane Smith"}], "total": 1}
    )
    route = mock_api.post("/api/v1/crm/people/p1/relationship").respond(200, json=PERSON)
    result = invoke(
        ["crm", "people", "mark-relationship", "--person-name", "Jane Smith", "--type", "client"]
    )
    assert result.exit_code == 0
    assert search.calls.last.request.url.params["search"] == "Jane Smith"
    assert route.called


def test_people_unmark_relationship_by_name(invoke, mock_api):
    mock_api.get("/api/v1/crm/people").respond(
        200, json={"data": [{"id": "p1", "full_name": "Jane Smith"}], "total": 1}
    )
    route = mock_api.delete("/api/v1/crm/people/p1/relationship").respond(
        200, json={**PERSON, "relationship_type": None, "section": "prospects"}
    )
    result = invoke(["crm", "people", "unmark-relationship", "--person-name", "Jane Smith"])
    assert result.exit_code == 0
    assert route.called


def test_people_mark_relationship_name_without_match_is_not_found(invoke, mock_api):
    mock_api.get("/api/v1/crm/people").respond(200, json={"data": [], "total": 0})
    result = invoke(
        ["crm", "people", "mark-relationship", "--person-name", "Nobody", "--type", "client"]
    )
    assert result.exit_code == 3


def test_people_mark_relationship_needs_an_id_or_a_name(invoke, mock_api):
    result = invoke(["crm", "people", "mark-relationship", "--type", "client"])
    assert result.exit_code == 2
    assert "Provide a person ID" in result.output


def test_people_unmark_relationship_needs_an_id_or_a_name(invoke, mock_api):
    result = invoke(["crm", "people", "unmark-relationship"])
    assert result.exit_code == 2
    assert "Provide a person ID" in result.output


def test_people_unmark_relationship_not_found(invoke, mock_api):
    mock_api.delete("/api/v1/crm/people/p1/relationship").respond(
        404, json={"detail": "Person not found"}
    )
    result = invoke(["crm", "people", "unmark-relationship", "p1"])
    assert result.exit_code == 3


def test_lists_mark_relationship_not_found(invoke, mock_api):
    mock_api.post("/api/v1/crm/lists/l1/relationship").respond(
        404, json={"detail": "List not found"}
    )
    result = invoke(["crm", "lists", "mark-relationship", "l1", "--type", "client"])
    assert result.exit_code == 3
