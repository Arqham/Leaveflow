from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.db import get_db
from app.errors import AppError
from app.models import Employee

_UNAUTHENTICATED_MESSAGE = "Authentication required."


def _unauthenticated() -> AppError:
    return AppError("UNAUTHENTICATED", 401, _UNAUTHENTICATED_MESSAGE)


def get_current_employee(
    request: Request,
    db: Session = Depends(get_db),
) -> Employee:
    raw = request.headers.get("X-Employee-Id")
    if raw is None:
        raise _unauthenticated() from None
    try:
        employee_id = int(raw)
    except ValueError:
        raise _unauthenticated() from None
    employee = db.get(Employee, employee_id)
    if employee is None or not employee.is_active:
        raise _unauthenticated()
    return employee


def require_hr(current: Employee = Depends(get_current_employee)) -> Employee:
    if current.role != "hr":
        raise AppError("FORBIDDEN", 403, "HR role required.")
    return current


def ensure_can_view_employee(current: Employee, target: Employee) -> None:
    if current.role == "hr" or target.id == current.id or target.manager_id == current.id:
        return
    raise AppError("FORBIDDEN", 403, "You may not view this employee.")
