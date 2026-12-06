import re
from pathlib import Path

WEB = Path(__file__).resolve().parent.parent / "web"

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


def test_ui_index_served(client):
    response = client.get("/ui/")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")


def test_ui_assets_served(client):
    js = client.get("/ui/app.js")
    css = client.get("/ui/styles.css")
    assert js.status_code == 200
    assert css.status_code == 200
    assert "javascript" in js.headers["content-type"]
    assert "text/css" in css.headers["content-type"]


def test_openapi_still_has_20_operations(client):
    paths = client.get("/openapi.json").json()["paths"]
    actual = {
        (method.upper(), path)
        for path, operations in paths.items()
        for method in operations
    }
    assert actual == EXPECTED_OPERATIONS


def test_openapi_has_no_ui_path(client):
    paths = client.get("/openapi.json").json()["paths"]
    assert not any(path.startswith("/ui") for path in paths)


def test_page_has_all_regions(client):
    page = client.get("/ui/").text
    for marker in (
        'id="sidebar"',
        'id="toast"',
        'id="confirm-dialog"',
        'id="section-my-leave"',
        'id="section-team"',
        'id="section-all-requests"',
        'id="section-admin"',
    ):
        assert marker in page, marker


def test_app_js_has_no_unsafe_dom():
    source = (WEB / "app.js").read_text(encoding="utf-8")
    assert "innerHTML" not in source
    assert not re.search(r"\balert\s*\(", source)
    assert not re.search(r"\bconfirm\s*\(", source)
    assert not re.search(r"\bprompt\s*\(", source)


def test_app_js_calls_only_known_routes():
    source = (WEB / "app.js").read_text(encoding="utf-8")
    prefixes = (
        "/employees",
        "/leave-types",
        "/holidays",
        "/leave-requests",
        "/health",
    )
    # Every string or template literal that starts with "/" is a request path.
    literals = re.findall(r'["`](/[^"`]*)["`]', source)
    assert literals
    for literal in literals:
        assert literal.startswith(prefixes), literal
