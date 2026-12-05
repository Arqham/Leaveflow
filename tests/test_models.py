from datetime import date

import pytest
from sqlalchemy import inspect
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db import Base, make_engine
from app.models import Employee, Holiday, LeaveBalance, LeaveRequest, LeaveType


@pytest.fixture
def engine(database_url):
    engine = make_engine(database_url)
    Base.metadata.create_all(engine)
    yield engine
    engine.dispose()


@pytest.fixture
def session(engine):
    with Session(engine) as session:
        yield session


def add_employee(session, email="ada@example.com", role="employee"):
    employee = Employee(name="Ada", email=email, role=role, is_active=True)
    session.add(employee)
    session.flush()
    return employee


def add_leave_type(session, name="Annual", allowance=20):
    leave_type = LeaveType(name=name, yearly_allowance=allowance, is_active=True)
    session.add(leave_type)
    session.flush()
    return leave_type


def test_five_tables_exist(engine):
    assert set(inspect(engine).get_table_names()) == {
        "employees",
        "leave_types",
        "holidays",
        "leave_balances",
        "leave_requests",
    }


def test_duplicate_email_rejected(session):
    add_employee(session, email="same@example.com")
    session.add(Employee(name="Grace", email="same@example.com", role="employee", is_active=True))

    with pytest.raises(IntegrityError):
        session.flush()


def test_duplicate_holiday_date_rejected(session):
    session.add(Holiday(holiday_date=date(2026, 1, 1), name="New Year"))
    session.flush()
    session.add(Holiday(holiday_date=date(2026, 1, 1), name="New Year again"))

    with pytest.raises(IntegrityError):
        session.flush()


def test_duplicate_balance_tuple_rejected(session):
    employee = add_employee(session)
    leave_type = add_leave_type(session)
    session.add(
        LeaveBalance(
            employee_id=employee.id,
            leave_type_id=leave_type.id,
            year=2026,
            used=0,
        )
    )
    session.flush()
    session.add(
        LeaveBalance(
            employee_id=employee.id,
            leave_type_id=leave_type.id,
            year=2026,
            used=1,
        )
    )

    with pytest.raises(IntegrityError):
        session.flush()


def test_invalid_role_rejected(session):
    session.add(Employee(name="Eve", email="eve@example.com", role="boss", is_active=True))

    with pytest.raises(IntegrityError):
        session.flush()


def test_negative_used_rejected(session):
    employee = add_employee(session)
    leave_type = add_leave_type(session)
    session.add(
        LeaveBalance(
            employee_id=employee.id,
            leave_type_id=leave_type.id,
            year=2026,
            used=-1,
        )
    )

    with pytest.raises(IntegrityError):
        session.flush()


def test_request_with_unknown_employee_rejected(session):
    leave_type = add_leave_type(session)
    session.add(
        LeaveRequest(
            employee_id=999,
            leave_type_id=leave_type.id,
            start_date=date(2026, 1, 5),
            end_date=date(2026, 1, 6),
            days=2,
            status="PENDING",
        )
    )

    with pytest.raises(IntegrityError):
        session.flush()


def test_decision_reason_column_exists(engine):
    columns = {
        column["name"]: column
        for column in inspect(engine).get_columns("leave_requests")
    }

    assert "decision_reason" in columns
    assert columns["decision_reason"]["nullable"] is True