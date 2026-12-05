from datetime import date

import pytest

from app.models import Employee, LeaveBalance, LeaveRequest, LeaveType


def auth(employee_id):
    return {"X-Employee-Id": str(employee_id)}


def assert_error(response, status_code, code):
    assert response.status_code == status_code
    body = response.json()
    assert set(body) == {"error"}
    assert set(body["error"]) == {"code", "message", "details"}
    assert body["error"]["code"] == code
    assert isinstance(body["error"]["details"], dict)


def seed_employee(app, *, email="employee@example.com", role="employee"):
    with app.state.sessionmaker() as session:
        employee = Employee(name="Person", email=email, role=role, is_active=True)
        session.add(employee)
        session.flush()
        employee_id = employee.id
        session.commit()
        return employee_id


def seed_leave_type(app, *, name="Annual", yearly_allowance=10, is_active=True):
    with app.state.sessionmaker() as session:
        leave_type = LeaveType(
            name=name, yearly_allowance=yearly_allowance, is_active=is_active
        )
        session.add(leave_type)
        session.flush()
        leave_type_id = leave_type.id
        session.commit()
        return leave_type_id


def seed_balance(app, employee_id, leave_type_id, *, used, year=2026):
    with app.state.sessionmaker() as session:
        session.add(
            LeaveBalance(
                employee_id=employee_id,
                leave_type_id=leave_type_id,
                year=year,
                used=used,
            )
        )
        session.commit()


def seed_request(app, employee_id, leave_type_id):
    with app.state.sessionmaker() as session:
        session.add(
            LeaveRequest(
                employee_id=employee_id,
                leave_type_id=leave_type_id,
                start_date=date(2026, 1, 5),
                end_date=date(2026, 1, 6),
                days=2,
                status="PENDING",
            )
        )
        session.commit()


@pytest.fixture
def hr(app):
    return seed_employee(app, email="hr@example.com", role="hr")


@pytest.fixture
def employee(app):
    return seed_employee(app, email="plain@example.com")


def create_type(client, hr, **overrides):
    payload = {"name": "Annual", "yearly_allowance": 10, **overrides}
    return client.post("/leave-types", json=payload, headers=auth(hr))


def test_hr_creates_with_default_active(client, app, hr):
    response = create_type(client, hr, name="  Annual  ")

    assert response.status_code == 201
    body = response.json()
    assert body["name"] == "Annual"
    assert body["yearly_allowance"] == 10
    assert body["is_active"] is True
    assert body["id"] > 0


def test_non_hr_write_forbidden_get_allowed(client, app, employee):
    create = client.post(
        "/leave-types",
        json={"name": "Annual", "yearly_allowance": 10},
        headers=auth(employee),
    )
    assert_error(create, 403, "FORBIDDEN")

    listing = client.get("/leave-types", headers=auth(employee))
    assert listing.status_code == 200
    assert isinstance(listing.json(), list)


def test_duplicate_name_rejected(client, app, hr):
    assert create_type(client, hr).status_code == 201

    response = create_type(client, hr)

    assert_error(response, 409, "DUPLICATE")


def test_invalid_schema_payloads_rejected(client, app, hr):
    leave_type_id = seed_leave_type(app)

    for payload in (
        {"name": "Zero", "yearly_allowance": 0},
        {"name": "Negative", "yearly_allowance": -1},
        {"name": "Extra", "yearly_allowance": 10, "nickname": "x"},
    ):
        response = client.post("/leave-types", json=payload, headers=auth(hr))
        assert_error(response, 422, "VALIDATION_ERROR")

    null_name = client.patch(
        f"/leave-types/{leave_type_id}", json={"name": None}, headers=auth(hr)
    )
    assert_error(null_name, 422, "VALIDATION_ERROR")


def test_patch_rename_toggle_and_unchanged_name(client, app, hr):
    leave_type_id = seed_leave_type(app, name="Annual")

    renamed = client.patch(
        f"/leave-types/{leave_type_id}",
        json={"name": "Vacation", "is_active": False},
        headers=auth(hr),
    )
    unchanged = client.patch(
        f"/leave-types/{leave_type_id}",
        json={"name": "Vacation"},
        headers=auth(hr),
    )

    assert renamed.status_code == 200
    assert renamed.json()["name"] == "Vacation"
    assert renamed.json()["is_active"] is False
    assert unchanged.status_code == 200


def test_patch_allowance_below_used(client, app, hr, employee):
    leave_type_id = seed_leave_type(app)
    seed_balance(app, employee, leave_type_id, used=5)

    too_low = client.patch(
        f"/leave-types/{leave_type_id}",
        json={"yearly_allowance": 4},
        headers=auth(hr),
    )
    assert_error(too_low, 409, "ALLOWANCE_BELOW_USED")
    assert too_low.json()["error"]["details"] == {
        "max_used": 5,
        "requested_allowance": 4,
    }

    equal = client.patch(
        f"/leave-types/{leave_type_id}",
        json={"yearly_allowance": 5},
        headers=auth(hr),
    )
    assert equal.status_code == 200
    assert equal.json()["yearly_allowance"] == 5


def test_delete_referenced_in_use(client, app, hr, employee):
    with_request = seed_leave_type(app, name="WithRequest")
    seed_request(app, employee, with_request)

    with_balance = seed_leave_type(app, name="WithBalance")
    seed_balance(app, employee, with_balance, used=0)

    request_delete = client.delete(
        f"/leave-types/{with_request}", headers=auth(hr)
    )
    balance_delete = client.delete(
        f"/leave-types/{with_balance}", headers=auth(hr)
    )

    assert_error(request_delete, 409, "IN_USE")
    assert_error(balance_delete, 409, "IN_USE")


def test_delete_clean_then_absent(client, app, hr):
    leave_type_id = seed_leave_type(app)

    response = client.delete(f"/leave-types/{leave_type_id}", headers=auth(hr))
    assert response.status_code == 204

    listing = client.get("/leave-types", headers=auth(hr))
    assert leave_type_id not in [item["id"] for item in listing.json()]


def test_missing_id_404(client, app, hr):
    patch = client.patch(
        "/leave-types/999999", json={"name": "Ghost"}, headers=auth(hr)
    )
    delete = client.delete("/leave-types/999999", headers=auth(hr))

    assert_error(patch, 404, "NOT_FOUND")
    assert_error(delete, 404, "NOT_FOUND")


def test_get_includes_inactive_types(client, app, hr):
    active_id = seed_leave_type(app, name="Active", is_active=True)
    inactive_id = seed_leave_type(app, name="Retired", is_active=False)

    response = client.get("/leave-types", headers=auth(hr))

    assert response.status_code == 200
    body = response.json()
    assert [item["id"] for item in body] == [active_id, inactive_id]
    by_id = {item["id"]: item for item in body}
    assert by_id[inactive_id]["is_active"] is False
