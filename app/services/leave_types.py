from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.errors import AppError
from app.models import LeaveBalance, LeaveRequest, LeaveType
from app.schemas.leave_types import LeaveTypeCreate, LeaveTypeUpdate


def _duplicate_name() -> AppError:
    return AppError("DUPLICATE", 409, "Leave type name already exists.")


def _in_use() -> AppError:
    return AppError("IN_USE", 409, "Leave type is referenced.")


def _allowance_below_used(max_used: int, requested: int) -> AppError:
    return AppError(
        "ALLOWANCE_BELOW_USED",
        409,
        "Yearly allowance is below the used balance.",
        {"max_used": max_used, "requested_allowance": requested},
    )


def _name_taken_by_other(db: Session, name: str, leave_type_id: int | None) -> bool:
    conditions = [LeaveType.name == name]
    if leave_type_id is not None:
        conditions.append(LeaveType.id != leave_type_id)
    return db.scalar(select(LeaveType.id).where(*conditions).limit(1)) is not None


def max_used_all_years(db: Session, leave_type_id: int) -> int:
    # Q5: lowering the allowance is checked against the highest usage in any year.
    stmt = select(func.max(LeaveBalance.used)).where(
        LeaveBalance.leave_type_id == leave_type_id
    )
    return db.scalar(stmt) or 0


def _has_requests_or_balances(db: Session, leave_type_id: int) -> bool:
    request = select(LeaveRequest.id).where(
        LeaveRequest.leave_type_id == leave_type_id
    ).limit(1)
    if db.scalar(request) is not None:
        return True
    balance = select(LeaveBalance.id).where(
        LeaveBalance.leave_type_id == leave_type_id
    ).limit(1)
    return db.scalar(balance) is not None


def create_leave_type(db: Session, data: LeaveTypeCreate) -> LeaveType:
    if _name_taken_by_other(db, data.name, None):
        raise _duplicate_name()

    leave_type = LeaveType(**data.model_dump())
    db.add(leave_type)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise _duplicate_name() from None
    db.commit()
    db.refresh(leave_type)
    return leave_type


def list_leave_types(db: Session) -> list[LeaveType]:
    return list(db.scalars(select(LeaveType).order_by(LeaveType.id.asc())).all())


def update_leave_type(
    db: Session, leave_type: LeaveType, data: LeaveTypeUpdate
) -> LeaveType:
    changes = data.model_dump(exclude_unset=True)

    if "name" in changes and _name_taken_by_other(db, changes["name"], leave_type.id):
        raise _duplicate_name()

    if "yearly_allowance" in changes:
        used = max_used_all_years(db, leave_type.id)
        if used > changes["yearly_allowance"]:
            raise _allowance_below_used(used, changes["yearly_allowance"])

    for field, value in changes.items():
        setattr(leave_type, field, value)

    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise _duplicate_name() from None
    db.commit()
    db.refresh(leave_type)
    return leave_type


def delete_leave_type(db: Session, leave_type: LeaveType) -> None:
    if _has_requests_or_balances(db, leave_type.id):
        raise _in_use()
    db.delete(leave_type)
    db.commit()
