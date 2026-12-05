from datetime import UTC, datetime

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import make_engine
from app.models import Employee, Holiday, LeaveBalance, LeaveRequest, LeaveType
from scripts.seed import SeedError, seed


@pytest.fixture
def db_path(tmp_path):
    return str(tmp_path / "seed.db")


@pytest.fixture
def seed_url(db_path):
    return f"sqlite:///{db_path}"


def row_counts(seed_url):
    engine = make_engine(seed_url)
    try:
        with Session(engine) as session:
            return {
                "employees": session.scalar(select(func.count()).select_from(Employee)),
                "leave_types": session.scalar(select(func.count()).select_from(LeaveType)),
                "holidays": session.scalar(select(func.count()).select_from(Holiday)),
                "balances": session.scalar(select(func.count()).select_from(LeaveBalance)),
                "requests": session.scalar(select(func.count()).select_from(LeaveRequest)),
            }
    finally:
        engine.dispose()


def test_seed_creates_expected_rows(db_path, seed_url):
    seed(db_path)
    counts = row_counts(seed_url)

    engine = make_engine(seed_url)
    try:
        with Session(engine) as session:
            roles = dict(
                session.execute(
                    select(Employee.role, func.count()).group_by(Employee.role)
                ).all()
            )
            allowances = dict(
                session.execute(
                    select(LeaveType.name, LeaveType.yearly_allowance)
                ).all()
            )
    finally:
        engine.dispose()

    assert roles == {"hr": 1, "manager": 2, "employee": 3}
    assert counts["leave_types"] == 2
    assert allowances == {"Annual": 20, "Sick": 10}
    assert counts["holidays"] >= 4
    assert counts["balances"] == 0
    assert counts["requests"] == 0


def test_every_non_hr_employee_has_manager(db_path, seed_url):
    seed(db_path)

    engine = make_engine(seed_url)
    try:
        with Session(engine) as session:
            missing = session.scalars(
                select(Employee).where(
                    Employee.role != "hr", Employee.manager_id.is_(None)
                )
            ).all()
    finally:
        engine.dispose()

    assert missing == []


def test_seed_has_weekday_holiday_in_current_year(db_path, seed_url):
    seed(db_path)

    engine = make_engine(seed_url)
    try:
        with Session(engine) as session:
            holidays = session.scalars(select(Holiday)).all()
    finally:
        engine.dispose()

    year = datetime.now(UTC).year
    assert holidays
    assert all(holiday.holiday_date.year == year for holiday in holidays)
    assert any(holiday.holiday_date.weekday() < 5 for holiday in holidays)


def test_second_seed_refuses_and_counts_unchanged(db_path, seed_url):
    seed(db_path)
    before = row_counts(seed_url)

    with pytest.raises(SeedError):
        seed(db_path)

    assert row_counts(seed_url) == before
