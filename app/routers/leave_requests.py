from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import get_current_employee
from app.models import Employee, LeaveRequest
from app.schemas.leave_requests import LeaveRequestCreate, LeaveRequestOut
from app.services import leave_requests as service

router = APIRouter(prefix="/leave-requests", tags=["leave-requests"])


@router.post("", response_model=LeaveRequestOut, status_code=201)
def create_leave_request(
    payload: LeaveRequestCreate,
    current: Employee = Depends(get_current_employee),
    db: Session = Depends(get_db),
) -> LeaveRequest:
    return service.create_leave_request(db, current, payload)
