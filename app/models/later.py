"""Attendance, assessment, examination, leave, and notice tables."""

from datetime import date, datetime, timezone
from enum import Enum
from typing import Optional

from sqlalchemy import UniqueConstraint
from sqlmodel import Field, SQLModel


class AttendanceStatus(str, Enum):
    present = "present"
    absent = "absent"
    late = "late"


class ExamType(str, Enum):
    mid1 = "mid1"
    mid2 = "mid2"
    internal = "internal"
    semester = "semester"


class ExamSession(str, Enum):
    FN = "FN"
    AN = "AN"


class LeaveStatus(str, Enum):
    pending = "pending"
    approved = "approved"
    rejected = "rejected"


class NoticeAudience(str, Enum):
    all = "all"
    department = "department"
    section = "section"
    role = "role"


class Attendance(SQLModel, table=True):
    __table_args__ = (
        UniqueConstraint(
            "student_id",
            "date",
            "period",
            name="uq_attendance_student_date_period",
        ),
    )

    id: Optional[int] = Field(default=None, primary_key=True)
    student_id: int = Field(foreign_key="student.id", index=True)
    section_id: int = Field(foreign_key="section.id", index=True)
    date: date
    period: int
    status: AttendanceStatus
    marked_by_user_id: int = Field(foreign_key="user.id")


class Mark(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    student_id: int = Field(foreign_key="student.id", index=True)
    subject_id: int = Field(foreign_key="subject.id", index=True)
    exam_type: ExamType
    max_marks: float
    marks_obtained: float
    entered_by_user_id: int = Field(foreign_key="user.id")


class Exam(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    name: str
    department_id: int = Field(foreign_key="department.id", index=True)
    year: int
    semester: int
    start_date: date
    end_date: date
    is_published: bool = Field(default=False)


class ExamSchedule(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    exam_id: int = Field(foreign_key="exam.id", index=True)
    subject_id: int = Field(foreign_key="subject.id", index=True)
    exam_date: date
    session: ExamSession
    room: str


class HallTicket(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    exam_id: int = Field(foreign_key="exam.id", index=True)
    student_id: int = Field(foreign_key="student.id", index=True)
    ticket_no: str = Field(unique=True, index=True)
    is_eligible: bool
    reason: Optional[str] = None
    generated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class LeaveRequest(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    student_id: int = Field(foreign_key="student.id", index=True)
    from_date: date
    to_date: date
    reason: str
    status: LeaveStatus = Field(default=LeaveStatus.pending, index=True)
    decided_by_user_id: Optional[int] = Field(default=None, foreign_key="user.id")


class Notice(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    title: str
    body: str
    audience: NoticeAudience
    department_id: Optional[int] = Field(default=None, foreign_key="department.id")
    section_id: Optional[int] = Field(default=None, foreign_key="section.id")
    role: Optional[str] = None
    created_by_user_id: int = Field(foreign_key="user.id")
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))