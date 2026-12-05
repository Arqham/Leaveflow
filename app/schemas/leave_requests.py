from datetime import date, datetime

from pydantic import BaseModel, ConfigDict


class LeaveRequestCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    leave_type_id: int
    start_date: date
    end_date: date
    reason: str | None = None


class LeaveRequestReject(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str | None = None


class LeaveRequestOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    employee_id: int
    leave_type_id: int
    start_date: date
    end_date: date
    days: int
    status: str
    reason: str | None
    decision_reason: str | None
    decided_by: int | None
    decided_at: datetime | None
    created_at: datetime


class LeaveRequestList(BaseModel):
    items: list[LeaveRequestOut]
    page: int
    page_size: int
    total: int
