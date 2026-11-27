"""Pure application placement decisions backed by SQLModel queries."""

from sqlalchemy import func
from sqlmodel import Session, select

from app.models.academics import Batch, Department, MentorGroup, Section, Student


def get_or_create_batch(
    session: Session,
    department: Department,
    admission_year: int,
) -> Batch:
    """Get the department cohort for an admission year, creating it if needed."""
    batch = session.exec(
        select(Batch).where(
            Batch.department_id == department.id,
            Batch.start_year == admission_year,
        )
    ).first()
    if batch is None:
        batch = Batch(
            department_id=department.id,
            start_year=admission_year,
            end_year=admission_year + 4,
        )
        session.add(batch)
        session.flush()
    return batch


def _student_count(session: Session, *, section_id=None, mentor_group_id=None) -> int:
    query = select(func.count(Student.id))
    if section_id is not None:
        query = query.where(Student.section_id == section_id)
    if mentor_group_id is not None:
        query = query.where(Student.mentor_group_id == mentor_group_id)
    return session.exec(query).one()


def _next_section_name(existing_names: set[str]) -> str:
    """Generate Excel-style section letters A, B, ..., Z, AA, AB, ..."""
    index = 0
    while True:
        number = index
        name = ""
        while number >= 0:
            number, remainder = divmod(number, 26)
            name = chr(ord("A") + remainder) + name
            number -= 1
        if name not in existing_names:
            return name
        index += 1


def pick_section(session: Session, batch: Batch) -> Section:
    """Choose the least-filled section with room, or create the next section."""
    sections = session.exec(
        select(Section)
        .where(Section.batch_id == batch.id)
        .order_by(Section.name)
    ).all()

    available = []
    for section in sections:
        count = _student_count(session, section_id=section.id)
        if count < section.capacity:
            available.append((section, count))
    if available:
        section, _ = min(available, key=lambda item: (item[1], item[0].name))
        return section

    name = _next_section_name({section.name for section in sections})
    section = Section(
        batch_id=batch.id,
        name=name,
        current_year=1,
        current_semester=1,
        capacity=60,
    )
    session.add(section)
    session.flush()
    return section


def pick_mentor_group(session: Session, section: Section) -> MentorGroup | None:
    """Return the least-filled group with fewer than 30 students, or None."""
    groups = session.exec(
        select(MentorGroup)
        .where(MentorGroup.section_id == section.id)
        .order_by(MentorGroup.id)
    ).all()
    available = [
        (group, _student_count(session, mentor_group_id=group.id))
        for group in groups
        if _student_count(session, mentor_group_id=group.id) < 30
    ]
    if not available:
        return None
    group, _ = min(available, key=lambda item: (item[1], item[0].id))
    return group
