import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import date

from sqlalchemy import func, select

from app.models import Employee, LeaveBalance, LeaveRequest, LeaveType


def auth(employee_id):
    return {"X-Employee-Id": str(employee_id)}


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


def seed_request(app, employee_id, leave_type_id, *, start, end, days=3):
    with app.state.sessionmaker() as session:
        request = LeaveRequest(
            employee_id=employee_id,
            leave_type_id=leave_type_id,
            start_date=start,
            end_date=end,
            days=days,
            status="PENDING",
        )
        session.add(request)
        session.flush()
        request_id = request.id
        session.commit()
        return request_id


def count_rows(app, model, *conditions):
    with app.state.sessionmaker() as session:
        return session.scalar(select(func.count()).select_from(model).where(*conditions))


def stored_used(app, employee_id, leave_type_id, year):
    with app.state.sessionmaker() as session:
        return session.scalar(
            select(LeaveBalance.used).where(
                LeaveBalance.employee_id == employee_id,
                LeaveBalance.leave_type_id == leave_type_id,
                LeaveBalance.year == year,
            )
        )


def run_together(first, second):
    barrier = threading.Barrier(2)

    def call(fn):
        barrier.wait()
        return fn()

    with ThreadPoolExecutor(max_workers=2) as pool:
        return list(pool.map(call, (first, second)))


def test_concurrent_overlapping_creates_one_wins(client, app):
    employee = seed_employee(app, email="emp@example.com")
    leave_type = seed_leave_type(app)
    payload = {
        "leave_type_id": leave_type,
        "start_date": "2026-03-02",
        "end_date": "2026-03-04",
    }

    responses = run_together(
        lambda: client.post("/leave-requests", json=payload, headers=auth(employee)),
        lambda: client.post("/leave-requests", json=payload, headers=auth(employee)),
    )

    assert sorted(r.status_code for r in responses) == [201, 409]
    loser = next(r for r in responses if r.status_code == 409)
    assert loser.json()["error"]["code"] == "OVERLAP"
    assert (
        count_rows(app, LeaveRequest, LeaveRequest.employee_id == employee) == 1
    )
    # A duplicate balance-row insert would surface as a misleading DUPLICATE 409.
    assert (
        count_rows(
            app,
            LeaveBalance,
            LeaveBalance.employee_id == employee,
            LeaveBalance.leave_type_id == leave_type,
            LeaveBalance.year == 2026,
        )
        == 1
    )


def test_concurrent_approves_deduct_once(client, app):
    manager = seed_employee(app, email="mgr@example.com", role="manager")
    employee = seed_employee(app, email="emp@example.com", manager_id=manager)
    leave_type = seed_leave_type(app, yearly_allowance=20)
    request_id = seed_request(
        app, employee, leave_type, start=date(2026, 3, 2), end=date(2026, 3, 4)
    )
    seed_balance(app, employee, leave_type, 2026, used=0)

    responses = run_together(
        lambda: client.post(
            f"/leave-requests/{request_id}/approve", headers=auth(manager)
        ),
        lambda: client.post(
            f"/leave-requests/{request_id}/approve", headers=auth(manager)
        ),
    )

    assert sorted(r.status_code for r in responses) == [200, 409]
    loser = next(r for r in responses if r.status_code == 409)
    assert loser.json()["error"]["code"] == "ILLEGAL_TRANSITION"
    assert stored_used(app, employee, leave_type, 2026) == 3


def test_concurrent_approves_never_exceed_allowance(client, app):
    manager = seed_employee(app, email="mgr@example.com", role="manager")
    employee = seed_employee(app, email="emp@example.com", manager_id=manager)
    leave_type = seed_leave_type(app, yearly_allowance=5)
    first_id = seed_request(
        app, employee, leave_type, start=date(2026, 3, 2), end=date(2026, 3, 4)
    )
    second_id = seed_request(
        app, employee, leave_type, start=date(2026, 3, 9), end=date(2026, 3, 11)
    )
    seed_balance(app, employee, leave_type, 2026, used=0)

    responses = run_together(
        lambda: client.post(
            f"/leave-requests/{first_id}/approve", headers=auth(manager)
        ),
        lambda: client.post(
            f"/leave-requests/{second_id}/approve", headers=auth(manager)
        ),
    )

    assert sorted(r.status_code for r in responses) == [200, 409]
    loser = next(r for r in responses if r.status_code == 409)
    assert loser.json()["error"]["code"] == "INSUFFICIENT_BALANCE"
    used = stored_used(app, employee, leave_type, 2026)
    assert used == 3
    assert used <= 5

    winner_id = first_id if responses[0].status_code == 200 else second_id
    losing_id = second_id if winner_id == first_id else first_id
    with app.state.sessionmaker() as session:
        losing = session.get(LeaveRequest, losing_id)
        # Proves the failed conditional UPDATE rolled back the status CAS.
        assert losing.status == "PENDING"
        assert losing.decided_by is None
        assert losing.decided_at is None
        assert session.get(LeaveRequest, winner_id).status == "APPROVED"
