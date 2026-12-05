from datetime import date

import pytest
from sqlalchemy import select

from app.models import Employee, Holiday, LeaveBalance, LeaveRequest, LeaveType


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


def seed_leave_type(app, *, name="Annual", yearly_allowance=30, is_active=True):
    with app.state.sessionmaker() as session:
        leave_type = LeaveType(
            name=name, yearly_allowance=yearly_allowance, is_active=is_active
        )
        session.add(leave_type)
        session.flush()
        leave_type_id = leave_type.id
        session.commit()
        return leave_type_id


def seed_holiday(app, holiday_date, name="Holiday"):
    with app.state.sessionmaker() as session:
        session.add(Holiday(holiday_date=holiday_date, name=name))
        session.commit()


def seed_request(app, employee_id, leave_type_id, start_date, end_date):
    with app.state.sessionmaker() as session:
        request = LeaveRequest(
            employee_id=employee_id,
            leave_type_id=leave_type_id,
            start_date=start_date,
            end_date=end_date,
            days=1,
            status="PENDING",
        )
        session.add(request)
        session.flush()
        request_id = request.id
        session.commit()
        return request_id


def post_request(client, employee, leave_type_id, start_date, end_date, reason=None):
    payload = {
        "leave_type_id": leave_type_id,
        "start_date": start_date,
        "end_date": end_date,
        "reason": reason,
    }
    return client.post("/leave-requests", json=payload, headers=auth(employee))


@pytest.fixture
def employee(app):
    return seed_employee(app)


def test_create_returns_201_pending_with_days_snapshot_and_reason(client, app, employee):
    leave_type_id = seed_leave_type(app)

    response = post_request(
        client, employee, leave_type_id, "2026-03-02", "2026-03-03", "Family trip"
    )

    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "PENDING"
    assert body["days"] == 2
    assert body["employee_id"] == employee
    assert body["reason"] == "Family trip"


def test_month_span_counts_only_weekdays(client, app, employee):
    leave_type_id = seed_leave_type(app)

    response = post_request(client, employee, leave_type_id, "2026-03-01", "2026-03-31")

    assert response.status_code == 201
    assert response.json()["days"] == 22


def test_holiday_is_excluded_from_days(client, app, employee):
    leave_type_id = seed_leave_type(app)
    seed_holiday(app, date(2026, 3, 4))

    response = post_request(client, employee, leave_type_id, "2026-03-01", "2026-03-31")

    assert response.status_code == 201
    assert response.json()["days"] == 21


def test_inactive_leave_type_404(client, app, employee):
    leave_type_id = seed_leave_type(app, is_active=False)

    response = post_request(client, employee, leave_type_id, "2026-03-02", "2026-03-03")

    assert_error(response, 404, "NOT_FOUND")


def test_unknown_leave_type_404(client, app, employee):
    response = post_request(client, employee, 999999, "2026-03-02", "2026-03-03")

    assert_error(response, 404, "NOT_FOUND")


def test_cross_year_refused(client, app, employee):
    leave_type_id = seed_leave_type(app)

    response = post_request(client, employee, leave_type_id, "2026-12-31", "2027-01-01")

    assert_error(response, 422, "CROSS_YEAR")


def test_start_after_end_refused(client, app, employee):
    leave_type_id = seed_leave_type(app)

    response = post_request(client, employee, leave_type_id, "2026-03-10", "2026-03-09")

    assert_error(response, 422, "INVALID_DATE_RANGE")


def test_weekend_only_span_has_no_working_days(client, app, employee):
    leave_type_id = seed_leave_type(app)

    response = post_request(client, employee, leave_type_id, "2026-03-07", "2026-03-08")

    assert_error(response, 422, "NO_WORKING_DAYS")


def test_insufficient_balance(client, app, employee):
    leave_type_id = seed_leave_type(app, yearly_allowance=1)

    response = post_request(client, employee, leave_type_id, "2026-03-02", "2026-03-03")

    assert_error(response, 409, "INSUFFICIENT_BALANCE")


def test_overlap_with_pending_rejected(client, app, employee):
    leave_type_id = seed_leave_type(app)
    existing_id = seed_request(
        app, employee, leave_type_id, date(2026, 3, 2), date(2026, 3, 4)
    )

    response = post_request(client, employee, leave_type_id, "2026-03-04", "2026-03-05")

    assert_error(response, 409, "OVERLAP")
    assert response.json()["error"]["details"] == {"request_id": existing_id}


def test_first_request_creates_balance_row_with_used_zero(client, app, employee):
    leave_type_id = seed_leave_type(app)

    response = post_request(client, employee, leave_type_id, "2026-03-02", "2026-03-03")

    assert response.status_code == 201
    with app.state.sessionmaker() as session:
        balance = session.scalar(
            select(LeaveBalance).where(
                LeaveBalance.employee_id == employee,
                LeaveBalance.leave_type_id == leave_type_id,
                LeaveBalance.year == 2026,
            )
        )
    assert balance is not None
    assert balance.used == 0


def test_leave_type_check_runs_before_date_range_check(client, app, employee):
    inactive_id = seed_leave_type(app, name="Retired", is_active=False)

    for leave_type_id in (inactive_id, 999999):
        response = post_request(
            client, employee, leave_type_id, "2026-03-10", "2026-03-09"
        )
        assert_error(response, 404, "NOT_FOUND")
