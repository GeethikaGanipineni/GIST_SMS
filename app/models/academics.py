"""Departments, cohorts, students, subjects, and teaching assignments."""

from datetime import date, datetime, timezone
from enum import Enum
from typing import Optional

from sqlalchemy import UniqueConstraint
from sqlmodel import Field, Relationship, SQLModel

from app.models.users import User


class StudentStatus(str, Enum):
    active = "active"
    detained = "detained"
    graduated = "graduated"
    dropped = "dropped"


class Department(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    code: str = Field(unique=True, index=True)
    name: str
    intake: int = Field(default=120)
    hod_user_id: Optional[int] = Field(default=None, foreign_key="user.id")


class Batch(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    department_id: int = Field(foreign_key="department.id", index=True)
    start_year: int
    end_year: int


class Section(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    batch_id: int = Field(foreign_key="batch.id", index=True)
    name: str
    current_year: int
    current_semester: int
    capacity: int = Field(default=60)


class MentorGroup(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    section_id: int = Field(foreign_key="section.id", index=True)
    name: str
    mentor_user_id: int = Field(foreign_key="user.id")
    capacity: int = Field(default=30)


class Student(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="user.id", unique=True)
    roll_number: str = Field(unique=True, index=True)
    full_name: str
    dob: Optional[date] = None
    gender: Optional[str] = None
    phone: Optional[str] = None
    email: Optional[str] = None
    parent_name: Optional[str] = None
    department_id: int = Field(foreign_key="department.id", index=True)
    batch_id: int = Field(foreign_key="batch.id", index=True)
    section_id: int = Field(foreign_key="section.id", index=True)
    mentor_group_id: Optional[int] = Field(default=None, foreign_key="mentorgroup.id")
    quota: Optional[str] = None
    admission_year: int
    status: StudentStatus = Field(default=StudentStatus.active)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    user: User = Relationship()
    department: Department = Relationship()
    section: Section = Relationship()
    mentor_group: Optional[MentorGroup] = Relationship()


class Subject(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    code: str = Field(index=True)
    name: str
    department_id: int = Field(foreign_key="department.id", index=True)
    year: int
    semester: int
    credits: int


class TeachingAssignment(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    subject_id: int = Field(foreign_key="subject.id", index=True)
    section_id: int = Field(foreign_key="section.id", index=True)
    teacher_user_id: int = Field(foreign_key="user.id", index=True)


class RollCounter(SQLModel, table=True):
    __table_args__ = (
        UniqueConstraint(
            "department_id",
            "admission_year",
            name="uq_rollcounter_department_year",
        ),
    )

    id: Optional[int] = Field(default=None, primary_key=True)
    department_id: int = Field(foreign_key="department.id", index=True)
    admission_year: int
    last_serial: int = Field(default=0)