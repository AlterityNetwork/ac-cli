"""Tests for the agentic platform run commands."""

import json
import uuid

import httpx
import pytest

from ac_cli.commands._helpers import HEADER_KEY_MAX_LENGTH
from ac_cli.commands.agentic import _LIST_FIELDS
from tests.conftest import UNSENDABLE_KEYS

SAMPLE_RUN = {
    "id": "11111111-1111-4111-8111-111111111111",
    "kind": "agent",
    "definition_id": "22222222-2222-4222-8222-222222222222",
    "definition_name": "Weekly digest",
    "search_query": None,
    "status": "running",
    "waiting_on": None,
    "source": "api",
    "root_run_id": "11111111-1111-4111-8111-111111111111",
    "parent_run_id": None,
    "created_at": "2026-08-23T10:00:00Z",
    "started_at": "2026-08-23T10:00:01Z",
    "ended_at": None,
    "input": {"q": "hello"},
    "result": None,
    "error": None,
    "usage": {
        "input_tokens": 10,
        "output_tokens": 20,
        "total_tokens": 30,
        "cost_cents": 4,
    },
    "child_count": 0,
    "pending_approval_id": None,
    "outcome": "started",
}

# Every key SpanNodeModel declares, and no key it does not. A hand-written
# fixture that omits a nullable field hides how the API really answers: the
# model always emits the key, so a test on a missing key tests nothing.
SAMPLE_SPAN = {
    "span_id": "33333333-3333-4333-8333-333333333333",
    "parent_span_id": None,
    "kind": "tool",
    "name": "crm.search",
    "status": "ok",
    "started_at": "2026-08-23T10:00:02Z",
    "updated_at": "2026-08-23T10:00:02Z",
    "duration_ms": 120,
    "usage_id": None,
    "no_call_reason": None,
    "error": None,
}


# --- start -----------------------------------------------------------------


def test_runs_start(invoke, mock_api):
    route = mock_api.post("/api/v1/agentic/runs").respond(200, json=SAMPLE_RUN)
    result = invoke(
        [
            "agentic",
            "runs",
            "start",
            "--definition",
            SAMPLE_RUN["definition_id"],
            "--input",
            '{"q": "hello"}',
        ]
    )
    assert result.exit_code == 0
    assert SAMPLE_RUN["id"] in result.output
    body = json.loads(route.calls[0].request.content)
    assert body == {
        "definition_id": SAMPLE_RUN["definition_id"],
        "input": {"q": "hello"},
    }


def test_runs_start_sends_the_people_search_company_filters(invoke, mock_api):
    """`companies` and `exclude_companies` ride in the input body unchanged."""
    route = mock_api.post("/api/v1/agentic/runs").respond(200, json=SAMPLE_RUN)
    people_input = {
        "query": "Heads of marketing",
        "filters": {"companies": ["Acme"], "exclude_companies": ["Globex"]},
    }
    result = invoke(
        [
            "agentic",
            "runs",
            "start",
            "--definition",
            SAMPLE_RUN["definition_id"],
            "--input",
            json.dumps(people_input),
        ]
    )

    assert result.exit_code == 0
    assert json.loads(route.calls[0].request.content)["input"] == people_input


def test_runs_start_mints_an_idempotency_key(invoke, mock_api):
    """A caller that names no key still gets the duplicate guard."""
    route = mock_api.post("/api/v1/agentic/runs").respond(200, json=SAMPLE_RUN)
    invoke(["agentic", "runs", "start", "--definition", SAMPLE_RUN["definition_id"]])

    key = route.calls[0].request.headers["Idempotency-Key"]
    assert uuid.UUID(key)


def test_runs_start_sends_the_key_it_was_given(invoke, mock_api):
    route = mock_api.post("/api/v1/agentic/runs").respond(200, json=SAMPLE_RUN)
    invoke(
        [
            "agentic",
            "runs",
            "start",
            "--definition",
            SAMPLE_RUN["definition_id"],
            "--idempotency-key",
            "slack-message-42",
        ]
    )

    assert route.calls[0].request.headers["Idempotency-Key"] == "slack-message-42"


def test_two_starts_mint_two_keys(invoke, mock_api):
    """A fresh key per invocation. A stable one would make tomorrow's run a
    duplicate of today's."""
    route = mock_api.post("/api/v1/agentic/runs").respond(200, json=SAMPLE_RUN)
    invoke(["agentic", "runs", "start", "--definition", SAMPLE_RUN["definition_id"]])
    invoke(["agentic", "runs", "start", "--definition", SAMPLE_RUN["definition_id"]])

    first = route.calls[0].request.headers["Idempotency-Key"]
    second = route.calls[1].request.headers["Idempotency-Key"]
    assert first != second


def test_runs_start_default_input(invoke, mock_api):
    route = mock_api.post("/api/v1/agentic/runs").respond(200, json=SAMPLE_RUN)
    invoke(["agentic", "runs", "start", "--definition", SAMPLE_RUN["definition_id"]])

    assert json.loads(route.calls[0].request.content)["input"] == {}


def test_runs_start_invalid_input(invoke, mock_api):
    """A typing error in --input answers the validation code, never code 1.

    Code 1 is the connection error of _api_request. A script that reads code 1
    from this command cannot tell a typing error from an unreachable API.
    """
    route = mock_api.post("/api/v1/agentic/runs").respond(200, json=SAMPLE_RUN)

    result = invoke(
        [
            "agentic",
            "runs",
            "start",
            "--definition",
            SAMPLE_RUN["definition_id"],
            "--input",
            "{bad",
        ]
    )

    assert result.exit_code == 2
    assert "--input is not valid JSON" in result.output
    assert not route.called


@pytest.mark.parametrize(
    ("input_json", "detail"),
    [
        ("{bad", "--input is not valid JSON"),
        ('["a"]', "--input must be a JSON object"),
    ],
)
def test_runs_start_refuses_an_invalid_input_as_json(invoke, mock_api, input_json, detail):
    """`--json` parses both refusals, and no rich text reaches stdout.

    refuse_local reads a contextvar, so the command must call set_json_mode
    before it refuses. This assertion is what catches an order that is wrong.
    """
    route = mock_api.post("/api/v1/agentic/runs").respond(200, json=SAMPLE_RUN)

    result = invoke(
        [
            "agentic",
            "runs",
            "start",
            "--definition",
            SAMPLE_RUN["definition_id"],
            "--input",
            input_json,
            "--json",
        ]
    )

    assert result.exit_code == 2
    body = json.loads(result.output)
    assert body == {"error": True, "status_code": None, "detail": detail}
    assert not route.called


def test_runs_start_json(invoke, mock_api):
    mock_api.post("/api/v1/agentic/runs").respond(200, json=SAMPLE_RUN)
    result = invoke(
        [
            "agentic",
            "runs",
            "start",
            "--definition",
            SAMPLE_RUN["definition_id"],
            "--json",
        ]
    )
    assert result.exit_code == 0
    assert json.loads(result.stdout)["id"] == SAMPLE_RUN["id"]


def test_runs_start_reports_a_duplicate(invoke, mock_api):
    """A duplicate is a success, and the caller is told which run it read."""
    mock_api.post("/api/v1/agentic/runs").respond(200, json={**SAMPLE_RUN, "outcome": "duplicate"})
    result = invoke(
        [
            "agentic",
            "runs",
            "start",
            "--definition",
            SAMPLE_RUN["definition_id"],
            "--idempotency-key",
            "same",
        ]
    )
    assert result.exit_code == 0
    assert "duplicate" in result.output.lower()


def test_runs_start_refusal(invoke, mock_api):
    """A draft answers 409, and the CLI keeps the exit code of that status."""
    mock_api.post("/api/v1/agentic/runs").respond(409, json={"detail": "definition is a draft"})
    result = invoke(["agentic", "runs", "start", "--definition", SAMPLE_RUN["definition_id"]])
    assert result.exit_code == 5
    assert "draft" in result.output


def test_runs_start_over_budget(invoke, mock_api):
    """429 carries no code of its own, so it takes the general failure."""
    mock_api.post("/api/v1/agentic/runs").respond(
        429, json={"detail": "the organization day cap is spent"}
    )
    result = invoke(["agentic", "runs", "start", "--definition", SAMPLE_RUN["definition_id"]])
    assert result.exit_code == 1
    assert "day cap" in result.output


# --- get -------------------------------------------------------------------


def test_runs_get(invoke, mock_api):
    mock_api.get(f"/api/v1/agentic/runs/{SAMPLE_RUN['id']}").respond(200, json=SAMPLE_RUN)
    result = invoke(["agentic", "runs", "get", SAMPLE_RUN["id"]])
    assert result.exit_code == 0
    assert "Weekly digest" in result.output
    assert "30 tokens, 4 cents" in result.output


def test_runs_get_json(invoke, mock_api):
    mock_api.get(f"/api/v1/agentic/runs/{SAMPLE_RUN['id']}").respond(200, json=SAMPLE_RUN)
    result = invoke(["agentic", "runs", "get", SAMPLE_RUN["id"], "--json"])
    assert result.exit_code == 0
    assert json.loads(result.output)["child_count"] == 0


def test_runs_get_prints_that_an_unread_usage_is_unknown(invoke, mock_api):
    """A null usage is a total the meter did not answer, and never a free run."""
    run = {**SAMPLE_RUN, "usage": None}
    mock_api.get(f"/api/v1/agentic/runs/{run['id']}").respond(200, json=run)
    result = invoke(["agentic", "runs", "get", run["id"]])
    assert result.exit_code == 0
    assert "unknown" in result.output
    assert "0 cents" not in result.output


def test_runs_get_not_found(invoke, mock_api):
    mock_api.get(f"/api/v1/agentic/runs/{SAMPLE_RUN['id']}").respond(
        404, json={"detail": "run not found"}
    )
    result = invoke(["agentic", "runs", "get", SAMPLE_RUN["id"]])
    assert result.exit_code == 3


# --- list ------------------------------------------------------------------


def test_runs_list(invoke, mock_api, table_column):
    mock_api.get("/api/v1/agentic/runs").respond(
        200, json={"items": [SAMPLE_RUN], "next_cursor": None}
    )
    result = invoke(["agentic", "runs", "list"])
    assert result.exit_code == 0
    # The cell folds on a narrow terminal, and the reader drops the fold points.
    definition = [key for key, _ in _LIST_FIELDS].index("display_name")
    assert table_column(result.output, definition).replace(" ", "") == "Weeklydigest"


def test_runs_list_shows_the_user_search_query(invoke, mock_api, table_column):
    run = {
        **SAMPLE_RUN,
        "definition_name": "People Search",
        "search_query": "Revenue leaders in London",
    }
    mock_api.get("/api/v1/agentic/runs").respond(200, json={"items": [run], "next_cursor": None})

    result = invoke(["agentic", "runs", "list", "--key", "people.search"])

    assert result.exit_code == 0
    assert table_column(result.output, 1).replace(" ", "") == "RevenueleadersinLondon"


#: The `Results` cell, read from the column list itself.
RESULT_COUNT_COLUMN = [key for key, _ in _LIST_FIELDS].index("result_count")


def test_runs_list_names_how_many_results_a_run_returned(invoke, mock_api, table_column):
    """The column reads the count as the API answers it."""
    run = {**SAMPLE_RUN, "capability_id": "signals.search", "result_count": 12}
    mock_api.get("/api/v1/agentic/runs").respond(200, json={"items": [run], "next_cursor": None})

    result = invoke(["agentic", "runs", "list", "--key", "signals.search"])

    assert result.exit_code == 0
    assert "Results" in result.output
    assert "Prospects" not in result.output
    assert table_column(result.output, RESULT_COUNT_COLUMN) == "12"


def test_runs_list_counts_a_search_run_on_an_unfiltered_list(invoke, mock_api, table_column):
    """The API counts each row by its own capability, so no filter is needed."""
    run = {**SAMPLE_RUN, "capability_id": "company.search", "result_count": 5}
    mock_api.get("/api/v1/agentic/runs").respond(200, json={"items": [run], "next_cursor": None})

    result = invoke(["agentic", "runs", "list"])

    assert table_column(result.output, RESULT_COUNT_COLUMN) == "5"


def test_runs_list_prints_zero_and_never_a_blank_for_an_empty_run(invoke, mock_api, table_column):
    """Zero is a search that found nothing. A blank cell is no count at all."""
    run = {**SAMPLE_RUN, "capability_id": "signals.search", "result_count": 0}
    mock_api.get("/api/v1/agentic/runs").respond(200, json={"items": [run], "next_cursor": None})

    result = invoke(["agentic", "runs", "list", "--key", "signals.search"])

    assert table_column(result.output, RESULT_COUNT_COLUMN) == "0"


def test_runs_list_prints_a_blank_result_cell_when_nobody_counted(invoke, mock_api, table_column):
    run = {**SAMPLE_RUN, "result_count": None}
    mock_api.get("/api/v1/agentic/runs").respond(200, json={"items": [run], "next_cursor": None})

    result = invoke(["agentic", "runs", "list"])

    assert table_column(result.output, RESULT_COUNT_COLUMN) == ""


def test_runs_list_json_passes_the_result_count_through(invoke, mock_api):
    page = {"items": [{**SAMPLE_RUN, "result_count": 12}], "next_cursor": None}
    mock_api.get("/api/v1/agentic/runs").respond(200, json=page)

    result = invoke(["agentic", "runs", "list", "--json"])

    assert json.loads(result.output) == page


def test_runs_list_passes_every_filter(invoke, mock_api):
    route = mock_api.get("/api/v1/agentic/runs").respond(
        200, json={"items": [], "next_cursor": None}
    )
    parent = SAMPLE_RUN["id"]
    invoke(
        [
            "agentic",
            "runs",
            "list",
            "--parent",
            parent,
            "--definition",
            SAMPLE_RUN["definition_id"],
            "--status",
            "running",
            "--limit",
            "10",
            "--cursor",
            "abc",
            "--saved-search-id",
            SEARCH_ID,
        ]
    )
    params = route.calls[0].request.url.params
    assert params["parent_run_id"] == parent
    assert params["saved_search_id"] == SEARCH_ID
    assert params["definition_id"] == SAMPLE_RUN["definition_id"]
    assert params["status"] == "running"
    assert params["limit"] == "10"
    assert params["cursor"] == "abc"


def test_runs_list_filters_on_the_capability(invoke, mock_api):
    """A product reads its runs by capability, because it holds no definition id."""
    route = mock_api.get("/api/v1/agentic/runs").respond(
        200, json={"items": [], "next_cursor": None}
    )
    invoke(["agentic", "runs", "list", "--key", "company.search"])

    assert route.calls[0].request.url.params["definition_key"] == "company.search"


def test_runs_list_filters_on_several_capabilities(invoke, mock_api):
    """The Signals history reads the company and the people Runs in one page."""
    route = mock_api.get("/api/v1/agentic/runs").respond(
        200, json={"items": [], "next_cursor": None}
    )
    invoke(
        [
            "agentic",
            "runs",
            "list",
            "--key",
            "signals.search",
            "--key",
            "people.search",
        ]
    )

    assert route.calls[0].request.url.params.get_list("definition_key") == [
        "signals.search",
        "people.search",
    ]


def test_runs_list_next_page_hint_repeats_each_capability(invoke, mock_api):
    """A cursor carries no filter, so the hint names every capability again."""
    mock_api.get("/api/v1/agentic/runs").respond(
        200, json={"items": [SAMPLE_RUN], "next_cursor": "abc"}
    )
    result = invoke(
        [
            "agentic",
            "runs",
            "list",
            "--key",
            "signals.search",
            "--key",
            "people.search",
        ]
    )

    assert result.exit_code == 0
    assert "--key signals.search --key people.search" in result.output


def test_runs_list_sends_no_capability_by_default(invoke, mock_api):
    route = mock_api.get("/api/v1/agentic/runs").respond(
        200, json={"items": [], "next_cursor": None}
    )
    invoke(["agentic", "runs", "list"])

    assert "definition_key" not in route.calls[0].request.url.params


SEARCH_ID = "77777777-7777-4777-8777-777777777777"


def test_runs_list_filters_on_the_saved_search(invoke, mock_api):
    """A saved search page lists the runs that this one search started."""
    route = mock_api.get("/api/v1/agentic/runs").respond(
        200, json={"items": [], "next_cursor": None}
    )
    invoke(["agentic", "runs", "list", "--saved-search-id", SEARCH_ID])

    assert route.calls[0].request.url.params["saved_search_id"] == SEARCH_ID


def test_runs_list_sends_no_saved_search_by_default(invoke, mock_api):
    route = mock_api.get("/api/v1/agentic/runs").respond(
        200, json={"items": [], "next_cursor": None}
    )
    invoke(["agentic", "runs", "list"])

    assert "saved_search_id" not in route.calls[0].request.url.params


def test_runs_list_next_page_hint_repeats_the_saved_search(invoke, mock_api):
    """A cursor carries no filter, so the hint names the saved search again."""
    mock_api.get("/api/v1/agentic/runs").respond(
        200, json={"items": [SAMPLE_RUN], "next_cursor": "abc"}
    )
    result = invoke(["agentic", "runs", "list", "--saved-search-id", SEARCH_ID])

    assert result.exit_code == 0
    assert f"--saved-search-id {SEARCH_ID}" in result.output


def test_runs_list_sends_no_root_only_by_default(invoke, mock_api):
    """The endpoint defaults to roots, and naming a parent is enough."""
    route = mock_api.get("/api/v1/agentic/runs").respond(
        200, json={"items": [], "next_cursor": None}
    )
    invoke(["agentic", "runs", "list"])

    assert "root_only" not in route.calls[0].request.url.params


def test_runs_list_sends_no_include_result_by_default(invoke, mock_api):
    """A list reads no payload column unless the caller asks."""
    route = mock_api.get("/api/v1/agentic/runs").respond(
        200, json={"items": [], "next_cursor": None}
    )
    invoke(["agentic", "runs", "list"])

    assert "include_result" not in route.calls[0].request.url.params


def test_runs_list_include_result_asks_for_each_result(invoke, mock_api):
    """One list request carries the result of each Run (ENG-2534)."""
    result_body = {"output": {"company_search": {"items": []}}}
    route = mock_api.get("/api/v1/agentic/runs").respond(
        200,
        json={"items": [{**SAMPLE_RUN, "result": result_body}], "next_cursor": None},
    )
    result = invoke(["agentic", "runs", "list", "--include-result", "--json"])

    assert result.exit_code == 0
    assert route.calls[0].request.url.params["include_result"] == "true"
    assert json.loads(result.output)["items"][0]["result"] == result_body


def test_runs_list_all_asks_for_every_run(invoke, mock_api):
    route = mock_api.get("/api/v1/agentic/runs").respond(
        200, json={"items": [], "next_cursor": None}
    )
    invoke(["agentic", "runs", "list", "--all"])

    assert route.calls[0].request.url.params["root_only"] == "false"


def test_runs_list_shows_the_next_cursor(invoke, mock_api):
    mock_api.get("/api/v1/agentic/runs").respond(
        200, json={"items": [SAMPLE_RUN], "next_cursor": "next-page"}
    )
    result = invoke(["agentic", "runs", "list"])
    assert "next-page" in result.output


def test_runs_list_json(invoke, mock_api):
    mock_api.get("/api/v1/agentic/runs").respond(
        200, json={"items": [SAMPLE_RUN], "next_cursor": None}
    )
    result = invoke(["agentic", "runs", "list", "--json"])
    assert json.loads(result.output)["items"][0]["id"] == SAMPLE_RUN["id"]


# --- spans -----------------------------------------------------------------


def test_runs_spans(invoke, mock_api):
    mock_api.get(f"/api/v1/agentic/runs/{SAMPLE_RUN['id']}/spans").respond(
        200, json={"items": [SAMPLE_SPAN], "next_cursor": None}
    )
    result = invoke(["agentic", "runs", "spans", SAMPLE_RUN["id"]])
    assert result.exit_code == 0
    assert "crm.search" in result.output


def test_runs_spans_json(invoke, mock_api):
    mock_api.get(f"/api/v1/agentic/runs/{SAMPLE_RUN['id']}/spans").respond(
        200, json={"items": [SAMPLE_SPAN], "next_cursor": None}
    )
    result = invoke(["agentic", "runs", "spans", SAMPLE_RUN["id"], "--json"])
    assert json.loads(result.output)["items"][0]["name"] == "crm.search"


def test_runs_span_detail_json(invoke, mock_api):
    path = f"/api/v1/agentic/runs/{SAMPLE_RUN['id']}/spans/{SAMPLE_SPAN['span_id']}"
    mock_api.get(path).respond(200, json={"input": {"query": "growth"}, "output": ["result"]})

    result = invoke(
        [
            "agentic",
            "runs",
            "span-detail",
            SAMPLE_RUN["id"],
            SAMPLE_SPAN["span_id"],
            "--json",
        ]
    )

    assert result.exit_code == 0
    assert json.loads(result.output) == {
        "input": {"query": "growth"},
        "output": ["result"],
    }


def test_runs_span_detail_displays_payload(invoke, mock_api):
    path = f"/api/v1/agentic/runs/{SAMPLE_RUN['id']}/spans/{SAMPLE_SPAN['span_id']}"
    mock_api.get(path).respond(200, json={"input": {"query": "growth"}, "output": ["result"]})

    result = invoke(["agentic", "runs", "span-detail", SAMPLE_RUN["id"], SAMPLE_SPAN["span_id"]])

    assert result.exit_code == 0
    assert '"query": "growth"' in result.output
    assert '"result"' in result.output


def test_runs_span_detail_reports_not_found(invoke, mock_api):
    path = f"/api/v1/agentic/runs/{SAMPLE_RUN['id']}/spans/{SAMPLE_SPAN['span_id']}"
    mock_api.get(path).respond(404, json={"detail": "Not found"})

    result = invoke(["agentic", "runs", "span-detail", SAMPLE_RUN["id"], SAMPLE_SPAN["span_id"]])

    assert result.exit_code == 3


def test_runs_span_detail_json_error(invoke, mock_api):
    path = f"/api/v1/agentic/runs/{SAMPLE_RUN['id']}/spans/{SAMPLE_SPAN['span_id']}"
    mock_api.get(path).respond(404, json={"detail": "Not found"})

    result = invoke(
        ["agentic", "runs", "span-detail", SAMPLE_RUN["id"], SAMPLE_SPAN["span_id"], "--json"]
    )

    assert result.exit_code == 3
    body = json.loads(result.output)
    assert body["error"] is True
    assert body["status_code"] == 404


def test_runs_spans_pages(invoke, mock_api):
    route = mock_api.get(f"/api/v1/agentic/runs/{SAMPLE_RUN['id']}/spans").respond(
        200, json={"items": [], "next_cursor": None}
    )
    invoke(["agentic", "runs", "spans", SAMPLE_RUN["id"], "--cursor", "c1", "--limit", "5"])
    params = route.calls[0].request.url.params
    assert params["cursor"] == "c1"
    assert params["limit"] == "5"


def test_runs_spans_sends_since(invoke, mock_api):
    """The reconnect read after a dropped stream.

    The stream keeps no backlog, so a client that lost its connection asks for
    the spans that moved while it was away. Without this parameter the CLI
    cannot drive the route the API serves.
    """
    route = mock_api.get(f"/api/v1/agentic/runs/{SAMPLE_RUN['id']}/spans").respond(
        200, json={"items": [], "next_cursor": None}
    )

    invoke(
        [
            "agentic",
            "runs",
            "spans",
            SAMPLE_RUN["id"],
            "--since",
            "2026-08-26T10:00:00+00:00",
        ]
    )

    assert route.calls[0].request.url.params["since"] == "2026-08-26T10:00:00+00:00"


def test_runs_spans_sends_the_tree_scope(invoke, mock_api):
    """A node that runs an agent starts a child Run holding its own spans.

    ENG-2559 measured a company.search Run whose default read answered two
    spans while the tree held five. Without this option the CLI cannot ask
    the route for the whole tree.
    """
    route = mock_api.get(f"/api/v1/agentic/runs/{SAMPLE_RUN['id']}/spans").respond(
        200, json={"items": [], "next_cursor": None}
    )

    invoke(["agentic", "runs", "spans", SAMPLE_RUN["id"], "--scope", "tree"])

    assert route.calls[0].request.url.params["scope"] == "tree"


def test_runs_spans_omits_the_scope_when_it_is_the_default(invoke, mock_api):
    """The API defaults to the run, so a plain read sends nothing."""
    route = mock_api.get(f"/api/v1/agentic/runs/{SAMPLE_RUN['id']}/spans").respond(
        200, json={"items": [], "next_cursor": None}
    )

    invoke(["agentic", "runs", "spans", SAMPLE_RUN["id"]])

    assert "scope" not in route.calls[0].request.url.params


def test_runs_spans_refuses_an_unknown_scope(invoke, mock_api):
    """It refuses the value, and not the option.

    Asserting the exit code alone passes before `--scope` exists at all, so
    the message must name the two the API accepts.
    """
    result = invoke(["agentic", "runs", "spans", SAMPLE_RUN["id"], "--scope", "everything"])

    assert result.exit_code != 0
    # Not "run": the usage line already holds the word "runs". Only the second
    # value proves the message names the choices.
    assert "tree" in result.output


def test_runs_spans_json_carries_the_capability_report(invoke, mock_api):
    """The funnel the run recorded, which the table has no column for."""
    report = {"company.search": {"totals": {"returned": 15, "excluded": 0}}}
    mock_api.get(f"/api/v1/agentic/runs/{SAMPLE_RUN['id']}/spans").respond(
        200,
        json={
            "items": [{**SAMPLE_SPAN, "reports": report}],
            "next_cursor": None,
        },
    )

    result = invoke(["agentic", "runs", "spans", SAMPLE_RUN["id"], "--json"])

    assert json.loads(result.output)["items"][0]["reports"] == report


def test_runs_spans_omits_since_when_absent(invoke, mock_api):
    """A plain read orders the page on `started_at`.

    Sending an empty `since` would name a filter the caller did not choose,
    and it would flip the page order the cursor is tagged for.
    """
    route = mock_api.get(f"/api/v1/agentic/runs/{SAMPLE_RUN['id']}/spans").respond(
        200, json={"items": [], "next_cursor": None}
    )

    invoke(["agentic", "runs", "spans", SAMPLE_RUN["id"]])

    assert "since" not in route.calls[0].request.url.params


# --- items -----------------------------------------------------------------

SAMPLE_ITEM = {
    "result_id": "33333333-3333-4333-8333-333333333333",
    "ref": {"kind": "domain", "value": "acme.com"},
    "display": {"name": "Acme Payments"},
}


def test_runs_items(invoke, mock_api):
    mock_api.get(f"/api/v1/agentic/runs/{SAMPLE_RUN['id']}/items").respond(
        200, json={"items": [SAMPLE_ITEM], "next_cursor": None}
    )

    result = invoke(["agentic", "runs", "items", SAMPLE_RUN["id"]])

    assert result.exit_code == 0
    assert "Acme Payments" in result.output
    assert SAMPLE_ITEM["result_id"] in result.output


def test_runs_items_json(invoke, mock_api):
    mock_api.get(f"/api/v1/agentic/runs/{SAMPLE_RUN['id']}/items").respond(
        200, json={"items": [SAMPLE_ITEM], "next_cursor": None}
    )

    result = invoke(["agentic", "runs", "items", SAMPLE_RUN["id"], "--json"])

    assert json.loads(result.output)["items"][0] == SAMPLE_ITEM


def test_runs_items_pages(invoke, mock_api):
    route = mock_api.get(f"/api/v1/agentic/runs/{SAMPLE_RUN['id']}/items").respond(
        200, json={"items": [], "next_cursor": None}
    )

    invoke(["agentic", "runs", "items", SAMPLE_RUN["id"], "--cursor", "c1", "--limit", "5"])

    params = route.calls[0].request.url.params
    assert params["cursor"] == "c1"
    assert params["limit"] == "5"


def test_runs_items_omits_cursor_when_absent(invoke, mock_api):
    route = mock_api.get(f"/api/v1/agentic/runs/{SAMPLE_RUN['id']}/items").respond(
        200, json={"items": [], "next_cursor": None}
    )

    invoke(["agentic", "runs", "items", SAMPLE_RUN["id"]])

    assert "cursor" not in route.calls[0].request.url.params


def test_runs_items_refuses_an_out_of_range_limit(invoke, mock_api):
    result = invoke(["agentic", "runs", "items", SAMPLE_RUN["id"], "--limit", "0"])

    assert result.exit_code != 0


def test_runs_items_empty_page(invoke, mock_api):
    mock_api.get(f"/api/v1/agentic/runs/{SAMPLE_RUN['id']}/items").respond(
        200, json={"items": [], "next_cursor": None}
    )

    result = invoke(["agentic", "runs", "items", SAMPLE_RUN["id"]])

    assert result.exit_code == 0
    assert "Items (0)" in result.output


def test_runs_items_next_page_hint(invoke, mock_api):
    mock_api.get(f"/api/v1/agentic/runs/{SAMPLE_RUN['id']}/items").respond(
        200, json={"items": [SAMPLE_ITEM], "next_cursor": "abc123"}
    )

    result = invoke(["agentic", "runs", "items", SAMPLE_RUN["id"]])

    assert "--cursor" in result.output
    assert "abc123" in result.output


def test_runs_items_not_found(invoke, mock_api):
    mock_api.get(f"/api/v1/agentic/runs/{SAMPLE_RUN['id']}/items").respond(
        404, json={"detail": "run not found"}
    )

    result = invoke(["agentic", "runs", "items", SAMPLE_RUN["id"]])

    assert result.exit_code == 3


def test_runs_items_not_found_as_json(invoke, mock_api):
    """A poll loop reads `--json` for the same route the table reads."""
    mock_api.get(f"/api/v1/agentic/runs/{SAMPLE_RUN['id']}/items").respond(
        404, json={"detail": "run not found"}
    )

    result = invoke(["agentic", "runs", "items", SAMPLE_RUN["id"], "--json"])

    assert result.exit_code == 3
    body = json.loads(result.output)
    assert body == {"error": True, "status_code": 404, "detail": "run not found"}


def test_runs_items_forbidden(invoke, mock_api):
    """A run of another organization answers 403, not 404."""
    mock_api.get(f"/api/v1/agentic/runs/{SAMPLE_RUN['id']}/items").respond(
        403, json={"detail": "not your organization"}
    )

    result = invoke(["agentic", "runs", "items", SAMPLE_RUN["id"]])

    assert result.exit_code == 4


def test_runs_items_server_error(invoke, mock_api):
    """A status code with no entry in `_EXIT_CODES` takes the general failure."""
    mock_api.get(f"/api/v1/agentic/runs/{SAMPLE_RUN['id']}/items").respond(
        500, json={"detail": "internal error"}
    )

    result = invoke(["agentic", "runs", "items", SAMPLE_RUN["id"]])

    assert result.exit_code == 1


def test_runs_items_refuses_a_page_size_the_api_refuses(invoke, mock_api):
    """The route shares the same `Query(50, ge=1, le=100)` bound as `spans`."""
    result = invoke(["agentic", "runs", "items", SAMPLE_RUN["id"], "--limit", "200"])

    assert result.exit_code != 0
    assert "100" in result.output


def test_runs_items_refuses_a_page_size_as_json(invoke, mock_api):
    route = mock_api.get(f"/api/v1/agentic/runs/{SAMPLE_RUN['id']}/items").respond(
        200, json={"items": [], "next_cursor": None}
    )

    result = invoke(["agentic", "runs", "items", SAMPLE_RUN["id"], "--limit", "0", "--json"])

    assert result.exit_code == 2
    body = json.loads(result.output)
    assert body["error"] is True
    assert body["detail"] == "--limit is not between 1 and 100: 0"
    assert not route.called


def test_runs_items_hint_omits_the_default_page_size(invoke, mock_api):
    mock_api.get(f"/api/v1/agentic/runs/{SAMPLE_RUN['id']}/items").respond(
        200, json={"items": [SAMPLE_ITEM], "next_cursor": "abc123"}
    )

    result = invoke(["agentic", "runs", "items", SAMPLE_RUN["id"]])

    assert "--limit" not in result.output
    assert "--cursor abc123" in result.output


def test_runs_items_hint_repeats_a_page_size_the_caller_chose(invoke, mock_api):
    """A walk started at 100 rows a page that continues at the default reads
    the set in twice the requests, and the pasted line says nothing."""
    mock_api.get(f"/api/v1/agentic/runs/{SAMPLE_RUN['id']}/items").respond(
        200, json={"items": [SAMPLE_ITEM], "next_cursor": "abc123"}
    )

    result = invoke(["agentic", "runs", "items", SAMPLE_RUN["id"], "--limit", "100"])

    assert "--limit 100 --cursor abc123" in result.output


def test_runs_items_omits_the_next_page_hint_when_no_cursor_key_is_sent(invoke, mock_api):
    """An older API answers with no `next_cursor` key at all.

    `data.get("next_cursor")` reads this the same as an explicit null, so the
    command prints no hint and raises no `KeyError`.
    """
    mock_api.get(f"/api/v1/agentic/runs/{SAMPLE_RUN['id']}/items").respond(
        200, json={"items": [SAMPLE_ITEM]}
    )

    result = invoke(["agentic", "runs", "items", SAMPLE_RUN["id"]])

    assert result.exit_code == 0
    assert "Next page:" not in result.output


def test_runs_items_name_blank_when_display_is_absent(invoke, mock_api):
    """An API that answers no `display` key at all names no result.

    `(item.get("display") or {}).get("name")` reads this the same as a null
    `display`, so the row renders with a blank name cell instead of a
    `KeyError` or `AttributeError`.
    """
    item = {key: value for key, value in SAMPLE_ITEM.items() if key != "display"}
    mock_api.get(f"/api/v1/agentic/runs/{SAMPLE_RUN['id']}/items").respond(
        200, json={"items": [item], "next_cursor": None}
    )

    result = invoke(["agentic", "runs", "items", SAMPLE_RUN["id"]])

    assert result.exit_code == 0
    assert "None" not in result.output


def test_runs_items_ref_blank_when_absent(invoke, mock_api):
    """A run with no durable row for this item answers a null `ref`.

    `_ref_text` returns `None` for that row, and the table prints the cell
    blank rather than the word `None`.
    """
    item = {**SAMPLE_ITEM, "ref": None}
    mock_api.get(f"/api/v1/agentic/runs/{SAMPLE_RUN['id']}/items").respond(
        200, json={"items": [item], "next_cursor": None}
    )

    result = invoke(["agentic", "runs", "items", SAMPLE_RUN["id"]])

    assert result.exit_code == 0
    assert "None" not in result.output


def test_runs_items_ref_falls_back_to_the_id_when_no_value_is_named(invoke, mock_api):
    """Some refs identify a row by `id` rather than `value`.

    `_ref_text` reads `ref.get("value", ref.get("id", ""))`, so a ref that
    carries an `id` and no `value` still renders an identity instead of a
    blank cell.
    """
    item = {**SAMPLE_ITEM, "ref": {"kind": "company", "id": "company-42"}}
    mock_api.get(f"/api/v1/agentic/runs/{SAMPLE_RUN['id']}/items").respond(
        200, json={"items": [item], "next_cursor": None}
    )

    result = invoke(["agentic", "runs", "items", SAMPLE_RUN["id"]])

    assert result.exit_code == 0
    assert "company:company-42" in result.output


# --- cancel ----------------------------------------------------------------


def test_runs_cancel_asks_first(invoke, mock_api):
    mock_api.post(f"/api/v1/agentic/runs/{SAMPLE_RUN['id']}/cancel").respond(
        200, json={**SAMPLE_RUN, "status": "cancelled"}
    )
    result = invoke(["agentic", "runs", "cancel", SAMPLE_RUN["id"]], input="n\n")
    assert result.exit_code != 0
    assert "Aborted" in result.output


def test_runs_cancel_with_yes(invoke, mock_api):
    route = mock_api.post(f"/api/v1/agentic/runs/{SAMPLE_RUN['id']}/cancel").respond(
        200, json={**SAMPLE_RUN, "status": "cancelled"}
    )
    result = invoke(["agentic", "runs", "cancel", SAMPLE_RUN["id"], "--yes"])
    assert result.exit_code == 0
    assert route.called
    assert "cancelled" in result.output


def test_runs_cancel_json(invoke, mock_api):
    mock_api.post(f"/api/v1/agentic/runs/{SAMPLE_RUN['id']}/cancel").respond(
        200, json={**SAMPLE_RUN, "status": "cancelled"}
    )
    result = invoke(["agentic", "runs", "cancel", SAMPLE_RUN["id"], "--yes", "--json"])
    assert json.loads(result.output)["status"] == "cancelled"


def test_runs_cancel_not_found(invoke, mock_api):
    mock_api.post(f"/api/v1/agentic/runs/{SAMPLE_RUN['id']}/cancel").respond(
        404, json={"detail": "run not found"}
    )
    result = invoke(["agentic", "runs", "cancel", SAMPLE_RUN["id"], "--yes"])
    assert result.exit_code == 3


def test_runs_start_renders_a_close_tag_in_the_definition_name(invoke, mock_api):
    """The author writes the definition name, as they write a definition."""
    mock_api.post("/api/v1/agentic/runs").respond(
        201,
        json={"id": "run-1", "definition_name": "Acme [/beta] agent", "status": "queued"},
    )
    result = invoke(["agentic", "runs", "start", "--definition", "def-1"])

    assert result.exit_code == 0
    assert "[/beta]" in result.output


def test_runs_start_renders_a_close_tag_on_the_duplicate_path(invoke, mock_api):
    mock_api.post("/api/v1/agentic/runs").respond(
        200,
        json={
            "id": "run[/x]",
            "definition_name": "a",
            "status": "running",
            "outcome": "duplicate",
        },
    )
    result = invoke(["agentic", "runs", "start", "--definition", "def-1"])

    assert result.exit_code == 0
    assert "run[/x]" in result.output


def test_runs_spans_shows_why_a_span_made_no_call(invoke, mock_api):
    """A `tool` span that reads `ok` is not always a call.

    A gate that stopped for a person and a call answered from the journal both
    close `ok` and both carry the tool name, so a person reading the table
    needs the column that tells them apart.
    """
    mock_api.get(f"/api/v1/agentic/runs/{SAMPLE_RUN['id']}/spans").respond(
        200,
        json={
            "items": [{**SAMPLE_SPAN, "no_call_reason": "gated"}],
            "next_cursor": None,
        },
    )

    result = invoke(["agentic", "runs", "spans", SAMPLE_RUN["id"]])

    assert "gated" in result.output


def test_runs_spans_leaves_the_no_call_cell_empty_for_a_real_call(invoke, mock_api):
    """The span that did make the call carries a null, and null reads blank.

    The API always emits the key, so the cell renders the null itself. Printed
    as `None` it reads as a reason, and the column then names every row a
    non-call, which inverts what a person counts with it.
    """
    mock_api.get(f"/api/v1/agentic/runs/{SAMPLE_RUN['id']}/spans").respond(
        200, json={"items": [SAMPLE_SPAN], "next_cursor": None}
    )

    result = invoke(["agentic", "runs", "spans", SAMPLE_RUN["id"]])

    assert SAMPLE_SPAN["no_call_reason"] is None
    assert "None" not in result.output


def test_runs_spans_next_page_hint_repeats_since(invoke, mock_api):
    """The hint is a command a person pastes.

    A cursor from a `--since` page is tagged `updated_at`. Pasted without
    `--since` it pages `started_at` and answers 400, so the hint carries both.
    """
    mock_api.get(f"/api/v1/agentic/runs/{SAMPLE_RUN['id']}/spans").respond(
        200, json={"items": [SAMPLE_SPAN], "next_cursor": "abc123"}
    )

    result = invoke(
        [
            "agentic",
            "runs",
            "spans",
            SAMPLE_RUN["id"],
            "--since",
            "2026-08-26T10:00:00+00:00",
        ]
    )

    assert "--since 2026-08-26T10:00:00+00:00 --cursor abc123" in result.output


def test_runs_spans_next_page_hint_omits_since_on_a_plain_read(invoke, mock_api):
    """A plain page is tagged `started_at`, so its hint names no `--since`."""
    mock_api.get(f"/api/v1/agentic/runs/{SAMPLE_RUN['id']}/spans").respond(
        200, json={"items": [SAMPLE_SPAN], "next_cursor": "abc123"}
    )

    result = invoke(["agentic", "runs", "spans", SAMPLE_RUN["id"]])

    assert "--since" not in result.output
    assert "--cursor abc123" in result.output


def test_runs_spans_end_of_drain_names_the_next_since(invoke, mock_api):
    """The reconnect loop reads `updated_at` off the page it just drained.

    A table cell cannot carry it: a timestamp beside a span id truncates at 80
    columns, so the value a person pastes prints on a line of its own. The page
    is ordered ascending, so the last row is the newest.
    """
    mock_api.get(f"/api/v1/agentic/runs/{SAMPLE_RUN['id']}/spans").respond(
        200,
        json={
            "items": [
                {**SAMPLE_SPAN, "updated_at": "2026-08-23T10:00:04Z"},
                {**SAMPLE_SPAN, "updated_at": "2026-08-23T10:00:09Z"},
            ],
            "next_cursor": None,
        },
    )

    result = invoke(
        [
            "agentic",
            "runs",
            "spans",
            SAMPLE_RUN["id"],
            "--since",
            "2026-08-26T10:00:00+00:00",
        ]
    )

    assert "Reconnect with: --since 2026-08-23T10:00:09Z" in result.output


def test_runs_spans_names_no_reconnect_before_the_drain_ends(invoke, mock_api):
    """A `>=` filter re-answers its boundary, so `--since` moves last.

    One `UPDATE` stamps every span of a batch alike. A reader that moved
    `--since` while a cursor remained would re-read that group and never pass
    it, so the line prints only when the cursor is spent.
    """
    mock_api.get(f"/api/v1/agentic/runs/{SAMPLE_RUN['id']}/spans").respond(
        200, json={"items": [SAMPLE_SPAN], "next_cursor": "abc123"}
    )

    result = invoke(
        [
            "agentic",
            "runs",
            "spans",
            SAMPLE_RUN["id"],
            "--since",
            "2026-08-26T10:00:00+00:00",
        ]
    )

    assert "Reconnect with" not in result.output
    assert "--since 2026-08-26T10:00:00+00:00 --cursor abc123" in result.output


def test_runs_spans_plain_read_names_no_reconnect(invoke, mock_api):
    """A plain read pages `started_at`, and it drives no reconnect loop."""
    mock_api.get(f"/api/v1/agentic/runs/{SAMPLE_RUN['id']}/spans").respond(
        200, json={"items": [SAMPLE_SPAN], "next_cursor": None}
    )

    result = invoke(["agentic", "runs", "spans", SAMPLE_RUN["id"]])

    assert "Reconnect with" not in result.output


def test_runs_spans_idle_poll_keeps_the_since_it_carried(invoke, mock_api):
    """An empty page is the steady state of the loop, not the end of it.

    Nothing moved, so the boundary stays where it is. Without the line a
    script extracts an empty `--since`, which answers 422 and stops the poll.
    """
    mock_api.get(f"/api/v1/agentic/runs/{SAMPLE_RUN['id']}/spans").respond(
        200, json={"items": [], "next_cursor": None}
    )

    result = invoke(
        [
            "agentic",
            "runs",
            "spans",
            SAMPLE_RUN["id"],
            "--since",
            "2026-08-26T10:00:00+00:00",
        ]
    )

    assert "Reconnect with: --since 2026-08-26T10:00:00+00:00" in result.output


def test_runs_spans_reconnects_against_an_api_that_omits_updated_at(invoke, mock_api):
    """The CLI ships to PyPI on its own cadence, so it meets an older API.

    A subscript would raise KeyError under a table it already printed. The
    boundary stays where it is instead.
    """
    older = {key: value for key, value in SAMPLE_SPAN.items() if key != "updated_at"}
    mock_api.get(f"/api/v1/agentic/runs/{SAMPLE_RUN['id']}/spans").respond(
        200, json={"items": [older], "next_cursor": None}
    )

    result = invoke(
        [
            "agentic",
            "runs",
            "spans",
            SAMPLE_RUN["id"],
            "--since",
            "2026-08-26T10:00:00+00:00",
        ]
    )

    assert result.exit_code == 0
    assert "Traceback" not in result.output
    assert "Reconnect with: --since 2026-08-26T10:00:00+00:00" in result.output
    assert "--since cannot advance" in result.output


def test_runs_spans_hint_keeps_a_long_cursor_on_one_line(invoke, mock_api):
    """The hint is pasted, so the cursor must survive the copy.

    A real cursor is about 108 characters and the line runs past 80. Hard
    wrapped, it pastes back cut in three and answers 400.
    """
    cursor = (
        "dXBkYXRlZF9hdHwyMDI2LTA4LTI2VDEwOjAwOjAwLjEyMzQ1NiswMDowMHwzMzMzMzMzMy0z"
        "MzMzLTQzMzMtODMzMy0zMzMzMzMzMzMzMzM"
    )
    mock_api.get(f"/api/v1/agentic/runs/{SAMPLE_RUN['id']}/spans").respond(
        200, json={"items": [SAMPLE_SPAN], "next_cursor": cursor}
    )

    result = invoke(
        [
            "agentic",
            "runs",
            "spans",
            SAMPLE_RUN["id"],
            "--since",
            "2026-08-26T10:00:00+00:00",
        ]
    )

    assert f"--cursor {cursor}" in result.output


def test_runs_spans_warns_on_a_stamp_that_cannot_move_the_boundary(invoke, mock_api):
    """An empty stamp moves the poll no further than a missing one.

    Printed bare it names an empty `--since`, which answers 422 and stops the
    loop this line exists to keep running. It takes the same fallback as a
    null, so it takes the same warning.
    """
    mock_api.get(f"/api/v1/agentic/runs/{SAMPLE_RUN['id']}/spans").respond(
        200,
        json={"items": [{**SAMPLE_SPAN, "updated_at": ""}], "next_cursor": None},
    )

    result = invoke(
        [
            "agentic",
            "runs",
            "spans",
            SAMPLE_RUN["id"],
            "--since",
            "2026-08-26T10:00:00+00:00",
        ]
    )

    assert "--since cannot advance" in result.output
    assert "Reconnect with: --since 2026-08-26T10:00:00+00:00" in result.output


def test_runs_spans_takes_the_newest_usable_stamp_of_the_page(invoke, mock_api):
    """A last row with no stamp must not discard the progress of the page.

    The rows are ordered, so the first usable stamp from the end is the newest
    one. Reading the last row alone would send the caller back to the boundary
    it started from and re-read every row the page just answered.
    """
    mock_api.get(f"/api/v1/agentic/runs/{SAMPLE_RUN['id']}/spans").respond(
        200,
        json={
            "items": [
                {**SAMPLE_SPAN, "updated_at": "2026-08-26T11:00:00Z"},
                {**SAMPLE_SPAN, "updated_at": None},
            ],
            "next_cursor": None,
        },
    )

    result = invoke(
        [
            "agentic",
            "runs",
            "spans",
            SAMPLE_RUN["id"],
            "--since",
            "2026-08-26T10:00:00+00:00",
        ]
    )

    assert "Reconnect with: --since 2026-08-26T11:00:00Z" in result.output
    assert "cannot advance" not in result.output


def test_runs_spans_hint_repeats_a_page_size_the_caller_chose(invoke, mock_api):
    """The hint is pasted, so it carries the whole read and not part of it.

    A drain that starts at 200 rows a page and continues at the default reads
    the run in four times the requests, and the pasted line says nothing.
    """
    mock_api.get(f"/api/v1/agentic/runs/{SAMPLE_RUN['id']}/spans").respond(
        200, json={"items": [SAMPLE_SPAN], "next_cursor": "abc123"}
    )

    result = invoke(["agentic", "runs", "spans", SAMPLE_RUN["id"], "--limit", "100"])

    assert "--limit 100 --cursor abc123" in result.output


def test_runs_spans_hint_repeats_the_scope(invoke, mock_api):
    """Dropped from the pasted line, the next page narrows back to the run.

    The API refuses that cursor, so the drain stops with spans unread rather
    than reading a different set. Either way the pasted line must carry it.
    """
    mock_api.get(f"/api/v1/agentic/runs/{SAMPLE_RUN['id']}/spans").respond(
        200, json={"items": [SAMPLE_SPAN], "next_cursor": "abc123"}
    )

    result = invoke(["agentic", "runs", "spans", SAMPLE_RUN["id"], "--scope", "tree"])

    assert "--scope tree" in result.output


def test_runs_spans_reconnect_hint_repeats_the_scope(invoke, mock_api):
    """A poll loop pastes this line every iteration.

    Without the scope the second iteration watches the root run alone, and it
    never sees a child run's spans close.
    """
    mock_api.get(f"/api/v1/agentic/runs/{SAMPLE_RUN['id']}/spans").respond(
        200,
        json={
            "items": [{**SAMPLE_SPAN, "updated_at": "2026-08-26T11:00:00Z"}],
            "next_cursor": None,
        },
    )

    result = invoke(
        [
            "agentic",
            "runs",
            "spans",
            SAMPLE_RUN["id"],
            "--since",
            "2026-08-26T10:00:00+00:00",
            "--scope",
            "tree",
        ]
    )

    assert "Reconnect with:" in result.output
    assert "--scope tree" in result.output


def test_runs_spans_hint_omits_the_default_scope(invoke, mock_api):
    """The API defaults to the run, so the line stays the one it was."""
    mock_api.get(f"/api/v1/agentic/runs/{SAMPLE_RUN['id']}/spans").respond(
        200, json={"items": [SAMPLE_SPAN], "next_cursor": "abc123"}
    )

    result = invoke(["agentic", "runs", "spans", SAMPLE_RUN["id"]])

    assert "--scope" not in result.output


def test_runs_spans_hint_omits_the_default_page_size(invoke, mock_api):
    """The default needs no flag, and a hint reads better without one."""
    mock_api.get(f"/api/v1/agentic/runs/{SAMPLE_RUN['id']}/spans").respond(
        200, json={"items": [SAMPLE_SPAN], "next_cursor": "abc123"}
    )

    result = invoke(["agentic", "runs", "spans", SAMPLE_RUN["id"]])

    assert "--limit" not in result.output
    assert "--cursor abc123" in result.output


def test_runs_spans_refuses_a_page_size_the_api_refuses(invoke, mock_api):
    """The route is `Query(50, ge=1, le=100)`, so the flag carries its bounds.

    Unbounded, the read reached the API and answered 422 after a round trip.
    """
    result = invoke(["agentic", "runs", "spans", SAMPLE_RUN["id"], "--limit", "200"])

    assert result.exit_code != 0
    assert "100" in result.output


def test_runs_spans_reconnect_line_repeats_a_page_size_the_caller_chose(invoke, mock_api):
    """This is the line a poll loop re-reads on every cycle.

    Dropped here, a loop started at 100 rows a page runs at 50 for the rest of
    its life, which is the failure the next-page echo already prevents.
    """
    mock_api.get(f"/api/v1/agentic/runs/{SAMPLE_RUN['id']}/spans").respond(
        200,
        json={
            "items": [{**SAMPLE_SPAN, "updated_at": "2026-08-26T11:00:00Z"}],
            "next_cursor": None,
        },
    )

    result = invoke(
        [
            "agentic",
            "runs",
            "spans",
            SAMPLE_RUN["id"],
            "--since",
            "2026-08-26T10:00:00+00:00",
            "--limit",
            "100",
        ]
    )

    assert "Reconnect with: --since 2026-08-26T11:00:00Z --limit 100" in result.output


def test_runs_spans_refuses_a_naive_since_before_the_request(invoke, mock_api):
    """A stamp with no offset names no instant, and the API answers 400.

    Refused here it costs no authenticated round trip, and the message names
    the flag and the value.
    """
    result = invoke(
        ["agentic", "runs", "spans", SAMPLE_RUN["id"], "--since", "2026-08-26T10:00:00"]
    )

    assert result.exit_code == 2
    assert "time zone" in result.output


def test_runs_spans_refuses_a_since_that_is_not_a_stamp(invoke, mock_api):
    """`--since yesterday` is not ISO 8601, and the flag says ISO 8601."""
    result = invoke(["agentic", "runs", "spans", SAMPLE_RUN["id"], "--since", "yesterday"])

    assert result.exit_code == 2
    assert "ISO 8601" in result.output


def test_runs_list_refuses_a_page_size_as_json(invoke, mock_api):
    """`runs list` shares _checked_limit with `runs spans`, and answers JSON too.

    Every plain list command refuses through refuse_local, which reads a
    contextvar rather than a parameter. The command must call set_json_mode
    before it refuses. This assertion is what catches an order that is wrong.
    """
    route = mock_api.get("/api/v1/agentic/runs").respond(
        200, json={"items": [], "next_cursor": None}
    )

    result = invoke(["agentic", "runs", "list", "--limit", "0", "--json"])

    assert result.exit_code == 2
    body = json.loads(result.output)
    assert body["error"] is True
    assert body["detail"] == "--limit is not between 1 and 100: 0"
    assert not route.called


def test_runs_list_hint_repeats_a_page_size_the_caller_chose(invoke, mock_api):
    """Every cursor hint of this file repeats the size, not the spans one alone.

    A walk started at 100 rows a page that continues at the default reads the
    set in twice the requests, and the pasted line says nothing.
    """
    mock_api.get("/api/v1/agentic/runs").respond(
        200, json={"items": [SAMPLE_RUN], "next_cursor": "abc123"}
    )

    result = invoke(["agentic", "runs", "list", "--limit", "100"])

    assert "--limit 100 --cursor abc123" in result.output


def test_runs_spans_accepts_the_since_it_printed(invoke, mock_api):
    """The round trip the whole flag exists for.

    The API writes `Z` and the `Reconnect with:` line prints what it wrote, so
    the value this command answers must be one it takes back. `fromisoformat`
    reads a `Z` only from Python 3.11, and this package supports 3.10, so a
    test that only ever passes `+00:00` would stay green while the loop is
    dead on the oldest interpreter the package claims.
    """
    stamp = "2026-08-23T10:00:09Z"
    route = mock_api.get(f"/api/v1/agentic/runs/{SAMPLE_RUN['id']}/spans").respond(
        200,
        json={"items": [{**SAMPLE_SPAN, "updated_at": stamp}], "next_cursor": None},
    )

    printed = invoke(
        ["agentic", "runs", "spans", SAMPLE_RUN["id"], "--since", "2026-08-26T10:00:00+00:00"]
    )
    assert f"Reconnect with: --since {stamp}" in printed.output

    replayed = invoke(["agentic", "runs", "spans", SAMPLE_RUN["id"], "--since", stamp])

    assert replayed.exit_code == 0
    assert route.calls[-1].request.url.params["since"] == "2026-08-23T10:00:09+00:00"


def test_runs_spans_reports_a_bad_since_as_json_when_asked(invoke, mock_api):
    """A poll drives this command with --json, and parses what it prints."""
    result = invoke(
        ["agentic", "runs", "spans", SAMPLE_RUN["id"], "--since", "yesterday", "--json"]
    )

    assert result.exit_code == 2
    body = json.loads(result.output)
    assert body["error"] is True
    assert "--since" in body["detail"]


def test_runs_list_hint_repeats_the_filters_the_read_carried(invoke, mock_api):
    """A cursor is a keyset position and carries no filter.

    Pasted without them the read answers page two of the unfiltered set, with
    a 200 and nothing to say the filter was lost.
    """
    mock_api.get("/api/v1/agentic/runs").respond(
        200, json={"items": [SAMPLE_RUN], "next_cursor": "abc123"}
    )

    result = invoke(["agentic", "runs", "list", "--status", "failed", "--all"])

    assert "--status failed --all --cursor abc123" in result.output


def test_runs_list_hint_quotes_a_value_a_shell_would_read(invoke, mock_api):
    """The hint is pasted into a shell, so a glob must not reach it.

    `crm.*` unquoted dies in zsh as `no matches found`, and in bash it matches
    a file and pages a filter the caller never named.
    """
    mock_api.get("/api/v1/agentic/runs").respond(
        200, json={"items": [SAMPLE_RUN], "next_cursor": "abc123"}
    )

    result = invoke(["agentic", "runs", "list", "--status", "crm.*"])

    assert "--status 'crm.*'" in result.output


def test_runs_spans_reports_a_limit_the_api_refuses_as_json(invoke, mock_api):
    """A range on the Option renders a usage box, and a poll cannot parse one.

    The bound is checked in the command, so `--json` answers the shape
    _handle_error answers.
    """
    result = invoke(["agentic", "runs", "spans", SAMPLE_RUN["id"], "--limit", "200", "--json"])

    assert result.exit_code == 2
    body = json.loads(result.output)
    assert body["error"] is True
    assert "--limit" in body["detail"]


def test_runs_spans_warns_when_the_api_reports_no_no_call_reason(invoke, mock_api):
    """An absent key is not a null one.

    A null says this span was the call. No key says the API does not report
    the fact, so the column is blank on every row and reads as a run that
    gated nothing.
    """
    older = {key: value for key, value in SAMPLE_SPAN.items() if key != "no_call_reason"}
    mock_api.get(f"/api/v1/agentic/runs/{SAMPLE_RUN['id']}/spans").respond(
        200, json={"items": [older], "next_cursor": None}
    )

    result = invoke(["agentic", "runs", "spans", SAMPLE_RUN["id"]])

    assert "does not report no_call_reason" in result.output


def test_runs_spans_stays_quiet_when_a_span_was_the_call(invoke, mock_api):
    """A null is the common answer, and it is not a warning."""
    mock_api.get(f"/api/v1/agentic/runs/{SAMPLE_RUN['id']}/spans").respond(
        200, json={"items": [SAMPLE_SPAN], "next_cursor": None}
    )

    result = invoke(["agentic", "runs", "spans", SAMPLE_RUN["id"]])

    assert "does not report" not in result.output


def test_runs_spans_idle_poll_warns_of_nothing(invoke, mock_api):
    """An empty page repeats the boundary, and that is the correct answer.

    It reads like the stuck poll on the line below, so only the stuck one
    carries the warning.
    """
    mock_api.get(f"/api/v1/agentic/runs/{SAMPLE_RUN['id']}/spans").respond(
        200, json={"items": [], "next_cursor": None}
    )

    result = invoke(
        [
            "agentic",
            "runs",
            "spans",
            SAMPLE_RUN["id"],
            "--since",
            "2026-08-26T10:00:00+00:00",
        ]
    )

    assert "cannot advance" not in result.output


def test_runs_spans_refuses_an_empty_since_rather_than_dropping_it(invoke, mock_api):
    """An empty value is a failed extraction, and it must not read silently.

    A poll builds `--since` from the last page. Dropped, the read loses its
    filter and its order, and the loop re-reads the whole run on every poll
    with nothing to say so. It is refused instead, and no request is made.
    """
    route = mock_api.get(f"/api/v1/agentic/runs/{SAMPLE_RUN['id']}/spans").respond(
        200, json={"items": [], "next_cursor": None}
    )

    result = invoke(["agentic", "runs", "spans", SAMPLE_RUN["id"], "--since", ""])

    assert result.exit_code == 2
    assert not route.calls


def test_runs_get_shows_the_definition_key(invoke, mock_api):
    run = {
        **SAMPLE_RUN,
        "capability_id": "company.search",
        "definition_key": "company.search",
        "contract_version": 7,
    }
    mock_api.get(f"/api/v1/agentic/runs/{run['id']}").respond(200, json=run)
    result = invoke(["agentic", "runs", "get", run["id"]])
    assert result.exit_code == 0
    assert "company.search" in result.output
    assert "Contract version" in result.output


def test_runs_get_preserves_null_capability(invoke, mock_api):
    run = {**SAMPLE_RUN, "capability_id": None, "contract_version": None}
    mock_api.get(f"/api/v1/agentic/runs/{run['id']}").respond(200, json=run)
    result = invoke(["agentic", "runs", "get", run["id"], "--json"])
    body = json.loads(result.output)
    assert body["capability_id"] is None
    assert body["contract_version"] is None


def test_run_list_json_keeps_identity(invoke, mock_api):
    run = {**SAMPLE_RUN, "capability_id": "signals.search", "contract_version": 4}
    mock_api.get("/api/v1/agentic/runs").respond(200, json={"items": [run], "next_cursor": None})
    result = invoke(["agentic", "runs", "list", "--json"])
    item = json.loads(result.output)["items"][0]
    assert item["capability_id"] == "signals.search"
    assert item["contract_version"] == 4


# -- the idempotency key the caller names --------------------------------------


@pytest.mark.parametrize("key", UNSENDABLE_KEYS)
def test_runs_start_refuses_a_key_the_header_refuses(invoke, mock_api, key):
    """A key that cannot travel is refused before any HTTP call."""
    mock_api.post("/api/v1/agentic/runs").respond(200, json=SAMPLE_RUN)

    result = invoke(
        [
            "agentic",
            "runs",
            "start",
            "--definition",
            SAMPLE_RUN["definition_id"],
            "--idempotency-key",
            key,
            "--json",
        ]
    )

    assert result.exit_code == 2, result.output
    body = json.loads(result.output)
    assert body["error"] is True
    assert body["status_code"] is None
    assert "--idempotency-key" in body["detail"]
    assert not mock_api.calls


def test_runs_start_never_mints_a_key_for_an_empty_flag(invoke, mock_api):
    """An unset shell variable must not silently disable the duplicate guard."""
    mock_api.post("/api/v1/agentic/runs").respond(200, json=SAMPLE_RUN)

    result = invoke(
        [
            "agentic",
            "runs",
            "start",
            "--definition",
            SAMPLE_RUN["definition_id"],
            "--idempotency-key",
            "",
        ]
    )

    assert result.exit_code == 2
    assert not mock_api.calls


def test_runs_start_sends_a_key_at_the_length_bound(invoke, mock_api):
    """HEADER_KEY_MAX_LENGTH is the last length the header check accepts."""
    route = mock_api.post("/api/v1/agentic/runs").respond(200, json=SAMPLE_RUN)
    key = "x" * HEADER_KEY_MAX_LENGTH

    result = invoke(
        [
            "agentic",
            "runs",
            "start",
            "--definition",
            SAMPLE_RUN["definition_id"],
            "--idempotency-key",
            key,
        ]
    )

    assert result.exit_code == 0, result.output
    assert route.calls[0].request.headers["Idempotency-Key"] == key


@pytest.mark.parametrize("json_output", [False, True])
def test_runs_progress(invoke, mock_api, json_output):
    data = {
        "run_id": SAMPLE_RUN["id"],
        "status": "running",
        "stages": [
            {
                "name": "Finding companies",
                "status": "running",
                "updated_at": None,
                "activity": [
                    {"id": "tool-1", "kind": "tool", "name": "Web search", "status": "running"}
                ],
            }
        ],
    }
    route = mock_api.get(f"/api/v1/agentic/runs/{SAMPLE_RUN['id']}/progress").respond(
        200, json=data
    )
    result = invoke(
        ["agentic", "runs", "progress", SAMPLE_RUN["id"]] + (["--json"] if json_output else [])
    )
    assert result.exit_code == 0
    assert route.called
    assert "running" in result.output
    assert "Web search" in result.output
    if json_output:
        assert json.loads(result.output) == data


SIGNALS_PROGRESS = {
    "run_id": SAMPLE_RUN["id"],
    "status": "running",
    "stages": [],
    "steps": [
        {
            "key": "find_signals",
            "label": "Find signals",
            "status": "completed",
            "percent": 100,
            "activity": None,
        },
        {
            "key": "enrich_companies",
            "label": "Enrich companies",
            "status": "running",
            "percent": 50,
            "activity": "Looking up Acme",
        },
    ],
    "rows": [
        {
            "id": "r1",
            "prospect_id": "pr1",
            "company": {"name": "Acme", "domain": "acme.com", "logo_url": None},
            "signal": {
                "type": "funding",
                "summary": "Acme raised a Series A",
                "source_url": None,
                "date": "2026-11-01",
            },
            "enrichment": {
                "state": "done",
                "industry": "Fintech",
                "location": "London",
                "employees": "11-50",
                "error": None,
            },
            "people": {
                "state": "done",
                "items": [
                    {
                        "id": "p1",
                        "name": "Ada Lovelace",
                        "title": "CEO",
                        "avatar_url": None,
                        "prospect_person_id": "pp1",
                    }
                ],
                "error": None,
            },
        },
        {
            "id": "r2",
            "prospect_id": None,
            "company": {"name": "Ghost", "domain": "ghost.io", "logo_url": None},
            "signal": {
                "type": "hiring",
                "summary": "Ghost is hiring",
                "source_url": None,
                "date": "2026-11-02",
            },
            "enrichment": {
                "state": "failed",
                "industry": None,
                "location": None,
                "employees": None,
                "error": "no website found",
            },
            "people": {"state": "pending", "items": [], "error": None},
        },
    ],
}


def test_runs_progress_renders_signals_steps_and_rows(invoke, mock_api):
    mock_api.get(f"/api/v1/agentic/runs/{SAMPLE_RUN['id']}/progress").respond(
        200, json=SIGNALS_PROGRESS
    )
    result = invoke(["agentic", "runs", "progress", SAMPLE_RUN["id"]])
    assert result.exit_code == 0
    out = " ".join(result.output.split())
    assert "Enrich companies" in out
    assert "50%" in out
    assert "Looking" in out
    assert "Series" in out
    assert "2026-11-01" in out
    assert "Ada Lovelace" in out
    assert "Not found" in out
    assert "website" in out


def test_runs_progress_hides_stage_tool_activity_when_steps_are_present(invoke, mock_api):
    stage = {
        "name": "Finding signals",
        "status": "running",
        "updated_at": None,
        "activity": [{"kind": "tool", "name": "signals.find", "status": "running"}],
    }
    progress = {**SIGNALS_PROGRESS, "stages": [stage]}
    mock_api.get(f"/api/v1/agentic/runs/{SAMPLE_RUN['id']}/progress").respond(200, json=progress)
    result = invoke(["agentic", "runs", "progress", SAMPLE_RUN["id"]])
    assert result.exit_code == 0
    assert "signals.find" not in result.output


def test_runs_progress_skips_a_person_with_no_name(invoke, mock_api):
    row = SIGNALS_PROGRESS["rows"][0]
    nameless = {
        "id": "p2",
        "name": None,
        "title": None,
        "avatar_url": None,
        "prospect_person_id": None,
    }
    people = {**row["people"], "items": [*row["people"]["items"], nameless]}
    progress = {**SIGNALS_PROGRESS, "rows": [{**row, "people": people}]}
    mock_api.get(f"/api/v1/agentic/runs/{SAMPLE_RUN['id']}/progress").respond(200, json=progress)
    result = invoke(["agentic", "runs", "progress", SAMPLE_RUN["id"]])
    assert result.exit_code == 0
    assert "Ada Lovelace," not in result.output


def test_runs_progress_json_passes_signals_fields_through(invoke, mock_api):
    mock_api.get(f"/api/v1/agentic/runs/{SAMPLE_RUN['id']}/progress").respond(
        200, json=SIGNALS_PROGRESS
    )
    result = invoke(["agentic", "runs", "progress", SAMPLE_RUN["id"], "--json"])
    assert json.loads(result.output) == SIGNALS_PROGRESS


def test_runs_progress_without_steps_prints_no_signals_tables(invoke, mock_api):
    mock_api.get(f"/api/v1/agentic/runs/{SAMPLE_RUN['id']}/progress").respond(
        200,
        json={
            "run_id": SAMPLE_RUN["id"],
            "status": "running",
            "stages": [],
            "steps": None,
            "rows": None,
        },
    )
    result = invoke(["agentic", "runs", "progress", SAMPLE_RUN["id"]])
    assert result.exit_code == 0
    assert "Signals found" not in result.output


@pytest.mark.parametrize("status,exit_code", [(404, 3), (403, 4), (422, 2)])
def test_runs_progress_errors(invoke, mock_api, status, exit_code):
    mock_api.get(f"/api/v1/agentic/runs/{SAMPLE_RUN['id']}/progress").respond(
        status, json={"detail": "Unavailable"}
    )
    result = invoke(["agentic", "runs", "progress", SAMPLE_RUN["id"], "--json"])
    assert result.exit_code == exit_code
    assert json.loads(result.output)["status_code"] == status


#: The `Title` cell, read from the column list itself.
TITLE_COLUMN = [key for key, _ in _LIST_FIELDS].index("title")


def test_runs_list_names_a_signals_run_by_its_title(invoke, mock_api, table_column):
    """Every Signals Run shares one definition name, so the title tells them apart."""
    run = {**SAMPLE_RUN, "capability_id": "signals.search", "title": "UK fintech"}
    mock_api.get("/api/v1/agentic/runs").respond(200, json={"items": [run], "next_cursor": None})

    result = invoke(["agentic", "runs", "list", "--key", "signals.search"])

    assert result.exit_code == 0
    assert "Title" in result.output
    assert table_column(result.output, TITLE_COLUMN).replace(" ", "") == "UKfintech"


def test_runs_list_sends_the_source_it_is_given(invoke, mock_api):
    """A schedule starts a run with the `trigger` source."""
    route = mock_api.get("/api/v1/agentic/runs").respond(
        200, json={"items": [], "next_cursor": None}
    )

    result = invoke(["agentic", "runs", "list", "--source", "trigger"])

    assert result.exit_code == 0
    assert route.calls[0].request.url.params["source"] == "trigger"


def test_runs_list_sends_no_source_by_default(invoke, mock_api):
    route = mock_api.get("/api/v1/agentic/runs").respond(
        200, json={"items": [], "next_cursor": None}
    )

    invoke(["agentic", "runs", "list"])

    assert "source" not in route.calls[0].request.url.params


def test_runs_list_keeps_the_source_in_the_next_page_hint(invoke, mock_api):
    mock_api.get("/api/v1/agentic/runs").respond(
        200, json={"items": [SAMPLE_RUN], "next_cursor": "next"}
    )

    result = invoke(["agentic", "runs", "list", "--source", "trigger"])

    assert "--source trigger" in " ".join(result.output.split())


# --- the name and the saved search of a run ----------------------------------


def test_runs_start_sends_the_name(invoke, mock_api):
    route = mock_api.post("/api/v1/agentic/runs").respond(200, json=SAMPLE_RUN)

    result = invoke(
        [
            "agentic",
            "runs",
            "start",
            "--definition",
            SAMPLE_RUN["definition_id"],
            "--title",
            "Weekly fintech",
        ]
    )

    assert result.exit_code == 0, result.output
    body = json.loads(route.calls[0].request.content)
    assert body["title"] == "Weekly fintech"


def test_runs_start_sends_no_name_by_default(invoke, mock_api):
    route = mock_api.post("/api/v1/agentic/runs").respond(200, json=SAMPLE_RUN)

    invoke(["agentic", "runs", "start", "--definition", SAMPLE_RUN["definition_id"]])

    assert "title" not in json.loads(route.calls[0].request.content)


def test_runs_rename_sends_the_name(invoke, mock_api):
    renamed = {**SAMPLE_RUN, "title": "Weekly fintech", "custom_title": "Weekly fintech"}
    route = mock_api.patch(f"/api/v1/agentic/runs/{SAMPLE_RUN['id']}").respond(200, json=renamed)

    result = invoke(["agentic", "runs", "rename", SAMPLE_RUN["id"], "--title", "Weekly fintech"])

    assert result.exit_code == 0, result.output
    assert json.loads(route.calls[0].request.content) == {"title": "Weekly fintech"}
    assert "Weekly fintech" in result.output


def test_runs_rename_json(invoke, mock_api):
    renamed = {**SAMPLE_RUN, "title": "Weekly fintech"}
    mock_api.patch(f"/api/v1/agentic/runs/{SAMPLE_RUN['id']}").respond(200, json=renamed)

    result = invoke(
        ["agentic", "runs", "rename", SAMPLE_RUN["id"], "--title", "Weekly fintech", "--json"]
    )

    assert json.loads(result.output)["title"] == "Weekly fintech"


def test_runs_rename_clear_sends_null(invoke, mock_api):
    route = mock_api.patch(f"/api/v1/agentic/runs/{SAMPLE_RUN['id']}").respond(200, json=SAMPLE_RUN)

    result = invoke(["agentic", "runs", "rename", SAMPLE_RUN["id"], "--clear"])

    assert result.exit_code == 0, result.output
    assert json.loads(route.calls[0].request.content) == {"title": None}


@pytest.mark.parametrize(
    "flags",
    [
        pytest.param([], id="neither"),
        pytest.param(["--title", "x", "--clear"], id="both"),
        pytest.param(["--title", "x" * 201], id="too_long"),
        pytest.param(["--title", "   "], id="blank"),
    ],
)
def test_runs_rename_refuses_locally(invoke, mock_api, flags):
    route = mock_api.patch(f"/api/v1/agentic/runs/{SAMPLE_RUN['id']}").respond(200, json=SAMPLE_RUN)

    result = invoke(["agentic", "runs", "rename", SAMPLE_RUN["id"], *flags, "--json"])

    assert result.exit_code == 2, result.output
    assert not route.called


@pytest.mark.parametrize("status,exit_code", [(404, 3), (422, 2), (403, 4)])
def test_runs_rename_errors(invoke, mock_api, status, exit_code):
    mock_api.patch(f"/api/v1/agentic/runs/{SAMPLE_RUN['id']}").respond(
        status, json={"detail": "refused"}
    )

    result = invoke(["agentic", "runs", "rename", SAMPLE_RUN["id"], "--title", "x", "--json"])

    assert result.exit_code == exit_code
    assert json.loads(result.output)["status_code"] == status


def test_runs_get_prints_the_title_and_the_saved_search(invoke, mock_api):
    run = {**SAMPLE_RUN, "title": "My strategy", "saved_search_name": "Weekly"}
    mock_api.get(f"/api/v1/agentic/runs/{SAMPLE_RUN['id']}").respond(200, json=run)

    result = invoke(["agentic", "runs", "get", SAMPLE_RUN["id"]])

    assert result.exit_code == 0, result.output
    assert "My strategy" in result.output
    assert "Weekly" in result.output


def _sent_then_lost(sent: list[str]):
    """Records the key the request carries, then loses the answer."""

    def side_effect(request):
        sent.append(request.headers["Idempotency-Key"])
        raise httpx.ConnectError("network down")

    return side_effect


@pytest.mark.parametrize(
    "target", [["--definition", SAMPLE_RUN["definition_id"]], ["--key", "signals.search"]]
)
def test_runs_start_prints_the_key_before_the_call(invoke, mock_api, target):
    """The answer is lost after the call, so only a key printed before it can retry the run."""
    sent: list[str] = []
    mock_api.post("/api/v1/agentic/runs").mock(side_effect=_sent_then_lost(sent))

    result = invoke(["agentic", "runs", "start", *target])

    assert result.exit_code == 1
    assert f"--idempotency-key {sent[0]}" in result.stderr


def test_runs_start_json_keeps_the_key_off_stdout(invoke, mock_api):
    route = mock_api.post("/api/v1/agentic/runs").respond(200, json=SAMPLE_RUN)

    result = invoke(
        ["agentic", "runs", "start", "--definition", SAMPLE_RUN["definition_id"], "--json"]
    )

    key = route.calls[0].request.headers["Idempotency-Key"]
    assert f"--idempotency-key {key}" in result.stderr
    assert json.loads(result.stdout) == SAMPLE_RUN
