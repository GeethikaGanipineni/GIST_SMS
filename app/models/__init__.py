"""Import every table model so SQLModel metadata includes the full schema."""

from app.models.users import Role, User
from app.models.academics import (
    Batch,
    Department,
    MentorGroup,
    RollCounter,
    Section,
    Student,
    StudentStatus,
    Subject,
    TeachingAssignment,
)
from app.models.registration import Quota, Registration, RegistrationStatus
from app.models.later import (
    Attendance,
    AttendanceStatus,
    Exam,
    ExamSchedule,
    ExamSession,
    ExamType,
    HallTicket,
    LeaveRequest,
    LeaveStatus,
    Mark,
    Notice,
    NoticeAudience,
)

__all__ = [
    "Role", "User", "Department", "Batch", "Section", "MentorGroup", "Student",
    "StudentStatus", "Subject", "TeachingAssignment", "RollCounter", "Quota",
    "Registration", "RegistrationStatus", "Attendance", "AttendanceStatus", "Mark",
    "Exam", "ExamSchedule", "ExamSession", "ExamType", "HallTicket", "LeaveRequest",
    "LeaveStatus", "Notice", "NoticeAudience",
]