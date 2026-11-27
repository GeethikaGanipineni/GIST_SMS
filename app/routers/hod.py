"""HOD-only registration review screens and decisions."""

from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import func
from sqlmodel import Session, select

from app.config import settings
from app.database import get_session
from app.deps import get_current_user, require_role
from app.models.academics import Batch, Department, MentorGroup, Section, Student
from app.models.registration import Registration, RegistrationStatus
from app.models.users import Role, User
from app.services.approval import approve_registration


router = APIRouter(
    prefix="/hod",
    dependencies=[Depends(require_role(Role.hod))],
)
templates = Jinja2Templates(
    directory=str(Path(__file__).resolve().parent.parent / "templates")
)
STATUS_FILTERS = ("all", "pending", "approved", "correction", "rejected")


def _department_or_404(session: Session, user: User) -> Department:
    if user.department_id is None:
        raise HTTPException(
            status_code=403,
            detail="Your account is not assigned to a department.",
        )

    department = session.get(Department, user.department_id)
    if department is None:
        raise HTTPException(
            status_code=403,
            detail="Your assigned department could not be found.",
        )

    return department


def _pending_count(session: Session, department_id: int) -> int:
    return session.exec(
        select(func.count(Registration.id)).where(
            Registration.department_id == department_id,
            Registration.status == RegistrationStatus.pending,
        )
    ).one()


def _hod_menu(pending_count: int, active: str) -> list[dict]:
    return [
        {"label": "Dashboard", "href": "/hod", "active": active == "dashboard"},
        {
            "label": "Registrations",
            "href": "/hod/registrations",
            "badge": pending_count,
            "active": active == "registrations",
        },
        {
            "label": "Students",
            "href": "/hod/students",
            "active": active == "students",
        },
        {
            "label": "Mentor groups",
            "href": "/hod/mentor-groups",
            "active": active == "mentor-groups",
        },
        {
            "label": "Subjects",
            "href": "/hod/subjects",
            "active": active == "subjects",
        },
        {
            "label": "Leave requests",
            "href": "/hod/leave-requests",
            "active": active == "leave-requests",
        },
        {
            "label": "Attendance (Day 2)",
            "href": "#",
            "disabled": True,
            "title": "Attendance arrives on Day 2",
        },
        {
            "label": "Marks (Day 3)",
            "href": "#",
            "disabled": True,
            "title": "Marks arrive on Day 3",
        },
    ]


def _registration_for_department(
    session: Session,
    registration_id: int,
    department_id: int,
) -> Registration:
    registration = session.exec(
        select(Registration).where(
            Registration.id == registration_id,
            Registration.department_id == department_id,
        )
    ).first()

    if registration is None:
        # Return the same response for nonexistent and other-department records.
        raise HTTPException(status_code=404, detail="Registration not found.")

    return registration


def _details_response(
    request: Request,
    session: Session,
    user: User,
    registration: Registration,
    *,
    message: Optional[str] = None,
    error: Optional[str] = None,
    status_code: int = 200,
):
    department = _department_or_404(session, user)
    pending_count = _pending_count(session, department.id)

    return templates.TemplateResponse(
        request=request,
        name="hod/registration_detail.html",
        context={
            "page_title": f"Application {registration.reference_no}",
            "app_name": settings.APP_NAME,
            "user": user,
            "department": department,
            "registration": registration,
            "pending_count": pending_count,
            "menu_links": _hod_menu(pending_count, "registrations"),
            "message": message,
            "error": error,
        },
        status_code=status_code,
    )


def _approval_response(
    request: Request,
    session: Session,
    user: User,
    result: dict,
):
    department = _department_or_404(session, user)
    pending_count = _pending_count(session, department.id)

    return templates.TemplateResponse(
        request=request,
        name="hod/registration_approved.html",
        context={
            "page_title": "Application approved",
            "app_name": settings.APP_NAME,
            "user": user,
            "department": department,
            "admission_year": settings.ADMISSION_YEAR,
            "pending_count": pending_count,
            "menu_links": _hod_menu(pending_count, "registrations"),
            "result": result,
        },
    )


@router.get("", name="hod_home")
def hod_home(
    request: Request,
    session: Session = Depends(get_session),
    user: User = Depends(get_current_user),
):
    department = _department_or_404(session, user)
    year = datetime.now().year
    approved_this_year = session.exec(
        select(func.count(Registration.id)).where(
            Registration.department_id == department.id,
            Registration.status == RegistrationStatus.approved,
            Registration.decided_at >= datetime(year, 1, 1, tzinfo=timezone.utc),
            Registration.decided_at < datetime(year + 1, 1, 1, tzinfo=timezone.utc),
        )
    ).one()
    student_count = session.exec(
        select(func.count(Student.id)).where(Student.department_id == department.id)
    ).one()
    pending_count = _pending_count(session, department.id)

    sections = session.exec(
        select(Section)
        .join(Batch, Batch.id == Section.batch_id)
        .where(Batch.department_id == department.id)
        .order_by(Batch.start_year.desc(), Section.name)
    ).all()
    mentor_groups_count = session.exec(
        select(func.count(MentorGroup.id))
        .join(Section, Section.id == MentorGroup.section_id)
        .join(Batch, Batch.id == Section.batch_id)
        .where(Batch.department_id == department.id)
    ).one()

    section_rows = []
    sections_without_group = []
    for section in sections:
        count = session.exec(
            select(func.count(Student.id)).where(Student.section_id == section.id)
        ).one()
        unassigned = session.exec(
            select(func.count(Student.id)).where(
                Student.section_id == section.id,
                Student.mentor_group_id.is_(None),
            )
        ).one()
        group = session.exec(
            select(MentorGroup).where(MentorGroup.section_id == section.id)
        ).first()
        mentor = (
            session.get(User, group.mentor_user_id) if group is not None else None
        )
        batch = session.get(Batch, section.batch_id)
        section_rows.append(
            {
                "name": section.name,
                "batch_year": batch.start_year if batch else "—",
                "students": count,
                "mentor_name": mentor.full_name if mentor else "Not assigned",
                "capacity": section.capacity,
            }
        )
        if unassigned or (count and group is None):
            sections_without_group.append(section.name)

    recent_registrations = session.exec(
        select(Registration)
        .where(Registration.department_id == department.id)
        .order_by(Registration.submitted_at.desc())
        .limit(5)
    ).all()

    return templates.TemplateResponse(
        request=request,
        name="hod/dashboard.html",
        context={
            "page_title": "HOD dashboard",
            "app_name": settings.APP_NAME,
            "user": user,
            "department": department,
            "admission_year": settings.ADMISSION_YEAR,
            "pending_count": pending_count,
            "approved_this_year": approved_this_year,
            "intake": department.intake,
            "student_count": student_count,
            "section_count": len(sections),
            "mentor_groups_count": mentor_groups_count,
            "section_rows": section_rows,
            "sections_without_group": sections_without_group,
            "recent_registrations": recent_registrations,
            "menu_links": _hod_menu(pending_count, "dashboard"),
        },
    )


@router.get("/registrations", name="hod_registrations")
def registrations_page(
    request: Request,
    status: str = "all",
    session: Session = Depends(get_session),
    user: User = Depends(get_current_user),
):
    department = _department_or_404(session, user)
    if status not in STATUS_FILTERS:
        status = "all"

    department_filter = Registration.department_id == department.id
    pending_count = _pending_count(session, department.id)
    approved_year_count = session.exec(
        select(func.count(Registration.id)).where(
            department_filter,
            Registration.status == RegistrationStatus.approved,
            Registration.decided_at
            >= datetime(datetime.now().year, 1, 1, tzinfo=timezone.utc),
            Registration.decided_at
            < datetime(datetime.now().year + 1, 1, 1, tzinfo=timezone.utc),
        )
    ).one()
    correction_count = session.exec(
        select(func.count(Registration.id)).where(
            department_filter,
            Registration.status == RegistrationStatus.correction,
        )
    ).one()
    rejected_count = session.exec(
        select(func.count(Registration.id)).where(
            department_filter,
            Registration.status == RegistrationStatus.rejected,
        )
    ).one()

    query = select(Registration).where(department_filter)
    if status != "all":
        query = query.where(Registration.status == RegistrationStatus(status))

    records = session.exec(
        query.order_by(Registration.submitted_at.desc())
    ).all()

    return templates.TemplateResponse(
        request=request,
        name="hod/registrations.html",
        context={
            "page_title": "Registration applications",
            "app_name": settings.APP_NAME,
            "user": user,
            "department": department,
            "registrations": records,
            "selected_status": status,
            "status_filters": STATUS_FILTERS,
            "pending_count": pending_count,
            "approved_year_count": approved_year_count,
            "intake": department.intake,
            "correction_count": correction_count,
            "rejected_count": rejected_count,
            "menu_links": _hod_menu(pending_count, "registrations"),
        },
    )


@router.get(
    "/registrations/{registration_id}",
    name="hod_registration_detail",
)
def registration_detail(
    registration_id: int,
    request: Request,
    message: Optional[str] = None,
    error: Optional[str] = None,
    session: Session = Depends(get_session),
    user: User = Depends(get_current_user),
):
    department = _department_or_404(session, user)
    registration = _registration_for_department(
        session,
        registration_id,
        department.id,
    )
    return _details_response(
        request,
        session,
        user,
        registration,
        message=message,
        error=error,
    )


@router.post(
    "/registrations/{registration_id}/approve",
    name="hod_registration_approve",
)
def approve_registration_route(
    registration_id: int,
    request: Request,
    session: Session = Depends(get_session),
    user: User = Depends(get_current_user),
):
    department = _department_or_404(session, user)
    registration = _registration_for_department(
        session,
        registration_id,
        department.id,
    )

    if registration.status != RegistrationStatus.pending:
        return _details_response(
            request,
            session,
            user,
            registration,
            message="This application is no longer pending and was not approved again.",
        )

    try:
        result = approve_registration(session, registration, user)
    except ValueError as exc:
        return _details_response(
            request,
            session,
            user,
            registration,
            error=str(exc),
            status_code=400,
        )

    return _approval_response(request, session, user, result)


def _review_with_remarks(
    *,
    request: Request,
    registration_id: int,
    remarks: str,
    new_status: RegistrationStatus,
    session: Session,
    user: User,
):
    department = _department_or_404(session, user)
    registration = _registration_for_department(
        session,
        registration_id,
        department.id,
    )

    if registration.status != RegistrationStatus.pending:
        return _details_response(
            request,
            session,
            user,
            registration,
            message="This application is no longer pending, so its status was not changed.",
        )

    if not remarks.strip():
        return _details_response(
            request,
            session,
            user,
            registration,
            error="Remarks are required for this decision.",
            status_code=400,
        )

    registration.status = new_status
    registration.hod_remarks = remarks.strip()
    registration.decided_at = datetime.now(timezone.utc)
    registration.decided_by_user_id = user.id
    session.add(registration)
    session.commit()

    return RedirectResponse(
        f"/hod/registrations/{registration.id}?message=Application+{new_status.value}.",
        status_code=303,
    )


@router.post(
    "/registrations/{registration_id}/reject",
    name="hod_registration_reject",
)
def reject_registration(
    registration_id: int,
    request: Request,
    remarks: str = Form(""),
    session: Session = Depends(get_session),
    user: User = Depends(get_current_user),
):
    return _review_with_remarks(
        request=request,
        registration_id=registration_id,
        remarks=remarks,
        new_status=RegistrationStatus.rejected,
        session=session,
        user=user,
    )


@router.post(
    "/registrations/{registration_id}/correction",
    name="hod_registration_correction",
)
def send_for_correction(
    registration_id: int,
    request: Request,
    remarks: str = Form(""),
    session: Session = Depends(get_session),
    user: User = Depends(get_current_user),
):
    return _review_with_remarks(
        request=request,
        registration_id=registration_id,
        remarks=remarks,
        new_status=RegistrationStatus.correction,
        session=session,
        user=user,
    )