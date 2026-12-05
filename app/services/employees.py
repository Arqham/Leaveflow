from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.errors import AppError
from app.models import Employee, LeaveRequest
from app.schemas.employees import EmployeeCreate, EmployeeUpdate

_MANAGER_ROLES = ("manager", "hr")


def _invalid_manager() -> AppError:
    return AppError(
        "VALIDATION_ERROR",
        422,
        "manager_id must reference an active manager or hr employee.",
        {"field": "manager_id"},
    )


def _duplicate_email() -> AppError:
    return AppError("DUPLICATE", 409, "Email already exists.")


def _in_use(message: str) -> AppError:
    return AppError("IN_USE", 409, message)


def validate_manager(db: Session, manager_id: int, self_id: int | None = None) -> None:
    if self_id is not None and manager_id == self_id:
        raise _invalid_manager()
    manager = db.get(Employee, manager_id)
    if manager is None or not manager.is_active or manager.role not in _MANAGER_ROLES:
        raise _invalid_manager()


def has_direct_reports(db: Session, employee_id: int) -> bool:
    stmt = select(Employee.id).where(Employee.manager_id == employee_id).limit(1)
    return db.scalar(stmt) is not None


def has_leave_requests(db: Session, employee_id: int) -> bool:
    stmt = select(LeaveRequest.id).where(LeaveRequest.employee_id == employee_id).limit(1)
    return db.scalar(stmt) is not None


def _email_taken_by_other(db: Session, email: str, employee_id: int) -> bool:
    stmt = (
        select(Employee.id)
        .where(Employee.email == email, Employee.id != employee_id)
        .limit(1)
    )
    return db.scalar(stmt) is not None


def create_employee(db: Session, data: EmployeeCreate) -> Employee:
    if data.manager_id is not None:
        validate_manager(db, data.manager_id)

    employee = Employee(**data.model_dump())
    db.add(employee)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise _duplicate_email() from None
    db.commit()
    db.refresh(employee)
    return employee


def update_employee(db: Session, employee: Employee, data: EmployeeUpdate) -> Employee:
    changes = data.model_dump(exclude_unset=True)

    if changes.get("manager_id") is not None:
        validate_manager(db, changes["manager_id"], employee.id)

    new_role = changes.get("role")
    if (
        new_role is not None
        and employee.role in _MANAGER_ROLES
        and new_role not in _MANAGER_ROLES
        and has_direct_reports(db, employee.id)
    ):
        raise _in_use("Employee has direct reports.")

    if changes.get("is_active") is False and has_direct_reports(db, employee.id):
        raise _in_use("Employee has direct reports.")

    if "email" in changes and _email_taken_by_other(db, changes["email"], employee.id):
        raise _duplicate_email()

    for field, value in changes.items():
        setattr(employee, field, value)

    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise _duplicate_email() from None
    db.commit()
    db.refresh(employee)
    return employee


def delete_employee(db: Session, employee: Employee) -> None:
    if has_direct_reports(db, employee.id) or has_leave_requests(db, employee.id):
        raise _in_use("Employee has direct reports or leave requests.")
    db.delete(employee)
    db.commit()


def list_employees(
    db: Session,
    *,
    role: str | None,
    manager_id: int | None,
    page: int,
    page_size: int,
) -> tuple[list[Employee], int]:
    conditions = []
    if role is not None:
        conditions.append(Employee.role == role)
    if manager_id is not None:
        conditions.append(Employee.manager_id == manager_id)

    total = db.scalar(select(func.count()).select_from(Employee).where(*conditions)) or 0
    items = db.scalars(
        select(Employee)
        .where(*conditions)
        .order_by(Employee.id.asc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return list(items), total
