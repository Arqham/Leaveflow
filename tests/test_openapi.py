EXPECTED_OPERATIONS = {
    ("GET", "/health"),
    ("POST", "/employees"),
    ("GET", "/employees"),
    ("GET", "/employees/{employee_id}"),
    ("PATCH", "/employees/{employee_id}"),
    ("DELETE", "/employees/{employee_id}"),
    ("GET", "/employees/{employee_id}/balances"),
    ("POST", "/leave-types"),
    ("GET", "/leave-types"),
    ("PATCH", "/leave-types/{leave_type_id}"),
    ("DELETE", "/leave-types/{leave_type_id}"),
    ("POST", "/holidays"),
    ("GET", "/holidays"),
    ("DELETE", "/holidays/{holiday_id}"),
    ("POST", "/leave-requests"),
    ("GET", "/leave-requests"),
    ("GET", "/leave-requests/{request_id}"),
    ("POST", "/leave-requests/{request_id}/approve"),
    ("POST", "/leave-requests/{request_id}/reject"),
    ("POST", "/leave-requests/{request_id}/cancel"),
}


def test_openapi_and_docs_render(client):
    assert client.get("/openapi.json").status_code == 200
    assert client.get("/docs").status_code == 200


def test_openapi_path_set_is_exact(client):
    paths = client.get("/openapi.json").json()["paths"]
    actual = {
        (method.upper(), path)
        for path, operations in paths.items()
        for method in operations
    }

    assert actual == EXPECTED_OPERATIONS


def test_openapi_declares_api_key_header(client):
    schemes = client.get("/openapi.json").json()["components"]["securitySchemes"]

    assert any(
        scheme.get("type") == "apiKey"
        and scheme.get("in") == "header"
        and scheme.get("name") == "X-Employee-Id"
        for scheme in schemes.values()
    )


def test_422_uses_error_envelope(client):
    paths = client.get("/openapi.json").json()["paths"]

    for path, method in [("/employees", "post"), ("/leave-requests", "get")]:
        schema = paths[path][method]["responses"]["422"]["content"][
            "application/json"
        ]["schema"]

        assert schema["$ref"] == "#/components/schemas/ErrorEnvelope"
