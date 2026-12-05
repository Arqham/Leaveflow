from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import ensure_can_view_employee, get_current_employee
from app.errors import AppError
from app.models import Employee
from app.schemas.leave_types import BalanceOut
from app.services import balances as service

router = APIRouter(prefix="/employees", tags=["balances"])


@router.get("/{employee_id}/balances", response_model=list[BalanceOut])
def get_employee_balances(
    employee_id: int,
    year: int | None = Query(default=None),
    current: Employee = Depends(get_current_employee),
    db: Session = Depends(get_db),
) -> list[BalanceOut]:
    employee = db.get(Employee, employee_id)
    if employee is None:
        raise AppError("NOT_FOUND", 404, "Employee not found.")
    ensure_can_view_employee(current, employee)
    return service.employee_balances(db, employee.id, service.resolve_year(year))
