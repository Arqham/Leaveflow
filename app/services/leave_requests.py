from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.errors import AppError
from app.models import Employee, Holiday, LeaveBalance, LeaveRequest, LeaveType
from app.schemas.leave_requests import LeaveRequestCreate
from app.services.working_days import count_working_days

_OVERLAP_STATUSES = ("PENDING", "APPROVED")


def _leave_type_not_found() -> AppError:
    return AppError("NOT_FOUND", 404, "Leave type not found.")


def _invalid_date_range() -> AppError:
    return AppError(
        "INVALID_DATE_RANGE", 422, "end_date must be on or after start_date."
    )


def _cross_year() -> AppError:
    return AppError(
        "CROSS_YEAR", 422, "start_date and end_date must be in the same year."
    )


def _no_working_days() -> AppError:
    return AppError("NO_WORKING_DAYS", 422, "The range contains no working days.")


def _insufficient_balance(days: int, remaining: int) -> AppError:
    return AppError(
        "INSUFFICIENT_BALANCE",
        409,
        "Requested days exceed the remaining balance.",
        {"days": days, "remaining": remaining},
    )


def _overlap(request_id: int) -> AppError:
    return AppError(
        "OVERLAP",
        409,
        "The request overlaps existing leave.",
        {"request_id": request_id},
    )


def _holidays_for_year(db: Session, year: int) -> set[date]:
    start = date(year, 1, 1)
    end = date(year, 12, 31)
    rows = db.scalars(
        select(Holiday.holiday_date).where(
            Holiday.holiday_date >= start, Holiday.holiday_date <= end
        )
    ).all()
    return set(rows)


def _get_balance(
    db: Session, employee_id: int, leave_type_id: int, year: int
) -> LeaveBalance | None:
    stmt = select(LeaveBalance).where(
        LeaveBalance.employee_id == employee_id,
        LeaveBalance.leave_type_id == leave_type_id,
        LeaveBalance.year == year,
    )
    return db.scalar(stmt)


def _find_overlap(
    db: Session, employee_id: int, start: date, end: date
) -> int | None:
    stmt = (
        select(LeaveRequest.id)
        .where(
            LeaveRequest.employee_id == employee_id,
            LeaveRequest.status.in_(_OVERLAP_STATUSES),
            LeaveRequest.start_date <= end,
            LeaveRequest.end_date >= start,
        )
        .limit(1)
    )
    return db.scalar(stmt)


def create_leave_request(
    db: Session, employee: Employee, data: LeaveRequestCreate
) -> LeaveRequest:
    leave_type = db.get(LeaveType, data.leave_type_id)
    if leave_type is None or not leave_type.is_active:
        raise _leave_type_not_found()

    if data.start_date > data.end_date:
        raise _invalid_date_range()
    if data.start_date.year != data.end_date.year:
        raise _cross_year()

    days = count_working_days(
        data.start_date, data.end_date, _holidays_for_year(db, data.start_date.year)
    )
    if days == 0:
        raise _no_working_days()

    year = data.start_date.year
    balance = _get_balance(db, employee.id, leave_type.id, year)
    used = balance.used if balance is not None else 0
    remaining = leave_type.yearly_allowance - used
    if days > remaining:
        raise _insufficient_balance(days, remaining)

    # B12: write lock here, before the overlap check and the insert.
    overlapping_id = _find_overlap(db, employee.id, data.start_date, data.end_date)
    if overlapping_id is not None:
        raise _overlap(overlapping_id)

    if balance is None:
        balance = LeaveBalance(
            employee_id=employee.id,
            leave_type_id=leave_type.id,
            year=year,
            used=0,
        )
        db.add(balance)

    request = LeaveRequest(
        employee_id=employee.id,
        leave_type_id=leave_type.id,
        start_date=data.start_date,
        end_date=data.end_date,
        days=days,
        status="PENDING",
        reason=data.reason,
    )
    db.add(request)
    db.flush()
    db.commit()
    db.refresh(request)
    return request
