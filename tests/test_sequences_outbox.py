"""Tests for sequences outbox commands."""

import json

SAMPLE_PENDING = {
    "id": "draft-1",
    "recipient_name": "Jane Doe",
    "subject": "Partnership opportunity",
    "body": "Hi Jane...",
    "sequence_name": "Q1 Outreach",
    "step_order": 1,
}

SAMPLE_SENT = {
    "id": "sent-1",
    "recipient_name": "Jane Doe",
    "subject": "Partnership opportunity",
    "status": "delivered",
    "sent_at": "2026-03-10T10:00:00Z",
}


def test_outbox_pending(invoke, mock_api):
    mock_api.get("/api/v1/sequences/outbox/pending").respond(
        200,
        json={"data": [SAMPLE_PENDING], "total": 1, "limit": 50, "offset": 0, "has_more": False},
    )
    result = invoke(["sequences", "outbox", "pending"])
    assert result.exit_code == 0
    assert "Jane Doe" in result.output
    assert "Partnership" in result.output
    assert "1 total" in result.output


def test_outbox_pending_json(invoke, mock_api):
    mock_api.get("/api/v1/sequences/outbox/pending").respond(
        200,
        json={"data": [SAMPLE_PENDING], "total": 1, "limit": 50, "offset": 0, "has_more": False},
    )
    result = invoke(["sequences", "outbox", "pending", "--json"])
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["data"][0]["id"] == "draft-1"


def test_outbox_pending_with_filters(invoke, mock_api):
    mock_api.get("/api/v1/sequences/outbox/pending").respond(
        200, json={"data": [], "total": 0, "limit": 50, "offset": 0, "has_more": False}
    )
    result = invoke(
        ["sequences", "outbox", "pending", "--sequence-id", "seq-1", "--step-id", "step-1"]
    )
    assert result.exit_code == 0


def test_outbox_pending_with_offset(invoke, mock_api):
    route = mock_api.get("/api/v1/sequences/outbox/pending").respond(
        200,
        json={"data": [SAMPLE_PENDING], "total": 11, "limit": 50, "offset": 10, "has_more": False},
    )
    result = invoke(["sequences", "outbox", "pending", "--offset", "10"])
    assert result.exit_code == 0
    assert "11 total" in result.output
    req = route.calls[0].request
    assert "offset=10" in str(req.url)


def test_outbox_sent(invoke, mock_api):
    mock_api.get("/api/v1/sequences/outbox/sent").respond(
        200, json={"data": [SAMPLE_SENT], "total": 1, "limit": 50, "offset": 0, "has_more": False}
    )
    result = invoke(["sequences", "outbox", "sent"])
    assert result.exit_code == 0
    assert "Jane Doe" in result.output
    assert "1 total" in result.output


def test_outbox_sent_json(invoke, mock_api):
    mock_api.get("/api/v1/sequences/outbox/sent").respond(
        200, json={"data": [SAMPLE_SENT], "total": 1, "limit": 50, "offset": 0, "has_more": False}
    )
    result = invoke(["sequences", "outbox", "sent", "--json"])
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["data"][0]["status"] == "delivered"


def test_outbox_sent_with_offset(invoke, mock_api):
    route = mock_api.get("/api/v1/sequences/outbox/sent").respond(
        200, json={"data": [SAMPLE_SENT], "total": 20, "limit": 50, "offset": 5, "has_more": False}
    )
    result = invoke(["sequences", "outbox", "sent", "--offset", "5"])
    assert result.exit_code == 0
    assert "20 total" in result.output
    req = route.calls[0].request
    assert "offset=5" in str(req.url)


def test_outbox_step_drafts(invoke, mock_api):
    mock_api.get("/api/v1/sequences/outbox/step-drafts").respond(
        200,
        json={"data": [SAMPLE_PENDING], "total": 1, "limit": 50, "offset": 0, "has_more": False},
    )
    result = invoke(
        ["sequences", "outbox", "step-drafts", "--sequence-id", "seq-1", "--step-id", "step-1"]
    )
    assert result.exit_code == 0
    assert "Jane Doe" in result.output
    assert "1 total" in result.output


def test_outbox_step_drafts_json(invoke, mock_api):
    mock_api.get("/api/v1/sequences/outbox/step-drafts").respond(
        200,
        json={"data": [SAMPLE_PENDING], "total": 1, "limit": 50, "offset": 0, "has_more": False},
    )
    result = invoke(
        [
            "sequences",
            "outbox",
            "step-drafts",
            "--sequence-id",
            "seq-1",
            "--step-id",
            "step-1",
            "--json",
        ]
    )
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["data"][0]["id"] == "draft-1"


def test_outbox_step_drafts_with_offset(invoke, mock_api):
    route = mock_api.get("/api/v1/sequences/outbox/step-drafts").respond(
        200,
        json={"data": [SAMPLE_PENDING], "total": 15, "limit": 50, "offset": 5, "has_more": False},
    )
    result = invoke(
        [
            "sequences",
            "outbox",
            "step-drafts",
            "--sequence-id",
            "seq-1",
            "--step-id",
            "step-1",
            "--offset",
            "5",
        ]
    )
    assert result.exit_code == 0
    assert "15 total" in result.output
    req = route.calls[0].request
    assert "offset=5" in str(req.url)


def test_outbox_update_draft(invoke, mock_api):
    updated = {**SAMPLE_PENDING, "subject": "New subject"}
    route = mock_api.patch("/api/v1/crm/communications/draft-1").respond(200, json=updated)
    result = invoke(["sequences", "outbox", "update-draft", "draft-1", "--subject", "New subject"])
    assert result.exit_code == 0
    assert "Updated draft" in result.output
    assert json.loads(route.calls.last.request.content) == {"subject": "New subject"}


def test_outbox_update_draft_sends_the_body_as_content(invoke, mock_api):
    """The draft lives in crm_communications, whose edit route reads `content`."""
    route = mock_api.patch("/api/v1/crm/communications/draft-1").respond(200, json={})
    result = invoke(
        [
            "sequences",
            "outbox",
            "update-draft",
            "draft-1",
            "--subject",
            "Hello again",
            "--body",
            "New body",
        ]
    )
    assert result.exit_code == 0
    assert json.loads(route.calls.last.request.content) == {
        "subject": "Hello again",
        "content": "New body",
    }


def test_outbox_update_draft_no_fields(invoke, mock_api):
    result = invoke(["sequences", "outbox", "update-draft", "draft-1"])
    assert result.exit_code == 1
    assert "No fields" in result.output


def test_outbox_approve(invoke, mock_api):
    route = mock_api.post("/api/v1/crm/communications/draft-1/approve").respond(
        200, json={"sent": True}
    )
    result = invoke(["sequences", "outbox", "approve", "draft-1"])
    assert result.exit_code == 0
    assert "Approved" in result.output
    assert route.calls.last.request.content == b""


def test_outbox_approve_sends_overrides_as_subject_and_content(invoke, mock_api):
    route = mock_api.post("/api/v1/crm/communications/draft-1/approve").respond(
        200, json={"sent": True}
    )
    result = invoke(["sequences", "outbox", "approve", "draft-1", "--subject", "S", "--body", "B"])
    assert result.exit_code == 0
    assert json.loads(route.calls.last.request.content) == {"subject": "S", "content": "B"}


def test_outbox_approve_json(invoke, mock_api):
    mock_api.post("/api/v1/crm/communications/draft-1/approve").respond(200, json={"sent": True})
    result = invoke(["sequences", "outbox", "approve", "draft-1", "--json"])
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["sent"] is True


def test_outbox_reject(invoke, mock_api):
    mock_api.post("/api/v1/crm/communications/draft-1/reject").respond(200, json={"rejected": True})
    result = invoke(
        [
            "sequences",
            "outbox",
            "reject",
            "draft-1",
            "--action",
            "regenerate",
            "--reason",
            "Too formal",
        ]
    )
    assert result.exit_code == 0
    assert "Rejected" in result.output
    assert "regenerate" in result.output


def test_outbox_reject_json(invoke, mock_api):
    mock_api.post("/api/v1/crm/communications/draft-1/reject").respond(200, json={"rejected": True})
    result = invoke(
        ["sequences", "outbox", "reject", "draft-1", "--action", "remove_recipient", "--json"]
    )
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["rejected"] is True


# ----- ENG-712: `ac sequences outbox edit` (PATCH /crm/communications/{id}) -----
# These edits hit the new canonical communications endpoint rather than the
# legacy /sequences/outbox/* PATCH so the new awaiting_approval edit-tracking
# (is_edited + edit_summary on communication_ai_metadata) fires server-side.


def test_outbox_edit_subject_only(invoke, mock_api):
    route = mock_api.patch("/api/v1/crm/communications/draft-1").respond(
        200, json={"id": "draft-1", "subject": "Edited subject"}
    )
    result = invoke(["sequences", "outbox", "edit", "draft-1", "--subject", "Edited subject"])
    assert result.exit_code == 0
    assert "Edited draft" in result.output
    body = json.loads(route.calls[0].request.content.decode())
    assert body == {"subject": "Edited subject"}


def test_outbox_edit_body_only(invoke, mock_api):
    route = mock_api.patch("/api/v1/crm/communications/draft-1").respond(
        200, json={"id": "draft-1", "content": "Edited body"}
    )
    result = invoke(["sequences", "outbox", "edit", "draft-1", "--body", "Edited body"])
    assert result.exit_code == 0
    body = json.loads(route.calls[0].request.content.decode())
    # CLI must map --body → API field "content" (the canonical communications schema).
    assert body == {"content": "Edited body"}


def test_outbox_edit_both_subject_and_body(invoke, mock_api):
    route = mock_api.patch("/api/v1/crm/communications/draft-1").respond(
        200, json={"id": "draft-1"}
    )
    result = invoke(
        [
            "sequences",
            "outbox",
            "edit",
            "draft-1",
            "--subject",
            "Edited subject",
            "--body",
            "Edited body",
        ]
    )
    assert result.exit_code == 0
    body = json.loads(route.calls[0].request.content.decode())
    assert body == {"subject": "Edited subject", "content": "Edited body"}


def test_outbox_edit_json_flag(invoke, mock_api):
    mock_api.patch("/api/v1/crm/communications/draft-1").respond(
        200, json={"id": "draft-1", "subject": "Edited"}
    )
    result = invoke(["sequences", "outbox", "edit", "draft-1", "--subject", "Edited", "--json"])
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["id"] == "draft-1"


def test_outbox_edit_missing_all_fields_errors(invoke, mock_api):
    result = invoke(["sequences", "outbox", "edit", "draft-1"])
    assert result.exit_code == 2  # BadParameter → typer exits 2
    assert "subject" in result.output.lower() or "body" in result.output.lower()


def test_outbox_edit_body_and_body_file_mutually_exclusive(invoke, mock_api, tmp_path):
    body_file = tmp_path / "draft.txt"
    body_file.write_text("From file")
    result = invoke(
        [
            "sequences",
            "outbox",
            "edit",
            "draft-1",
            "--body",
            "inline",
            "--body-file",
            str(body_file),
        ]
    )
    assert result.exit_code == 2
    assert "body" in result.output.lower()


def test_outbox_edit_body_file_sends_file_contents(invoke, mock_api, tmp_path):
    body_file = tmp_path / "draft.txt"
    body_file.write_text("Body loaded from file\n\nSecond paragraph.")
    route = mock_api.patch("/api/v1/crm/communications/draft-1").respond(
        200, json={"id": "draft-1"}
    )
    result = invoke(["sequences", "outbox", "edit", "draft-1", "--body-file", str(body_file)])
    assert result.exit_code == 0
    body = json.loads(route.calls[0].request.content.decode())
    assert body == {"content": "Body loaded from file\n\nSecond paragraph."}


def test_outbox_regenerate(invoke, mock_api):
    mock_api.post("/api/v1/crm/communications/draft-1/regenerate").respond(
        200, json={"regenerated": True}
    )
    result = invoke(
        ["sequences", "outbox", "regenerate", "draft-1", "--instruction", "Make it shorter"]
    )
    assert result.exit_code == 0
    assert "Regenerating 1 drafts from draft-1" in result.output


def test_outbox_regenerate_saves_feedback_on_the_sequence(invoke, mock_api):
    route = mock_api.post("/api/v1/crm/communications/draft-1/regenerate").respond(
        200, json={"regenerated_count": 1}
    )
    result = invoke(
        [
            "sequences",
            "outbox",
            "regenerate",
            "draft-1",
            "--instruction",
            "Write in British English.",
            "--apply-to-sequence",
        ]
    )
    assert result.exit_code == 0
    body = json.loads(route.calls[0].request.content.decode())
    assert body == {"instruction": "Write in British English.", "apply_to_sequence": True}


def test_outbox_regenerate_applies_feedback_to_the_writing_style(invoke, mock_api):
    route = mock_api.post("/api/v1/crm/communications/draft-1/regenerate").respond(
        200, json={"regenerated_count": 1}
    )
    result = invoke(
        [
            "sequences",
            "outbox",
            "regenerate",
            "draft-1",
            "--instruction",
            "Shorter.",
            "--apply-to-writing-style",
        ]
    )
    assert result.exit_code == 0
    body = json.loads(route.calls[0].request.content.decode())
    assert body == {"instruction": "Shorter.", "apply_to_writing_style": True}


def test_outbox_regenerate_step_scope_reports_the_count(invoke, mock_api):
    mock_api.post("/api/v1/crm/communications/draft-1/regenerate").respond(
        200, json={"regenerated_count": 8}
    )
    result = invoke(["sequences", "outbox", "regenerate", "draft-1", "--scope", "step"])
    assert result.exit_code == 0
    assert "Regenerating 8 drafts from draft-1" in result.output


def test_outbox_regenerate_json(invoke, mock_api):
    mock_api.post("/api/v1/crm/communications/draft-1/regenerate").respond(
        200, json={"regenerated": True}
    )
    result = invoke(["sequences", "outbox", "regenerate", "draft-1", "--json"])
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["regenerated"] is True
