"""External trainer dashboard built from their teaching assignments."""

from pathlib import Path

from fastapi import APIRouter, Depends, Request
from fastapi.templating import Jinja2Templates
from sqlalchemy import func
from sqlmodel import Session, select

from app.config import settings
from app.database import get_session
from app.deps import get_current_user, require_role
from app.models.academics import Section, Student, Subject, TeachingAssignment
from app.models.users import Role, User


router = APIRouter(
    prefix="/trainer",
    dependencies=[Depends(require_role(Role.trainer))],
)
templates = Jinja2Templates(
    directory=str(Path(__file__).resolve().parent.parent / "templates")
)


@router.get("", name="trainer_home")
def trainer_home(
    request: Request,
    session: Session = Depends(get_session),
    user: User = Depends(get_current_user),
):
    assignments = session.exec(
        select(TeachingAssignment)
        .where(TeachingAssignment.teacher_user_id == user.id)
        .order_by(TeachingAssignment.id)
    ).all()

    assignment_rows = []
    for assignment in assignments:
        subject = session.get(Subject, assignment.subject_id)
        section = session.get(Section, assignment.section_id)
        student_count = session.exec(
            select(func.count(Student.id)).where(
                Student.section_id == assignment.section_id
            )
        ).one()
        assignment_rows.append(
            {
                "code": subject.code if subject else "—",
                "subject": subject.name if subject else "—",
                "section": section.name if section else "—",
                "students": student_count,
            }
        )

    return templates.TemplateResponse(
        request=request,
        name="trainer/dashboard.html",
        context={
            "page_title": "Trainer dashboard",
            "app_name": settings.APP_NAME,
            "user": user,
            "assignment_rows": assignment_rows,
            "menu_links": [
                {"label": "Dashboard", "href": "/trainer", "active": True},
                {"label": "Assignments", "href": "/trainer#assignments"},
                {
                    "label": "Enter marks (Day 3)",
                    "href": "#",
                    "disabled": True,
                    "title": "Marks arrive on Day 3",
                },
            ],
        },
    )
