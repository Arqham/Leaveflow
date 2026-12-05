"""Leave request rules.

Single-process only: _CREATE_LOCK guards create in this process. A real
deployment would use a PostgreSQL exclusion constraint on the date range.
"""

import threading
from datetime import UTC, date, datetime

from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from app.errors import AppError
from app.models import Employee, Holiday, LeaveBalance, LeaveRequest, LeaveType
from app.schemas.leave_requests import LeaveRequestCreate
from app.services.working_days import count_working_days

_OVERLAP_STATUSES = ("PENDING", "APPROVED")

# Create is check-then-insert; this keeps the overlap check and the insert
# atomic in one process. Approve needs no lock (CAS + conditional UPDATE).
_CREATE_LOCK = threading.Lock()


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


def _invalid_range(from_: date, to: date) -> AppError:
    return AppError(
        "VALIDATION_ERROR",
        422,
        "from must be on or before to.",
        {"from": from_.isoformat(), "to": to.isoformat()},
    )


def _overlap(request_id: int) -> AppError:
    return AppError(
        "OVERLAP",
        409,
        "The request overlaps existing leave.",
        {"request_id": request_id},
    )


def _request_not_found() -> AppError:
    return AppError("NOT_FOUND", 404, "Leave request not found.")


def _decide_forbidden() -> AppError:
    return AppError("FORBIDDEN", 403, "You may not decide this request.")


def _illegal_transition(action: str = "approved") -> AppError:
    return AppError(
        "ILLEGAL_TRANSITION", 409, f"Only a pending request can be {action}."
    )


def _cancel_window_closed() -> AppError:
    return AppError(
        "CANCEL_WINDOW_CLOSED",
        409,
        "A request can only be cancelled before its start date.",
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
    with _CREATE_LOCK:
        balance = _get_balance(db, employee.id, leave_type.id, year)
        used = balance.used if balance is not None else 0
        remaining = leave_type.yearly_allowance - used
        if days > remaining:
            raise _insufficient_balance(days, remaining)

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


def approve_leave_request(
    db: Session, current: Employee, request_id: int
) -> LeaveRequest:
    request = db.get(LeaveRequest, request_id)
    if request is None:
        raise _request_not_found()

    owner = db.get(Employee, request.employee_id)
    # SPEC Rules: only the employee's manager may approve; Q16 is the manager at decision time.
    if owner is None or owner.manager_id != current.id:
        raise _decide_forbidden()

    if request.status != "PENDING":
        raise _illegal_transition()

    leave_type = db.get(LeaveType, request.leave_type_id)
    year = request.start_date.year
    balance = _get_balance(db, request.employee_id, request.leave_type_id, year)
    used = balance.used if balance is not None else 0

    claimed = db.execute(
        update(LeaveRequest)
        .where(LeaveRequest.id == request.id, LeaveRequest.status == "PENDING")
        .values(
            status="APPROVED",
            decided_by=current.id,
            decided_at=datetime.now(UTC),
        )
        .execution_options(synchronize_session=False)
    )
    if claimed.rowcount != 1:
        raise _illegal_transition()

    deducted = db.execute(
        update(LeaveBalance)
        .where(
            LeaveBalance.employee_id == request.employee_id,
            LeaveBalance.leave_type_id == request.leave_type_id,
            LeaveBalance.year == year,
            LeaveBalance.used + request.days <= leave_type.yearly_allowance,
        )
        .values(used=LeaveBalance.used + request.days)
        .execution_options(synchronize_session=False)
    )
    # rowcount 0 also covers a missing balance row, not only an allowance overflow.
    if deducted.rowcount != 1:
        db.rollback()
        raise _insufficient_balance(
            request.days, leave_type.yearly_allowance - used
        )

    db.commit()
    db.refresh(request)
    return request


def reject_leave_request(
    db: Session, current: Employee, request_id: int, reason: str | None
) -> LeaveRequest:
    request = db.get(LeaveRequest, request_id)
    if request is None:
        raise _request_not_found()

    owner = db.get(Employee, request.employee_id)
    # SPEC Rules: only the employee's manager may reject; Q16 is the manager at decision time.
    if owner is None or owner.manager_id != current.id:
        raise _decide_forbidden()

    if request.status != "PENDING":
        raise _illegal_transition("rejected")

    claimed = db.execute(
        update(LeaveRequest)
        .where(LeaveRequest.id == request.id, LeaveRequest.status == "PENDING")
        .values(
            status="REJECTED",
            decision_reason=reason,
            decided_by=current.id,
            decided_at=datetime.now(UTC),
        )
        .execution_options(synchronize_session=False)
    )
    if claimed.rowcount != 1:
        raise _illegal_transition("rejected")

    db.commit()
    db.refresh(request)
    return request


def cancel_leave_request(
    db: Session,
    current: Employee,
    request_id: int,
    today: date | None = None,
) -> LeaveRequest:
    request = db.get(LeaveRequest, request_id)
    if request is None:
        raise _request_not_found()

    # SPEC Rules: owner only.
    if request.employee_id != current.id:
        raise _decide_forbidden()

    if request.status != "PENDING":
        raise _illegal_transition("cancelled")

    if today is None:
        today = datetime.now(UTC).date()
    # SPEC Rules: strictly today < start_date (Q10).
    if today >= request.start_date:
        raise _cancel_window_closed()

    claimed = db.execute(
        update(LeaveRequest)
        .where(LeaveRequest.id == request.id, LeaveRequest.status == "PENDING")
        .values(status="CANCELLED")
        .execution_options(synchronize_session=False)
    )
    if claimed.rowcount != 1:
        raise _illegal_transition("cancelled")

    db.commit()
    db.refresh(request)
    return request


def list_leave_requests(
    db: Session,
    *,
    current: Employee,
    status: str | None,
    employee_id: int | None,
    from_: date | None,
    to: date | None,
    page: int,
    page_size: int,
) -> tuple[list[LeaveRequest], int]:
    if from_ is not None and to is not None and from_ > to:
        raise _invalid_range(from_, to)

    if current.role == "hr":
        scope = []
    elif current.role == "manager":
        reports = select(Employee.id).where(Employee.manager_id == current.id)
        scope = [
            or_(
                LeaveRequest.employee_id == current.id,
                LeaveRequest.employee_id.in_(reports),
            )
        ]
    else:
        scope = [LeaveRequest.employee_id == current.id]

    conditions = list(scope)
    if employee_id is not None:
        conditions.append(LeaveRequest.employee_id == employee_id)
    if status is not None:
        conditions.append(LeaveRequest.status == status)
    if from_ is not None:
        conditions.append(LeaveRequest.end_date >= from_)
    if to is not None:
        conditions.append(LeaveRequest.start_date <= to)

    total = db.scalar(select(func.count()).select_from(LeaveRequest).where(*conditions)) or 0
    items = db.scalars(
        select(LeaveRequest)
        .where(*conditions)
        .order_by(LeaveRequest.id.asc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return list(items), total
