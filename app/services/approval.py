"""Plain business logic for approving first-year applications."""

from datetime import datetime, timezone
import secrets
import string
from typing import Any

from sqlalchemy import update
from sqlmodel import Session

from app.config import settings
from app.models.academics import Department, Student, StudentStatus
from app.models.registration import Registration, RegistrationStatus
from app.models.users import Role, User
from app.security import hash_password
from app.services.placement import get_or_create_batch, pick_mentor_group, pick_section
from app.services.roll_number import next_roll_number


def _temporary_password() -> str:
    alphabet = string.ascii_letters + string.digits
    return "".join(secrets.choice(alphabet) for _ in range(8))


def approve_registration(
    session: Session,
    registration: Registration,
    hod_user: User,
) -> dict[str, Any]:
    """Approve a pending registration and create its student records atomically."""
    try:
        if registration.id is None:
            raise ValueError("Save the registration before approving it.")
        if hod_user.role != Role.hod:
            raise ValueError("Only an HOD can approve a registration.")
        if hod_user.department_id != registration.department_id:
            raise ValueError("An HOD can approve registrations only for their department.")
        if registration.status != RegistrationStatus.pending:
            raise ValueError("This registration is no longer pending.")

        department = session.get(Department, registration.department_id)
        if department is None:
            raise ValueError("The registration department could not be found.")
        decided_at = datetime.now(timezone.utc)

        # Claim the pending row within the same transaction. This prevents two
        # simultaneous approval requests from creating two student accounts.
        claim = session.exec(
            update(Registration)
            .where(
                Registration.id == registration.id,
                Registration.status == RegistrationStatus.pending,
            )
            .values(
                status=RegistrationStatus.approved,
                decided_at=decided_at,
                decided_by_user_id=hod_user.id,
            )
            .execution_options(synchronize_session="fetch")
        )
        if claim.rowcount != 1:
            raise ValueError("This registration is no longer pending.")

        roll_number = next_roll_number(
            session,
            department,
            settings.ADMISSION_YEAR,
        )
        batch = get_or_create_batch(
            session,
            department,
            settings.ADMISSION_YEAR,
        )
        section = pick_section(session, batch)
        mentor_group = pick_mentor_group(session, section)

        temporary_password = _temporary_password()
        user = User(
            username=roll_number,
            full_name=registration.full_name,
            email=registration.email,
            password_hash=hash_password(temporary_password),
            role=Role.student,
            department_id=department.id,
            is_active=True,
            must_change_password=True,
            created_at=decided_at,
        )
        session.add(user)
        session.flush()

        student = Student(
            user_id=user.id,
            roll_number=roll_number,
            full_name=registration.full_name,
            dob=registration.dob,
            gender=registration.gender,
            phone=registration.phone,
            email=registration.email,
            parent_name=registration.parent_name,
            department_id=department.id,
            batch_id=batch.id,
            section_id=section.id,
            mentor_group_id=mentor_group.id if mentor_group else None,
            quota=registration.quota.value,
            admission_year=settings.ADMISSION_YEAR,
            status=StudentStatus.active,
            created_at=decided_at,
        )
        session.add(student)
        session.flush()

        registration.status = RegistrationStatus.approved
        registration.decided_at = decided_at
        registration.decided_by_user_id = hod_user.id
        registration.student_id = student.id
        session.add(registration)

        mentor = (
            session.get(User, mentor_group.mentor_user_id)
            if mentor_group is not None
            else None
        )
        serial_part = roll_number[-3:]
        result = {
            "registration": registration,
            "student": student,
            "user": user,
            "roll_number": roll_number,
            "temporary_password": temporary_password,
            "section": section,
            "section_name": section.name,
            "mentor_group": mentor_group,
            "mentor_group_name": mentor_group.name if mentor_group else None,
            "mentor_name": mentor.full_name if mentor else None,
            "year_part": f"{settings.ADMISSION_YEAR % 100:02d}",
            "branch_part": department.code,
            "serial_part": serial_part,
        }
        session.commit()
        return result

    except Exception:
        session.rollback()
        raise
