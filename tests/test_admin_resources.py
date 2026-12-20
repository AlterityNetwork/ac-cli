"""Tests for admin resource management commands."""

import json

SAMPLE_RESOURCE = {
    "id": "r-1",
    "source_name": "Guide.pdf",
    "status": "active",
    "file_type": "pdf",
    "date_added": "2026-01-01T00:00:00Z",
}
SAMPLE_CHUNK = {
    "id": "ch-1",
    "chunk_index": 7,
    "chunk_text": "hello",
    "created_at": "2026-01-01T00:00:00Z",
}


def test_resources_list(invoke, mock_api):
    mock_api.get("/api/v1/admin/resources").respond(200, json={"items": [SAMPLE_RESOURCE]})
    result = invoke(["admin", "resources", "list"])
    assert result.exit_code == 0
    assert "Guide.pdf" in result.output
    assert "pdf" in result.output


def test_resources_list_json(invoke, mock_api):
    mock_api.get("/api/v1/admin/resources").respond(200, json={"items": [SAMPLE_RESOURCE]})
    result = invoke(["admin", "resources", "list", "--json"])
    assert result.exit_code == 0
    json.loads(result.output)


def test_resources_get(invoke, mock_api):
    mock_api.get("/api/v1/admin/resources/r-1").respond(200, json=SAMPLE_RESOURCE)
    result = invoke(["admin", "resources", "get", "r-1"])
    assert result.exit_code == 0
    assert "Guide.pdf" in result.output
    assert "2026-01-01" in result.output


def test_resources_get_json(invoke, mock_api):
    mock_api.get("/api/v1/admin/resources/r-1").respond(200, json=SAMPLE_RESOURCE)
    result = invoke(["admin", "resources", "get", "r-1", "--json"])
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["id"] == "r-1"


def test_resources_chunks(invoke, mock_api):
    mock_api.get("/api/v1/admin/resources/r-1/chunks").respond(200, json={"items": [SAMPLE_CHUNK]})
    result = invoke(["admin", "resources", "chunks", "r-1"])
    assert result.exit_code == 0
    assert "ch-1" in result.output


def test_resources_chunks_json(invoke, mock_api):
    mock_api.get("/api/v1/admin/resources/r-1/chunks").respond(200, json={"items": [SAMPLE_CHUNK]})
    result = invoke(["admin", "resources", "chunks", "r-1", "--json"])
    assert result.exit_code == 0
    json.loads(result.output)


def test_resources_preview_url(invoke, mock_api):
    mock_api.get("/api/v1/admin/resources/r-1/preview-url").respond(
        200, json={"url": "https://example.com/preview"}
    )
    result = invoke(["admin", "resources", "preview-url", "r-1"])
    assert result.exit_code == 0
    assert "preview" in result.output.lower()


def test_resources_preview_url_json(invoke, mock_api):
    mock_api.get("/api/v1/admin/resources/r-1/preview-url").respond(
        200, json={"url": "https://example.com/preview"}
    )
    result = invoke(["admin", "resources", "preview-url", "r-1", "--json"])
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert "url" in parsed


def test_resources_update(invoke, mock_api):
    mock_api.patch("/api/v1/admin/resources/r-1").respond(
        200, json={**SAMPLE_RESOURCE, "name": "Updated.pdf"}
    )
    result = invoke(["admin", "resources", "update", "r-1", "--name", "Updated.pdf"])
    assert result.exit_code == 0
    assert "Updated" in result.output


def test_resources_update_no_fields(invoke, mock_api):
    result = invoke(["admin", "resources", "update", "r-1"])
    assert result.exit_code == 1
    assert "No fields" in result.output


def test_resources_delete(invoke, mock_api):
    mock_api.delete("/api/v1/admin/resources/r-1").respond(204)
    result = invoke(["admin", "resources", "delete", "r-1", "--yes"])
    assert result.exit_code == 0
    assert "Deleted" in result.output


def test_resources_delete_abort(invoke, mock_api):
    result = invoke(["admin", "resources", "delete", "r-1"], input="n\n")
    assert result.exit_code != 0
    assert "Aborted" in result.output


def test_resources_reprocess(invoke, mock_api):
    mock_api.post("/api/v1/admin/resources/r-1/reprocess").respond(
        200, json={"status": "processing"}
    )
    result = invoke(["admin", "resources", "reprocess", "r-1"])
    assert result.exit_code == 0
    assert "Reprocessing" in result.output


def test_resources_reprocess_json(invoke, mock_api):
    mock_api.post("/api/v1/admin/resources/r-1/reprocess").respond(
        200, json={"status": "processing"}
    )
    result = invoke(["admin", "resources", "reprocess", "r-1", "--json"])
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert parsed["status"] == "processing"


def test_resources_get_404(invoke, mock_api):
    mock_api.get("/api/v1/admin/resources/bad").respond(404, json={"detail": "Not found"})
    result = invoke(["admin", "resources", "get", "bad"])
    assert result.exit_code == 3


def test_resources_list_sends_page_params(invoke, mock_api):
    route = mock_api.get("/api/v1/admin/resources").respond(200, json={"items": []})
    result = invoke(["admin", "resources", "list", "--page", "3", "--page-size", "10"])
    assert result.exit_code == 0
    assert dict(route.calls.last.request.url.params) == {"page": "3", "page_size": "10"}


def test_resources_list_rejects_org_id(invoke, mock_api):
    route = mock_api.get("/api/v1/admin/resources").respond(200, json={"items": []})
    result = invoke(["admin", "resources", "list", "--org-id", "org-1"])
    assert result.exit_code == 2
    assert not route.called


def test_resources_upload_sends_source_name(invoke, mock_api, tmp_path):
    path = tmp_path / "guide.pdf"
    path.write_bytes(b"%PDF-1.4")
    route = mock_api.post("/api/v1/admin/resources/upload").respond(
        200, json={"id": "r-1", "status": "processing", "source_name": "Guide"}
    )
    result = invoke(
        ["admin", "resources", "upload", str(path), "--org-id", "org-1", "--name", "Guide"]
    )
    assert result.exit_code == 0
    content = route.calls.last.request.content
    assert b'name="source_name"\r\n\r\nGuide' in content
    assert b'name="organization_id"\r\n\r\norg-1' in content
    assert b'name="name"' not in content


def test_resources_upload_requires_name(invoke, mock_api, tmp_path):
    path = tmp_path / "guide.pdf"
    path.write_bytes(b"%PDF-1.4")
    route = mock_api.post("/api/v1/admin/resources/upload").respond(200, json={"id": "r-1"})
    result = invoke(["admin", "resources", "upload", str(path), "--org-id", "org-1"])
    assert result.exit_code == 2
    assert not route.called


def test_resources_update_sends_source_name(invoke, mock_api):
    route = mock_api.patch("/api/v1/admin/resources/r-1").respond(200, json=SAMPLE_RESOURCE)
    result = invoke(["admin", "resources", "update", "r-1", "--name", "Updated.pdf"])
    assert result.exit_code == 0
    assert json.loads(route.calls.last.request.content) == {"source_name": "Updated.pdf"}
