"""Tests for admin organizations commands."""

import json

import pytest

SAMPLE_ORG = {
    "id": "org-1",
    "name": "Test Corp",
    "slug": "test-corp",
    "plan": "pro",
    "created_at": "2026-01-01T00:00:00Z",
}

SAMPLE_MEMBER = {
    "profile_id": "u-1",
    "email": "member@test.com",
    "role": "admin",
}


def test_orgs_list(invoke, mock_api):
    mock_api.get("/api/v1/admin/organizations").respond(
        200,
        json={
            "data": [SAMPLE_ORG],
            "total": 1,
            "limit": 50,
            "offset": 0,
            "has_more": False,
        },
    )
    result = invoke(["admin", "orgs", "list"])
    assert result.exit_code == 0
    assert "Test Corp" in result.output


def test_orgs_list_country_and_status_filters(invoke, mock_api):
    """ENG-1143 C2: --country and --status reach the API as query params."""
    payload = {"data": [], "total": 0, "limit": 50, "offset": 0, "has_more": False}
    route = mock_api.get("/api/v1/admin/organizations").respond(200, json=payload)
    result = invoke(["admin", "orgs", "list", "--country", "GB", "--status", "live", "--json"])
    assert result.exit_code == 0
    url = str(route.calls.last.request.url)
    assert "country=GB" in url
    assert "status=live" in url


def test_orgs_list_json(invoke, mock_api):
    payload = {"data": [SAMPLE_ORG], "total": 1, "limit": 50, "offset": 0, "has_more": False}
    mock_api.get("/api/v1/admin/organizations").respond(200, json=payload)
    result = invoke(["admin", "orgs", "list", "--json"])
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["data"][0]["name"] == "Test Corp"


def test_orgs_get(invoke, mock_api):
    mock_api.get("/api/v1/admin/organizations/org-1").respond(200, json=SAMPLE_ORG)
    result = invoke(["admin", "orgs", "get", "org-1"])
    assert result.exit_code == 0
    assert "Test Corp" in result.output


def test_orgs_get_shows_when_scheduled_searches_paused(invoke, mock_api):
    org = {**SAMPLE_ORG, "scheduled_searches_paused_at": "2026-11-20T06:00:00Z"}
    mock_api.get("/api/v1/admin/organizations/org-1").respond(200, json=org)

    result = invoke(["admin", "orgs", "get", "org-1"])

    assert result.exit_code == 0
    assert "Searches paused since:" in result.output
    assert "2026-11-20" in result.output


def test_orgs_get_json_keeps_the_pause_time(invoke, mock_api):
    org = {**SAMPLE_ORG, "scheduled_searches_paused_at": "2026-11-20T06:00:00Z"}
    mock_api.get("/api/v1/admin/organizations/org-1").respond(200, json=org)

    result = invoke(["admin", "orgs", "get", "org-1", "--json"])

    assert json.loads(result.output)["scheduled_searches_paused_at"] == "2026-11-20T06:00:00Z"


def test_orgs_get_not_found(invoke, mock_api):
    mock_api.get("/api/v1/admin/organizations/bad").respond(404, json={"detail": "Not found"})
    result = invoke(["admin", "orgs", "get", "bad"])
    assert result.exit_code == 3
    assert "404" in result.output


def test_orgs_create(invoke, mock_api):
    mock_api.post("/api/v1/admin/organizations").respond(201, json=SAMPLE_ORG)
    result = invoke(["admin", "orgs", "create", "--name", "Test Corp"])
    assert result.exit_code == 0
    assert "Created org" in result.output
    assert "Test Corp" in result.output


def test_orgs_update(invoke, mock_api):
    updated = {**SAMPLE_ORG, "name": "Updated Corp"}
    mock_api.patch("/api/v1/admin/organizations/org-1").respond(200, json=updated)
    result = invoke(["admin", "orgs", "update", "org-1", "--name", "Updated Corp"])
    assert result.exit_code == 0
    assert "Updated org" in result.output


def test_orgs_update_logo_url(invoke, mock_api):
    import json as _json

    updated = {**SAMPLE_ORG, "name": "Acme"}
    route = mock_api.patch("/api/v1/admin/organizations/org-1").respond(200, json=updated)
    result = invoke(
        ["admin", "orgs", "update", "org-1", "--logo-url", "https://r2.example.com/logo.png"]
    )
    assert result.exit_code == 0
    body = _json.loads(route.calls.last.request.content)
    assert body["logo_url"] == "https://r2.example.com/logo.png"


def test_orgs_update_no_comped_clears_the_flag(invoke, mock_api):
    import json as _json

    route = mock_api.patch("/api/v1/admin/organizations/org-1").respond(200, json=SAMPLE_ORG)
    result = invoke(["admin", "orgs", "update", "org-1", "--no-comped"])
    assert result.exit_code == 0
    body = _json.loads(route.calls.last.request.content)
    assert body == {"is_comped": False}


def test_orgs_update_comped_sets_the_flag(invoke, mock_api):
    import json as _json

    route = mock_api.patch("/api/v1/admin/organizations/org-1").respond(200, json=SAMPLE_ORG)
    result = invoke(["admin", "orgs", "update", "org-1", "--comped"])
    assert result.exit_code == 0
    body = _json.loads(route.calls.last.request.content)
    assert body["is_comped"] is True


def test_orgs_update_no_fields(invoke, mock_api):
    result = invoke(["admin", "orgs", "update", "org-1"])
    assert result.exit_code == 1
    assert "No fields" in result.output


def test_orgs_delete_with_yes(invoke, mock_api):
    mock_api.delete("/api/v1/admin/organizations/org-1").respond(204)
    result = invoke(["admin", "orgs", "delete", "org-1", "--yes"])
    assert result.exit_code == 0
    assert "Deleted" in result.output


def test_orgs_delete_aborted(invoke, mock_api):
    result = invoke(["admin", "orgs", "delete", "org-1"], input="n\n")
    assert result.exit_code == 1
    assert "Aborted" in result.output


def test_orgs_members(invoke, mock_api):
    mock_api.get("/api/v1/admin/organizations/org-1/members").respond(
        200,
        json={
            "members": [SAMPLE_MEMBER],
            "page": 1,
            "page_size": 50,
            "total": 1,
        },
    )
    result = invoke(["admin", "orgs", "members", "org-1"])
    assert result.exit_code == 0
    assert "member@test.com" in result.output
    assert "u-1" in result.output


def test_orgs_add_member(invoke, mock_api):
    mock_api.post("/api/v1/admin/organizations/org-1/members").respond(201, json=SAMPLE_MEMBER)
    result = invoke(["admin", "orgs", "add-member", "org-1", "--user-id", "u-1"])
    assert result.exit_code == 0
    assert "Added" in result.output


def test_orgs_update_member(invoke, mock_api):
    updated_member = {**SAMPLE_MEMBER, "role": "member"}
    mock_api.patch("/api/v1/admin/organizations/org-1/members/u-1").respond(
        200, json=updated_member
    )
    result = invoke(["admin", "orgs", "update-member", "org-1", "u-1", "--role", "member"])
    assert result.exit_code == 0
    assert "Updated member" in result.output


def test_orgs_remove_member_with_yes(invoke, mock_api):
    mock_api.delete("/api/v1/admin/organizations/org-1/members/u-1").respond(204)
    result = invoke(["admin", "orgs", "remove-member", "org-1", "u-1", "--yes"])
    assert result.exit_code == 0
    assert "Removed" in result.output


def test_orgs_remove_member_aborted(invoke, mock_api):
    result = invoke(["admin", "orgs", "remove-member", "org-1", "u-1"], input="n\n")
    assert result.exit_code == 1
    assert "Aborted" in result.output


def test_orgs_transfer_ownership(invoke, mock_api):
    mock_api.post("/api/v1/admin/organizations/org-1/transfer-ownership").respond(
        200, json={"status": "ok"}
    )
    result = invoke(
        ["admin", "orgs", "transfer-ownership", "org-1", "--new-owner-id", "u-2", "--yes"]
    )
    assert result.exit_code == 0
    assert "Transferred" in result.output


def test_orgs_suspend(invoke, mock_api):
    mock_api.post("/api/v1/admin/organizations/org-1/suspend").respond(200, json={"id": "org-1"})
    result = invoke(["admin", "orgs", "suspend", "org-1", "--reason", "non_payment", "--yes"])
    assert result.exit_code == 0
    assert "Suspended organization org-1" in result.output


def test_orgs_suspend_json(invoke, mock_api):
    mock_api.post("/api/v1/admin/organizations/org-1/suspend").respond(200, json={"id": "org-1"})
    result = invoke(
        ["admin", "orgs", "suspend", "org-1", "--reason", "non_payment", "--yes", "--json"]
    )
    assert result.exit_code == 0
    assert json.loads(result.output)["id"] == "org-1"


def test_orgs_unsuspend(invoke, mock_api):
    mock_api.post("/api/v1/admin/organizations/org-1/unsuspend").respond(200, json={"id": "org-1"})
    result = invoke(["admin", "orgs", "unsuspend", "org-1"])
    assert result.exit_code == 0
    assert "Unsuspended organization org-1" in result.output


def test_orgs_suspend_aborted(invoke, mock_api):
    result = invoke(["admin", "orgs", "suspend", "org-1", "--reason", "non_payment"], input="n\n")
    assert result.exit_code == 1
    assert "Aborted" in result.output


def test_orgs_unsuspend_json(invoke, mock_api):
    mock_api.post("/api/v1/admin/organizations/org-1/unsuspend").respond(
        200, json={"id": "org-1", "suspended_at": None}
    )
    result = invoke(["admin", "orgs", "unsuspend", "org-1", "--json"])
    assert result.exit_code == 0
    assert json.loads(result.output)["suspended_at"] is None


def test_orgs_suspend_error_maps_exit_code(invoke, mock_api):
    mock_api.post("/api/v1/admin/organizations/org-1/suspend").respond(
        422, json={"detail": "Invalid suspension reason"}
    )
    result = invoke(
        ["admin", "orgs", "suspend", "org-1", "--reason", "non_payment", "--yes", "--json"]
    )
    assert result.exit_code == 2


def test_orgs_unsuspend_error_maps_exit_code(invoke, mock_api):
    mock_api.post("/api/v1/admin/organizations/org-1/unsuspend").respond(
        404, json={"detail": "Organization not found"}
    )
    result = invoke(["admin", "orgs", "unsuspend", "org-1", "--json"])
    assert result.exit_code == 3


def test_orgs_update_targeting(invoke, mock_api):
    import json as _json

    updated = {**SAMPLE_ORG, "name": "Acme"}
    route = mock_api.patch("/api/v1/admin/organizations/org-1").respond(200, json=updated)
    result = invoke(
        [
            "admin",
            "orgs",
            "update",
            "org-1",
            "--target-customers",
            "UK software teams",
            "--target-locations",
            "gb, ie",
        ]
    )
    assert result.exit_code == 0
    body = _json.loads(route.calls.last.request.content)
    assert body["target_customers"] == "UK software teams"
    assert body["target_locations"] == ["GB", "IE"]


def test_orgs_update_clears_target_locations(invoke, mock_api):
    import json as _json

    route = mock_api.patch("/api/v1/admin/organizations/org-1").respond(200, json=SAMPLE_ORG)
    result = invoke(["admin", "orgs", "update", "org-1", "--target-locations", ""])
    assert result.exit_code == 0
    body = _json.loads(route.calls.last.request.content)
    assert body["target_locations"] == []


def test_orgs_update_multiple_icps_and_clear(invoke, mock_api, tmp_path):
    profiles = [
        {"name": "Software", "description": "Software teams", "country_codes": ["GB"]},
        {"name": "Manufacturing", "country_codes": ["DE"]},
    ]
    path = tmp_path / "icps.json"
    route = mock_api.patch("/api/v1/admin/organizations/org-1").respond(200, json=SAMPLE_ORG)
    for values in [profiles, []]:
        path.write_text(json.dumps(values))
        result = invoke(["admin", "orgs", "update", "org-1", "--icps-file", str(path), "--json"])
        assert result.exit_code == 0, result.output
        assert json.loads(route.calls.last.request.content)["ideal_customer_profiles"] == values


def test_orgs_create_with_icps(invoke, mock_api, tmp_path):
    path = tmp_path / "icps.json"
    path.write_text('[{"name":"Software"}]')
    route = mock_api.post("/api/v1/admin/organizations").respond(201, json=SAMPLE_ORG)
    result = invoke(["admin", "orgs", "create", "--name", "Test Corp", "--icps-file", str(path)])
    assert result.exit_code == 0, result.output
    assert json.loads(route.calls.last.request.content)["ideal_customer_profiles"] == [
        {"name": "Software"}
    ]


def test_orgs_icps_reject_invalid_json_without_request(invoke, mock_api, tmp_path):
    path = tmp_path / "icps.json"
    for text in ["{", "{}", '["wrong"]']:
        path.write_text(text)
        result = invoke(["admin", "orgs", "update", "org-1", "--icps-file", str(path), "--json"])
        assert result.exit_code == 2
        assert not mock_api.calls


def test_orgs_update_sets_the_prospect_email_cap(invoke, mock_api):
    route = mock_api.patch("/api/v1/admin/organizations/org-1").respond(200, json=SAMPLE_ORG)
    result = invoke(["admin", "orgs", "update", "org-1", "--prospect-emails-per-day", "12"])
    assert result.exit_code == 0
    assert json.loads(route.calls.last.request.content) == {"prospect_emails_per_day": 12}


def test_orgs_update_clears_the_prospect_email_cap(invoke, mock_api):
    route = mock_api.patch("/api/v1/admin/organizations/org-1").respond(200, json=SAMPLE_ORG)
    result = invoke(["admin", "orgs", "update", "org-1", "--clear-prospect-emails-per-day"])
    assert result.exit_code == 0
    assert json.loads(route.calls.last.request.content) == {"prospect_emails_per_day": None}


def test_orgs_update_refuses_a_cap_and_a_clear_together(invoke, mock_api):
    result = invoke(
        [
            "admin",
            "orgs",
            "update",
            "org-1",
            "--prospect-emails-per-day",
            "12",
            "--clear-prospect-emails-per-day",
        ]
    )
    assert result.exit_code != 0


def test_orgs_update_refuses_a_negative_cap(invoke, mock_api):
    result = invoke(["admin", "orgs", "update", "org-1", "--prospect-emails-per-day", "-1"])
    assert result.exit_code != 0


def test_orgs_list_query_sends_q(invoke, mock_api):
    route = mock_api.get("/api/v1/admin/organizations").respond(200, json={"data": [], "total": 0})
    result = invoke(["admin", "orgs", "list", "--query", "acme", "--json"])
    assert result.exit_code == 0
    params = route.calls.last.request.url.params
    assert params["q"] == "acme"
    assert "query" not in params


@pytest.mark.parametrize("flag", ["--slug", "--plan"])
def test_orgs_create_rejects_dead_flags(invoke, mock_api, flag):
    route = mock_api.post("/api/v1/admin/organizations").respond(201, json=SAMPLE_ORG)
    result = invoke(["admin", "orgs", "create", "--name", "Test Corp", flag, "x"])
    assert result.exit_code == 2
    assert not route.called


@pytest.mark.parametrize("flag", ["--slug", "--plan"])
def test_orgs_update_rejects_dead_flags(invoke, mock_api, flag):
    route = mock_api.patch("/api/v1/admin/organizations/org-1").respond(200, json=SAMPLE_ORG)
    result = invoke(["admin", "orgs", "update", "org-1", flag, "x"])
    assert result.exit_code == 2
    assert not route.called


def test_orgs_create_user_sends_the_api_fields(invoke, mock_api):
    route = mock_api.post("/api/v1/admin/organizations/org-1/users").respond(
        201, json={"user_id": "u-9", "role": "member", "email_sent": False}
    )
    result = invoke(
        [
            "admin",
            "orgs",
            "create-user",
            "org-1",
            "--email",
            "new@example.com",
            "--first-name",
            "Ada",
            "--last-name",
            "Lovelace",
            "--job-title",
            "CTO",
            "--no-send-email",
        ]
    )
    assert result.exit_code == 0
    assert "u-9" in result.output
    assert json.loads(route.calls.last.request.content) == {
        "email": "new@example.com",
        "first_name": "Ada",
        "last_name": "Lovelace",
        "job_title": "CTO",
        "send_email": False,
    }


def test_orgs_create_user_json_and_role(invoke, mock_api):
    route = mock_api.post("/api/v1/admin/organizations/org-1/users").respond(
        201, json={"user_id": "u-9", "role": "admin", "email_sent": True}
    )
    result = invoke(
        [
            "admin",
            "orgs",
            "create-user",
            "org-1",
            "--email",
            "a@example.com",
            "--first-name",
            "A",
            "--last-name",
            "B",
            "--role",
            "admin",
            "--json",
        ]
    )
    assert result.exit_code == 0
    assert json.loads(result.output)["email_sent"] is True
    sent = json.loads(route.calls.last.request.content)
    assert sent["role"] == "admin"
    assert sent["send_email"] is True


def test_orgs_create_user_conflict_exit_code(invoke, mock_api):
    mock_api.post("/api/v1/admin/organizations/org-1/users").respond(
        409, json={"detail": "A user with this email already exists"}
    )
    result = invoke(
        [
            "admin",
            "orgs",
            "create-user",
            "org-1",
            "--email",
            "a@example.com",
            "--first-name",
            "A",
            "--last-name",
            "B",
            "--json",
        ]
    )
    assert result.exit_code == 5
    assert json.loads(result.output)["status_code"] == 409


_CREATE_USER_ARGS = [
    "admin",
    "orgs",
    "create-user",
    "org-1",
    "--email",
    "a@example.com",
    "--first-name",
    "A",
    "--last-name",
    "B",
]
_LINK = "https://sb.example.com/auth/v1/verify?token=abc&type=recovery&redirect_to=x"


def test_orgs_create_user_return_link_prints_the_link(invoke, mock_api):
    route = mock_api.post("/api/v1/admin/organizations/org-1/users").respond(
        201,
        json={"user_id": "u-9", "role": "member", "email_sent": False, "sign_in_link": _LINK},
    )
    result = invoke([*_CREATE_USER_ARGS, "--return-link"])
    assert result.exit_code == 0
    assert _LINK in result.output.splitlines()
    sent = json.loads(route.calls.last.request.content)
    assert sent["return_link"] is True
    assert sent["send_email"] is False


def test_orgs_create_user_return_link_without_link_says_so(invoke, mock_api):
    mock_api.post("/api/v1/admin/organizations/org-1/users").respond(
        201,
        json={"user_id": "u-9", "role": "member", "email_sent": False, "sign_in_link": None},
    )
    result = invoke([*_CREATE_USER_ARGS, "--return-link"])
    assert result.exit_code == 0
    assert "reset-password" in result.output


def test_orgs_create_user_return_link_json(invoke, mock_api):
    payload = {"user_id": "u-9", "role": "member", "email_sent": False, "sign_in_link": _LINK}
    mock_api.post("/api/v1/admin/organizations/org-1/users").respond(201, json=payload)
    result = invoke([*_CREATE_USER_ARGS, "--return-link", "--json"])
    assert result.exit_code == 0
    assert json.loads(result.output) == payload


def test_orgs_create_user_omits_return_link_by_default(invoke, mock_api):
    route = mock_api.post("/api/v1/admin/organizations/org-1/users").respond(
        201, json={"user_id": "u-9", "role": "member", "email_sent": True}
    )
    result = invoke(_CREATE_USER_ARGS)
    assert result.exit_code == 0
    assert "return_link" not in json.loads(route.calls.last.request.content)
