from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import get_current_employee, require_hr
from app.errors import AppError
from app.models import Employee, Holiday
from app.schemas.holidays import HolidayCreate, HolidayOut
from app.services import holidays as service

router = APIRouter(prefix="/holidays", tags=["holidays"])


def _get_holiday_or_404(db: Session, holiday_id: int) -> Holiday:
    holiday = db.get(Holiday, holiday_id)
    if holiday is None:
        raise AppError("NOT_FOUND", 404, "Holiday not found.")
    return holiday


@router.post("", response_model=HolidayOut, status_code=201)
def create_holiday(
    payload: HolidayCreate,
    _current: Employee = Depends(require_hr),
    db: Session = Depends(get_db),
) -> Holiday:
    return service.create_holiday(db, payload)


@router.get("", response_model=list[HolidayOut])
def list_holidays(
    year: int | None = Query(default=None, ge=2000, le=2100),
    _current: Employee = Depends(get_current_employee),
    db: Session = Depends(get_db),
) -> list[Holiday]:
    return service.list_holidays(db, year)


@router.delete("/{holiday_id}", status_code=204)
def delete_holiday(
    holiday_id: int,
    _current: Employee = Depends(require_hr),
    db: Session = Depends(get_db),
) -> Response:
    holiday = _get_holiday_or_404(db, holiday_id)
    service.delete_holiday(db, holiday)
    return Response(status_code=204)
