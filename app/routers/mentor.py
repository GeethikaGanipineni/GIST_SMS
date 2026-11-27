"""Mentor dashboard and attendance marking for the assigned mentor group."""

from datetime import date
from pathlib import Path

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlmodel import Session, select

from app.config import settings
from app.database import get_session
from app.deps import get_current_user, require_role
from app.models.academics import MentorGroup, Section, Student
from app.models.later import Attendance, AttendanceStatus
from app.models.users import Role, User


router = APIRouter(
    prefix="/mentor",
    dependencies=[Depends(require_role(Role.mentor))],
)
templates = Jinja2Templates(
    directory=str(Path(__file__).resolve().parent.parent / "templates")
)


def _mentor_menu(active: str) -> list[dict]:
    return [
        {"label": "Dashboard", "href": "/mentor", "active": active == "dashboard"},
        {"label": "My group", "href": "/mentor#group"},
        {"label": "Students", "href": "/mentor#students"},
        {"label": "Mark attendance", "href": "/mentor/attendance", "active": active == "attendance"},
    ]


def _group_students(session: Session, user: User):
    group = session.exec(select(MentorGroup).where(MentorGroup.mentor_user_id == user.id)).first()
    section = session.get(Section, group.section_id) if group else None
    students = (
        session.exec(select(Student).where(Student.mentor_group_id == group.id).order_by(Student.roll_number)).all()
        if group
        else []
    )
    return group, section, students


@router.get("", name="mentor_home")
def mentor_home(
    request: Request,
    session: Session = Depends(get_session),
    user: User = Depends(get_current_user),
):
    group, section, students = _group_students(session, user)

    return templates.TemplateResponse(
        request=request,
        name="mentor/dashboard.html",
        context={
            "page_title": "Mentor dashboard",
            "app_name": settings.APP_NAME,
            "user": user,
            "group": group,
            "section": section,
            "students": students,
            "student_count": len(students),
            "menu_links": _mentor_menu("dashboard"),
        },
    )


@router.get("/attendance", name="mentor_attendance")
def mentor_attendance_page(
    request: Request,
    date_str: str | None = None,
    period: int = 1,
    message: str | None = None,
    error: str | None = None,
    session: Session = Depends(get_session),
    user: User = Depends(get_current_user),
):
    # query param name is `date` in form, but avoid shadowing; FastAPI gives as query param
    selected_date = date.today()
    if date_str:
        try:
            selected_date = date.fromisoformat(date_str)
        except ValueError:
            pass
    # also support `date` query param
    req_date = request.query_params.get("date")
    if req_date:
        try:
            selected_date = date.fromisoformat(req_date)
        except ValueError:
            pass
    if period not in range(1, 7):
        period = 1

    group, _, students = _group_students(session, user)
    existing = {}
    if group and students:
        student_ids = [s.id for s in students]
        rows = session.exec(
            select(Attendance).where(
                Attendance.student_id.in_(student_ids),
                Attendance.date == selected_date,
                Attendance.period == period,
            )
        ).all()
        existing = {r.student_id: (r.status.value if hasattr(r.status, "value") else str(r.status)) for r in rows}

    student_rows = [
        {"student": s, "status": existing.get(s.id, "present")}
        for s in students
    ]

    return templates.TemplateResponse(
        request=request,
        name="mentor/attendance.html",
        context={
            "page_title": "Mark attendance",
            "app_name": settings.APP_NAME,
            "user": user,
            "group": group,
            "students": students,
            "student_rows": student_rows,
            "selected_date": selected_date,
            "selected_period": period,
            "message": message,
            "error": error,
            "menu_links": _mentor_menu("attendance"),
        },
    )


@router.post("/attendance", name="mentor_attendance_save")
async def mentor_attendance_save(
    request: Request,
    session: Session = Depends(get_session),
    user: User = Depends(get_current_user),
):
    form = await request.form()
    date_raw = str(form.get("date", ""))
    period_raw = str(form.get("period", "1"))
    try:
        selected_date = date.fromisoformat(date_raw)
        period = int(period_raw)
    except Exception:
        return RedirectResponse("/mentor/attendance?error=Invalid+date+or+period", status_code=303)
    if period not in range(1, 7):
        return RedirectResponse("/mentor/attendance?error=Invalid+period", status_code=303)
    if selected_date > date.today():
        return RedirectResponse("/mentor/attendance?error=Cannot+mark+future+attendance", status_code=303)

    group, _, students = _group_students(session, user)
    if not group:
        return RedirectResponse("/mentor/attendance?error=No+mentor+group+assigned", status_code=303)

    student_ids = [s.id for s in students]
    existing_rows = session.exec(
        select(Attendance).where(
            Attendance.student_id.in_(student_ids),
            Attendance.date == selected_date,
            Attendance.period == period,
        )
    ).all()
    existing_by_student = {r.student_id: r for r in existing_rows}

    for student in students:
        raw_status = str(form.get(f"status_{student.id}", "present")).lower()
        if raw_status not in {"present", "absent", "late"}:
            raw_status = "present"
        status = AttendanceStatus(raw_status)
        rec = existing_by_student.get(student.id)
        if rec:
            rec.status = status
            rec.marked_by_user_id = user.id
            rec.section_id = student.section_id
            session.add(rec)
        else:
            session.add(
                Attendance(
                    student_id=student.id,
                    section_id=student.section_id,
                    date=selected_date,
                    period=period,
                    status=status,
                    marked_by_user_id=user.id,
                )
            )
    session.commit()
    return RedirectResponse(
        f"/mentor/attendance?date={selected_date.isoformat()}&period={period}&message=Attendance+saved",
        status_code=303,
    )
