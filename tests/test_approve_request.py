from datetime import date

from sqlalchemy import select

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


def seed_employee(app, *, email, role="employee", manager_id=None):
    with app.state.sessionmaker() as session:
        employee = Employee(
            name="Person", email=email, role=role, manager_id=manager_id, is_active=True
        )
        session.add(employee)
        session.flush()
        employee_id = employee.id
        session.commit()
        return employee_id


def seed_leave_type(app, *, name="Annual", yearly_allowance=20):
    with app.state.sessionmaker() as session:
        leave_type = LeaveType(
            name=name, yearly_allowance=yearly_allowance, is_active=True
        )
        session.add(leave_type)
        session.flush()
        leave_type_id = leave_type.id
        session.commit()
        return leave_type_id


def seed_request(
    app, employee_id, leave_type_id, *, start, end, days, status="PENDING", reason=None
):
    with app.state.sessionmaker() as session:
        request = LeaveRequest(
            employee_id=employee_id,
            leave_type_id=leave_type_id,
            start_date=start,
            end_date=end,
            days=days,
            status=status,
            reason=reason,
        )
        session.add(request)
        session.flush()
        request_id = request.id
        session.commit()
        return request_id


def seed_balance(app, employee_id, leave_type_id, year, *, used=0):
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


def approve(client, request_id, employee_id):
    return client.post(
        f"/leave-requests/{request_id}/approve", headers=auth(employee_id)
    )


def stored_status(app, request_id):
    with app.state.sessionmaker() as session:
        return session.get(LeaveRequest, request_id).status


def stored_used(app, employee_id, leave_type_id, year):
    with app.state.sessionmaker() as session:
        balance = session.scalar(
            select(LeaveBalance).where(
                LeaveBalance.employee_id == employee_id,
                LeaveBalance.leave_type_id == leave_type_id,
                LeaveBalance.year == year,
            )
        )
    return None if balance is None else balance.used


def test_manager_approves_and_deducts_stored_days(client, app):
    manager = seed_employee(app, email="mgr@example.com", role="manager")
    employee = seed_employee(app, email="emp@example.com", manager_id=manager)
    leave_type = seed_leave_type(app, yearly_allowance=20)
    request_id = seed_request(
        app, employee, leave_type, start=date(2026, 3, 2), end=date(2026, 3, 4), days=3
    )
    seed_balance(app, employee, leave_type, 2026, used=1)

    response = approve(client, request_id, manager)

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "APPROVED"
    assert body["decided_by"] == manager
    assert body["decided_at"] is not None
    assert body["days"] == 3
    assert stored_used(app, employee, leave_type, 2026) == 4


def test_hr_who_is_the_manager_can_approve(client, app):
    hr = seed_employee(app, email="hr@example.com", role="hr")
    employee = seed_employee(app, email="emp@example.com", manager_id=hr)
    leave_type = seed_leave_type(app)
    request_id = seed_request(
        app, employee, leave_type, start=date(2026, 3, 2), end=date(2026, 3, 3), days=2
    )
    seed_balance(app, employee, leave_type, 2026, used=0)

    response = approve(client, request_id, hr)

    assert response.status_code == 200
    assert response.json()["status"] == "APPROVED"
    assert stored_used(app, employee, leave_type, 2026) == 2


def test_hr_who_is_not_the_manager_forbidden(client, app):
    hr = seed_employee(app, email="hr@example.com", role="hr")
    manager = seed_employee(app, email="mgr@example.com", role="manager")
    employee = seed_employee(app, email="emp@example.com", manager_id=manager)
    leave_type = seed_leave_type(app)
    request_id = seed_request(
        app, employee, leave_type, start=date(2026, 3, 2), end=date(2026, 3, 3), days=2
    )
    seed_balance(app, employee, leave_type, 2026, used=0)

    response = approve(client, request_id, hr)

    assert_error(response, 403, "FORBIDDEN")
    assert stored_status(app, request_id) == "PENDING"
    assert stored_used(app, employee, leave_type, 2026) == 0


def test_unrelated_employee_forbidden(client, app):
    manager = seed_employee(app, email="mgr@example.com", role="manager")
    employee = seed_employee(app, email="emp@example.com", manager_id=manager)
    outsider = seed_employee(app, email="out@example.com")
    leave_type = seed_leave_type(app)
    request_id = seed_request(
        app, employee, leave_type, start=date(2026, 3, 2), end=date(2026, 3, 3), days=2
    )
    seed_balance(app, employee, leave_type, 2026, used=0)

    response = approve(client, request_id, outsider)

    assert_error(response, 403, "FORBIDDEN")
    assert stored_status(app, request_id) == "PENDING"


def test_non_pending_request_illegal_transition(client, app):
    manager = seed_employee(app, email="mgr@example.com", role="manager")
    employee = seed_employee(app, email="emp@example.com", manager_id=manager)
    leave_type = seed_leave_type(app)
    request_id = seed_request(
        app,
        employee,
        leave_type,
        start=date(2026, 3, 2),
        end=date(2026, 3, 3),
        days=2,
        status="REJECTED",
    )
    seed_balance(app, employee, leave_type, 2026, used=0)

    response = approve(client, request_id, manager)

    assert_error(response, 409, "ILLEGAL_TRANSITION")
    assert stored_status(app, request_id) == "REJECTED"
    assert stored_used(app, employee, leave_type, 2026) == 0


def test_approve_twice_deducts_once(client, app):
    manager = seed_employee(app, email="mgr@example.com", role="manager")
    employee = seed_employee(app, email="emp@example.com", manager_id=manager)
    leave_type = seed_leave_type(app)
    request_id = seed_request(
        app, employee, leave_type, start=date(2026, 3, 2), end=date(2026, 3, 3), days=2
    )
    seed_balance(app, employee, leave_type, 2026, used=0)

    first = approve(client, request_id, manager)
    second = approve(client, request_id, manager)

    assert first.status_code == 200
    assert_error(second, 409, "ILLEGAL_TRANSITION")
    assert stored_used(app, employee, leave_type, 2026) == 2


def test_allowance_lowered_after_creation_insufficient_balance(client, app):
    manager = seed_employee(app, email="mgr@example.com", role="manager")
    employee = seed_employee(app, email="emp@example.com", manager_id=manager)
    leave_type = seed_leave_type(app, yearly_allowance=10)
    request_id = seed_request(
        app, employee, leave_type, start=date(2026, 3, 2), end=date(2026, 3, 4), days=3
    )
    seed_balance(app, employee, leave_type, 2026, used=0)

    with app.state.sessionmaker() as session:
        session.get(LeaveType, leave_type).yearly_allowance = 2
        session.commit()

    response = approve(client, request_id, manager)

    assert_error(response, 409, "INSUFFICIENT_BALANCE")
    assert stored_status(app, request_id) == "PENDING"
    assert stored_used(app, employee, leave_type, 2026) == 0


def test_balances_endpoint_reflects_approval(client, app):
    manager = seed_employee(app, email="mgr@example.com", role="manager")
    employee = seed_employee(app, email="emp@example.com", manager_id=manager)
    leave_type = seed_leave_type(app, yearly_allowance=20)
    request_id = seed_request(
        app, employee, leave_type, start=date(2026, 3, 2), end=date(2026, 3, 4), days=3
    )
    seed_balance(app, employee, leave_type, 2026, used=0)
    assert approve(client, request_id, manager).status_code == 200

    response = client.get(
        f"/employees/{employee}/balances",
        params={"year": 2026},
        headers=auth(manager),
    )

    assert response.status_code == 200
    assert response.json() == [
        {
            "leave_type_id": leave_type,
            "leave_type_name": "Annual",
            "year": 2026,
            "yearly_allowance": 20,
            "used": 3,
            "remaining": 17,
        }
    ]


def test_decision_reason_stays_null(client, app):
    manager = seed_employee(app, email="mgr@example.com", role="manager")
    employee = seed_employee(app, email="emp@example.com", manager_id=manager)
    leave_type = seed_leave_type(app)
    request_id = seed_request(
        app,
        employee,
        leave_type,
        start=date(2026, 3, 2),
        end=date(2026, 3, 3),
        days=2,
        reason="Family trip",
    )
    seed_balance(app, employee, leave_type, 2026, used=0)

    response = approve(client, request_id, manager)

    assert response.status_code == 200
    body = response.json()
    assert body["reason"] == "Family trip"
    assert body["decision_reason"] is None
    with app.state.sessionmaker() as session:
        assert session.get(LeaveRequest, request_id).decision_reason is None


def test_missing_request_404(client, app):
    employee = seed_employee(app, email="emp@example.com")

    response = approve(client, 999999, employee)

    assert_error(response, 404, "NOT_FOUND")


def test_missing_request_404_before_forbidden(client, app):
    caller = seed_employee(app, email="caller@example.com")

    response = approve(client, 999999, caller)

    assert_error(response, 404, "NOT_FOUND")


def test_managerless_owner_cannot_be_approved(client, app):
    hr = seed_employee(app, email="hr@example.com", role="hr")
    employee = seed_employee(app, email="emp@example.com", manager_id=None)
    leave_type = seed_leave_type(app)
    request_id = seed_request(
        app, employee, leave_type, start=date(2026, 3, 2), end=date(2026, 3, 3), days=2
    )
    seed_balance(app, employee, leave_type, 2026, used=0)

    response = approve(client, request_id, hr)

    assert_error(response, 403, "FORBIDDEN")
    assert stored_status(app, request_id) == "PENDING"
    assert stored_used(app, employee, leave_type, 2026) == 0
