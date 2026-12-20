"""Tests for sequences steps commands."""

import json

SAMPLE_STEP = {
    "id": "step-1",
    "sequence_id": "seq-1",
    "type": "message",
    "step_order": 1,
    "message_template": "Hi {{name}}",
    "prompt": None,
    "delay_value": None,
    "delay_unit": None,
}


def test_steps_create(invoke, mock_api):
    mock_api.post("/api/v1/sequences/sequences/seq-1/steps").respond(201, json=SAMPLE_STEP)
    result = invoke(
        [
            "sequences",
            "steps",
            "create",
            "seq-1",
            "--type",
            "message",
            "--message-template",
            "Hi {{name}}",
        ]
    )
    assert result.exit_code == 0
    assert "Created step: message (step-1)" in result.output


def test_steps_create_json(invoke, mock_api):
    mock_api.post("/api/v1/sequences/sequences/seq-1/steps").respond(201, json=SAMPLE_STEP)
    result = invoke(["sequences", "steps", "create", "seq-1", "--type", "message", "--json"])
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["type"] == "message"


def test_steps_update(invoke, mock_api):
    updated = {**SAMPLE_STEP, "message_template": "Hello {{name}}"}
    mock_api.patch("/api/v1/sequences/sequences/seq-1/steps/step-1").respond(200, json=updated)
    result = invoke(
        ["sequences", "steps", "update", "seq-1", "step-1", "--message-template", "Hello {{name}}"]
    )
    assert result.exit_code == 0
    assert "Updated step" in result.output


def test_steps_update_no_fields(invoke, mock_api):
    result = invoke(["sequences", "steps", "update", "seq-1", "step-1"])
    assert result.exit_code == 1
    assert "No fields" in result.output


def test_steps_delete_with_yes(invoke, mock_api):
    mock_api.delete("/api/v1/sequences/sequences/seq-1/steps/step-1").respond(204)
    result = invoke(["sequences", "steps", "delete", "seq-1", "step-1", "--yes"])
    assert result.exit_code == 0
    assert "Deleted" in result.output


def test_steps_delete_aborted(invoke, mock_api):
    result = invoke(["sequences", "steps", "delete", "seq-1", "step-1"], input="n\n")
    assert result.exit_code == 1
    assert "Aborted" in result.output


def test_steps_reorder(invoke, mock_api):
    mock_api.put("/api/v1/sequences/sequences/seq-1/steps/reorder").respond(
        200, json={"reordered": True}
    )
    result = invoke(
        ["sequences", "steps", "reorder", "seq-1", "--step-ids", "step-2,step-1,step-3"]
    )
    assert result.exit_code == 0
    assert "Reordered 3 steps" in result.output


def test_steps_reorder_json(invoke, mock_api):
    mock_api.put("/api/v1/sequences/sequences/seq-1/steps/reorder").respond(
        200, json={"reordered": True}
    )
    result = invoke(
        ["sequences", "steps", "reorder", "seq-1", "--step-ids", "step-2,step-1", "--json"]
    )
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["reordered"] is True


STATS = {
    "sequence_id": "seq-1",
    "steps": [
        {
            "step_id": "s1",
            "step_order": 1,
            "step_type": "message",
            "recipients_total": 50,
            "recipients_sent": 48,
            "recipients_failed": 2,
            "messages_sent": 48,
        },
        {
            "step_id": "s2",
            "step_order": 2,
            "step_type": "delay",
            "recipients_total": 40,
            "recipients_sent": 38,
            "recipients_failed": 0,
            "messages_sent": 0,
        },
    ],
}


def test_steps_stats(invoke, mock_api):
    mock_api.get("/api/v1/sequences/sequences/seq-1/step-stats").respond(200, json=STATS)
    result = invoke(["sequences", "steps", "stats", "seq-1"])
    assert result.exit_code == 0
    assert "Step Statistics" in result.output
    assert "delay" in result.output
    assert "50" in result.output


def test_steps_stats_json(invoke, mock_api):
    mock_api.get("/api/v1/sequences/sequences/seq-1/step-stats").respond(200, json=STATS)
    result = invoke(["sequences", "steps", "stats", "seq-1", "--json"])
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["steps"][0]["recipients_total"] == 50


def test_steps_stats_empty(invoke, mock_api):
    mock_api.get("/api/v1/sequences/sequences/seq-1/step-stats").respond(
        200, json={"sequence_id": "seq-1", "steps": []}
    )
    result = invoke(["sequences", "steps", "stats", "seq-1"])
    assert result.exit_code == 0
    assert "No step statistics" in result.output


def test_steps_retry(invoke, mock_api):
    mock_api.post("/api/v1/sequences/sequences/seq-1/steps/step-1/retry").respond(
        200, json={"retried": 3}
    )
    result = invoke(["sequences", "steps", "retry", "seq-1", "step-1"])
    assert result.exit_code == 0
    assert "3" in result.output


def test_steps_retry_json(invoke, mock_api):
    mock_api.post("/api/v1/sequences/sequences/seq-1/steps/step-1/retry").respond(
        200, json={"retried": 3}
    )
    result = invoke(["sequences", "steps", "retry", "seq-1", "step-1", "--json"])
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["retried"] == 3


def test_steps_retry_not_found(invoke, mock_api):
    mock_api.post("/api/v1/sequences/sequences/seq-1/steps/step-x/retry").respond(
        404, json={"detail": "Sequence not found"}
    )
    result = invoke(["sequences", "steps", "retry", "seq-1", "step-x"])
    assert result.exit_code == 3


def test_steps_create_sends_the_linkedin_execution_fields(invoke, mock_api):
    """An automated LinkedIn step names its subtype, its execution and how
    long it waits for the acceptance."""
    route = mock_api.post("/api/v1/sequences/sequences/seq-1/steps").respond(
        201, json={**SAMPLE_STEP, "type": "task"}
    )
    result = invoke(
        [
            "sequences",
            "steps",
            "create",
            "seq-1",
            "--type",
            "task",
            "--step-subtype",
            "linkedin_connection",
            "--execution",
            "automated",
            "--accept-wait-days",
            "10",
        ]
    )
    assert result.exit_code == 0
    body = json.loads(route.calls.last.request.content)
    assert body["step_subtype"] == "linkedin_connection"
    assert body["execution"] == "automated"
    assert body["accept_wait_days"] == 10


def test_steps_update_sends_the_linkedin_execution_fields(invoke, mock_api):
    route = mock_api.patch("/api/v1/sequences/sequences/seq-1/steps/step-1").respond(
        200, json=SAMPLE_STEP
    )
    result = invoke(
        [
            "sequences",
            "steps",
            "update",
            "seq-1",
            "step-1",
            "--execution",
            "manual",
            "--accept-wait-days",
            "3",
        ]
    )
    assert result.exit_code == 0
    body = json.loads(route.calls.last.request.content)
    assert body == {"execution": "manual", "accept_wait_days": 3}


def test_steps_create_sends_the_hold_for_the_acceptance(invoke, mock_api):
    route = mock_api.post("/api/v1/sequences/sequences/seq-1/steps").respond(
        201, json={**SAMPLE_STEP, "type": "task"}
    )
    result = invoke(
        [
            "sequences",
            "steps",
            "create",
            "seq-1",
            "--type",
            "task",
            "--step-subtype",
            "linkedin_connection",
            "--wait-for-acceptance",
        ]
    )
    assert result.exit_code == 0
    body = json.loads(route.calls.last.request.content)
    assert body["wait_for_acceptance"] is True


def test_steps_update_can_lift_the_hold(invoke, mock_api):
    route = mock_api.patch("/api/v1/sequences/sequences/seq-1/steps/step-1").respond(
        200, json=SAMPLE_STEP
    )
    result = invoke(["sequences", "steps", "update", "seq-1", "step-1", "--no-wait-for-acceptance"])
    assert result.exit_code == 0
    body = json.loads(route.calls.last.request.content)
    assert body == {"wait_for_acceptance": False}


def test_steps_reorder_sends_step_ids_in_order(invoke, mock_api):
    route = mock_api.put("/api/v1/sequences/sequences/seq-1/steps/reorder").respond(
        200, json=[SAMPLE_STEP]
    )
    result = invoke(["sequences", "steps", "reorder", "seq-1", "--step-ids", "s-2, s-1"])
    assert result.exit_code == 0
    body = json.loads(route.calls.last.request.content)
    assert body == {"step_ids_in_order": ["s-2", "s-1"]}


def test_steps_create_sends_the_message_mode_and_the_subject(invoke, mock_api):
    """A template email step names its mode and its subject template."""
    route = mock_api.post("/api/v1/sequences/sequences/seq-1/steps").respond(201, json=SAMPLE_STEP)
    result = invoke(
        [
            "sequences",
            "steps",
            "create",
            "seq-1",
            "--type",
            "message",
            "--message-mode",
            "template",
            "--message-template",
            "Hi {{ firstName }}",
            "--subject-template",
            "Hello {{ company }}",
        ]
    )
    assert result.exit_code == 0
    body = json.loads(route.calls.last.request.content)
    assert body["message_mode"] == "template"
    assert body["subject_template"] == "Hello {{ company }}"


def test_steps_update_switches_the_message_mode(invoke, mock_api):
    route = mock_api.patch("/api/v1/sequences/sequences/seq-1/steps/step-1").respond(
        200, json=SAMPLE_STEP
    )
    result = invoke(
        ["sequences", "steps", "update", "seq-1", "step-1", "--message-mode", "instruction"]
    )
    assert result.exit_code == 0
    body = json.loads(route.calls.last.request.content)
    assert body == {"message_mode": "instruction"}


def test_steps_update_clears_the_subject_template(invoke, mock_api):
    route = mock_api.patch("/api/v1/sequences/sequences/seq-1/steps/step-1").respond(
        200, json=SAMPLE_STEP
    )
    result = invoke(["sequences", "steps", "update", "seq-1", "step-1", "--subject-template", ""])
    assert result.exit_code == 0
    body = json.loads(route.calls.last.request.content)
    assert body == {"subject_template": ""}


def test_steps_update_message_mode_json(invoke, mock_api):
    mock_api.patch("/api/v1/sequences/sequences/seq-1/steps/step-1").respond(
        200, json={**SAMPLE_STEP, "message_mode": "template"}
    )
    result = invoke(
        [
            "sequences",
            "steps",
            "update",
            "seq-1",
            "step-1",
            "--message-mode",
            "template",
            "--json",
        ]
    )
    assert result.exit_code == 0
    assert json.loads(result.output)["message_mode"] == "template"


def test_steps_create_refused_mode_exits_with_validation_code(invoke, mock_api):
    mock_api.post("/api/v1/sequences/sequences/seq-1/steps").respond(
        422, json={"detail": "message_mode must be template or instruction"}
    )
    result = invoke(
        ["sequences", "steps", "create", "seq-1", "--type", "message", "--message-mode", "freeform"]
    )
    assert result.exit_code == 2
