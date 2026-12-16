"""Tests for the agentic conversation commands."""

import json

import httpx
import pytest

from tests.conftest import UNSENDABLE_KEYS

BASE = "/api/v1/agentic/conversations"
CONVERSATION_ID = "11111111-1111-4111-8111-111111111111"
MESSAGE_ID = "22222222-2222-4222-8222-222222222222"
USER_ID = "33333333-3333-4333-8333-333333333333"
MESSAGES = f"{BASE}/{CONVERSATION_ID}/messages"

CONVERSATION = {
    "id": CONVERSATION_ID,
    "created_by": USER_ID,
    "title": "A plan for Q4",
    "summary": None,
    "last_activity_at": "2026-08-30T10:00:00Z",
    "created_at": "2026-08-30T09:00:00Z",
}
MESSAGE = {
    "id": MESSAGE_ID,
    "conversation_id": CONVERSATION_ID,
    "role": "user",
    "sender_user_id": USER_ID,
    "text": "what is my pipeline",
    "attachment_count": 0,
    "run_id": None,
    "in_reply_to": None,
    "kind": "reply",
    "created_at": "2026-08-30T10:00:00Z",
}


# --- list ------------------------------------------------------------------


def test_list_reads_the_page(invoke, mock_api):
    route = mock_api.get(BASE).respond(200, json={"items": [CONVERSATION], "next_cursor": None})

    result = invoke(["agentic", "conversations", "list"])

    assert result.exit_code == 0
    assert route.called
    assert "A plan for Q4" in result.output


def test_list_json_keeps_the_page(invoke, mock_api):
    page = {"items": [CONVERSATION], "next_cursor": "abc"}
    mock_api.get(BASE).respond(200, json=page)

    result = invoke(["agentic", "conversations", "list", "--json"])

    assert json.loads(result.output) == page


def test_list_sends_the_cursor_and_the_limit(invoke, mock_api):
    route = mock_api.get(BASE).respond(200, json={"items": [], "next_cursor": None})

    invoke(["agentic", "conversations", "list", "--cursor", "abc", "--limit", "10"])

    assert route.calls[0].request.url.params["cursor"] == "abc"
    assert route.calls[0].request.url.params["limit"] == "10"


def test_list_refuses_a_page_size_the_api_refuses(invoke, mock_api):
    """The flag carries the API bounds, so a bad size never travels.

    The refusal answers JSON, because refuse_local reads a contextvar that
    set_json_mode writes. A command that refuses before it calls set_json_mode
    answers human text to a poll, and this assertion is what catches that.
    """
    route = mock_api.get(BASE).respond(200, json={"items": [], "next_cursor": None})

    result = invoke(["agentic", "conversations", "list", "--limit", "101", "--json"])

    assert result.exit_code == 2
    body = json.loads(result.output)
    assert body["error"] is True
    assert "--limit" in body["detail"]
    assert not route.called


# --- create ----------------------------------------------------------------


def test_create_sends_the_title(invoke, mock_api):
    route = mock_api.post(BASE).respond(201, json=CONVERSATION)

    result = invoke(["agentic", "conversations", "create", "--title", "A plan for Q4"])

    assert result.exit_code == 0
    assert json.loads(route.calls[0].request.content) == {"title": "A plan for Q4"}
    assert CONVERSATION_ID in result.output


def test_create_sends_an_empty_body_with_no_title(invoke, mock_api):
    route = mock_api.post(BASE).respond(201, json={**CONVERSATION, "title": None})

    invoke(["agentic", "conversations", "create"])

    assert json.loads(route.calls[0].request.content) == {}


def test_create_json_keeps_the_conversation(invoke, mock_api):
    mock_api.post(BASE).respond(201, json=CONVERSATION)

    result = invoke(["agentic", "conversations", "create", "--json"])

    assert json.loads(result.output) == CONVERSATION


# --- messages --------------------------------------------------------------


def test_messages_reads_one_conversation(invoke, mock_api):
    route = mock_api.get(MESSAGES).respond(200, json={"items": [MESSAGE], "next_cursor": None})

    result = invoke(["agentic", "conversations", "messages", CONVERSATION_ID])

    assert result.exit_code == 0
    assert route.called
    # The table can wrap the text after adding the message kind column.
    assert "what is my" in result.output
    assert "pipeline" in result.output


def test_messages_tells_the_handoff_from_the_work_report(invoke, mock_api):
    page = {
        "items": [
            {**MESSAGE, "role": "assistant", "text": "I started that.", "kind": "reply"},
            {
                **MESSAGE,
                "id": "44444444-4444-4444-8444-444444444444",
                "role": "assistant",
                "text": "The search found 18 companies.",
                "kind": "report",
            },
        ],
        "next_cursor": None,
    }
    mock_api.get(MESSAGES).respond(200, json=page)

    result = invoke(["agentic", "conversations", "messages", CONVERSATION_ID])

    assert result.exit_code == 0
    assert "reply" in result.output
    assert "report" in result.output


def test_messages_json_keeps_the_page(invoke, mock_api):
    page = {"items": [MESSAGE], "next_cursor": None}
    mock_api.get(MESSAGES).respond(200, json=page)

    result = invoke(["agentic", "conversations", "messages", CONVERSATION_ID, "--json"])

    assert json.loads(result.output) == page


def test_messages_reports_a_conversation_this_person_does_not_own(invoke, mock_api):
    """A missing, a foreign and a colleague's conversation share one answer."""
    mock_api.get(MESSAGES).respond(404, json={"detail": "conversation not found"})

    result = invoke(["agentic", "conversations", "messages", CONVERSATION_ID, "--json"])

    # 3 is what _EXIT_CODES maps a 404 to, and a script reads that code.
    assert result.exit_code == 3
    assert json.loads(result.output)["status_code"] == 404


# --- send ------------------------------------------------------------------


def test_send_posts_the_text_with_a_fresh_key(invoke, mock_api):
    """The key names one delivery, so a fresh one is minted per invocation."""
    route = mock_api.post(MESSAGES).respond(202, json=MESSAGE)

    result = invoke(["agentic", "conversations", "send", CONVERSATION_ID, "what is my pipeline"])

    assert result.exit_code == 0
    request = route.calls[0].request
    assert json.loads(request.content) == {"text": "what is my pipeline"}
    assert len(request.headers["Idempotency-Key"]) > 0
    assert MESSAGE_ID in result.output
    # The id prints on both branches, so the line is what separates a 202 from
    # the 200 a repeated key answers.
    assert "Message sent" in result.output
    assert "Duplicate" not in result.output


def test_send_takes_a_key_the_caller_names(invoke, mock_api):
    route = mock_api.post(MESSAGES).respond(202, json=MESSAGE)

    invoke(
        [
            "agentic",
            "conversations",
            "send",
            CONVERSATION_ID,
            "hello",
            "--idempotency-key",
            "k1",
        ]
    )

    assert route.calls[0].request.headers["Idempotency-Key"] == "k1"


def test_two_sends_mint_two_keys(invoke, mock_api):
    """A key derived from the text would make tomorrow's message a duplicate."""
    route = mock_api.post(MESSAGES).respond(202, json=MESSAGE)

    invoke(["agentic", "conversations", "send", CONVERSATION_ID, "hello"])
    invoke(["agentic", "conversations", "send", CONVERSATION_ID, "hello"])

    first = route.calls[0].request.headers["Idempotency-Key"]
    second = route.calls[1].request.headers["Idempotency-Key"]
    assert first != second


def test_send_reports_a_repeated_key_as_a_duplicate(invoke, mock_api):
    """The API answers 200 with the first message, and never a 409."""
    mock_api.post(MESSAGES).respond(200, json=MESSAGE)

    result = invoke(
        [
            "agentic",
            "conversations",
            "send",
            CONVERSATION_ID,
            "hello",
            "--idempotency-key",
            "k1",
        ]
    )

    assert result.exit_code == 0
    assert "Duplicate" in result.output
    assert "Message sent" not in result.output


def test_send_json_keeps_the_message(invoke, mock_api):
    mock_api.post(MESSAGES).respond(202, json=MESSAGE)

    result = invoke(["agentic", "conversations", "send", CONVERSATION_ID, "hello", "--json"])

    assert json.loads(result.stdout) == MESSAGE


def test_send_reports_a_refused_message(invoke, mock_api):
    mock_api.post(MESSAGES).respond(400, json={"detail": "a message needs text"})

    result = invoke(["agentic", "conversations", "send", CONVERSATION_ID, " ", "--json"])

    # 400 is not in _EXIT_CODES, so it takes the default.
    assert result.exit_code == 1
    assert json.loads(result.stdout)["status_code"] == 400


# -- the idempotency key the caller names --------------------------------------


@pytest.mark.parametrize("key", UNSENDABLE_KEYS)
def test_send_refuses_a_key_the_header_refuses(invoke, mock_api, key):
    """A key that cannot travel is refused before any HTTP call."""
    mock_api.post(MESSAGES).respond(202, json=MESSAGE)

    result = invoke(
        [
            "agentic",
            "conversations",
            "send",
            CONVERSATION_ID,
            "hi",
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


def test_send_never_mints_a_key_for_an_empty_flag(invoke, mock_api):
    """An unset shell variable must not silently disable the duplicate guard."""
    mock_api.post(MESSAGES).respond(202, json=MESSAGE)

    result = invoke(
        ["agentic", "conversations", "send", CONVERSATION_ID, "hi", "--idempotency-key", ""]
    )

    assert result.exit_code == 2
    assert not mock_api.calls


# --- entity refs -----------------------------------------------------------


def test_send_names_the_rows_the_message_is_about(invoke, mock_api):
    """The scope of that conversation then resolves "this company"."""
    route = mock_api.post(MESSAGES).respond(202, json=MESSAGE)

    result = invoke(
        [
            "agentic",
            "conversations",
            "send",
            CONVERSATION_ID,
            "enrich this company",
            "--entity-ref",
            f"crm.company:{USER_ID}",
        ]
    )

    assert result.exit_code == 0
    assert json.loads(route.calls[0].request.content) == {
        "text": "enrich this company",
        "entity_refs": [{"kind": "crm.company", "id": USER_ID}],
    }


def test_send_names_more_than_one_row(invoke, mock_api):
    route = mock_api.post(MESSAGES).respond(202, json=MESSAGE)

    result = invoke(
        [
            "agentic",
            "conversations",
            "send",
            CONVERSATION_ID,
            "compare these",
            "--entity-ref",
            f"crm.company:{USER_ID}",
            "--entity-ref",
            f"crm.company:{MESSAGE_ID}",
        ]
    )

    assert result.exit_code == 0, result.output
    assert json.loads(route.calls[0].request.content)["entity_refs"] == [
        {"kind": "crm.company", "id": USER_ID},
        {"kind": "crm.company", "id": MESSAGE_ID},
    ]


def test_send_omits_the_field_when_no_row_is_named(invoke, mock_api):
    """The body stays the shape every earlier client sent."""
    route = mock_api.post(MESSAGES).respond(202, json=MESSAGE)

    result = invoke(["agentic", "conversations", "send", CONVERSATION_ID, "hello"])

    assert result.exit_code == 0, result.output
    assert json.loads(route.calls[0].request.content) == {"text": "hello"}


def test_send_refuses_a_row_in_the_json_envelope(invoke, mock_api):
    """The refusal runs after `set_json_mode`, so an agent reads an envelope
    and not prose."""
    route = mock_api.post(MESSAGES).respond(202, json=MESSAGE)

    result = invoke(
        [
            "agentic",
            "conversations",
            "send",
            CONVERSATION_ID,
            "hello",
            "--entity-ref",
            "crm.company",
            "--json",
        ]
    )

    assert result.exit_code == 2, result.output
    body = json.loads(result.output)
    assert body["error"] is True
    assert body["status_code"] is None
    assert "--entity-ref" in body["detail"]
    assert not route.called


@pytest.mark.parametrize(
    "value",
    ["crm.company", f"crm.company{USER_ID}", f":{USER_ID}", "crm.company:", " : "],
)
def test_send_refuses_a_row_that_is_no_kind_and_id(invoke, mock_api, value):
    """A typing error must not reach the API as a silent drop."""
    route = mock_api.post(MESSAGES).respond(202, json=MESSAGE)

    result = invoke(
        [
            "agentic",
            "conversations",
            "send",
            CONVERSATION_ID,
            "hello",
            "--entity-ref",
            value,
        ]
    )

    assert result.exit_code == 2
    assert not route.called


# --- draft conversations ---------------------------------------------------

_DRAFT = {"definition_key": "signals.search", "input": {"query": "UK fintech funding"}}


def test_create_opens_a_draft_conversation(invoke, mock_api):
    route = mock_api.post(BASE).respond(
        201, json={**CONVERSATION, "draft_definition_keys": ["signals.search"]}
    )

    result = invoke(
        [
            "agentic",
            "conversations",
            "create",
            "--draft-key",
            "signals.search",
        ]
    )

    assert result.exit_code == 0, result.output
    assert json.loads(route.calls[0].request.content) == {
        "draft_definition_keys": ["signals.search"]
    }
    assert "signals.search" in result.output


def test_list_reads_the_draft_conversations_of_one_capability(invoke, mock_api):
    route = mock_api.get(BASE).respond(200, json={"items": [], "next_cursor": None})

    invoke(["agentic", "conversations", "list", "--draft-key", "signals.search"])

    assert route.calls[0].request.url.params["draft_definition_key"] == "signals.search"


def test_list_sends_no_filter_by_default(invoke, mock_api):
    route = mock_api.get(BASE).respond(200, json={"items": [], "next_cursor": None})

    invoke(["agentic", "conversations", "list"])

    assert "draft_definition_key" not in route.calls[0].request.url.params


def test_send_carries_the_form_state(invoke, mock_api):
    route = mock_api.post(MESSAGES).respond(202, json={**MESSAGE, "draft": _DRAFT})

    result = invoke(
        [
            "agentic",
            "conversations",
            "send",
            CONVERSATION_ID,
            "only fintechs",
            "--draft",
            json.dumps(_DRAFT),
        ]
    )

    assert result.exit_code == 0, result.output
    assert json.loads(route.calls[0].request.content) == {
        "text": "only fintechs",
        "draft": _DRAFT,
    }


@pytest.mark.parametrize(
    "value",
    [
        "not json",
        "[]",
        '{"definition_key": "signals.search"}',
        '{"definition_key": 1, "input": {}}',
        '{"definition_key": "signals.search", "input": []}',
    ],
)
def test_send_refuses_a_draft_of_the_wrong_shape(invoke, mock_api, value):
    route = mock_api.post(MESSAGES).respond(202, json=MESSAGE)

    result = invoke(
        ["agentic", "conversations", "send", CONVERSATION_ID, "hi", "--draft", value, "--json"]
    )

    assert result.exit_code == 2, result.output
    assert "--draft" in json.loads(result.output)["detail"]
    assert not route.called


def test_send_reports_an_oversized_draft(invoke, mock_api):
    mock_api.post(MESSAGES).respond(413, json={"detail": "a draft holds 65536 bytes at most"})

    result = invoke(
        ["agentic", "conversations", "send", CONVERSATION_ID, "hi", "--draft", json.dumps(_DRAFT)]
    )

    assert result.exit_code != 0
    assert "65536" in result.output


def test_messages_json_keeps_the_draft(invoke, mock_api):
    page = {"items": [{**MESSAGE, "draft": _DRAFT}], "next_cursor": None}
    mock_api.get(MESSAGES).respond(200, json=page)

    result = invoke(["agentic", "conversations", "messages", CONVERSATION_ID, "--json"])

    assert json.loads(result.output)["items"][0]["draft"] == _DRAFT


def test_send_carries_the_title_of_the_form(invoke, mock_api):
    draft = {**_DRAFT, "title": "Weekly fintech"}
    route = mock_api.post(MESSAGES).respond(202, json={**MESSAGE, "draft": draft})

    result = invoke(
        ["agentic", "conversations", "send", CONVERSATION_ID, "hi", "--draft", json.dumps(draft)]
    )

    assert result.exit_code == 0, result.output
    assert json.loads(route.calls[0].request.content)["draft"] == draft


def test_send_refuses_a_title_that_is_not_text(invoke, mock_api):
    route = mock_api.post(MESSAGES).respond(202, json=MESSAGE)
    draft = json.dumps({**_DRAFT, "title": 3})

    result = invoke(
        ["agentic", "conversations", "send", CONVERSATION_ID, "hi", "--draft", draft, "--json"]
    )

    assert result.exit_code == 2, result.output
    assert not route.called


def test_send_prints_the_key_before_the_call(invoke, mock_api):
    """The answer is lost after the call, so only a key printed before it can retry the message."""
    sent: list[str] = []

    def side_effect(request):
        sent.append(request.headers["Idempotency-Key"])
        raise httpx.ConnectError("network down")

    mock_api.post(MESSAGES).mock(side_effect=side_effect)

    result = invoke(["agentic", "conversations", "send", CONVERSATION_ID, "hello"])

    assert result.exit_code == 1
    assert f"--idempotency-key {sent[0]}" in result.stderr
