"""Department-scoped, sequential roll-number allocation."""

from sqlmodel import Session, select

from app.models.academics import Department, RollCounter


def next_roll_number(
    session: Session,
    department: Department,
    admission_year: int,
) -> str:
    """Advance the department/year counter and return the next roll number."""
    counter = session.exec(
        select(RollCounter).where(
            RollCounter.department_id == department.id,
            RollCounter.admission_year == admission_year,
        )
    ).first()

    if counter is None:
        counter = RollCounter(
            department_id=department.id,
            admission_year=admission_year,
            last_serial=0,
        )

    # A counter is safer than counting students: deleted or incomplete student
    # rows cannot cause an already-issued serial number to be reused.
    counter.last_serial += 1
    session.add(counter)
    session.flush()

    serial = counter.last_serial
    return f"{admission_year % 100:02d}{department.code}{serial:03d}"
