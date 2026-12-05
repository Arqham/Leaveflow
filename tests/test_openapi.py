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
