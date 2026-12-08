"""Tests for the agentic saved-search commands."""

import json

import pytest

from tests.conftest import UNSENDABLE_KEYS

BASE = "/api/v1/agentic/saved-searches"
SEARCH_ID = "11111111-1111-4111-8111-111111111111"
RUN_ID = "22222222-2222-4222-8222-222222222222"
DEFINITION_ID = "33333333-3333-4333-8333-333333333333"

SIGNALS = "signals.search"
SUMMARY = {
    "id": SEARCH_ID,
    "capability_id": SIGNALS,
    "definition_key": SIGNALS,
    "contract_version": 3,
    "name": "UK fintech",
    "last_run_id": RUN_ID,
    "last_run_at": "2026-08-28T10:00:00Z",
    "created_at": "2026-08-28T09:00:00Z",
    "updated_at": "2026-08-28T10:00:00.123456Z",
    "description": "Hiring a head of RevOps",
}
SCHEDULE = {"cron": "0 9 * * 1", "timezone": "Europe/London"}
#: A list item also carries the schedule an enabled trigger gives the search.
LIST_ITEM = {**SUMMARY, "schedule": SCHEDULE}
BRIEF = {
    "query": "UK fintech hiring a head of RevOps",
    "about": "company",
    "recency": "3m",
    "watch": [{"domain": "acme.test"}],
}
DETAIL = {**SUMMARY, "brief": BRIEF}
RUN = {
    "id": RUN_ID,
    "definition_id": DEFINITION_ID,
    "definition_name": "Signals Search",
    "status": "queued",
    "outcome": "started",
}
PROSPECT = {
    "id": "44444444-4444-4444-8444-444444444444",
    "company_name": "Acme",
    "company_domain": "acme.test",
    "review_state": "new",
    "opportunity_score": 80,
    "opportunity_reason": "Good fit",
    "recommended_action": "Review",
    "people_state": "pending",
    "people_state_reason": None,
    "crm_company_id": None,
    "first_seen_at": "2026-08-28T10:00:00Z",
    "last_seen_at": "2026-08-28T10:00:00Z",
    "created_at": "2026-08-28T10:00:00Z",
    "updated_at": "2026-08-28T10:00:00Z",
}
DIFF_ITEM = {
    "change_kinds": ["new", "new_signals"],
    "first_seen_at": "2026-08-28T10:00:00Z",
    "last_seen_at": "2026-08-28T10:00:00Z",
    "prospect": PROSPECT,
}


def test_create_sends_name_and_full_brief(invoke, mock_api):
    route = mock_api.post(BASE).respond(201, json=DETAIL)

    result = invoke(
        [
            "agentic",
            "saved-searches",
            "create",
            "--key",
            SIGNALS,
            "--name",
            "UK fintech",
            "--brief",
            json.dumps(BRIEF),
        ]
    )

    assert result.exit_code == 0
    assert json.loads(route.calls[0].request.content) == {
        "definition_key": SIGNALS,
        "name": "UK fintech",
        "brief": BRIEF,
    }
    assert "UK fintech" in result.output
    assert "recency" in result.output


def test_create_json_keeps_the_detail(invoke, mock_api):
    mock_api.post(BASE).respond(201, json=DETAIL)

    result = invoke(
        [
            "agentic",
            "saved-searches",
            "create",
            "--key",
            SIGNALS,
            "--name",
            "UK fintech",
            "--brief",
            json.dumps(BRIEF),
            "--json",
        ]
    )

    assert json.loads(result.output) == DETAIL


def test_create_refuses_non_object_brief_before_request(invoke, mock_api):
    route = mock_api.post(BASE).respond(201, json=DETAIL)

    result = invoke(
        [
            "agentic",
            "saved-searches",
            "create",
            "--key",
            SIGNALS,
            "--name",
            "UK fintech",
            "--brief",
            "[]",
            "--json",
        ]
    )

    assert result.exit_code == 2
    assert json.loads(result.output)["detail"].startswith("--brief")
    assert not route.called


def test_create_refuses_invalid_json_before_request(invoke, mock_api):
    route = mock_api.post(BASE).respond(201, json=DETAIL)

    result = invoke(
        [
            "agentic",
            "saved-searches",
            "create",
            "--key",
            SIGNALS,
            "--name",
            "UK fintech",
            "--brief",
            "not-json",
        ]
    )

    assert result.exit_code == 2
    assert "--brief is not valid JSON" in result.output
    assert not route.called


def test_list_sends_page_options_and_prints_summary(invoke, mock_api):
    route = mock_api.get(BASE).respond(200, json={"items": [SUMMARY], "next_cursor": "next"})

    result = invoke(
        [
            "agentic",
            "saved-searches",
            "list",
            "--key",
            SIGNALS,
            "--cursor",
            "current",
            "--limit",
            "10",
        ]
    )

    assert result.exit_code == 0
    assert "UK fintech" in result.output
    assert f"--key {SIGNALS} --limit 10 --cursor next" in result.output
    params = route.calls[0].request.url.params
    assert params["definition_key"] == SIGNALS
    assert params["cursor"] == "current"
    assert params["limit"] == "10"


def test_list_forwards_an_empty_cursor_for_api_validation(invoke, mock_api):
    route = mock_api.get(BASE).respond(400, json={"detail": "cursor is empty"})

    result = invoke(["agentic", "saved-searches", "list", "--key", SIGNALS, "--cursor", ""])

    assert result.exit_code == 1
    assert route.calls[0].request.url.params["cursor"] == ""


def test_list_refuses_invalid_limit_before_request(invoke, mock_api):
    route = mock_api.get(BASE).respond(200, json={"items": [], "next_cursor": None})

    result = invoke(
        [
            "agentic",
            "saved-searches",
            "list",
            "--key",
            SIGNALS,
            "--limit",
            "101",
            "--json",
        ]
    )

    assert result.exit_code == 2
    assert json.loads(result.output)["detail"].startswith("--limit")
    assert not route.called


def test_list_json_keeps_the_page(invoke, mock_api):
    page = {"items": [SUMMARY], "next_cursor": "next"}
    mock_api.get(BASE).respond(200, json=page)

    result = invoke(["agentic", "saved-searches", "list", "--key", SIGNALS, "--json"])

    assert json.loads(result.output) == page


def test_list_without_a_next_cursor_prints_no_hint(invoke, mock_api):
    mock_api.get(BASE).respond(200, json={"items": [], "next_cursor": None})

    result = invoke(["agentic", "saved-searches", "list", "--key", SIGNALS])

    assert result.exit_code == 0
    assert "Next page" not in result.output


def test_list_combines_multiple_capabilities(invoke, mock_api, table_column):
    people = {**SUMMARY, "id": RUN_ID, "definition_key": "people.search", "name": "Leaders"}
    route = mock_api.get(BASE).respond(
        200, json={"items": [SUMMARY, people], "next_cursor": "next"}
    )

    result = invoke(
        [
            "agentic",
            "saved-searches",
            "list",
            "--key",
            SIGNALS,
            "--key",
            "people.search",
        ]
    )

    assert result.exit_code == 0
    request = route.calls[-1].request
    assert request.url.params.get_list("definition_key") == [SIGNALS, "people.search"]
    assert "--key signals.search --key people.search" in result.output
    assert "Type" in result.output
    assert "signals.search" in table_column(result.output, 2)
    assert "people.search" in table_column(result.output, 2)


def test_get_prints_detail_and_full_brief(invoke, mock_api):
    mock_api.get(f"{BASE}/{SEARCH_ID}").respond(200, json=DETAIL)

    result = invoke(["agentic", "saved-searches", "get", SEARCH_ID])

    assert result.exit_code == 0
    assert "UK fintech" in result.output
    assert "recency" in result.output


@pytest.mark.parametrize(("schedule", "cell"), [(SCHEDULE, "09**1Europe/London"), (None, "")])
def test_list_shows_the_schedule_of_each_search(invoke, mock_api, table_column, schedule, cell):
    item = {**SUMMARY, "schedule": schedule}
    mock_api.get(BASE).respond(200, json={"items": [item], "next_cursor": None})

    result = invoke(["agentic", "saved-searches", "list", "--key", SIGNALS])

    assert result.exit_code == 0
    # The cell folds, and the reader drops the fold points and their spaces.
    assert table_column(result.output, 2).replace(" ", "") == cell


def test_schedule_get_prints_the_schedule_or_none(invoke, mock_api):
    route = mock_api.get(f"{BASE}/{SEARCH_ID}/schedule")
    route.respond(200, json={"schedule": SCHEDULE})

    result = invoke(["agentic", "saved-searches", "schedule", "get", SEARCH_ID])
    assert result.exit_code == 0
    assert "0 9 * * 1" in result.output
    assert "Europe/London" in result.output

    route.respond(200, json={"schedule": None})
    result = invoke(["agentic", "saved-searches", "schedule", "get", SEARCH_ID])
    assert "No schedule" in result.output


@pytest.mark.parametrize(
    ("outcome", "words"),
    [
        ("started", "started"),
        ("not_enough_credits", "did not start: not enough credits"),
        ("budget_reached", "did not start: the spend limit for the day was reached"),
        ("not_started", "did not start"),
    ],
)
def test_schedule_get_prints_the_last_scheduled_run(invoke, mock_api, outcome, words):
    last_start = {"outcome": outcome, "at": "2026-11-24T09:00:00Z"}
    mock_api.get(f"{BASE}/{SEARCH_ID}/schedule").respond(
        200, json={"schedule": {**SCHEDULE, "last_start": last_start}}
    )

    result = invoke(["agentic", "saved-searches", "schedule", "get", SEARCH_ID])

    assert result.exit_code == 0
    assert "Last scheduled run:" in result.output
    assert words in result.output
    assert "2026-11-24" in result.output


def test_schedule_get_prints_no_last_run_before_the_first(invoke, mock_api):
    mock_api.get(f"{BASE}/{SEARCH_ID}/schedule").respond(
        200, json={"schedule": {**SCHEDULE, "last_start": None}}
    )

    result = invoke(["agentic", "saved-searches", "schedule", "get", SEARCH_ID])

    assert "Last scheduled run" not in result.output


def test_schedule_set_sends_the_cron_and_zone(invoke, mock_api):
    route = mock_api.put(f"{BASE}/{SEARCH_ID}/schedule").respond(200, json={"schedule": SCHEDULE})

    result = invoke(
        [
            "agentic",
            "saved-searches",
            "schedule",
            "set",
            SEARCH_ID,
            "--cron",
            "0 9 * * 1",
            "--timezone",
            "Europe/London",
            "--json",
        ]
    )

    assert result.exit_code == 0
    assert json.loads(route.calls[0].request.content) == SCHEDULE
    assert json.loads(result.output) == {"schedule": SCHEDULE}


def test_schedule_set_maps_an_unrunnable_schedule_to_exit_one(invoke, mock_api):
    mock_api.put(f"{BASE}/{SEARCH_ID}/schedule").respond(
        422, json={"detail": {"code": "schedule_invalid", "message": "never fires"}}
    )

    result = invoke(
        ["agentic", "saved-searches", "schedule", "set", SEARCH_ID, "--cron", "0 0 30 2 *"]
    )

    assert result.exit_code != 0


def test_schedule_clear_confirms_then_deletes(invoke, mock_api):
    route = mock_api.delete(f"{BASE}/{SEARCH_ID}/schedule").respond(204)

    refused = invoke(["agentic", "saved-searches", "schedule", "clear", SEARCH_ID], input="n\n")
    assert refused.exit_code != 0
    assert not route.called

    result = invoke(["agentic", "saved-searches", "schedule", "clear", SEARCH_ID, "--yes"])
    assert result.exit_code == 0
    assert route.called


PAUSE = {"reason": "inactivity", "since": "2026-11-20T06:00:00Z"}
PAUSED_SCHEDULE = {**SCHEDULE, "paused": PAUSE}
OTHER_ID = "77777777-7777-4777-8777-777777777777"
PAUSED_ITEM = {
    "id": SEARCH_ID,
    "name": "UK fintech",
    "capability_id": SIGNALS,
    "paused_at": "2026-11-20T06:00:00Z",
}
PAUSED_PAGE = {"paused_since": "2026-11-20T06:00:00Z", "searches": [PAUSED_ITEM]}
RESUME_ANSWER = {
    "resumed": [{"id": SEARCH_ID, "name": "UK fintech", "capability_id": SIGNALS}],
    "not_resumed": [
        {
            "id": OTHER_ID,
            "name": "",
            "capability_id": "",
            "reason": "This search no longer exists.",
        }
    ],
}
LAPSED = {
    "error": "Plan Limit",
    "message": "Your subscription has ended, so schedules cannot start.",
    "type": "entitlement",
    "code": "subscription_lapsed",
    "context": {
        "code": "subscription_lapsed",
        "message": "Your subscription has ended, so schedules cannot start.",
        "remedy": "Choose a plan in Settings > Billing.",
    },
}


def test_schedule_get_shows_a_pause_and_its_date(invoke, mock_api):
    mock_api.get(f"{BASE}/{SEARCH_ID}/schedule").respond(200, json={"schedule": PAUSED_SCHEDULE})

    result = invoke(["agentic", "saved-searches", "schedule", "get", SEARCH_ID])

    assert result.exit_code == 0
    assert "0 9 * * 1" in result.output
    assert "Paused since 2026-11-20: no recent activity in the organization." in result.output
    assert "schedule resume" in result.output


def test_schedule_get_shows_no_pause_for_a_running_schedule(invoke, mock_api):
    mock_api.get(f"{BASE}/{SEARCH_ID}/schedule").respond(
        200, json={"schedule": {**SCHEDULE, "paused": None}}
    )

    result = invoke(["agentic", "saved-searches", "schedule", "get", SEARCH_ID])

    assert result.exit_code == 0
    assert "Paused" not in result.output


def test_schedule_get_json_keeps_the_pause(invoke, mock_api):
    mock_api.get(f"{BASE}/{SEARCH_ID}/schedule").respond(200, json={"schedule": PAUSED_SCHEDULE})

    result = invoke(["agentic", "saved-searches", "schedule", "get", SEARCH_ID, "--json"])

    assert json.loads(result.output) == {"schedule": PAUSED_SCHEDULE}


def test_list_marks_a_paused_schedule(invoke, mock_api, table_column):
    item = {**SUMMARY, "schedule": PAUSED_SCHEDULE}
    mock_api.get(BASE).respond(200, json={"items": [item], "next_cursor": None})

    result = invoke(["agentic", "saved-searches", "list", "--key", SIGNALS])

    assert result.exit_code == 0
    assert table_column(result.output, 2).replace(" ", "") == "09**1Europe/London(paused)"


def test_list_json_keeps_the_pause(invoke, mock_api):
    page = {"items": [{**SUMMARY, "schedule": PAUSED_SCHEDULE}], "next_cursor": None}
    mock_api.get(BASE).respond(200, json=page)

    result = invoke(["agentic", "saved-searches", "list", "--key", SIGNALS, "--json"])

    assert json.loads(result.output) == page


def test_schedule_paused_lists_the_paused_searches(invoke, mock_api, table_column):
    mock_api.get(f"{BASE}/schedules/paused").respond(200, json=PAUSED_PAGE)

    result = invoke(["agentic", "saved-searches", "schedule", "paused"])

    assert result.exit_code == 0
    assert "Paused since:" in result.output
    assert "2026-11-20" in result.output
    assert table_column(result.output, 0) == SEARCH_ID
    assert table_column(result.output, 1) == "UK fintech"
    assert "schedule resume" in result.output


def test_schedule_paused_says_when_nothing_is_paused(invoke, mock_api):
    mock_api.get(f"{BASE}/schedules/paused").respond(
        200, json={"paused_since": None, "searches": []}
    )

    result = invoke(["agentic", "saved-searches", "schedule", "paused"])

    assert result.exit_code == 0
    assert "No scheduled search is paused." in result.output


def test_schedule_paused_json_keeps_the_answer(invoke, mock_api):
    mock_api.get(f"{BASE}/schedules/paused").respond(200, json=PAUSED_PAGE)

    result = invoke(["agentic", "saved-searches", "schedule", "paused", "--json"])

    assert json.loads(result.output) == PAUSED_PAGE


def test_schedule_paused_maps_a_refusal_to_its_exit_code(invoke, mock_api):
    mock_api.get(f"{BASE}/schedules/paused").respond(403, json={"detail": "Forbidden"})

    result = invoke(["agentic", "saved-searches", "schedule", "paused"])

    assert result.exit_code == 4


def test_schedule_resume_confirms_before_it_resumes(invoke, mock_api):
    route = mock_api.post(f"{BASE}/schedules/resume").respond(200, json=RESUME_ANSWER)

    result = invoke(["agentic", "saved-searches", "schedule", "resume"], input="n\n")

    assert result.exit_code != 0
    assert not route.called


def test_schedule_resume_prints_resumed_and_not_resumed(invoke, mock_api, table_column):
    route = mock_api.post(f"{BASE}/schedules/resume").respond(200, json=RESUME_ANSWER)

    result = invoke(["agentic", "saved-searches", "schedule", "resume", "--yes"])

    assert result.exit_code == 0
    assert route.calls[0].request.content in (b"", b"{}")
    assert "Resumed 1 scheduled search" in result.output
    assert "UK fintech" in result.output
    assert "1 not resumed" in result.output
    # Two tables print. The reader joins one column of both.
    assert table_column(result.output, 0) == SEARCH_ID + OTHER_ID
    assert "This search no longer exists." in result.output


def test_schedule_resume_skips_the_prompt_with_ac_yes(invoke, mock_api, monkeypatch):
    monkeypatch.setenv("AC_YES", "1")
    route = mock_api.post(f"{BASE}/schedules/resume").respond(200, json=RESUME_ANSWER)

    result = invoke(["agentic", "saved-searches", "schedule", "resume"])

    assert result.exit_code == 0
    assert route.called


def test_schedule_resume_says_when_nothing_was_paused(invoke, mock_api):
    mock_api.post(f"{BASE}/schedules/resume").respond(200, json={"resumed": [], "not_resumed": []})

    result = invoke(["agentic", "saved-searches", "schedule", "resume", "--yes"])

    assert result.exit_code == 0
    assert "No scheduled search was paused." in result.output


def test_schedule_resume_json_keeps_the_answer(invoke, mock_api):
    mock_api.post(f"{BASE}/schedules/resume").respond(200, json=RESUME_ANSWER)

    result = invoke(["agentic", "saved-searches", "schedule", "resume", "--yes", "--json"])

    assert json.loads(result.output) == RESUME_ANSWER


def test_schedule_resume_prints_the_lapsed_subscription_refusal(invoke, mock_api):
    mock_api.post(f"{BASE}/schedules/resume").respond(402, json=LAPSED)

    result = invoke(["agentic", "saved-searches", "schedule", "resume", "--yes"])

    assert result.exit_code == 6
    assert "subscription has ended" in result.output
    assert "Choose a plan" in result.output


@pytest.mark.parametrize(("status", "code"), [(403, 4), (404, 3)])
def test_schedule_resume_maps_a_refusal_to_its_exit_code(invoke, mock_api, status, code):
    mock_api.post(f"{BASE}/schedules/resume").respond(status, json={"detail": "refused"})

    result = invoke(["agentic", "saved-searches", "schedule", "resume", "--yes", "--json"])

    assert result.exit_code == code
    assert json.loads(result.output)["status_code"] == status


def test_get_prints_the_description(invoke, mock_api):
    mock_api.get(f"{BASE}/{SEARCH_ID}").respond(200, json=DETAIL)

    result = invoke(["agentic", "saved-searches", "get", SEARCH_ID])

    assert "Description:" in result.output
    assert "Hiring a head of RevOps" in result.output


def test_get_json_keeps_detail(invoke, mock_api):
    mock_api.get(f"{BASE}/{SEARCH_ID}").respond(200, json=DETAIL)

    result = invoke(["agentic", "saved-searches", "get", SEARCH_ID, "--json"])

    assert json.loads(result.output) == DETAIL


def test_get_maps_not_found_to_exit_three(invoke, mock_api):
    mock_api.get(f"{BASE}/{SEARCH_ID}").respond(404, json={"detail": "saved search not found"})

    result = invoke(["agentic", "saved-searches", "get", SEARCH_ID])

    assert result.exit_code == 3


def test_patch_sends_only_named_fields_and_opaque_token(invoke, mock_api):
    route = mock_api.patch(f"{BASE}/{SEARCH_ID}").respond(200, json=DETAIL)

    result = invoke(
        [
            "agentic",
            "saved-searches",
            "patch",
            SEARCH_ID,
            "--expected-updated-at",
            "opaque-token",
            "--brief",
            '{"query":"UK fintechs that raised a funding round","about":"auto","recency":"3m"}',
        ]
    )

    assert result.exit_code == 0
    assert json.loads(route.calls[0].request.content) == {
        "expected_updated_at": "opaque-token",
        "brief": {
            "query": "UK fintechs that raised a funding round",
            "about": "auto",
            "recency": "3m",
        },
    }


def test_patch_can_rename_without_replacing_brief(invoke, mock_api):
    route = mock_api.patch(f"{BASE}/{SEARCH_ID}").respond(200, json=DETAIL)

    result = invoke(
        [
            "agentic",
            "saved-searches",
            "patch",
            SEARCH_ID,
            "--expected-updated-at",
            "opaque-token",
            "--name",
            "New name",
            "--json",
        ]
    )

    assert result.exit_code == 0
    assert json.loads(route.calls[0].request.content) == {
        "expected_updated_at": "opaque-token",
        "name": "New name",
    }
    assert json.loads(result.output) == DETAIL


def test_patch_refuses_no_change_before_request(invoke, mock_api):
    route = mock_api.patch(f"{BASE}/{SEARCH_ID}").respond(200, json=DETAIL)

    result = invoke(
        [
            "agentic",
            "saved-searches",
            "patch",
            SEARCH_ID,
            "--expected-updated-at",
            "opaque-token",
            "--json",
        ]
    )

    assert result.exit_code == 2
    detail = json.loads(result.output)["detail"]
    for flag in ("--name", "--brief", "--watch-list-id", "--clear-watch-list-id"):
        assert flag in detail
    assert not route.called


def test_delete_asks_for_confirmation(invoke, mock_api):
    route = mock_api.delete(f"{BASE}/{SEARCH_ID}").respond(204)

    result = invoke(["agentic", "saved-searches", "delete", SEARCH_ID], input="n\n")

    assert result.exit_code == 1
    assert not route.called


def test_delete_with_yes_and_json(invoke, mock_api):
    route = mock_api.delete(f"{BASE}/{SEARCH_ID}").respond(204)

    result = invoke(["agentic", "saved-searches", "delete", SEARCH_ID, "--yes", "--json"])

    assert route.called
    assert json.loads(result.output) == {"id": SEARCH_ID, "deleted": True}


def test_delete_with_yes_prints_success(invoke, mock_api):
    mock_api.delete(f"{BASE}/{SEARCH_ID}").respond(204)

    result = invoke(["agentic", "saved-searches", "delete", SEARCH_ID, "--yes"])

    assert result.exit_code == 0
    assert "Saved search deleted" in result.output


def test_start_uses_active_contract_and_given_key(invoke, mock_api):
    route = mock_api.post(f"{BASE}/{SEARCH_ID}/runs").respond(200, json=RUN)

    result = invoke(
        [
            "agentic",
            "saved-searches",
            "start",
            SEARCH_ID,
            "--idempotency-key",
            "delivery-1",
        ]
    )

    assert result.exit_code == 0
    assert json.loads(route.calls[0].request.content) == {}
    assert route.calls[0].request.headers["Idempotency-Key"] == "delivery-1"
    assert RUN_ID in result.output


def test_start_requires_key(invoke, mock_api):
    route = mock_api.post(f"{BASE}/{SEARCH_ID}/runs").respond(200, json=RUN)

    missing_key = invoke(["agentic", "saved-searches", "start", SEARCH_ID])

    assert missing_key.exit_code == 2
    assert not route.called


def test_start_json_keeps_run_detail(invoke, mock_api):
    mock_api.post(f"{BASE}/{SEARCH_ID}/runs").respond(200, json=RUN)

    result = invoke(
        [
            "agentic",
            "saved-searches",
            "start",
            SEARCH_ID,
            "--idempotency-key",
            "delivery-1",
            "--json",
        ]
    )

    assert json.loads(result.output) == RUN


def test_start_reports_duplicate_run(invoke, mock_api):
    mock_api.post(f"{BASE}/{SEARCH_ID}/runs").respond(200, json={**RUN, "outcome": "duplicate"})

    result = invoke(
        [
            "agentic",
            "saved-searches",
            "start",
            SEARCH_ID,
            "--idempotency-key",
            "delivery-1",
        ]
    )

    assert "Duplicate" in result.output


def test_start_maps_in_progress_to_conflict_exit(invoke, mock_api):
    mock_api.post(f"{BASE}/{SEARCH_ID}/runs").respond(
        409, json={"detail": {"code": "start_in_progress"}}
    )

    result = invoke(
        [
            "agentic",
            "saved-searches",
            "start",
            SEARCH_ID,
            "--idempotency-key",
            "delivery-1",
            "--json",
        ]
    )

    assert result.exit_code == 5
    assert json.loads(result.output)["detail"]["code"] == "start_in_progress"


def test_diff_prints_nested_prospect_and_change_reasons(invoke, mock_api, table_column):
    route = mock_api.get(f"{BASE}/{SEARCH_ID}/diff").respond(
        200,
        json={"run_id": RUN_ID, "items": [DIFF_ITEM], "next_cursor": "next"},
    )

    result = invoke(
        [
            "agentic",
            "saved-searches",
            "diff",
            SEARCH_ID,
            "--cursor",
            "current",
            "--limit",
            "5",
        ]
    )

    assert result.exit_code == 0
    assert "Acme" in result.output
    assert "new_signals" in table_column(result.output, 3)
    assert RUN_ID in result.output
    assert "--limit 5 --cursor next" in result.output
    assert route.calls[0].request.url.params["cursor"] == "current"


def test_diff_prints_no_publish_state(invoke, mock_api):
    mock_api.get(f"{BASE}/{SEARCH_ID}/diff").respond(
        200, json={"run_id": None, "items": [], "next_cursor": None}
    )

    result = invoke(["agentic", "saved-searches", "diff", SEARCH_ID])

    assert result.exit_code == 0
    assert "No published run" in result.output


def test_diff_json_keeps_nested_page(invoke, mock_api):
    page = {"run_id": RUN_ID, "items": [DIFF_ITEM], "next_cursor": None}
    mock_api.get(f"{BASE}/{SEARCH_ID}/diff").respond(200, json=page)

    result = invoke(["agentic", "saved-searches", "diff", SEARCH_ID, "--json"])

    assert json.loads(result.output) == page


def test_diff_maps_changed_snapshot_to_conflict_exit(invoke, mock_api):
    mock_api.get(f"{BASE}/{SEARCH_ID}/diff").respond(
        409, json={"detail": "the latest diff changed"}
    )

    result = invoke(["agentic", "saved-searches", "diff", SEARCH_ID])

    assert result.exit_code == 5


@pytest.mark.parametrize("key", UNSENDABLE_KEYS)
def test_start_refuses_a_key_the_header_refuses(invoke, mock_api, key):
    """A key that cannot travel is refused before any HTTP call."""
    route = mock_api.post(f"{BASE}/{SEARCH_ID}/runs").respond(200, json=RUN)

    result = invoke(
        [
            "agentic",
            "saved-searches",
            "start",
            SEARCH_ID,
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
    assert not route.called


@pytest.mark.parametrize("command", ["create", "list"])
def test_a_capability_that_holds_no_saved_search_is_refused_locally(invoke, mock_api, command):
    route = mock_api.get(BASE).respond(200, json={"items": [], "next_cursor": None})
    created = mock_api.post(BASE).respond(201, json=DETAIL)
    arguments = ["agentic", "saved-searches", command, "--key", "people.enrich"]
    if command == "create":
        arguments += [
            "--name",
            "One",
            "--brief",
            json.dumps(BRIEF),
        ]

    result = invoke(arguments)

    assert result.exit_code != 0
    assert "people.enrich" in result.output
    assert not route.calls
    assert not created.calls


def test_get_prints_the_capability_and_the_stored_version(invoke, mock_api):
    mock_api.get(f"{BASE}/{SEARCH_ID}").respond(200, json=DETAIL)

    result = invoke(["agentic", "saved-searches", "get", SEARCH_ID])

    assert result.exit_code == 0
    assert SIGNALS in result.output


def test_create_sends_another_capability_and_its_brief(invoke, mock_api):
    people_brief = {
        "query": "CTOs at acme.test",
        "filters": {"titles": ["CTO"], "target": 10},
    }
    detail = {**DETAIL, "capability_id": "people.search", "brief": people_brief}
    route = mock_api.post(BASE).respond(201, json=detail)

    result = invoke(
        [
            "agentic",
            "saved-searches",
            "create",
            "--key",
            "people.search",
            "--name",
            "EU engineers",
            "--brief",
            json.dumps(people_brief),
            "--json",
        ]
    )

    assert result.exit_code == 0
    assert json.loads(route.calls[0].request.content) == {
        "definition_key": "people.search",
        "name": "EU engineers",
        "brief": people_brief,
    }


def test_create_refuses_the_retired_people_signals_key_without_http(invoke, mock_api):
    result = invoke(
        [
            "agentic",
            "saved-searches",
            "create",
            "--key",
            "people.signals",
            "--name",
            "Marketing leaders",
            "--brief",
            json.dumps({"query": "New marketing leaders", "about": "person"}),
            "--json",
        ]
    )

    assert result.exit_code == 2
    assert "people.signals" in result.output
    assert not mock_api.calls


def test_diff_reports_the_refusal_of_a_product_that_publishes_none(invoke, mock_api):
    mock_api.get(f"{BASE}/{SEARCH_ID}/diff").respond(
        409, json={"detail": "a saved search for this capability has no diff"}
    )

    result = invoke(["agentic", "saved-searches", "diff", SEARCH_ID])

    assert result.exit_code != 0
    assert "no diff" in result.output


def test_patch_sends_a_replacement_brief(invoke, mock_api):
    route = mock_api.patch(f"{BASE}/{SEARCH_ID}").respond(200, json=DETAIL)

    result = invoke(
        [
            "agentic",
            "saved-searches",
            "patch",
            SEARCH_ID,
            "--expected-updated-at",
            "opaque",
            "--brief",
            json.dumps(BRIEF),
        ]
    )

    assert result.exit_code == 0
    assert json.loads(route.calls[0].request.content) == {
        "expected_updated_at": "opaque",
        "brief": BRIEF,
    }


LIST_ID = "55555555-5555-4555-8555-555555555555"
WATCH_BRIEF = {"query": "Any recent sales signal at the company"}
WATCH_DETAIL = {**DETAIL, "brief": WATCH_BRIEF, "watch_list_id": LIST_ID}


def test_create_sends_the_watch_list_id(invoke, mock_api):
    route = mock_api.post(BASE).respond(201, json=WATCH_DETAIL)

    result = invoke(
        [
            "agentic",
            "saved-searches",
            "create",
            "--key",
            SIGNALS,
            "--name",
            "Watched accounts",
            "--brief",
            json.dumps(WATCH_BRIEF),
            "--watch-list-id",
            LIST_ID,
        ]
    )

    assert result.exit_code == 0
    assert json.loads(route.calls[0].request.content) == {
        "definition_key": SIGNALS,
        "name": "Watched accounts",
        "brief": WATCH_BRIEF,
        "watch_list_id": LIST_ID,
    }


def test_the_watch_list_help_says_each_run_checks_the_whole_list():
    from ac_cli.commands.saved_searches import _WATCH_LIST_HELP

    assert "up to 200" in _WATCH_LIST_HELP
    assert "Each Run checks every company on the list" in _WATCH_LIST_HELP
    assert "rotation" not in _WATCH_LIST_HELP


def test_create_reports_a_list_too_large_to_watch(invoke, mock_api):
    mock_api.post(BASE).respond(
        422,
        json={
            "detail": {
                "code": "watch_list_too_large",
                "message": "The CRM list holds 201 companies. A saved search watches at most 200.",
            }
        },
    )

    result = invoke(
        [
            "agentic",
            "saved-searches",
            "create",
            "--key",
            SIGNALS,
            "--name",
            "Watched accounts",
            "--brief",
            json.dumps(WATCH_BRIEF),
            "--watch-list-id",
            LIST_ID,
        ]
    )

    assert result.exit_code == 2
    assert "watches at most 200" in result.output
    assert "(watch_list_too_large)" in result.output


def test_start_reports_a_watch_list_refusal_as_message_and_code(invoke, mock_api):
    mock_api.post(f"{BASE}/{SEARCH_ID}/runs").respond(
        422,
        json={
            "detail": {"code": "watch_list_empty", "message": "The watch list holds no company."}
        },
    )

    result = invoke(["agentic", "saved-searches", "start", SEARCH_ID, "--idempotency-key", "k1"])

    assert result.exit_code == 2
    assert "The watch list holds no company. (watch_list_empty)" in result.output


def test_patch_sends_the_watch_list_id(invoke, mock_api):
    route = mock_api.patch(f"{BASE}/{SEARCH_ID}").respond(200, json=WATCH_DETAIL)

    result = invoke(
        [
            "agentic",
            "saved-searches",
            "patch",
            SEARCH_ID,
            "--expected-updated-at",
            "opaque",
            "--watch-list-id",
            LIST_ID,
        ]
    )

    assert result.exit_code == 0
    assert json.loads(route.calls[0].request.content) == {
        "expected_updated_at": "opaque",
        "watch_list_id": LIST_ID,
    }


def test_patch_clear_sends_a_null_watch_list_id(invoke, mock_api):
    route = mock_api.patch(f"{BASE}/{SEARCH_ID}").respond(200, json=DETAIL)

    result = invoke(
        [
            "agentic",
            "saved-searches",
            "patch",
            SEARCH_ID,
            "--expected-updated-at",
            "opaque",
            "--clear-watch-list-id",
        ]
    )

    assert result.exit_code == 0
    assert json.loads(route.calls[0].request.content) == {
        "expected_updated_at": "opaque",
        "watch_list_id": None,
    }


def test_patch_refuses_both_watch_list_flags_before_request(invoke, mock_api):
    route = mock_api.patch(f"{BASE}/{SEARCH_ID}").respond(200, json=DETAIL)

    result = invoke(
        [
            "agentic",
            "saved-searches",
            "patch",
            SEARCH_ID,
            "--expected-updated-at",
            "opaque",
            "--watch-list-id",
            LIST_ID,
            "--clear-watch-list-id",
            "--json",
        ]
    )

    assert result.exit_code == 2
    assert json.loads(result.output)["detail"] == (
        "use --watch-list-id or --clear-watch-list-id, not both"
    )
    assert not route.called


def test_get_prints_the_watch_list(invoke, mock_api):
    mock_api.get(f"{BASE}/{SEARCH_ID}").respond(200, json=WATCH_DETAIL)

    result = invoke(["agentic", "saved-searches", "get", SEARCH_ID])

    assert result.exit_code == 0
    assert "Watch list:" in result.output
    assert LIST_ID in result.output


OTHER_LIST_ID = "66666666-6666-4666-8666-666666666666"
SOURCE_DETAIL = {
    **WATCH_DETAIL,
    "sources": [
        {
            "id": "77777777-7777-4777-8777-777777777777",
            "kind": "crm_list",
            "list_id": LIST_ID,
            "name": "Q4 targets",
            "sync": True,
        },
        {
            "id": "88888888-8888-4888-8888-888888888888",
            "kind": "csv",
            "name": "accounts.csv",
            "rows": [{"domain": "a.test"}, {"domain": "b.test"}],
        },
    ],
}


def _create(invoke, *flags: str):
    return invoke(
        [
            "agentic",
            "saved-searches",
            "create",
            "--key",
            SIGNALS,
            "--name",
            "Watched accounts",
            "--brief",
            json.dumps(WATCH_BRIEF),
            *flags,
        ]
    )


def test_create_sends_synced_and_fixed_lists(invoke, mock_api):
    route = mock_api.post(BASE).respond(201, json=SOURCE_DETAIL)

    result = _create(invoke, "--source-list", LIST_ID, "--source-list-fixed", OTHER_LIST_ID)

    assert result.exit_code == 0
    assert json.loads(route.calls[0].request.content)["sources"] == [
        {"kind": "crm_list", "list_id": LIST_ID, "sync": True},
        {"kind": "crm_list", "list_id": OTHER_LIST_ID, "sync": False},
    ]


def test_create_sends_the_sources_json(invoke, mock_api):
    route = mock_api.post(BASE).respond(201, json=SOURCE_DETAIL)
    sources = [{"kind": "manual", "rows": [{"domain": "a.test"}]}]

    result = _create(invoke, "--sources", json.dumps(sources))

    assert result.exit_code == 0
    assert json.loads(route.calls[0].request.content)["sources"] == sources


def test_create_refuses_sources_json_that_is_not_a_list(invoke, mock_api):
    result = _create(invoke, "--sources", json.dumps({"kind": "manual"}))

    assert result.exit_code == 2
    assert not mock_api.calls


@pytest.mark.parametrize(
    "flags",
    [
        ("--watch-list-id", LIST_ID, "--source-list", OTHER_LIST_ID),
        ("--sources", "[]", "--source-list", LIST_ID),
    ],
)
def test_create_refuses_two_ways_to_name_the_sources(invoke, mock_api, flags):
    result = _create(invoke, *flags)

    assert result.exit_code == 2
    assert not mock_api.calls


def test_patch_clear_sources_sends_an_empty_set(invoke, mock_api):
    route = mock_api.patch(f"{BASE}/{SEARCH_ID}").respond(200, json=DETAIL)

    result = invoke(
        [
            "agentic",
            "saved-searches",
            "patch",
            SEARCH_ID,
            "--expected-updated-at",
            "opaque",
            "--clear-sources",
        ]
    )

    assert result.exit_code == 0
    assert json.loads(route.calls[0].request.content) == {
        "expected_updated_at": "opaque",
        "sources": [],
    }


def test_patch_sends_a_synced_list_as_the_whole_set(invoke, mock_api):
    route = mock_api.patch(f"{BASE}/{SEARCH_ID}").respond(200, json=SOURCE_DETAIL)

    result = invoke(
        [
            "agentic",
            "saved-searches",
            "patch",
            SEARCH_ID,
            "--expected-updated-at",
            "opaque",
            "--source-list",
            LIST_ID,
        ]
    )

    assert result.exit_code == 0
    assert json.loads(route.calls[0].request.content)["sources"] == [
        {"kind": "crm_list", "list_id": LIST_ID, "sync": True}
    ]


def test_get_prints_each_source(invoke, mock_api):
    mock_api.get(f"{BASE}/{SEARCH_ID}").respond(200, json=SOURCE_DETAIL)

    result = invoke(["agentic", "saved-searches", "get", SEARCH_ID])

    assert result.exit_code == 0
    assert "CRM list Q4 targets, kept in sync" in result.output
    assert "CSV accounts.csv, 2 rows" in result.output


def test_the_source_help_says_what_the_api_refuses_today():
    from ac_cli.commands.saved_searches import (
        _FIXED_LIST_HELP,
        _SOURCE_LIST_HELP,
        _SOURCES_HELP,
    )

    assert "one CRM list kept in sync" in _SOURCE_LIST_HELP
    for text in (_FIXED_LIST_HELP, _SOURCES_HELP):
        assert "The API refuses this today" in text


def test_the_signals_brief_help_shows_the_one_input_shape():
    from ac_cli.commands._helpers import SIGNALS_INPUT_HELP

    for word in (
        "query",
        "about",
        "auto",
        "company",
        "person",
        "recency",
        "1w",
        "1m",
        "3m",
        "6m",
        "12m",
        "watch",
        "linkedin_url",
        "25",
        "10",
        "2000",
        "signal_types",
        "new_role",
    ):
        assert word in SIGNALS_INPUT_HELP
    for gone in (
        "filters",
        "target",
        "layoff",
        "podcast_guest",
        "24m",
        "companies",
        "countries",
    ):
        assert gone not in SIGNALS_INPUT_HELP


def _squeezed(text: str) -> str:
    return "".join(ch for ch in text if ch.isalnum() or ch in "_.")


def test_help_of_create_patch_and_start_carries_the_signals_input(invoke):
    for command in (
        ["agentic", "saved-searches", "create"],
        ["agentic", "saved-searches", "patch"],
        ["agentic", "runs", "start"],
    ):
        result = invoke([*command, "--help"])
        for word in ("about", "recency", "watch", "linkedin_url"):
            assert word in _squeezed(result.output), command
        assert "signals.search" in _squeezed(result.output), command
