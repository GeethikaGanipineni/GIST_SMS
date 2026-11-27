"""First-year student applications and their review state."""

from datetime import date, datetime, timezone
from enum import Enum
from typing import Optional

from sqlmodel import Field, SQLModel


class RegistrationStatus(str, Enum):
    pending = "pending"
    approved = "approved"
    rejected = "rejected"
    correction = "correction"


class Quota(str, Enum):
    convener = "convener"
    management = "management"
    spot = "spot"


class Registration(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    reference_no: str = Field(unique=True, index=True)
    full_name: str
    dob: date
    gender: str
    phone: str
    email: str
    parent_name: str
    department_id: int = Field(foreign_key="department.id", index=True)
    quota: Quota
    entrance_rank: Optional[int] = None
    tenth_percent: float
    inter_percent: float
    photo_path: Optional[str] = None
    marks_memo_path: Optional[str] = None
    id_proof_path: Optional[str] = None
    status: RegistrationStatus = Field(
        default=RegistrationStatus.pending,
        index=True,
    )
    hod_remarks: Optional[str] = None
    submitted_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    decided_at: Optional[datetime] = None
    decided_by_user_id: Optional[int] = Field(default=None, foreign_key="user.id")
    student_id: Optional[int] = Field(default=None, foreign_key="student.id")