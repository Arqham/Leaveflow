from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import get_current_employee, require_hr
from app.errors import AppError
from app.models import Employee, LeaveType
from app.schemas.leave_types import LeaveTypeCreate, LeaveTypeOut, LeaveTypeUpdate
from app.services import leave_types as service

router = APIRouter(prefix="/leave-types", tags=["leave-types"])


def _get_leave_type_or_404(db: Session, leave_type_id: int) -> LeaveType:
    leave_type = db.get(LeaveType, leave_type_id)
    if leave_type is None:
        raise AppError("NOT_FOUND", 404, "Leave type not found.")
    return leave_type


@router.post("", response_model=LeaveTypeOut, status_code=201)
def create_leave_type(
    payload: LeaveTypeCreate,
    _current: Employee = Depends(require_hr),
    db: Session = Depends(get_db),
) -> LeaveType:
    return service.create_leave_type(db, payload)


@router.get("", response_model=list[LeaveTypeOut])
def list_leave_types(
    _current: Employee = Depends(get_current_employee),
    db: Session = Depends(get_db),
) -> list[LeaveType]:
    return service.list_leave_types(db)


@router.patch("/{leave_type_id}", response_model=LeaveTypeOut)
def update_leave_type(
    leave_type_id: int,
    payload: LeaveTypeUpdate,
    _current: Employee = Depends(require_hr),
    db: Session = Depends(get_db),
) -> LeaveType:
    leave_type = _get_leave_type_or_404(db, leave_type_id)
    return service.update_leave_type(db, leave_type, payload)


@router.delete("/{leave_type_id}", status_code=204)
def delete_leave_type(
    leave_type_id: int,
    _current: Employee = Depends(require_hr),
    db: Session = Depends(get_db),
) -> Response:
    leave_type = _get_leave_type_or_404(db, leave_type_id)
    service.delete_leave_type(db, leave_type)
    return Response(status_code=204)
