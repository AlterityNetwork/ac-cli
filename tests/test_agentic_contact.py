"""Tests for `ac agentic contact`: start and read work-email lookups (ENG-3470).

The mock bodies follow LookupStartResponse and LookupStatusResponse in
`contracts/ac-python-api.openapi.json`.
"""

import json

import httpx

_PATH = "/api/v1/people-contact/lookups"
_ID_A = "11111111-1111-4111-8111-111111111111"
_ID_B = "22222222-2222-4222-8222-222222222222"
_RUN = "33333333-3333-4333-8333-333333333333"

STARTED = {
    "run_id": _RUN,
    "started": [{"ref": _ID_A, "crm_person_id": _ID_A}, {"ref": "r1", "crm_person_id": None}],
    "not_lookupable": [{"ref": _ID_B, "crm_person_id": _ID_B, "reason": "no_name"}],
}

NO_RUN = {
    "run_id": None,
    "started": [],
    "not_lookupable": [{"ref": "r1", "crm_person_id": None, "reason": "no_company_or_linkedin"}],
}

STATUS = {
    "items": [
        {
            "ref": _ID_A,
            "crm_person_id": _ID_A,
            "status": "found",
            "email": "ada@example.com",
            "run_id": _RUN,
            "updated_at": "2026-12-08T10:00:00+00:00",
        },
        {
            "ref": "r1",
            "crm_person_id": None,
            "status": "none",
            "email": None,
            "run_id": None,
            "updated_at": None,
        },
    ]
}


def test_start_happy_path(invoke, mock_api):
    route = mock_api.post(_PATH).respond(200, json=STARTED)
    result = invoke(
        [
            "agentic", "contact", "start",
            "--crm-person-id", _ID_A,
            "--crm-person-id", _ID_B,
            "--people-json", '[{"ref": "r1", "full_name": "Ada Lovelace"}]',
        ]
    )  # fmt: skip

    assert result.exit_code == 0
    request = route.calls[0].request
    assert json.loads(request.content) == {
        "crm_person_ids": [_ID_A, _ID_B],
        "people": [{"ref": "r1", "full_name": "Ada Lovelace"}],
    }
    assert request.headers["Idempotency-Key"]
    assert _RUN in result.output
    assert "no_name" in result.output
    assert "r1" in result.output


def test_start_uses_given_idempotency_key(invoke, mock_api):
    route = mock_api.post(_PATH).respond(200, json=STARTED)
    result = invoke(
        ["agentic", "contact", "start", "--crm-person-id", _ID_A, "--idempotency-key", "k-1"]
    )

    assert result.exit_code == 0
    assert route.calls[0].request.headers["Idempotency-Key"] == "k-1"


def test_start_mints_fresh_key_each_call(invoke, mock_api):
    route = mock_api.post(_PATH).respond(200, json=STARTED)
    invoke(["agentic", "contact", "start", "--crm-person-id", _ID_A])
    invoke(["agentic", "contact", "start", "--crm-person-id", _ID_A])

    keys = {c.request.headers["Idempotency-Key"] for c in route.calls}
    assert len(keys) == 2


def test_start_json(invoke, mock_api):
    mock_api.post(_PATH).respond(200, json=STARTED)
    result = invoke(["agentic", "contact", "start", "--crm-person-id", _ID_A, "--json"])

    assert result.exit_code == 0
    assert json.loads(result.stdout) == STARTED


def test_start_people_file(invoke, mock_api, tmp_path):
    route = mock_api.post(_PATH).respond(200, json=STARTED)
    path = tmp_path / "people.json"
    path.write_text('[{"ref": "r1", "linkedin_url": "https://linkedin.com/in/ada"}]')
    result = invoke(["agentic", "contact", "start", "--people-file", str(path)])

    assert result.exit_code == 0
    assert json.loads(route.calls[0].request.content) == {
        "crm_person_ids": [],
        "people": [{"ref": "r1", "linkedin_url": "https://linkedin.com/in/ada"}],
    }


def test_start_run_id_null(invoke, mock_api):
    mock_api.post(_PATH).respond(200, json=NO_RUN)
    result = invoke(["agentic", "contact", "start", "--people-json", '[{"ref": "r1"}]'])

    assert result.exit_code == 0
    assert "No run started" in result.output
    assert "no_company_or_linkedin" in result.output


def test_start_api_400_exits_nonzero(invoke, mock_api):
    mock_api.post(_PATH).respond(400, json={"detail": "More than 100 people"})
    result = invoke(["agentic", "contact", "start", "--crm-person-id", _ID_A])

    assert result.exit_code != 0
    assert "More than 100 people" in result.output


def test_start_api_400_json(invoke, mock_api):
    mock_api.post(_PATH).respond(400, json={"detail": "Duplicate ref"})
    result = invoke(["agentic", "contact", "start", "--crm-person-id", _ID_A, "--json"])

    assert result.exit_code != 0
    body = json.loads(result.stdout)
    assert body["error"] is True
    assert body["status_code"] == 400


def test_start_needs_a_person(invoke, mock_api):
    route = mock_api.post(_PATH).respond(200, json=STARTED)
    result = invoke(["agentic", "contact", "start"])

    assert result.exit_code != 0
    assert not route.called


def test_start_refuses_both_people_sources(invoke, mock_api, tmp_path):
    route = mock_api.post(_PATH).respond(200, json=STARTED)
    path = tmp_path / "p.json"
    path.write_text("[]")
    result = invoke(
        ["agentic", "contact", "start", "--people-json", "[]", "--people-file", str(path)]
    )

    assert result.exit_code != 0
    assert not route.called


def test_start_refuses_bad_people_json(invoke, mock_api):
    route = mock_api.post(_PATH).respond(200, json=STARTED)
    result = invoke(["agentic", "contact", "start", "--people-json", '{"ref": "r1"}'])

    assert result.exit_code != 0
    assert not route.called


def test_start_escapes_markup_in_reason_and_ref(invoke, mock_api):
    body = {
        "run_id": None,
        "started": [],
        "not_lookupable": [{"ref": "[/x]", "crm_person_id": None, "reason": "no_name"}],
    }
    mock_api.post(_PATH).respond(200, json=body)
    result = invoke(["agentic", "contact", "start", "--people-json", '[{"ref": "[/x]"}]'])

    assert result.exit_code == 0
    assert "[/x]" in result.output


def test_status_table(invoke, mock_api):
    route = mock_api.get(_PATH).respond(200, json=STATUS)
    result = invoke(
        [
            "agentic", "contact", "status",
            "--crm-person-id", _ID_A,
            "--crm-person-id", _ID_B,
            "--ref", "r1",
        ]
    )  # fmt: skip

    assert result.exit_code == 0
    url = route.calls[0].request.url
    assert url.params.get_list("crm_person_id") == [_ID_A, _ID_B]
    assert url.params.get_list("ref") == ["r1"]
    assert "ada@example.com" in result.output
    assert "found" in result.output
    assert "none" in result.output


def test_status_json(invoke, mock_api):
    mock_api.get(_PATH).respond(200, json=STATUS)
    result = invoke(["agentic", "contact", "status", "--ref", "r1", "--json"])

    assert result.exit_code == 0
    assert json.loads(result.output) == STATUS


def test_status_needs_an_id(invoke, mock_api):
    route = mock_api.get(_PATH).respond(200, json=STATUS)
    result = invoke(["agentic", "contact", "status"])

    assert result.exit_code != 0
    assert not route.called


def test_status_api_error(invoke, mock_api):
    mock_api.get(_PATH).respond(400, json={"detail": "Name at least one person"})
    result = invoke(["agentic", "contact", "status", "--ref", "r1"])

    assert result.exit_code != 0


def test_start_prints_the_key_before_the_call(invoke, mock_api):
    """The answer is lost after the call, so only a key printed before it can retry the lookup."""
    sent: list[str] = []

    def side_effect(request):
        sent.append(request.headers["Idempotency-Key"])
        raise httpx.ConnectError("network down")

    mock_api.post(_PATH).mock(side_effect=side_effect)

    result = invoke(["agentic", "contact", "start", "--crm-person-id", _ID_A])

    assert result.exit_code == 1
    assert f"--idempotency-key {sent[0]}" in result.stderr
