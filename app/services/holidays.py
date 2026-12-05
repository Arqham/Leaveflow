from datetime import UTC, date, datetime

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.errors import AppError
from app.models import Holiday
from app.schemas.holidays import HolidayCreate


def _duplicate_date() -> AppError:
    return AppError("DUPLICATE", 409, "Holiday date already exists.")


def _date_exists(db: Session, holiday_date) -> bool:
    stmt = select(Holiday.id).where(Holiday.holiday_date == holiday_date).limit(1)
    return db.scalar(stmt) is not None


def create_holiday(db: Session, data: HolidayCreate) -> Holiday:
    if _date_exists(db, data.holiday_date):
        raise _duplicate_date()

    holiday = Holiday(**data.model_dump())
    db.add(holiday)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise _duplicate_date() from None
    db.commit()
    db.refresh(holiday)
    return holiday


def list_holidays(db: Session, year: int | None = None) -> list[Holiday]:
    # Q13: an omitted year means the current UTC year.
    if year is None:
        year = datetime.now(UTC).year
    start = date(year, 1, 1)
    end = date(year, 12, 31)
    stmt = (
        select(Holiday)
        .where(Holiday.holiday_date >= start, Holiday.holiday_date <= end)
        .order_by(Holiday.holiday_date.asc())
    )
    return list(db.scalars(stmt).all())


def delete_holiday(db: Session, holiday: Holiday) -> None:
    db.delete(holiday)
    db.commit()
