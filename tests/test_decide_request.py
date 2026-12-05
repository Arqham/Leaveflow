from datetime import date

import pytest
from sqlalchemy import select

from app.errors import AppError
from app.models import Employee, LeaveBalance, LeaveRequest, LeaveType
from app.services.leave_requests import cancel_leave_request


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


def seed_request(app, employee_id, leave_type_id, *, start, end, days, status="PENDING"):
    with app.state.sessionmaker() as session:
        request = LeaveRequest(
            employee_id=employee_id,
            leave_type_id=leave_type_id,
            start_date=start,
            end_date=end,
            days=days,
            status=status,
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


def stored_request(app, request_id):
    with app.state.sessionmaker() as session:
        request = session.get(LeaveRequest, request_id)
        return (
            request.status,
            request.decision_reason,
            request.decided_by,
            request.decided_at,
        )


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


def reject(client, request_id, employee_id, payload=None):
    url = f"/leave-requests/{request_id}/reject"
    if payload is None:
        return client.post(url, headers=auth(employee_id))
    return client.post(url, json=payload, headers=auth(employee_id))


def cancel(client, request_id, employee_id):
    return client.post(
        f"/leave-requests/{request_id}/cancel", headers=auth(employee_id)
    )


def test_manager_rejects_and_leaves_balance_untouched(client, app):
    manager = seed_employee(app, email="mgr@example.com", role="manager")
    employee = seed_employee(app, email="emp@example.com", manager_id=manager)
    leave_type = seed_leave_type(app)
    request_id = seed_request(
        app, employee, leave_type, start=date(2026, 3, 2), end=date(2026, 3, 4), days=3
    )
    seed_balance(app, employee, leave_type, 2026, used=1)

    response = reject(client, request_id, manager, {"reason": "Staffing shortage"})

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "REJECTED"
    assert body["decision_reason"] == "Staffing shortage"
    assert body["decided_by"] == manager
    assert body["decided_at"] is not None
    assert stored_used(app, employee, leave_type, 2026) == 1


def test_reject_without_reason_stores_null(client, app):
    manager = seed_employee(app, email="mgr@example.com", role="manager")
    employee = seed_employee(app, email="emp@example.com", manager_id=manager)
    leave_type = seed_leave_type(app)
    request_id = seed_request(
        app, employee, leave_type, start=date(2026, 3, 2), end=date(2026, 3, 3), days=2
    )
    seed_balance(app, employee, leave_type, 2026, used=0)

    response = reject(client, request_id, manager)

    assert response.status_code == 200
    assert response.json()["decision_reason"] is None
    status, decision_reason, _, _ = stored_request(app, request_id)
    assert status == "REJECTED"
    assert decision_reason is None


def test_hr_who_is_not_the_manager_cannot_reject(client, app):
    hr = seed_employee(app, email="hr@example.com", role="hr")
    manager = seed_employee(app, email="mgr@example.com", role="manager")
    employee = seed_employee(app, email="emp@example.com", manager_id=manager)
    leave_type = seed_leave_type(app)
    request_id = seed_request(
        app, employee, leave_type, start=date(2026, 3, 2), end=date(2026, 3, 3), days=2
    )

    response = reject(client, request_id, hr, {"reason": "No"})

    assert_error(response, 403, "FORBIDDEN")
    assert stored_request(app, request_id)[0] == "PENDING"


def test_unrelated_employee_cannot_reject(client, app):
    manager = seed_employee(app, email="mgr@example.com", role="manager")
    employee = seed_employee(app, email="emp@example.com", manager_id=manager)
    outsider = seed_employee(app, email="out@example.com")
    leave_type = seed_leave_type(app)
    request_id = seed_request(
        app, employee, leave_type, start=date(2026, 3, 2), end=date(2026, 3, 3), days=2
    )

    response = reject(client, request_id, outsider)

    assert_error(response, 403, "FORBIDDEN")
    assert stored_request(app, request_id)[0] == "PENDING"


def test_reject_non_pending_illegal_transition(client, app):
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
        status="APPROVED",
    )

    response = reject(client, request_id, manager, {"reason": "Too late"})

    assert_error(response, 409, "ILLEGAL_TRANSITION")
    assert stored_request(app, request_id)[0] == "APPROVED"


def test_reject_twice_keeps_first_decision(client, app):
    manager = seed_employee(app, email="mgr@example.com", role="manager")
    employee = seed_employee(app, email="emp@example.com", manager_id=manager)
    leave_type = seed_leave_type(app)
    request_id = seed_request(
        app, employee, leave_type, start=date(2026, 3, 2), end=date(2026, 3, 3), days=2
    )

    first = reject(client, request_id, manager, {"reason": "No coverage"})
    assert first.status_code == 200
    after_first = stored_request(app, request_id)

    second = reject(client, request_id, manager, {"reason": "Changed mind"})

    assert_error(second, 409, "ILLEGAL_TRANSITION")
    assert stored_request(app, request_id) == after_first


def test_owner_cancels_future_pending_and_leaves_balance_untouched(client, app):
    employee = seed_employee(app, email="emp@example.com")
    leave_type = seed_leave_type(app)
    request_id = seed_request(
        app, employee, leave_type, start=date(2030, 1, 7), end=date(2030, 1, 8), days=2
    )
    seed_balance(app, employee, leave_type, 2030, used=1)

    response = cancel(client, request_id, employee)

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "CANCELLED"
    assert body["decided_by"] is None
    assert body["decided_at"] is None
    assert body["decision_reason"] is None
    assert stored_used(app, employee, leave_type, 2030) == 1


def test_manager_and_hr_cannot_cancel_someone_elses_request(client, app):
    manager = seed_employee(app, email="mgr@example.com", role="manager")
    hr = seed_employee(app, email="hr@example.com", role="hr")
    employee = seed_employee(app, email="emp@example.com", manager_id=manager)
    leave_type = seed_leave_type(app)
    request_id = seed_request(
        app, employee, leave_type, start=date(2030, 1, 7), end=date(2030, 1, 8), days=2
    )

    manager_response = cancel(client, request_id, manager)
    hr_response = cancel(client, request_id, hr)

    assert_error(manager_response, 403, "FORBIDDEN")
    assert_error(hr_response, 403, "FORBIDDEN")
    assert stored_request(app, request_id)[0] == "PENDING"


def test_cancel_approved_illegal_transition(client, app):
    employee = seed_employee(app, email="emp@example.com")
    leave_type = seed_leave_type(app)
    request_id = seed_request(
        app,
        employee,
        leave_type,
        start=date(2030, 1, 7),
        end=date(2030, 1, 8),
        days=2,
        status="APPROVED",
    )

    response = cancel(client, request_id, employee)

    assert_error(response, 409, "ILLEGAL_TRANSITION")
    assert stored_request(app, request_id)[0] == "APPROVED"


def test_cancel_window_closed_for_past_start(client, app):
    employee = seed_employee(app, email="emp@example.com")
    leave_type = seed_leave_type(app)
    request_id = seed_request(
        app, employee, leave_type, start=date(2026, 2, 27), end=date(2026, 2, 28), days=2
    )

    with app.state.sessionmaker() as session:
        owner = session.get(Employee, employee)
        with pytest.raises(AppError) as excinfo:
            cancel_leave_request(session, owner, request_id, today=date(2026, 3, 1))

    assert excinfo.value.code == "CANCEL_WINDOW_CLOSED"
    assert excinfo.value.status_code == 409
    assert stored_request(app, request_id)[0] == "PENDING"


def test_cancel_window_closed_on_start_date(client, app):
    employee = seed_employee(app, email="emp@example.com")
    leave_type = seed_leave_type(app)
    request_id = seed_request(
        app, employee, leave_type, start=date(2026, 3, 1), end=date(2026, 3, 1), days=1
    )

    with app.state.sessionmaker() as session:
        owner = session.get(Employee, employee)
        with pytest.raises(AppError) as excinfo:
            cancel_leave_request(session, owner, request_id, today=date(2026, 3, 1))

    assert excinfo.value.code == "CANCEL_WINDOW_CLOSED"
    assert excinfo.value.status_code == 409
    assert stored_request(app, request_id)[0] == "PENDING"


def test_cancelled_request_does_not_block_overlap(client, app):
    employee = seed_employee(app, email="emp@example.com")
    leave_type = seed_leave_type(app)
    seed_request(
        app,
        employee,
        leave_type,
        start=date(2030, 1, 7),
        end=date(2030, 1, 8),
        days=2,
        status="CANCELLED",
    )

    response = client.post(
        "/leave-requests",
        json={
            "leave_type_id": leave_type,
            "start_date": "2030-01-07",
            "end_date": "2030-01-08",
        },
        headers=auth(employee),
    )

    assert response.status_code == 201


def test_rejected_request_does_not_block_overlap(client, app):
    employee = seed_employee(app, email="emp@example.com")
    leave_type = seed_leave_type(app)
    seed_request(
        app,
        employee,
        leave_type,
        start=date(2030, 1, 7),
        end=date(2030, 1, 8),
        days=2,
        status="REJECTED",
    )

    response = client.post(
        "/leave-requests",
        json={
            "leave_type_id": leave_type,
            "start_date": "2030-01-07",
            "end_date": "2030-01-08",
        },
        headers=auth(employee),
    )

    assert response.status_code == 201
