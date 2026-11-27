"""Student dashboard and read-only attendance view."""

from datetime import date
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.templating import Jinja2Templates
from sqlmodel import Session, select

from app.config import settings
from app.database import get_session
from app.deps import get_current_user, require_role
from app.models.academics import (
    Batch,
    Department,
    MentorGroup,
    Section,
    Student,
)
from app.models.later import Notice
from app.models.users import Role, User
from app.services.attendance import (
    get_attendance_calendar,
    get_attendance_day_detail,
    get_student_attendance_summary,
)


router = APIRouter(
    prefix="/student",
    dependencies=[Depends(require_role(Role.student))],
)
templates = Jinja2Templates(
    directory=str(Path(__file__).resolve().parent.parent / "templates")
)


def _student_for_user(session: Session, user: User) -> Student:
    student = session.exec(select(Student).where(Student.user_id == user.id)).first()
    if student is None:
        raise HTTPException(status_code=404, detail="Student record not found.")
    return student


def _student_menu(active: str) -> list[dict]:
    return [
        {"label": "Dashboard", "href": "/student", "active": active == "dashboard"},
        {"label": "My details", "href": "/student#details", "active": False},
        {"label": "My mentor", "href": "/student#mentor", "active": False},
        {"label": "Attendance", "href": "/student/attendance", "active": active == "attendance"},
        {
            "label": "Marks (Day 3)",
            "href": "#",
            "disabled": True,
            "title": "Marks arrive on Day 3",
        },
    ]


@router.get("", name="student_home")
def student_home(
    request: Request,
    session: Session = Depends(get_session),
    user: User = Depends(get_current_user),
):
    student = session.exec(select(Student).where(Student.user_id == user.id)).first()
    department = session.get(Department, student.department_id) if student else None
    section = session.get(Section, student.section_id) if student else None
    batch = session.get(Batch, student.batch_id) if student else None
    group = (
        session.get(MentorGroup, student.mentor_group_id)
        if student and student.mentor_group_id
        else None
    )
    mentor = session.get(User, group.mentor_user_id) if group else None
    notice = session.exec(select(Notice).order_by(Notice.created_at.desc())).first()
    attendance_summary = get_student_attendance_summary(session, student) if student else None

    first_name = student.full_name.split()[0] if student else user.full_name

    return templates.TemplateResponse(
        request=request,
        name="student/dashboard.html",
        context={
            "page_title": "Student dashboard",
            "app_name": settings.APP_NAME,
            "user": user,
            "student": student,
            "first_name": first_name,
            "department": department,
            "section": section,
            "batch": batch,
            "mentor_group": group,
            "mentor": mentor,
            "latest_notice": notice,
            "attendance_summary": attendance_summary,
            "menu_links": _student_menu("dashboard"),
        },
    )


@router.get("/attendance", name="student_attendance")
def student_attendance(
    request: Request,
    month: int | None = None,
    year: int | None = None,
    day: str | None = None,
    student_id: int | None = None,
    session: Session = Depends(get_session),
    user: User = Depends(get_current_user),
):
    student = _student_for_user(session, user)
    if student_id is not None and student_id != student.id:
        raise HTTPException(status_code=403, detail="Not allowed")
    summary = get_student_attendance_summary(session, student)

    today = date.today()
    cal_year = year or today.year
    cal_month = month or today.month
    if not (1 <= cal_month <= 12):
        cal_month = today.month
    if not (2000 <= cal_year <= 2100):
        cal_year = today.year

    calendar = get_attendance_calendar(session, student, cal_year, cal_month)

    selected_day = None
    selected_detail = None
    if day:
        try:
            selected_day = date.fromisoformat(day)
            selected_detail = get_attendance_day_detail(session, student, selected_day)
        except ValueError:
            selected_day = None

    return templates.TemplateResponse(
        request=request,
        name="student/attendance.html",
        context={
            "page_title": "My attendance",
            "app_name": settings.APP_NAME,
            "user": user,
            "student": student,
            "summary": summary,
            "calendar": calendar,
            "selected_day": selected_day,
            "selected_detail": selected_detail,
            "menu_links": _student_menu("attendance"),
        },
    )
