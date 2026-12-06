"""ENG-3454: CSV upload parse, check, enrich start and export. Shapes follow openapi.json."""

import json

UPLOAD_ID = "a" * 32
RUN_ID = "11111111-1111-1111-1111-111111111111"

PARSE = {
    "companies": [{"name": "Acme", "website": "https://acme.com", "source_type": "csv"}],
    "total_rows": 3,
    "truncated": False,
    "upload_id": UPLOAD_ID,
    "columns": [
        {"header": "Company", "samples": ["Acme", "Beta"], "use_as": "name"},
        {"header": "Notes [x]", "samples": ["hi"], "use_as": None},
    ],
    "counts": {"ready": 1, "repeats": 1, "skipped": 1},
    "skipped_rows": [3],
}
CHECK = {
    "counts": {"ready": 2, "repeats": 0, "skipped": 1},
    "skipped_rows": [3],
    "total_rows": 3,
    "truncated": False,
}


def test_parse_shows_upload_columns_counts(invoke, mock_api, tmp_path):
    mock_api.post("/api/v1/workflows/csv/parse-companies").respond(200, json=PARSE)
    f = tmp_path / "c.csv"
    f.write_text("Company,Notes [x]\nAcme,hi\n")
    result = invoke(["workflows", "csv-parse", str(f)])
    assert result.exit_code == 0, result.output
    assert UPLOAD_ID in result.output
    assert "Notes [x]" in result.output
    assert "name" in result.output
    assert "Ready: 1" in result.output
    assert "Repeats: 1" in result.output
    assert "Skipped: 1" in result.output
    assert "3" in result.output


def test_parse_people_json_keeps_whole_response(invoke, mock_api, tmp_path):
    body = {**PARSE, "people": [], "companies": None}
    del body["companies"]
    mock_api.post("/api/v1/workflows/csv/parse-people").respond(200, json=body)
    f = tmp_path / "p.csv"
    f.write_text("a\n1\n")
    result = invoke(["workflows", "csv-parse-people", str(f), "--json"])
    assert json.loads(result.output)["upload_id"] == UPLOAD_ID


def test_check_sends_mapping(invoke, mock_api):
    route = mock_api.post("/api/v1/workflows/csv/check").respond(200, json=CHECK)
    result = invoke(
        [
            "workflows", "csv-check", "--upload-id", UPLOAD_ID, "--kind", "companies",
            "--map", "Company=name", "--map", "Site=website", "--skip", "Notes",
        ]
    )  # fmt: skip
    assert result.exit_code == 0, result.output
    assert json.loads(route.calls[0].request.content) == {
        "upload_id": UPLOAD_ID,
        "kind": "companies",
        "mapping": {"Company": "name", "Site": "website", "Notes": None},
    }
    assert "Ready: 2" in result.output
    assert "3" in result.output


def test_check_bad_map_refused_locally(invoke, mock_api):
    result = invoke(
        ["workflows", "csv-check", "--upload-id", UPLOAD_ID, "--kind", "people", "--map", "oops"]
    )
    assert result.exit_code == 2


def test_check_bad_kind(invoke, mock_api):
    result = invoke(["workflows", "csv-check", "--upload-id", UPLOAD_ID, "--kind", "x"])
    assert result.exit_code == 2


def test_start_with_upload(invoke, mock_api):
    route = mock_api.post("/api/v1/agentic/runs").respond(
        200, json={"id": RUN_ID, "status": "queued", "outcome": "started"}
    )
    result = invoke(
        [
            "agentic", "runs", "start", "--key", "company.enrich", "--upload-id", UPLOAD_ID,
            "--map", "Company=name", "--skip", "Notes", "--json",
        ]
    )  # fmt: skip
    assert result.exit_code == 0, result.output
    body = json.loads(route.calls[0].request.content)
    assert body["input"] == {
        "upload": {"id": UPLOAD_ID, "mapping": {"Company": "name", "Notes": None}}
    }


def test_start_upload_keeps_other_input(invoke, mock_api):
    route = mock_api.post("/api/v1/agentic/runs").respond(
        200, json={"id": RUN_ID, "status": "queued", "outcome": "started"}
    )
    result = invoke(
        [
            "agentic", "runs", "start", "--key", "people.enrich", "--upload-id", UPLOAD_ID,
            "--input", '{"preset": "p"}', "--map", "N=full_name", "--json",
        ]
    )  # fmt: skip
    assert result.exit_code == 0, result.output
    body = json.loads(route.calls[0].request.content)
    assert body["input"]["preset"] == "p"
    assert body["input"]["upload"]["id"] == UPLOAD_ID


def test_map_without_upload_refused(invoke, mock_api):
    result = invoke(["agentic", "runs", "start", "--key", "company.enrich", "--map", "A=name"])
    assert result.exit_code == 2


def test_export_writes_file(invoke, mock_api, tmp_path):
    mock_api.get(f"/api/v1/agentic/runs/{RUN_ID}/export.csv").respond(
        200, content=b"Company,Status\nAcme,Enriched\n", headers={"content-type": "text/csv"}
    )
    out = tmp_path / "o.csv"
    result = invoke(["agentic", "runs", "export", RUN_ID, "--output", str(out)])
    assert result.exit_code == 0, result.output
    assert out.read_bytes() == b"Company,Status\nAcme,Enriched\n"


def test_export_stdout(invoke, mock_api):
    mock_api.get(f"/api/v1/agentic/runs/{RUN_ID}/export.csv").respond(200, content=b"a,b\n1,2\n")
    result = invoke(["agentic", "runs", "export", RUN_ID, "--output", "-"])
    assert result.exit_code == 0
    assert "a,b" in result.output


def test_export_child_run_422(invoke, mock_api):
    mock_api.get(f"/api/v1/agentic/runs/{RUN_ID}/export.csv").respond(
        422, json={"detail": "child run"}
    )
    result = invoke(["agentic", "runs", "export", RUN_ID])
    assert result.exit_code == 2


def test_progress_shows_steps_and_row_counts(invoke, mock_api):
    mock_api.get(f"/api/v1/agentic/runs/{RUN_ID}/progress").respond(
        200,
        json={
            "run_id": RUN_ID,
            "status": "running",
            "stages": [],
            "steps": [
                {
                    "key": "batch_1", "label": "Batch 1 of 2", "status": "running",
                    "percent": 50, "activity": "100 rows",
                }
            ],
            "columns": ["Company", "Name"],
            "rows": [
                {"row": 1, "cells": ["Acme"], "added": {"Name": "Acme"}, "status": "enriched"},
                {"row": 2, "cells": ["B"], "added": {}, "status": "pending"},
            ],
        },
    )  # fmt: skip
    result = invoke(["agentic", "runs", "progress", RUN_ID])
    assert result.exit_code == 0, result.output
    assert "Batch 1 of 2" in result.output
    assert "enriched: 1" in result.output
    assert "pending: 1" in result.output


def test_check_map_and_skip_same_header_refused(invoke, mock_api):
    result = invoke(
        [
            "workflows",
            "csv-check",
            "--upload-id",
            UPLOAD_ID,
            "--kind",
            "people",
            "--map",
            "Company=name",
            "--skip",
            "Company",
        ]
    )
    assert result.exit_code == 2
    assert "Company" in result.output


def test_parse_without_upload_id_prints_no_none(invoke, mock_api, tmp_path):
    body = {k: v for k, v in PARSE.items() if k != "upload_id"}
    mock_api.post("/api/v1/workflows/csv/parse-companies").respond(200, json=body)
    f = tmp_path / "c.csv"
    f.write_text("Company\nAcme\n")
    result = invoke(["workflows", "csv-parse", str(f)])
    assert result.exit_code == 0, result.output
    assert "None" not in result.output


def test_parse_with_null_upload_id_says_the_file_was_not_stored(invoke, mock_api, tmp_path):
    mock_api.post("/api/v1/workflows/csv/parse-companies").respond(
        200, json={**PARSE, "upload_id": None}
    )
    f = tmp_path / "c.csv"
    f.write_text("Company\nAcme\n")
    result = invoke(["workflows", "csv-parse", str(f)])
    assert result.exit_code == 0, result.output
    assert "None" not in result.output
    assert "not stored" in result.output


def test_progress_counts_failed_rows(invoke, mock_api):
    mock_api.get(f"/api/v1/agentic/runs/{RUN_ID}/progress").respond(
        200,
        json={
            "run_id": RUN_ID,
            "status": "completed",
            "stages": [],
            "steps": [],
            "columns": ["Company"],
            "rows": [
                {"row": 1, "cells": ["A"], "added": {}, "status": "enriched"},
                {"row": 2, "cells": ["B"], "added": {}, "status": "failed"},
            ],
        },
    )
    result = invoke(["agentic", "runs", "progress", RUN_ID])
    assert result.exit_code == 0, result.output
    assert "failed: 1" in result.output
