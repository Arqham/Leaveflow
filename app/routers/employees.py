from typing import Literal

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import ensure_can_view_employee, get_current_employee, require_hr
from app.errors import AppError
from app.models import Employee
from app.schemas.employees import (
    EmployeeCreate,
    EmployeeList,
    EmployeeOut,
    EmployeeUpdate,
)
from app.services import employees as service

router = APIRouter(prefix="/employees", tags=["employees"])


def _get_employee_or_404(db: Session, employee_id: int) -> Employee:
    employee = db.get(Employee, employee_id)
    if employee is None:
        raise AppError("NOT_FOUND", 404, "Employee not found.")
    return employee


@router.post("", response_model=EmployeeOut, status_code=201)
def create_employee(
    payload: EmployeeCreate,
    _current: Employee = Depends(require_hr),
    db: Session = Depends(get_db),
) -> Employee:
    return service.create_employee(db, payload)


@router.get("", response_model=EmployeeList)
def list_employees(
    role: Literal["employee", "manager", "hr"] | None = Query(default=None),
    manager_id: int | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    _current: Employee = Depends(require_hr),
    db: Session = Depends(get_db),
) -> EmployeeList:
    items, total = service.list_employees(
        db, role=role, manager_id=manager_id, page=page, page_size=page_size
    )
    return EmployeeList(items=items, page=page, page_size=page_size, total=total)


@router.get("/{employee_id}", response_model=EmployeeOut)
def get_employee(
    employee_id: int,
    current: Employee = Depends(get_current_employee),
    db: Session = Depends(get_db),
) -> Employee:
    employee = _get_employee_or_404(db, employee_id)
    ensure_can_view_employee(current, employee)
    return employee


@router.patch("/{employee_id}", response_model=EmployeeOut)
def update_employee(
    employee_id: int,
    payload: EmployeeUpdate,
    _current: Employee = Depends(require_hr),
    db: Session = Depends(get_db),
) -> Employee:
    employee = _get_employee_or_404(db, employee_id)
    return service.update_employee(db, employee, payload)


@router.delete("/{employee_id}", status_code=204)
def delete_employee(
    employee_id: int,
    _current: Employee = Depends(require_hr),
    db: Session = Depends(get_db),
) -> Response:
    employee = _get_employee_or_404(db, employee_id)
    service.delete_employee(db, employee)
    return Response(status_code=204)
