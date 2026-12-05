from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import LeaveBalance, LeaveType
from app.schemas.leave_types import BalanceOut


def resolve_year(year: int | None) -> int:
    if year is not None:
        return year
    return datetime.now(UTC).year


def employee_balances(db: Session, employee_id: int, year: int) -> list[BalanceOut]:
    used_by_type = {
        row.leave_type_id: row.used
        for row in db.scalars(
            select(LeaveBalance).where(
                LeaveBalance.employee_id == employee_id,
                LeaveBalance.year == year,
            )
        ).all()
    }
    leave_types = db.scalars(select(LeaveType).order_by(LeaveType.id.asc())).all()
    return [
        BalanceOut(
            leave_type_id=leave_type.id,
            leave_type_name=leave_type.name,
            year=year,
            yearly_allowance=leave_type.yearly_allowance,
            used=used_by_type.get(leave_type.id, 0),
            remaining=leave_type.yearly_allowance - used_by_type.get(leave_type.id, 0),
        )
        for leave_type in leave_types
    ]
