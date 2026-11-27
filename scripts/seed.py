"""Load deterministic demo data with: python -m scripts.seed.

The loader always drops and recreates the tables, so rerunning it starts from a
fresh database.  A fixed random seed gives every run the same people and phones.
"""

from datetime import date, datetime, timedelta, timezone
import random
import warnings
from typing import Any

from sqlalchemy import func
from sqlalchemy.exc import SAWarning
from sqlmodel import Session, SQLModel, select

from app.config import settings
from app.database import engine as default_engine
from app.models.academics import (
    Batch,
    Department,
    MentorGroup,
    Section,
    Student,
    StudentStatus,
    Subject,
    TeachingAssignment,
)
from app.models.later import Attendance, AttendanceStatus, Notice, NoticeAudience
from app.models.registration import (
    Quota,
    Registration,
    RegistrationStatus,
)
from app.models.users import Role, User
from app.security import hash_password
from app.services.roll_number import next_roll_number


DATA_SEED = 20260101
FIXED_NOW = datetime(2026, 11, 1, 9, 0, tzinfo=timezone.utc)
DEPARTMENTS = (
    ("CSE", "Computer Science and Engineering"),
    ("ECE", "Electronics and Communication Engineering"),
    ("EEE", "Electrical and Electronics Engineering"),
    ("MECH", "Mechanical Engineering"),
    ("CIVIL", "Civil Engineering"),
)
ADMISSION_YEARS = (2023, 2024, 2025, 2026)

FIRST_NAMES = (
    "Ravi", "Aarav", "Ananya", "Diya", "Ishaan", "Kavya", "Rohan", "Meera",
    "Arjun", "Priya", "Vihaan", "Sanya", "Aditya", "Isha", "Kabir", "Neha",
    "Varun", "Pooja", "Siddharth", "Nisha", "Rahul", "Anika", "Vikram",
    "Shreya", "Manish", "Tara", "Nikhil", "Riya", "Amit", "Sneha", "Deepak",
    "Kavita", "Suresh", "Lakshmi", "Rajesh", "Sunita", "Prateek", "Megha",
    "Gaurav", "Divya", "Aman", "Preeti", "Harsh", "Bhumika", "Yash", "Sejal",
    "Karan", "Ruchi", "Naveen", "Payal",
)
LAST_NAMES = (
    "Sharma", "Verma", "Patel", "Reddy", "Iyer", "Nair", "Rao", "Mehta",
    "Gupta", "Singh", "Kumar", "Das", "Bose", "Chopra", "Malhotra", "Kapoor",
    "Bhatt", "Pillai", "Menon", "Joshi", "Desai", "Shah", "Agarwal", "Mishra",
    "Pandey", "Yadav", "Khan", "Kaur", "Chauhan", "Saxena",
)
CITIES = (
    "Delhi", "Mumbai", "Bengaluru", "Hyderabad", "Chennai", "Kolkata",
    "Pune", "Jaipur", "Lucknow", "Ahmedabad", "Kochi", "Chandigarh",
    "Nagpur", "Indore", "Bhopal", "Patna", "Varanasi", "Mysuru",
    "Thiruvananthapuram", "Guwahati",
)
SUBJECT_NAMES = {
    "CSE": (
        "Programming in C", "Data Structures", "Database Systems",
        "Operating Systems", "Computer Networks", "Machine Learning",
    ),
    "ECE": (
        "Circuit Theory", "Digital Electronics", "Signals and Systems",
        "Microprocessors", "Communication Systems", "Embedded Systems",
    ),
    "EEE": (
        "Circuit Analysis", "Electrical Machines", "Power Systems",
        "Control Systems", "Power Electronics", "High Voltage Engineering",
    ),
    "MECH": (
        "Engineering Drawing", "Thermodynamics", "Strength of Materials",
        "Machine Design", "Heat and Mass Transfer", "Manufacturing Processes",
    ),
    "CIVIL": (
        "Building Materials", "Surveying", "Structural Analysis",
        "Fluid Mechanics", "Geotechnical Engineering", "Concrete Technology",
    ),
}


def _current_academic_position(start_year: int) -> tuple[int, int]:
    """Return the academic year and semester for a batch as of today."""
    today = date.today()
    academic_year = min(4, max(1, today.year - start_year + 1))
    first_semester = 1 if today.month >= 7 else 2
    return academic_year, first_semester + (2 * (academic_year - 1))


def _person(rng: random.Random, index: int) -> dict[str, str]:
    first = rng.choice(FIRST_NAMES)
    last = rng.choice(LAST_NAMES)
    city = rng.choice(CITIES)
    phone = f"{rng.choice('6789')}{rng.randint(100000000, 999999999):09d}"
    email = (
        f"{first.lower()}.{last.lower()}.{city.lower().replace(' ', '')}"
        f"{index}@college.edu"
    )
    return {
        "first": first,
        "last": last,
        "full_name": f"{first} {last}",
        "city": city,
        "phone": phone,
        "email": email,
    }


def _add_user(
    session: Session,
    *,
    username: str,
    full_name: str,
    email: str,
    password_hash: str,
    role: Role,
    department_id: int | None = None,
) -> User:
    user = User(
        username=username,
        full_name=full_name,
        email=email,
        password_hash=password_hash,
        role=role,
        department_id=department_id,
        is_active=True,
        must_change_password=False,
        created_at=FIXED_NOW,
    )
    session.add(user)
    session.flush()
    return user


def _table_counts(session: Session) -> dict[str, int]:
    return {
        table.name: session.exec(select(func.count()).select_from(table)).one()
        for table in SQLModel.metadata.tables.values()
    }


ATTENDANCE_PERIODS_PER_DAY = 6
ATTENDANCE_WORKING_DAYS = 6
ATTENDANCE_TOTAL_PERIODS = ATTENDANCE_PERIODS_PER_DAY * ATTENDANCE_WORKING_DAYS


def _last_working_days(reference: date, count: int) -> list[date]:
    """Return the last `count` working days before reference (Mon-Sat), ascending."""
    days: list[date] = []
    current = reference - timedelta(days=1)
    while len(days) < count:
        if current.weekday() != 6:  # Sunday
            days.append(current)
        current -= timedelta(days=1)
    days.reverse()
    return days


def _attendance_absent_counts(total_students: int, rng: random.Random) -> list[int]:
    """Build a deterministic absent-count per student matching the required distribution."""
    below_75 = max(1, round(total_students * 0.10))
    mid_band = round(total_students * 0.85)
    if below_75 + mid_band > total_students:
        mid_band = total_students - below_75
    other = total_students - below_75 - mid_band

    counts: list[int] = []
    # 80-95% => 2-7 absences out of 36
    mid_options = list(range(2, 8))
    for i in range(mid_band):
        counts.append(mid_options[i % len(mid_options)])

    # below 75% => more than 9 absences
    low_options = list(range(10, 16))
    for i in range(below_75):
        counts.append(low_options[i % len(low_options)])

    # remaining: realistic mix, keep outside the mandated buckets where possible
    other_options = [0, 1, 8, 9, 1, 0, 8, 2]
    for i in range(other):
        counts.append(other_options[i % len(other_options)])

    rng.shuffle(counts)
    return counts


def _build_attendance_rows(
    session: Session, rng: random.Random
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    students = session.exec(select(Student).order_by(Student.id)).all()
    if not students:
        return [], {
            "total_records": 0,
            "students_below_75": 0,
            "students_below_75_pct": 0.0,
            "total_students": 0,
            "date_range": "",
        }

    groups = session.exec(select(MentorGroup)).all()
    section_mentor = {group.section_id: group.mentor_user_id for group in groups}

    attendance_dates = _last_working_days(date.today(), ATTENDANCE_WORKING_DAYS)
    slot_indices = list(range(ATTENDANCE_TOTAL_PERIODS))
    absent_counts = _attendance_absent_counts(len(students), rng)

    rows: list[dict[str, Any]] = []
    below_75_students = 0

    for student, absent_count in zip(students, absent_counts):
        mentor_id = section_mentor.get(student.section_id)
        if mentor_id is None:
            raise ValueError(
                f"Section {student.section_id} has no mentor group for attendance seeding."
            )

        absent_count = max(0, min(ATTENDANCE_TOTAL_PERIODS, absent_count))
        present_equivalent = ATTENDANCE_TOTAL_PERIODS - absent_count
        attendance_pct = (present_equivalent / ATTENDANCE_TOTAL_PERIODS) * 100
        if attendance_pct < 75:
            below_75_students += 1

        chosen_absent = set(rng.sample(slot_indices, absent_count))
        # Small deterministic number of late records among non-absent slots.
        non_absent = [idx for idx in slot_indices if idx not in chosen_absent]
        late_count = 0
        if non_absent:
            # ~3% of periods become late, at least 0; keep small.
            late_count = 1 if (student.id or 0) % 7 == 0 else 0
            if (student.id or 0) % 23 == 0 and len(non_absent) > 1:
                late_count = 2
            late_count = min(late_count, len(non_absent))
        chosen_late = set(rng.sample(non_absent, late_count)) if late_count else set()

        for slot in slot_indices:
            day_index = slot // ATTENDANCE_PERIODS_PER_DAY
            period = (slot % ATTENDANCE_PERIODS_PER_DAY) + 1
            if slot in chosen_absent:
                status = AttendanceStatus.absent
            elif slot in chosen_late:
                status = AttendanceStatus.late
            else:
                status = AttendanceStatus.present
            rows.append(
                {
                    "student_id": student.id,
                    "section_id": student.section_id,
                    "date": attendance_dates[day_index],
                    "period": period,
                    "status": status,
                    "marked_by_user_id": mentor_id,
                }
            )

    if attendance_dates:
        date_range = f"{attendance_dates[0].isoformat()} to {attendance_dates[-1].isoformat()}"
    else:
        date_range = ""
    summary = {
        "total_records": len(rows),
        "students_below_75": below_75_students,
        "students_below_75_pct": (
            round((below_75_students / len(students)) * 100, 2) if students else 0.0
        ),
        "total_students": len(students),
        "date_range": date_range,
    }
    return rows, summary


def seed_database(database_engine: Any) -> tuple[dict[str, int], str, dict[str, Any]]:
    """Replace all data with the deterministic demo dataset and return counts."""
    # Department.hod_user_id and User.department_id intentionally form a
    # cycle, which SQLite cannot reorder for DROP.  All tables are still
    # dropped successfully, so silence only that specific advisory.
    with warnings.catch_warnings():
        warnings.filterwarnings(
            "ignore",
            message="Can't sort tables for DROP",
            category=SAWarning,
        )
        SQLModel.metadata.drop_all(database_engine)
    SQLModel.metadata.create_all(database_engine)

    rng = random.Random(DATA_SEED)
    demo_student_roll = ""
    # Every account in a role shares one demo password, so hash each password
    # once instead of paying the bcrypt cost hundreds of times.
    password_hashes = {
        password: hash_password(password)
        for password in (
            "Admin@123",
            "Hod@123",
            "Mentor@123",
            "Trainer@123",
            "Student@123",
        )
    }

    with Session(database_engine) as session:
        management = _add_user(
            session,
            username="management@college.edu",
            full_name="College Management",
            email="management@college.edu",
            password_hash=password_hashes["Admin@123"],
            role=Role.management,
        )

        departments: list[Department] = []
        for code, name in DEPARTMENTS:
            hod_email = f"hod.{code.lower()}@college.edu"
            hod = _add_user(
                session,
                username=hod_email,
                full_name=f"{code} Head of Department",
                email=hod_email,
                password_hash=password_hashes["Hod@123"],
                role=Role.hod,
            )
            department = Department(
                code=code,
                name=name,
                intake=120,
                hod_user_id=hod.id,
            )
            session.add(department)
            session.flush()
            # Link the HOD back to the department so the role-restricted HOD
            # screens can resolve it from the logged-in user.
            hod.department_id = department.id
            session.add(hod)
            departments.append(department)

        trainers = []
        for number in range(1, 4):
            email = f"trainer{number}@college.edu"
            trainers.append(
                _add_user(
                    session,
                    username=email,
                    full_name=f"External Trainer {number}",
                    email=email,
                    password_hash=password_hashes["Trainer@123"],
                    role=Role.trainer,
                )
            )

        section_map: dict[tuple[int, int], dict[str, tuple[Section, MentorGroup]]] = {}
        batch_map: dict[tuple[int, int], Batch] = {}

        for department in departments:
            for start_year in ADMISSION_YEARS:
                batch = Batch(
                    department_id=department.id,
                    start_year=start_year,
                    end_year=start_year + 4,
                )
                session.add(batch)
                session.flush()
                batch_map[(department.id, start_year)] = batch

                academic_year, semester = _current_academic_position(start_year)
                section_map[(department.id, start_year)] = {}

                for letter in ("A", "B"):
                    section = Section(
                        batch_id=batch.id,
                        name=letter,
                        current_year=academic_year,
                        current_semester=semester,
                        capacity=60,
                    )
                    session.add(section)
                    session.flush()

                    mentor_email = (
                        f"mentor.{department.code.lower()}."
                        f"{start_year}{letter.lower()}@college.edu"
                    )
                    mentor = _add_user(
                        session,
                        username=mentor_email,
                        full_name=f"{department.code} {start_year} {letter} Mentor",
                        email=mentor_email,
                        password_hash=password_hashes["Mentor@123"],
                        role=Role.mentor,
                        department_id=department.id,
                    )
                    group = MentorGroup(
                        section_id=section.id,
                        name=f"{department.code} {start_year} {letter} Group 1",
                        mentor_user_id=mentor.id,
                        capacity=30,
                    )
                    session.add(group)
                    session.flush()
                    section_map[(department.id, start_year)][letter] = (
                        section,
                        group,
                    )

        student_index = 0
        section_number = 0
        quota_values = [quota.value for quota in Quota]
        for department in departments:
            for start_year in ADMISSION_YEARS:
                batch = batch_map[(department.id, start_year)]
                for letter in ("A", "B"):
                    section, group = section_map[(department.id, start_year)][letter]
                    count = 13 if section_number % 2 == 0 else 12
                    section_number += 1

                    for _ in range(count):
                        person = _person(rng, student_index)
                        if student_index == 0:
                            person["first"] = "Ravi"
                            person["last"] = "Kumar"
                            person["full_name"] = "Ravi Kumar"

                        roll_number = next_roll_number(
                            session, department, start_year
                        )
                        if student_index == 0:
                            demo_student_roll = roll_number
                        user = _add_user(
                            session,
                            username=roll_number,
                            full_name=person["full_name"],
                            email=person["email"],
                            password_hash=password_hashes["Student@123"],
                            role=Role.student,
                            department_id=department.id,
                        )
                        dob_year = 2004 + (start_year - 2023)
                        session.add(
                            Student(
                                user_id=user.id,
                                roll_number=roll_number,
                                full_name=person["full_name"],
                                dob=date(
                                    dob_year,
                                    rng.randint(1, 12),
                                    rng.randint(1, 28),
                                ),
                                gender=rng.choice(("Female", "Male", "Other")),
                                phone=person["phone"],
                                email=person["email"],
                                parent_name=f"{rng.choice(FIRST_NAMES)} {person['last']}",
                                department_id=department.id,
                                batch_id=batch.id,
                                section_id=section.id,
                                mentor_group_id=group.id,
                                quota=quota_values[student_index % len(quota_values)],
                                admission_year=start_year,
                                status=StudentStatus.active,
                                created_at=FIXED_NOW,
                            )
                        )
                        student_index += 1

        for department in departments:
            for start_year in ADMISSION_YEARS:
                academic_year, semester = _current_academic_position(start_year)
                sections = section_map[(department.id, start_year)]
                for index, subject_name in enumerate(
                    SUBJECT_NAMES[department.code]
                ):
                    subject = Subject(
                        code=f"{department.code}{start_year % 100}{index + 1:02d}",
                        name=subject_name,
                        department_id=department.id,
                        year=academic_year,
                        semester=1 if index % 2 == 0 else 2,
                        credits=4 if index < 4 else 3,
                    )
                    session.add(subject)
                    session.flush()

                    section, _ = sections["A" if index < 3 else "B"]
                    session.add(
                        TeachingAssignment(
                            subject_id=subject.id,
                            section_id=section.id,
                            teacher_user_id=trainers[index % len(trainers)].id,
                        )
                    )

        registration_number = 0
        for department in departments:
            statuses = (
                [RegistrationStatus.pending] * 6
                + [RegistrationStatus.correction, RegistrationStatus.rejected]
            )
            for status in statuses:
                registration_number += 1
                person = _person(rng, 20000 + registration_number)
                terminal = status in (
                    RegistrationStatus.correction,
                    RegistrationStatus.rejected,
                )
                session.add(
                    Registration(
                        reference_no=(
                            f"REG-{settings.ADMISSION_YEAR}-{registration_number:05d}"
                        ),
                        full_name=person["full_name"],
                        dob=date(2007, rng.randint(1, 12), rng.randint(1, 28)),
                        gender=rng.choice(("Female", "Male", "Other")),
                        phone=person["phone"],
                        email=person["email"],
                        parent_name=f"{rng.choice(FIRST_NAMES)} {person['last']}",
                        department_id=department.id,
                        quota=quota_values[registration_number % len(quota_values)],
                        entrance_rank=rng.randint(1000, 50000),
                        tenth_percent=round(rng.uniform(72, 98), 2),
                        inter_percent=round(rng.uniform(70, 97), 2),
                        status=status,
                        hod_remarks=(
                            "Please verify your documents."
                            if status == RegistrationStatus.correction
                            else "Does not meet the intake criteria."
                            if status == RegistrationStatus.rejected
                            else None
                        ),
                        submitted_at=FIXED_NOW,
                        decided_at=FIXED_NOW if terminal else None,
                        decided_by_user_id=management.id if terminal else None,
                    )
                )

        notices = (
            (
                "Semester begins next week",
                "Regular classes for all sections begin next Monday. "
                "Please check the notice board for your timetable.",
            ),
            (
                "Library timing extended",
                "The central library will remain open until 9 PM during "
                "the examination preparation period.",
            ),
            (
                "Mentor meeting schedule",
                "Mentors will meet their groups this Friday after the "
                "last lecture. Attendance is mandatory.",
            ),
        )
        for title, body in notices:
            session.add(
                Notice(
                    title=title,
                    body=body,
                    audience=NoticeAudience.all,
                    created_by_user_id=management.id,
                    created_at=FIXED_NOW,
                )
            )

        attendance_rows, attendance_summary = _build_attendance_rows(session, rng)
        if attendance_rows:
            session.execute(Attendance.__table__.insert(), attendance_rows)

        session.commit()
        counts = _table_counts(session)

    return counts, demo_student_roll, attendance_summary


def main() -> None:
    counts, demo_student_roll, attendance_summary = seed_database(default_engine)
    hod_email = f"hod.cse@college.edu"
    mentor_email = "mentor.cse.2026a@college.edu"

    print("Demo data loaded from a fresh database.")
    print("Demo logins:")
    print(f"  Management : management@college.edu / Admin@123")
    print(f"  HOD        : {hod_email} / Hod@123")
    print(f"  Mentor     : {mentor_email} / Mentor@123")
    print(f"  Trainer    : trainer1@college.edu / Trainer@123")
    print(f"  Student    : {demo_student_roll} / Student@123")
    print("Record counts:")
    for table_name, count in counts.items():
        print(f"  {table_name}: {count}")
    print("Attendance summary:")
    print(f"  Total attendance records created : {attendance_summary['total_records']}")
    print(
        "  Total students below 75%        : "
        f"{attendance_summary['students_below_75']} "
        f"({attendance_summary['students_below_75_pct']}%)"
    )
    print(f"  Total students processed         : {attendance_summary['total_students']}")
    print(f"  Attendance date range            : {attendance_summary['date_range']}")
    print(
        "Demo passwords are for demonstration only. "
        "Never use them for real users."
    )


if __name__ == "__main__":
    main()
