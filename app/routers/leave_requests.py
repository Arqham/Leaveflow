from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import ensure_can_view_employee, get_current_employee
from app.errors import AppError
from app.models import Employee, LeaveRequest
from app.schemas.leave_requests import (
    LeaveRequestCreate,
    LeaveRequestList,
    LeaveRequestOut,
    LeaveRequestReject,
)
from app.services import leave_requests as service

router = APIRouter(prefix="/leave-requests", tags=["leave-requests"])

_Status = Literal["PENDING", "APPROVED", "REJECTED", "CANCELLED"]


@router.post("", response_model=LeaveRequestOut, status_code=201)
def create_leave_request(
    payload: LeaveRequestCreate,
    current: Employee = Depends(get_current_employee),
    db: Session = Depends(get_db),
) -> LeaveRequest:
    return service.create_leave_request(db, current, payload)


@router.get("", response_model=LeaveRequestList)
def list_leave_requests(
    status: _Status | None = Query(default=None),
    employee_id: int | None = Query(default=None),
    from_: date | None = Query(default=None, alias="from"),
    to: date | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    current: Employee = Depends(get_current_employee),
    db: Session = Depends(get_db),
) -> LeaveRequestList:
    if employee_id is not None:
        target = db.get(Employee, employee_id)
        if target is None:
            raise AppError("NOT_FOUND", 404, "Employee not found.")
        ensure_can_view_employee(current, target)
    items, total = service.list_leave_requests(
        db,
        current=current,
        status=status,
        employee_id=employee_id,
        from_=from_,
        to=to,
        page=page,
        page_size=page_size,
    )
    return LeaveRequestList(items=items, page=page, page_size=page_size, total=total)


@router.get("/{request_id}", response_model=LeaveRequestOut)
def get_leave_request(
    request_id: int,
    current: Employee = Depends(get_current_employee),
    db: Session = Depends(get_db),
) -> LeaveRequest:
    request = db.get(LeaveRequest, request_id)
    if request is None:
        raise AppError("NOT_FOUND", 404, "Leave request not found.")
    owner = db.get(Employee, request.employee_id)
    ensure_can_view_employee(current, owner)
    return request


@router.post("/{request_id}/approve", response_model=LeaveRequestOut)
def approve_leave_request(
    request_id: int,
    current: Employee = Depends(get_current_employee),
    db: Session = Depends(get_db),
) -> LeaveRequest:
    return service.approve_leave_request(db, current, request_id)


@router.post("/{request_id}/reject", response_model=LeaveRequestOut)
def reject_leave_request(
    request_id: int,
    payload: LeaveRequestReject | None = None,
    current: Employee = Depends(get_current_employee),
    db: Session = Depends(get_db),
) -> LeaveRequest:
    reason = payload.reason if payload is not None else None
    return service.reject_leave_request(db, current, request_id, reason)


@router.post("/{request_id}/cancel", response_model=LeaveRequestOut)
def cancel_leave_request(
    request_id: int,
    current: Employee = Depends(get_current_employee),
    db: Session = Depends(get_db),
) -> LeaveRequest:
    return service.cancel_leave_request(db, current, request_id)
