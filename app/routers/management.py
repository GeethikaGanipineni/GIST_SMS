"""Management dashboard, including the link to the SQLAdmin screens."""

from pathlib import Path

from fastapi import APIRouter, Depends, Request
from fastapi.templating import Jinja2Templates
from sqlalchemy import func
from sqlmodel import Session, select

from app.config import settings
from app.database import get_session
from app.deps import get_current_user, require_role
from app.models.academics import Department, Student
from app.models.registration import Registration, RegistrationStatus
from app.models.users import Role, User


router = APIRouter(
    prefix="/management",
    dependencies=[Depends(require_role(Role.management))],
)
templates = Jinja2Templates(
    directory=str(Path(__file__).resolve().parent.parent / "templates")
)


@router.get("", name="management_home")
def management_home(
    request: Request,
    session: Session = Depends(get_session),
    user: User = Depends(get_current_user),
):
    students = session.exec(select(Student)).all()
    departments = session.exec(select(Department).order_by(Department.code)).all()

    students_by_year = {
        year: sum(1 for student in students if student.admission_year == year)
        for year in sorted({student.admission_year for student in students})
    }
    pending_total = session.exec(
        select(func.count(Registration.id)).where(
            Registration.status == RegistrationStatus.pending
        )
    ).one()

    department_rows = []
    for department in departments:
        student_count = session.exec(
            select(func.count(Student.id)).where(
                Student.department_id == department.id
            )
        ).one()
        pending_count = session.exec(
            select(func.count(Registration.id)).where(
                Registration.department_id == department.id,
                Registration.status == RegistrationStatus.pending,
            )
        ).one()
        hod = (
            session.get(User, department.hod_user_id)
            if department.hod_user_id
            else None
        )
        department_rows.append(
            {
                "code": department.code,
                "name": department.name,
                "hod_name": hod.full_name if hod else "Not assigned",
                "students": student_count,
                "pending": pending_count,
            }
        )

    max_students = max((row["students"] for row in department_rows), default=0) or 1
    for row in department_rows:
        row["bar_width"] = round(100 * row["students"] / max_students)

    return templates.TemplateResponse(
        request=request,
        name="management/dashboard.html",
        context={
            "page_title": "Management dashboard",
            "app_name": settings.APP_NAME,
            "user": user,
            "total_students": len(students),
            "students_by_year": students_by_year,
            "department_count": len(departments),
            "pending_total": pending_total,
            "department_rows": department_rows,
            "menu_links": [
                {"label": "Dashboard", "href": "/management", "active": True},
                {"label": "Students", "href": "/admin/student/list"},
                {"label": "Registrations", "href": "/admin/registration/list"},
                {
                    "label": "Reports (Day 3)",
                    "href": "#",
                    "disabled": True,
                    "title": "Reports arrive on Day 3",
                },
            ],
        },
    )
