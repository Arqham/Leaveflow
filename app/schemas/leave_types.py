from typing import Annotated

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)

Name = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=50),
]


class LeaveTypeCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Name
    yearly_allowance: int = Field(gt=0)
    is_active: bool = True


class LeaveTypeUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Name | None = None
    yearly_allowance: int | None = Field(default=None, gt=0)
    is_active: bool | None = None

    @model_validator(mode="after")
    def _reject_explicit_nulls(self) -> "LeaveTypeUpdate":
        for field in ("name", "yearly_allowance", "is_active"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} may not be null.")
        return self


class LeaveTypeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    yearly_allowance: int
    is_active: bool


class BalanceOut(BaseModel):
    leave_type_id: int
    leave_type_name: str
    year: int
    yearly_allowance: int
    used: int
    remaining: int
