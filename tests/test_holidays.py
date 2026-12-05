from datetime import UTC, datetime

import pytest

from app.models import Employee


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


@pytest.fixture
def hr(app):
    return seed_employee(app, email="hr@example.com", role="hr")


@pytest.fixture
def employee(app):
    return seed_employee(app, email="plain@example.com")


def create_holiday(client, hr, *, name="Public Holiday", holiday_date="2026-03-01"):
    return client.post(
        "/holidays",
        json={"name": name, "holiday_date": holiday_date},
        headers=auth(hr),
    )


def test_hr_creates_holiday(client, hr):
    response = create_holiday(client, hr, name="  Public Holiday  ")

    assert response.status_code == 201
    body = response.json()
    assert body["name"] == "Public Holiday"
    assert body["holiday_date"] == "2026-03-01"
    assert body["id"] > 0


def test_non_hr_write_forbidden_get_allowed(client, employee):
    create = client.post(
        "/holidays",
        json={"name": "Public Holiday", "holiday_date": "2026-03-01"},
        headers=auth(employee),
    )
    delete = client.delete("/holidays/999999", headers=auth(employee))
    listing = client.get("/holidays", headers=auth(employee))

    assert_error(create, 403, "FORBIDDEN")
    assert_error(delete, 403, "FORBIDDEN")
    assert listing.status_code == 200
    assert isinstance(listing.json(), list)


def test_same_name_allowed_but_duplicate_date_rejected(client, hr):
    first = create_holiday(
        client, hr, name="Public Holiday", holiday_date="2026-03-01"
    )
    second = create_holiday(
        client, hr, name="Public Holiday", holiday_date="2026-08-15"
    )
    duplicate = create_holiday(
        client, hr, name="Founders Day", holiday_date="2026-03-01"
    )

    assert first.status_code == 201
    assert second.status_code == 201
    assert_error(duplicate, 409, "DUPLICATE")
    assert duplicate.json()["error"]["details"] == {}


def test_invalid_date_string_rejected(client, hr):
    response = create_holiday(client, hr, holiday_date="2026-13-40")

    assert_error(response, 422, "VALIDATION_ERROR")


def test_unknown_field_rejected(client, hr):
    response = client.post(
        "/holidays",
        json={"name": "Public Holiday", "holiday_date": "2026-03-01", "note": "x"},
        headers=auth(hr),
    )

    assert_error(response, 422, "VALIDATION_ERROR")


def test_get_filters_by_year_and_orders_by_date(client, hr):
    create_holiday(client, hr, name="Later", holiday_date="2026-08-15")
    create_holiday(client, hr, name="Earlier", holiday_date="2026-03-01")
    create_holiday(client, hr, name="Other Year", holiday_date="2025-12-25")

    response = client.get("/holidays?year=2026", headers=auth(hr))

    assert response.status_code == 200
    assert [item["holiday_date"] for item in response.json()] == [
        "2026-03-01",
        "2026-08-15",
    ]


def test_delete_then_gone_and_missing_id_404(client, hr):
    created = create_holiday(client, hr)
    holiday_id = created.json()["id"]

    response = client.delete(f"/holidays/{holiday_id}", headers=auth(hr))
    missing = client.delete("/holidays/999999", headers=auth(hr))
    listing = client.get("/holidays?year=2026", headers=auth(hr))

    assert response.status_code == 204
    assert_error(missing, 404, "NOT_FOUND")
    assert holiday_id not in [item["id"] for item in listing.json()]


def test_year_bounds_and_default_year(client, hr):
    current_year = datetime.now(UTC).year
    other_year = current_year - 1 if current_year > 2000 else current_year + 1

    create_holiday(client, hr, name="Current", holiday_date=f"{current_year}-03-01")
    create_holiday(client, hr, name="Other", holiday_date=f"{other_year}-03-01")

    default = client.get("/holidays", headers=auth(hr))
    assert default.status_code == 200
    assert [item["holiday_date"] for item in default.json()] == [
        f"{current_year}-03-01"
    ]

    for year in ("1999", "2101", "abc"):
        response = client.get(f"/holidays?year={year}", headers=auth(hr))
        assert_error(response, 422, "VALIDATION_ERROR")
