import pytest
from fastapi import Depends
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import ensure_can_view_employee, get_current_employee, require_hr
from app.models import Employee


def seed_employee(app, *, name="Alice", email="alice@example.com", role="employee",
                  is_active=True, manager_id=None):
    with app.state.sessionmaker() as session:
        employee = Employee(
            name=name,
            email=email,
            role=role,
            is_active=is_active,
            manager_id=manager_id,
        )
        session.add(employee)
        session.flush()
        employee_id = employee.id
        session.commit()
        return employee_id


def assert_error(response, status_code, code):
    assert response.status_code == status_code
    body = response.json()
    assert set(body) == {"error"}
    assert set(body["error"]) == {"code", "message", "details"}
    assert body["error"]["code"] == code
    assert isinstance(body["error"]["details"], dict)


@pytest.fixture
def test_app(app):
    @app.get("/_test/me")
    def me(current: Employee = Depends(get_current_employee)):
        return {"id": current.id, "role": current.role}

    @app.get("/_test/hr")
    def hr(current: Employee = Depends(require_hr)):
        return {"id": current.id}

    @app.get("/_test/validation")
    def validation(n: int):
        return {"n": n}

    @app.get("/_test/view/{employee_id}")
    def view(
        employee_id: int,
        current: Employee = Depends(get_current_employee),
        db: Session = Depends(get_db),
    ):
        target = db.get(Employee, employee_id)
        assert target is not None
        ensure_can_view_employee(current, target)
        return {"id": target.id}

    return app


@pytest.fixture
def test_client(test_app):
    with TestClient(test_app) as test_client:
        yield test_client


def _auth_headers(employee_id):
    return {"X-Employee-Id": str(employee_id)}


def test_auth_rejects_missing_header(test_client):
    response = test_client.get("/_test/me")

    assert_error(response, 401, "UNAUTHENTICATED")


def test_auth_rejects_non_integer_header(test_client):
    response = test_client.get("/_test/me", headers={"X-Employee-Id": "abc"})

    assert_error(response, 401, "UNAUTHENTICATED")


def test_auth_rejects_unknown_employee(test_client):
    response = test_client.get("/_test/me", headers=_auth_headers(999999))

    assert_error(response, 401, "UNAUTHENTICATED")


def test_auth_rejects_inactive_employee(test_client, test_app):
    employee_id = seed_employee(test_app, is_active=False)

    response = test_client.get("/_test/me", headers=_auth_headers(employee_id))

    assert_error(response, 401, "UNAUTHENTICATED")


def test_401_bodies_are_identical(test_client, test_app):
    inactive_id = seed_employee(test_app, email="inactive@example.com", is_active=False)

    bodies = [
        test_client.get("/_test/me").json(),
        test_client.get("/_test/me", headers={"X-Employee-Id": "abc"}).json(),
        test_client.get("/_test/me", headers=_auth_headers(999999)).json(),
        test_client.get("/_test/me", headers=_auth_headers(inactive_id)).json(),
    ]

    assert all(body == bodies[0] for body in bodies)


def test_active_employee_passes(test_client, test_app):
    employee_id = seed_employee(test_app)

    response = test_client.get("/_test/me", headers=_auth_headers(employee_id))

    assert response.status_code == 200
    assert response.json() == {"id": employee_id, "role": "employee"}


def test_employee_forbidden_on_require_hr(test_client, test_app):
    employee_id = seed_employee(test_app)

    response = test_client.get("/_test/hr", headers=_auth_headers(employee_id))

    assert_error(response, 403, "FORBIDDEN")


def test_hr_passes_require_hr(test_client, test_app):
    hr_id = seed_employee(test_app, email="hr@example.com", role="hr")

    response = test_client.get("/_test/hr", headers=_auth_headers(hr_id))

    assert response.status_code == 200
    assert response.json() == {"id": hr_id}


def test_validation_error_uses_envelope(test_client):
    response = test_client.get("/_test/validation")

    assert_error(response, 422, "VALIDATION_ERROR")
    details = response.json()["error"]["details"]
    assert isinstance(details, dict)
    assert isinstance(details["errors"], list)
    assert details["errors"]


def test_can_view_employee_allows_hr_self_and_manager(test_client, test_app):
    hr_id = seed_employee(test_app, email="hr@example.com", role="hr")
    manager_id = seed_employee(test_app, email="manager@example.com", role="manager")
    report_id = seed_employee(
        test_app, email="report@example.com", manager_id=manager_id
    )

    for viewer_id, target_id in [
        (hr_id, report_id),
        (report_id, report_id),
        (manager_id, report_id),
    ]:
        response = test_client.get(
            f"/_test/view/{target_id}", headers=_auth_headers(viewer_id)
        )
        assert response.status_code == 200
        assert response.json() == {"id": target_id}


def test_can_view_employee_forbids_unrelated(test_client, test_app):
    outsider_id = seed_employee(test_app, email="outsider@example.com")
    other_id = seed_employee(test_app, email="other@example.com")

    response = test_client.get(
        f"/_test/view/{other_id}", headers=_auth_headers(outsider_id)
    )

    assert_error(response, 403, "FORBIDDEN")
