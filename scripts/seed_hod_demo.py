"""Create local demo accounts and one pending CSE application for HOD testing."""

import sys
from datetime import date
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from sqlmodel import Session, select

from app.config import settings
from app.database import create_db_and_tables, engine
from app.models.academics import Department
from app.models.registration import Quota, Registration, RegistrationStatus
from app.models.users import Role, User
from app.security import hash_password


HOD_USERNAME = "hod.cse@college.edu"
HOD_PASSWORD = "HOD@123"
MENTOR_USERNAME = "mentor.cse@college.edu"
MENTOR_PASSWORD = "Mentor@123"


def _get_or_create_user(
    session: Session,
    *,
    username: str,
    full_name: str,
    password: str,
    role: Role,
    department_id: int,
) -> User:
    user = session.exec(select(User).where(User.username == username)).first()

    if user is None:
        user = User(
            username=username,
            full_name=full_name,
            email=username,
            password_hash=hash_password(password),
            role=role,
            department_id=department_id,
            is_active=True,
            must_change_password=False,
        )
    else:
        # These are dedicated demo accounts, so rerunning the script resets them.
        user.full_name = full_name
        user.email = username
        user.password_hash = hash_password(password)
        user.role = role
        user.department_id = department_id
        user.is_active = True
        user.must_change_password = False

    session.add(user)
    session.flush()
    return user


def _next_reference(session: Session) -> str:
    registrations = session.exec(select(Registration)).all()
    next_id = max(
        (registration.id or 0 for registration in registrations),
        default=0,
    ) + 1

    while True:
        reference_no = f"REG-{settings.ADMISSION_YEAR}-{next_id:05d}"
        existing = session.exec(
            select(Registration).where(
                Registration.reference_no == reference_no
            )
        ).first()
        if existing is None:
            return reference_no
        next_id += 1


def main() -> None:
    create_db_and_tables()

    with Session(engine) as session:
        department = session.exec(
            select(Department).where(Department.code == "CSE")
        ).first()

        if department is None:
            department = Department(
                code="CSE",
                name="Computer Science and Engineering",
            )
            session.add(department)
            session.flush()

        hod = _get_or_create_user(
            session,
            username=HOD_USERNAME,
            full_name="CSE Head of Department",
            password=HOD_PASSWORD,
            role=Role.hod,
            department_id=department.id,
        )
        _get_or_create_user(
            session,
            username=MENTOR_USERNAME,
            full_name="CSE Demo Mentor",
            password=MENTOR_PASSWORD,
            role=Role.mentor,
            department_id=department.id,
        )

        if department.hod_user_id is None:
            department.hod_user_id = hod.id
            session.add(department)

        reference_no = _next_reference(session)
        applicant_number = int(reference_no.rsplit("-", 1)[1])
        applicant_email = f"demo.applicant{applicant_number}@college.edu"

        registration = Registration(
            reference_no=reference_no,
            full_name="Ananya Sharma",
            dob=date(2007, 7, 18),
            gender="Female",
            phone="9876543210",
            email=applicant_email,
            parent_name="Ravi Sharma",
            department_id=department.id,
            quota=Quota.convener,
            entrance_rank=12450,
            tenth_percent=92.4,
            inter_percent=94.2,
            status=RegistrationStatus.pending,
        )
        session.add(registration)
        session.commit()

    print("Demo data is ready.")
    print(f"HOD login: {HOD_USERNAME} / {HOD_PASSWORD}")
    print(f"Mentor login: {MENTOR_USERNAME} / {MENTOR_PASSWORD}")
    print(f"Pending application: {reference_no}")
    print("Open /hod/registrations after logging in as the HOD.")


if __name__ == "__main__":
    main()