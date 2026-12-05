from datetime import date

import pytest

from app.models import Employee, LeaveRequest, LeaveType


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


def seed_leave_request(app, employee_id):
    with app.state.sessionmaker() as session:
        leave_type = LeaveType(name="Annual", yearly_allowance=10, is_active=True)
        session.add(leave_type)
        session.flush()
        request = LeaveRequest(
            employee_id=employee_id,
            leave_type_id=leave_type.id,
            start_date=date(2026, 1, 5),
            end_date=date(2026, 1, 6),
            days=2,
            status="PENDING",
        )
        session.add(request)
        session.commit()


def auth(employee_id):
    return {"X-Employee-Id": str(employee_id)}


def assert_error(response, status_code, code):
    assert response.status_code == status_code
    body = response.json()
    assert set(body) == {"error"}
    assert set(body["error"]) == {"code", "message", "details"}
    assert body["error"]["code"] == code
    assert isinstance(body["error"]["details"], dict)


@pytest.fixture
def hr(app):
    return seed_employee(app, email="hr@example.com", role="hr")


def test_hr_creates_employee(client, app, hr):
    response = client.post(
        "/employees",
        json={"name": " Alice ", "email": " Alice@Example.COM "},
        headers=auth(hr),
    )

    assert response.status_code == 201
    body = response.json()
    assert body["name"] == "Alice"
    assert body["email"] == "alice@example.com"
    assert body["role"] == "employee"
    assert body["is_active"] is True
    assert body["manager_id"] is None
    assert body["id"] > 0
    assert "created_at" in body


def test_duplicate_email_is_case_insensitive(client, app, hr):
    first = client.post(
        "/employees",
        json={"name": "Alice", "email": "alice@example.com"},
        headers=auth(hr),
    )
    assert first.status_code == 201

    response = client.post(
        "/employees",
        json={"name": "Alice Two", "email": "ALICE@EXAMPLE.COM"},
        headers=auth(hr),
    )

    assert_error(response, 409, "DUPLICATE")


def test_non_hr_cannot_create_or_list(client, app):
    employee_id = seed_employee(app)

    create = client.post(
        "/employees",
        json={"name": "Bob", "email": "bob@example.com"},
        headers=auth(employee_id),
    )
    listing = client.get("/employees", headers=auth(employee_id))

    assert_error(create, 403, "FORBIDDEN")
    assert_error(listing, 403, "FORBIDDEN")


def test_invalid_email_rejected(client, app, hr):
    response = client.post(
        "/employees",
        json={"name": "Bob", "email": "not-an-email"},
        headers=auth(hr),
    )

    assert_error(response, 422, "VALIDATION_ERROR")


def test_unknown_field_rejected(client, app, hr):
    response = client.post(
        "/employees",
        json={"name": "Bob", "email": "bob@example.com", "nickname": "B"},
        headers=auth(hr),
    )

    assert_error(response, 422, "VALIDATION_ERROR")


def test_create_managers_missing_inactive_or_wrong_role_rejected(client, app, hr):
    inactive = seed_employee(
        app, email="inactive@example.com", role="manager", is_active=False
    )
    plain = seed_employee(app, email="plain@example.com", role="employee")

    for manager_id in (999999, inactive, plain):
        response = client.post(
            "/employees",
            json={
                "name": "Bob",
                "email": f"bob{manager_id}@example.com",
                "manager_id": manager_id,
            },
            headers=auth(hr),
        )
        assert_error(response, 422, "VALIDATION_ERROR")
        assert response.json()["error"]["details"] == {"field": "manager_id"}


def test_list_filters_pagination_and_total(client, app, hr):
    manager_id = seed_employee(app, email="manager@example.com", role="manager")
    first = seed_employee(app, email="first@example.com", manager_id=manager_id)
    second = seed_employee(app, email="second@example.com", manager_id=manager_id)
    seed_employee(app, email="other@example.com")

    filtered = client.get(
        "/employees",
        params={"role": "employee", "manager_id": manager_id},
        headers=auth(hr),
    )
    assert filtered.status_code == 200
    body = filtered.json()
    assert body["total"] == 2
    assert [item["id"] for item in body["items"]] == [first, second]

    page_one = client.get(
        "/employees", params={"role": "employee", "page_size": 1, "page": 1},
        headers=auth(hr),
    ).json()
    page_two = client.get(
        "/employees", params={"role": "employee", "page_size": 1, "page": 2},
        headers=auth(hr),
    ).json()

    assert page_one["total"] == 3
    assert page_two["total"] == 3
    assert page_one["page_size"] == 1
    assert page_one["items"][0]["id"] == first
    assert page_two["items"][0]["id"] == second


def test_list_rejects_invalid_pagination(client, app, hr):
    for params in ({"page": 0}, {"page_size": 0}, {"page_size": 101}, {"role": "boss"}):
        response = client.get("/employees", params=params, headers=auth(hr))
        assert_error(response, 422, "VALIDATION_ERROR")


def test_get_employee_scopes(client, app):
    hr_id = seed_employee(app, email="hr@example.com", role="hr")
    manager_id = seed_employee(app, email="manager@example.com", role="manager")
    report_id = seed_employee(
        app, email="report@example.com", manager_id=manager_id
    )
    outsider_id = seed_employee(app, email="outsider@example.com")

    for viewer_id in (hr_id, report_id, manager_id):
        response = client.get(f"/employees/{report_id}", headers=auth(viewer_id))
        assert response.status_code == 200
        assert response.json()["id"] == report_id

    forbidden = client.get(f"/employees/{report_id}", headers=auth(outsider_id))
    missing = client.get("/employees/999999", headers=auth(hr_id))

    assert_error(forbidden, 403, "FORBIDDEN")
    assert_error(missing, 404, "NOT_FOUND")


def test_patch_name_and_clear_manager(client, app, hr):
    manager_id = seed_employee(app, email="manager@example.com", role="manager")
    employee_id = seed_employee(
        app, email="bob@example.com", manager_id=manager_id
    )

    response = client.patch(
        f"/employees/{employee_id}",
        json={"name": "Robert", "manager_id": None},
        headers=auth(hr),
    )

    assert response.status_code == 200
    assert response.json()["name"] == "Robert"
    assert response.json()["manager_id"] is None


def test_patch_explicit_null_and_self_manager_rejected(client, app, hr):
    employee_id = seed_employee(app)

    null_name = client.patch(
        f"/employees/{employee_id}", json={"name": None}, headers=auth(hr)
    )
    self_manager = client.patch(
        f"/employees/{employee_id}",
        json={"manager_id": employee_id},
        headers=auth(hr),
    )

    assert_error(null_name, 422, "VALIDATION_ERROR")
    assert_error(self_manager, 422, "VALIDATION_ERROR")
    assert self_manager.json()["error"]["details"] == {"field": "manager_id"}


def test_patch_role_away_with_reports_is_in_use(client, app, hr):
    manager_id = seed_employee(app, email="manager@example.com", role="manager")
    seed_employee(
        app, email="report@example.com", manager_id=manager_id
    )

    response = client.patch(
        f"/employees/{manager_id}", json={"role": "employee"}, headers=auth(hr)
    )

    assert_error(response, 409, "IN_USE")


def test_patch_deactivate(client, app, hr):
    manager_id = seed_employee(app, email="manager@example.com", role="manager")
    seed_employee(
        app, email="report@example.com", manager_id=manager_id
    )
    plain_id = seed_employee(app, email="plain@example.com")

    blocked = client.patch(
        f"/employees/{manager_id}", json={"is_active": False}, headers=auth(hr)
    )
    assert_error(blocked, 409, "IN_USE")

    deactivated = client.patch(
        f"/employees/{plain_id}", json={"is_active": False}, headers=auth(hr)
    )
    assert deactivated.status_code == 200
    assert deactivated.json()["is_active"] is False

    rejected = client.get("/employees", headers=auth(plain_id))
    assert_error(rejected, 401, "UNAUTHENTICATED")


def test_patch_email_duplicate_and_unchanged(client, app, hr):
    first_id = seed_employee(app, email="first@example.com")
    second_id = seed_employee(app, email="second@example.com")

    duplicate = client.patch(
        f"/employees/{second_id}",
        json={"email": "FIRST@EXAMPLE.COM"},
        headers=auth(hr),
    )
    assert_error(duplicate, 409, "DUPLICATE")

    unchanged = client.patch(
        f"/employees/{second_id}",
        json={"email": "SECOND@EXAMPLE.COM"},
        headers=auth(hr),
    )
    assert unchanged.status_code == 200
    assert unchanged.json()["email"] == "second@example.com"


def test_delete_in_use(client, app, hr):
    manager_id = seed_employee(app, email="manager@example.com", role="manager")
    seed_employee(
        app, email="report@example.com", manager_id=manager_id
    )
    requester_id = seed_employee(app, email="requester@example.com")
    seed_leave_request(app, requester_id)

    with_report = client.delete(f"/employees/{manager_id}", headers=auth(hr))
    with_request = client.delete(f"/employees/{requester_id}", headers=auth(hr))

    assert_error(with_report, 409, "IN_USE")
    assert_error(with_request, 409, "IN_USE")


def test_delete_clean_then_missing(client, app, hr):
    employee_id = seed_employee(app, email="gone@example.com")

    response = client.delete(f"/employees/{employee_id}", headers=auth(hr))
    assert response.status_code == 204

    missing = client.get(f"/employees/{employee_id}", headers=auth(hr))
    assert_error(missing, 404, "NOT_FOUND")
