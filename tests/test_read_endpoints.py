from datetime import UTC, date, datetime

from sqlalchemy import func, select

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


def seed_leave_type(app, *, name, yearly_allowance=20):
    with app.state.sessionmaker() as session:
        leave_type = LeaveType(name=name, yearly_allowance=yearly_allowance, is_active=True)
        session.add(leave_type)
        session.flush()
        leave_type_id = leave_type.id
        session.commit()
        return leave_type_id


def seed_request(app, employee_id, leave_type_id, start, end, status="PENDING"):
    with app.state.sessionmaker() as session:
        request = LeaveRequest(
            employee_id=employee_id,
            leave_type_id=leave_type_id,
            start_date=start,
            end_date=end,
            days=1,
            status=status,
        )
        session.add(request)
        session.flush()
        request_id = request.id
        session.commit()
        return request_id


def seed_balance(app, employee_id, leave_type_id, year, used):
    with app.state.sessionmaker() as session:
        session.add(
            LeaveBalance(
                employee_id=employee_id, leave_type_id=leave_type_id, year=year, used=used
            )
        )
        session.commit()


def test_list_no_status_returns_all_statuses(client, app):
    employee = seed_employee(app, email="emp@example.com")
    leave_type = seed_leave_type(app, name="Annual")
    pending = seed_request(app, employee, leave_type, date(2026, 2, 2), date(2026, 2, 3))
    rejected = seed_request(
        app, employee, leave_type, date(2026, 3, 2), date(2026, 3, 3), status="REJECTED"
    )

    response = client.get("/leave-requests", headers=auth(employee))

    assert response.status_code == 200
    assert {item["id"] for item in response.json()["items"]} == {pending, rejected}


def test_list_status_filter(client, app):
    employee = seed_employee(app, email="emp@example.com")
    leave_type = seed_leave_type(app, name="Annual")
    seed_request(app, employee, leave_type, date(2026, 2, 2), date(2026, 2, 3))
    approved = seed_request(
        app, employee, leave_type, date(2026, 3, 2), date(2026, 3, 3), status="APPROVED"
    )

    response = client.get(
        "/leave-requests", params={"status": "APPROVED"}, headers=auth(employee)
    )

    assert response.status_code == 200
    assert [item["id"] for item in response.json()["items"]] == [approved]


def test_list_unknown_status_422(client, app):
    employee = seed_employee(app, email="emp@example.com")

    response = client.get(
        "/leave-requests", params={"status": "BOGUS"}, headers=auth(employee)
    )

    assert_error(response, 422, "VALIDATION_ERROR")


def test_list_from_to_overlap_includes_straddling_request(client, app):
    employee = seed_employee(app, email="emp@example.com")
    leave_type = seed_leave_type(app, name="Annual")
    straddling = seed_request(
        app, employee, leave_type, date(2026, 1, 1), date(2026, 1, 31)
    )

    response = client.get(
        "/leave-requests",
        params={"from": "2026-01-15", "to": "2026-01-20"},
        headers=auth(employee),
    )

    assert response.status_code == 200
    assert [item["id"] for item in response.json()["items"]] == [straddling]


def test_list_from_to_excludes_adjacent_request(client, app):
    employee = seed_employee(app, email="emp@example.com")
    leave_type = seed_leave_type(app, name="Annual")
    seed_request(app, employee, leave_type, date(2026, 1, 1), date(2026, 1, 14))

    response = client.get(
        "/leave-requests", params={"from": "2026-01-15"}, headers=auth(employee)
    )

    assert response.status_code == 200
    assert response.json()["items"] == []


def test_list_employee_scope(client, app):
    manager = seed_employee(app, email="mgr@example.com", role="manager")
    report = seed_employee(app, email="report@example.com", manager_id=manager)
    outsider = seed_employee(app, email="out@example.com")
    leave_type = seed_leave_type(app, name="Annual")
    own = seed_request(app, manager, leave_type, date(2026, 2, 2), date(2026, 2, 3))
    report_request = seed_request(
        app, report, leave_type, date(2026, 2, 2), date(2026, 2, 3)
    )
    outsider_request = seed_request(
        app, outsider, leave_type, date(2026, 2, 2), date(2026, 2, 3)
    )

    employee_view = client.get("/leave-requests", headers=auth(report)).json()
    manager_view = client.get("/leave-requests", headers=auth(manager)).json()
    hr = seed_employee(app, email="hr@example.com", role="hr")
    hr_view = client.get("/leave-requests", headers=auth(hr)).json()

    assert [item["id"] for item in employee_view["items"]] == [report_request]
    assert {item["id"] for item in manager_view["items"]} == {own, report_request}
    assert {item["id"] for item in hr_view["items"]} == {
        own,
        report_request,
        outsider_request,
    }


def test_list_employee_filter_outside_scope_403(client, app):
    employee = seed_employee(app, email="emp@example.com")
    stranger = seed_employee(app, email="stranger@example.com")

    response = client.get(
        "/leave-requests", params={"employee_id": stranger}, headers=auth(employee)
    )

    assert_error(response, 403, "FORBIDDEN")


def test_list_unknown_employee_filter_404(client, app):
    employee = seed_employee(app, email="emp@example.com")

    response = client.get(
        "/leave-requests", params={"employee_id": 999999}, headers=auth(employee)
    )

    assert_error(response, 404, "NOT_FOUND")


def test_list_from_after_to_422_with_details(client, app):
    employee = seed_employee(app, email="emp@example.com")

    response = client.get(
        "/leave-requests",
        params={"from": "2026-02-10", "to": "2026-02-01"},
        headers=auth(employee),
    )

    assert_error(response, 422, "VALIDATION_ERROR")
    assert response.json()["error"]["details"] == {"from": "2026-02-10", "to": "2026-02-01"}


def test_list_pagination_bounds_and_envelope(client, app):
    employee = seed_employee(app, email="emp@example.com")
    leave_type = seed_leave_type(app, name="Annual")
    for day in (2, 3, 4):
        seed_request(app, employee, leave_type, date(2026, 2, day), date(2026, 2, day))

    page_zero = client.get("/leave-requests", params={"page": 0}, headers=auth(employee))
    size_zero = client.get(
        "/leave-requests", params={"page_size": 0}, headers=auth(employee)
    )
    size_big = client.get(
        "/leave-requests", params={"page_size": 101}, headers=auth(employee)
    )
    first_page = client.get(
        "/leave-requests", params={"page": 1, "page_size": 2}, headers=auth(employee)
    )

    assert_error(page_zero, 422, "VALIDATION_ERROR")
    assert_error(size_zero, 422, "VALIDATION_ERROR")
    assert_error(size_big, 422, "VALIDATION_ERROR")
    assert first_page.status_code == 200
    body = first_page.json()
    assert body["page"] == 1 and body["page_size"] == 2 and body["total"] == 3
    assert len(body["items"]) == 2


def test_get_request_owner_manager_hr_ok(client, app):
    manager = seed_employee(app, email="mgr@example.com", role="manager")
    report = seed_employee(app, email="report@example.com", manager_id=manager)
    hr = seed_employee(app, email="hr@example.com", role="hr")
    leave_type = seed_leave_type(app, name="Annual")
    request_id = seed_request(app, report, leave_type, date(2026, 2, 2), date(2026, 2, 3))

    for viewer in (report, manager, hr):
        response = client.get(f"/leave-requests/{request_id}", headers=auth(viewer))
        assert response.status_code == 200
        assert response.json()["id"] == request_id


def test_get_request_unrelated_forbidden_403(client, app):
    owner = seed_employee(app, email="owner@example.com")
    other = seed_employee(app, email="other@example.com")
    leave_type = seed_leave_type(app, name="Annual")
    request_id = seed_request(app, owner, leave_type, date(2026, 2, 2), date(2026, 2, 3))

    response = client.get(f"/leave-requests/{request_id}", headers=auth(other))

    assert_error(response, 403, "FORBIDDEN")


def test_get_request_missing_404(client, app):
    employee = seed_employee(app, email="emp@example.com")

    response = client.get("/leave-requests/999999", headers=auth(employee))

    assert_error(response, 404, "NOT_FOUND")


def test_balances_explicit_year_used_and_remaining(client, app):
    employee = seed_employee(app, email="emp@example.com")
    leave_type = seed_leave_type(app, name="Annual", yearly_allowance=20)
    seed_balance(app, employee, leave_type, 2026, used=5)

    response = client.get(
        f"/employees/{employee}/balances", params={"year": 2026}, headers=auth(employee)
    )

    assert response.status_code == 200
    assert response.json() == [
        {
            "leave_type_id": leave_type,
            "leave_type_name": "Annual",
            "year": 2026,
            "yearly_allowance": 20,
            "used": 5,
            "remaining": 15,
        }
    ]


def test_balances_no_row_means_used_zero(client, app):
    employee = seed_employee(app, email="emp@example.com")
    leave_type = seed_leave_type(app, name="Annual", yearly_allowance=20)

    response = client.get(
        f"/employees/{employee}/balances", params={"year": 2026}, headers=auth(employee)
    )

    assert response.status_code == 200
    assert response.json() == [
        {
            "leave_type_id": leave_type,
            "leave_type_name": "Annual",
            "year": 2026,
            "yearly_allowance": 20,
            "used": 0,
            "remaining": 20,
        }
    ]
    with app.state.sessionmaker() as session:
        rows = session.scalar(
            select(func.count())
            .select_from(LeaveBalance)
            .where(
                LeaveBalance.employee_id == employee,
                LeaveBalance.leave_type_id == leave_type,
                LeaveBalance.year == 2026,
            )
        )
    assert rows == 0


def test_balances_defaults_to_current_utc_year(client, app):
    employee = seed_employee(app, email="emp@example.com")
    leave_type = seed_leave_type(app, name="Annual", yearly_allowance=20)
    this_year = datetime.now(UTC).year
    seed_balance(app, employee, leave_type, this_year, used=3)

    response = client.get(f"/employees/{employee}/balances", headers=auth(employee))

    assert response.status_code == 200
    body = response.json()
    assert body[0]["year"] == this_year
    assert body[0]["used"] == 3
    assert body[0]["remaining"] == 17


def test_balances_forbidden_403(client, app):
    employee = seed_employee(app, email="emp@example.com")
    stranger = seed_employee(app, email="stranger@example.com")
    seed_leave_type(app, name="Annual")

    response = client.get(f"/employees/{employee}/balances", headers=auth(stranger))

    assert_error(response, 403, "FORBIDDEN")


def test_balances_missing_404(client, app):
    employee = seed_employee(app, email="emp@example.com")

    response = client.get("/employees/999999/balances", headers=auth(employee))

    assert_error(response, 404, "NOT_FOUND")
