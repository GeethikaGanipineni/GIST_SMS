"""User accounts and their system roles."""

from datetime import datetime, timezone
from enum import Enum
from typing import Optional

from sqlmodel import Field, SQLModel


class Role(str, Enum):
    management = "management"
    hod = "hod"
    mentor = "mentor"
    trainer = "trainer"
    student = "student"


class User(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    username: str = Field(index=True, unique=True)
    full_name: str
    email: str
    password_hash: str
    role: Role
    department_id: Optional[int] = Field(default=None, foreign_key="department.id")
    is_active: bool = Field(default=True)
    must_change_password: bool = Field(default=False)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))