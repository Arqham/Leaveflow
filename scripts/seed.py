import os
import sys
from datetime import UTC, date, datetime
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import Base, make_engine
from app.models import Employee, Holiday, LeaveType

DEFAULT_DATABASE_URL = "sqlite:///./leaveflow.db"

# Month/day candidates for the current UTC year. The seed keeps the first four
# that fall on a weekday, so a demo can always show working days minus a holiday.
HOLIDAY_CANDIDATES = [
    (1, 1, "New Year's Day"),
    (1, 15, "Founders' Day"),
    (2, 12, "Company Day"),
    (3, 3, "Spring Day"),
    (4, 14, "Volunteer Day"),
    (5, 1, "Labour Day"),
    (6, 15, "Mid-Year Day"),
    (7, 4, "Independence Day"),
    (8, 15, "Public Holiday"),
    (9, 21, "Peace Day"),
    (10, 2, "Autumn Day"),
    (11, 11, "Remembrance Day"),
    (12, 25, "Christmas Day"),
    (12, 31, "Year End"),
]


class SeedError(Exception):
    pass


def seed(db_path: str) -> dict:
    engine = make_engine(f"sqlite:///{Path(db_path).as_posix()}")
    try:
        Base.metadata.create_all(engine)
        with Session(engine) as session:
            if session.scalar(select(func.count()).select_from(Employee)):
                raise SeedError("employees already exist; seed will not overwrite data")

            hr = Employee(
                name="Asha", email="asha@example.com", role="hr", is_active=True
            )
            session.add(hr)
            session.flush()

            manager_a = Employee(
                name="Maya",
                email="maya@example.com",
                role="manager",
                manager_id=hr.id,
                is_active=True,
            )
            manager_b = Employee(
                name="Rohan",
                email="rohan@example.com",
                role="manager",
                manager_id=hr.id,
                is_active=True,
            )
            session.add_all([manager_a, manager_b])
            session.flush()

            staff = [
                Employee(
                    name="Priya",
                    email="priya@example.com",
                    role="employee",
                    manager_id=manager_a.id,
                    is_active=True,
                ),
                Employee(
                    name="Omar",
                    email="omar@example.com",
                    role="employee",
                    manager_id=manager_a.id,
                    is_active=True,
                ),
                Employee(
                    name="Neha",
                    email="neha@example.com",
                    role="employee",
                    manager_id=manager_b.id,
                    is_active=True,
                ),
            ]
            session.add_all(staff)
            session.flush()

            annual = LeaveType(name="Annual", yearly_allowance=20, is_active=True)
            sick = LeaveType(name="Sick", yearly_allowance=10, is_active=True)
            session.add_all([annual, sick])
            session.flush()

            year = datetime.now(UTC).year
            holidays = [
                Holiday(holiday_date=date(year, month, day), name=name)
                for month, day, name in HOLIDAY_CANDIDATES
                if date(year, month, day).weekday() < 5
            ][:4]
            if len(holidays) < 4:
                raise SeedError(f"could not find four weekday holidays in {year}")
            session.add_all(holidays)
            session.flush()

            summary = {
                "hr_id": hr.id,
                "manager_ids": [manager_a.id, manager_b.id],
                "employee_ids": [employee.id for employee in staff],
                "leave_type_ids": {"Annual": annual.id, "Sick": sick.id},
                "holiday_ids": [holiday.id for holiday in holidays],
                "holiday_dates": [holiday.holiday_date.isoformat() for holiday in holidays],
            }
            session.commit()
            return summary
    finally:
        engine.dispose()


def main() -> None:
    database_url = os.getenv("DATABASE_URL", DEFAULT_DATABASE_URL)
    if not database_url.startswith("sqlite:///"):
        print(f"DATABASE_URL must start with sqlite:///, got: {database_url}")
        sys.exit(1)

    try:
        summary = seed(database_url.removeprefix("sqlite:///"))
    except SeedError as exc:
        print(f"seed refused: {exc}")
        sys.exit(1)

    print("Seeded LeaveFlow")
    print(f"  HR id:          {summary['hr_id']} (Asha)")
    print(f"  Manager ids:    {summary['manager_ids']} (Maya, Rohan)")
    print(f"  Employee ids:   {summary['employee_ids']} (Priya, Omar, Neha)")
    print(
        f"  Leave types:    Annual id={summary['leave_type_ids']['Annual']} (20), "
        f"Sick id={summary['leave_type_ids']['Sick']} (10)"
    )
    print("  Holidays:")
    for holiday_id, holiday_date in zip(summary["holiday_ids"], summary["holiday_dates"]):
        print(f"    id={holiday_id}  {holiday_date}")


if __name__ == "__main__":
    main()
