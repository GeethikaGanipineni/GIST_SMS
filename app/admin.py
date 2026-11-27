"""Management-only SQLAdmin screens.

The admin area uses SQLAdmin's own login page and signed session cookie so it is
independent of the regular application login.  Every view excludes password
hashes from lists, details, forms and exports.
"""

from secrets import token_urlsafe
from typing import Any

from fastapi import FastAPI
from sqlalchemy import or_
from sqlalchemy.orm import sessionmaker
from sqladmin import Admin, ModelView
from sqladmin.authentication import AuthenticationBackend
from sqlmodel import Session, select
from starlette.requests import Request
from starlette.responses import RedirectResponse, Response

from app.config import settings
from app.database import engine
from app.models.academics import (
    Batch,
    Department,
    MentorGroup,
    Section,
    Student,
    Subject,
    TeachingAssignment,
)
from app.models.later import (
    Attendance,
    Exam,
    ExamSchedule,
    HallTicket,
    LeaveRequest,
    Mark,
    Notice,
)
from app.models.registration import Registration
from app.models.users import Role, User
from app.security import hash_password, verify_password


SessionLocal = sessionmaker(
    bind=engine,
    class_=Session,
    autoflush=False,
    autocommit=False,
)


def _role_value(role: Any) -> str:
    return role.value if hasattr(role, "value") else str(role)


def _enum_text(value: Any) -> str:
    return _role_value(value) if value is not None else "—"


def _related_name(model: Any, relation: str) -> str:
    """Show a related record's name, falling back safely for detached rows."""
    try:
        related = getattr(model, relation, None)
    except Exception:
        return "—"
    if related is None:
        return "—"
    return getattr(related, "name", None) or _enum_text(
        getattr(related, "full_name", None) or getattr(related, "title", None)
    )


class AdminAuthenticationBackend(AuthenticationBackend):
    """Authenticate /admin against the application's User accounts."""

    def __init__(
        self,
        secret_key: str,
        session_maker: Any = SessionLocal,
        **session_kwargs: Any,
    ) -> None:
        options = {
            "session_cookie": "admin_session",
            "path": "/admin",
            "max_age": settings.ACCESS_TOKEN_MINUTES * 60,
            "same_site": "lax",
            "https_only": False,
            **session_kwargs,
        }
        super().__init__(secret_key, **options)
        self.session_maker = session_maker

    async def login(self, request: Request) -> Response | bool:
        form = await request.form()
        username = str(form.get("username", "")).strip()
        password = str(form.get("password", ""))

        with self.session_maker() as session:
            user = session.exec(
                select(User).where(
                    or_(User.username == username, User.email == username)
                )
            ).first()

            is_management = (
                user is not None
                and user.is_active
                and _role_value(user.role) == Role.management.value
                and verify_password(password, user.password_hash)
            )
            if not is_management:
                # Deliberately the same refusal for unknown users, bad passwords
                # and non-management roles.
                return False

            request.session["user_id"] = user.id
            request.session["role"] = Role.management.value

        return True

    async def logout(self, request: Request) -> Response | bool:
        request.session.clear()
        return RedirectResponse(url="/admin/login", status_code=303)

    async def authenticate(self, request: Request) -> Response | bool:
        user_id = request.session.get("user_id")
        if user_id is None:
            return False

        try:
            with self.session_maker() as session:
                user = session.get(User, int(user_id))
                still_allowed = (
                    user is not None
                    and user.is_active
                    and _role_value(user.role) == Role.management.value
                )
        except (TypeError, ValueError):
            still_allowed = False

        if not still_allowed:
            request.session.clear()
            return False
        return True


class SecureModelView(ModelView):
    """Base view that keeps stored password hashes out of every admin screen."""

    can_export = False
    can_import = False
    column_exclude_list = ["password_hash"]
    column_details_exclude_list = ["password_hash"]
    column_export_exclude_list = ["password_hash"]
    form_excluded_columns = ["password_hash"]


class UserAdmin(SecureModelView, model=User):
    name = "Users"
    name_plural = "Users"
    category = "People"
    icon = "fa-solid fa-users"
    column_list = [
        "username",
        "full_name",
        "email",
        "role",
        "department_id",
        "is_active",
        "must_change_password",
    ]
    column_searchable_list = ["username", "role"]
    column_labels = {
        "username": "Username",
        "full_name": "Full name",
        "role": "Role",
        "department_id": "Department ID",
        "is_active": "Active",
        "must_change_password": "Must change password",
    }
    column_formatters = {"role": lambda model, attribute: _enum_text(model.role)}

    async def on_model_change(
        self, data: dict, model: Any, is_created: bool, request: Request
    ) -> None:
        # The password field is deliberately absent from the admin form.  New
        # accounts still need a stored hash, so generate a temporary one that
        # the user must replace at their first regular login.
        if is_created and not getattr(model, "password_hash", None):
            temporary_hash = hash_password(token_urlsafe(12))
            model.password_hash = temporary_hash
            model.must_change_password = True
            # SQLAdmin re-applies the form data after this hook, so update the
            # data dict as well to keep the generated hash and forced flag.
            data["password_hash"] = temporary_hash
            data["must_change_password"] = True


class StudentAdmin(SecureModelView, model=Student):
    name = "Student"
    name_plural = "Students"
    category = "People"
    icon = "fa-solid fa-user-graduate"
    column_list = [
        "roll_number",
        "full_name",
        "department_id",
        "section_id",
        "mentor_group_id",
        "status",
        "admission_year",
    ]
    column_searchable_list = ["roll_number", "full_name"]
    column_labels = {
        "roll_number": "Roll number",
        "full_name": "Name",
        "department_id": "Department",
        "section_id": "Section",
        "mentor_group_id": "Mentor group",
    }
    column_formatters = {
        "department_id": lambda model, attribute: _related_name(model, "department"),
        "section_id": lambda model, attribute: _related_name(model, "section"),
        "mentor_group_id": lambda model, attribute: _related_name(
            model, "mentor_group"
        ),
        "status": lambda model, attribute: _enum_text(model.status),
    }


class DepartmentAdmin(SecureModelView, model=Department):
    name = "Department"
    name_plural = "Departments"
    category = "Academics"
    icon = "fa-solid fa-building-columns"
    column_list = ["code", "name", "intake", "hod_user_id"]
    column_searchable_list = ["code", "name"]


class BatchAdmin(SecureModelView, model=Batch):
    name = "Batch"
    name_plural = "Batches"
    category = "Academics"
    icon = "fa-solid fa-layer-group"
    column_list = ["department_id", "start_year", "end_year"]


class SectionAdmin(SecureModelView, model=Section):
    name = "Section"
    name_plural = "Sections"
    category = "Academics"
    icon = "fa-solid fa-chalkboard"
    column_list = [
        "batch_id",
        "name",
        "current_year",
        "current_semester",
        "capacity",
    ]
    column_searchable_list = ["name"]


class MentorGroupAdmin(SecureModelView, model=MentorGroup):
    name = "Mentor group"
    name_plural = "Mentor groups"
    category = "Academics"
    icon = "fa-solid fa-people-group"
    column_list = ["section_id", "name", "mentor_user_id", "capacity"]
    column_searchable_list = ["name"]


class SubjectAdmin(SecureModelView, model=Subject):
    name = "Subject"
    name_plural = "Subjects"
    category = "Academics"
    icon = "fa-solid fa-book"
    column_list = [
        "code",
        "name",
        "department_id",
        "year",
        "semester",
        "credits",
    ]
    column_searchable_list = ["code", "name"]


class TeachingAssignmentAdmin(SecureModelView, model=TeachingAssignment):
    name = "Teaching assignment"
    name_plural = "Teaching assignments"
    category = "Academics"
    icon = "fa-solid fa-chalkboard-user"
    column_list = ["subject_id", "section_id", "teacher_user_id"]


class RegistrationAdmin(SecureModelView, model=Registration):
    name = "Registration"
    name_plural = "Registrations"
    category = "Admissions"
    icon = "fa-solid fa-file-circle-check"
    column_list = [
        "reference_no",
        "full_name",
        "department_id",
        "status",
        "quota",
        "submitted_at",
    ]
    column_searchable_list = ["reference_no", "status"]
    column_formatters = {
        "status": lambda model, attribute: _enum_text(model.status),
        "quota": lambda model, attribute: _enum_text(model.quota),
    }


class AttendanceAdmin(SecureModelView, model=Attendance):
    name = "Attendance"
    name_plural = "Attendance"
    category = "Exams and attendance"
    icon = "fa-solid fa-calendar-check"
    column_list = ["student_id", "section_id", "date", "period", "status"]
    column_searchable_list = ["status"]
    column_formatters = {
        "status": lambda model, attribute: _enum_text(model.status)
    }


class MarkAdmin(SecureModelView, model=Mark):
    name = "Mark"
    name_plural = "Marks"
    category = "Exams and attendance"
    icon = "fa-solid fa-graduation-cap"
    column_list = [
        "student_id",
        "subject_id",
        "exam_type",
        "max_marks",
        "marks_obtained",
        "entered_by_user_id",
    ]
    column_searchable_list = ["exam_type"]
    column_formatters = {
        "exam_type": lambda model, attribute: _enum_text(model.exam_type)
    }


class ExamAdmin(SecureModelView, model=Exam):
    name = "Exam"
    name_plural = "Exams"
    category = "Exams and attendance"
    icon = "fa-solid fa-file-pen"
    column_list = [
        "name",
        "department_id",
        "year",
        "semester",
        "start_date",
        "end_date",
        "is_published",
    ]
    column_searchable_list = ["name"]


class ExamScheduleAdmin(SecureModelView, model=ExamSchedule):
    name = "Exam schedule"
    name_plural = "Exam schedules"
    category = "Exams and attendance"
    icon = "fa-solid fa-calendar-day"
    column_list = ["exam_id", "subject_id", "exam_date", "session"]
    column_searchable_list = ["session"]
    column_formatters = {
        "session": lambda model, attribute: _enum_text(model.session)
    }


class HallTicketAdmin(SecureModelView, model=HallTicket):
    name = "Hall ticket"
    name_plural = "Hall tickets"
    category = "Exams and attendance"
    icon = "fa-solid fa-ticket"
    column_list = [
        "ticket_no",
        "student_id",
        "exam_id",
        "is_eligible",
        "generated_at",
    ]
    column_searchable_list = ["ticket_no"]


class LeaveRequestAdmin(SecureModelView, model=LeaveRequest):
    name = "Leave request"
    name_plural = "Leave requests"
    category = "Exams and attendance"
    icon = "fa-solid fa-calendar-minus"
    column_list = [
        "student_id",
        "from_date",
        "to_date",
        "status",
        "reason",
    ]
    column_searchable_list = ["status"]
    column_formatters = {
        "status": lambda model, attribute: _enum_text(model.status)
    }


class NoticeAdmin(SecureModelView, model=Notice):
    name = "Notice"
    name_plural = "Notices"
    category = "Exams and attendance"
    icon = "fa-solid fa-bullhorn"
    column_list = [
        "title",
        "audience",
        "department_id",
        "section_id",
        "created_at",
    ]
    column_searchable_list = ["title", "audience"]
    column_formatters = {
        "audience": lambda model, attribute: _enum_text(model.audience)
    }


ADMIN_VIEWS = (
    UserAdmin,
    StudentAdmin,
    DepartmentAdmin,
    BatchAdmin,
    SectionAdmin,
    MentorGroupAdmin,
    SubjectAdmin,
    TeachingAssignmentAdmin,
    RegistrationAdmin,
    AttendanceAdmin,
    MarkAdmin,
    ExamAdmin,
    ExamScheduleAdmin,
    HallTicketAdmin,
    LeaveRequestAdmin,
    NoticeAdmin,
)


def setup_admin(
    app: FastAPI,
    *,
    admin_engine: Any = engine,
    session_maker: Any = SessionLocal,
) -> Admin:
    """Attach the SQLAdmin interface to the FastAPI application."""
    authentication_backend = AdminAuthenticationBackend(
        settings.SECRET_KEY,
        session_maker=session_maker,
    )
    admin = Admin(
        app=app,
        engine=admin_engine,
        session_maker=session_maker,
        base_url="/admin",
        title="GIST SMS Admin",
        logo_url="/static/img/gist-logo.jpg",
        favicon_url="/static/img/favicon.png",
        authentication_backend=authentication_backend,
    )
    for view in ADMIN_VIEWS:
        admin.add_view(view)
    return admin
