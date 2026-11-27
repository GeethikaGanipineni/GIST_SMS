"""Shared attendance calculations for student dashboards and attendance views."""

from __future__ import annotations

from calendar import monthrange
from datetime import date, timedelta
import math

from sqlmodel import Session, select

from app.models.academics import Batch, Section, Student, Subject
from app.models.later import Attendance, AttendanceStatus, LeaveRequest, LeaveStatus


PERIOD_SUBJECT_MAP = {
    1: 0,
    2: 1,
    3: 2,
    4: 3,
    5: 4,
    6: 5,
}
PERIODS_PER_DAY = 6


def attendance_percentage(present_periods: int, total_periods: int) -> float:
    if total_periods <= 0:
        return 0.0
    return (present_periods / total_periods) * 100


def periods_to_reach_75(present_periods: int, total_periods: int) -> int:
    """Consecutive attended periods needed to reach >=75%."""
    if total_periods <= 0:
        return 0
    if (present_periods / total_periods) * 100 >= 75:
        return 0
    # (present + x) / (total + x) >= 0.75 => x >= 3*total - 4*present
    needed = 3 * total_periods - 4 * present_periods
    return max(0, math.ceil(needed))


def periods_can_miss_and_stay_75(present_periods: int, total_periods: int) -> int:
    """Additional missed periods possible while maintaining >=75%."""
    if total_periods <= 0:
        return 0
    if (present_periods / total_periods) * 100 < 75:
        return 0
    # present / (total + x) >= 0.75 => x <= 4*present/3 - total
    allowed = math.floor((4 * present_periods / 3) - total_periods)
    return max(0, allowed)


def get_student_subjects(session: Session, student: Student) -> list[Subject]:
    section = session.get(Section, student.section_id)
    if section is None:
        return []
    subjects = session.exec(
        select(Subject)
        .where(
            Subject.department_id == student.department_id,
            Subject.year == section.current_year,
        )
        .order_by(Subject.code)
    ).all()
    # Fixed timetable mapping expects 6 subjects for periods 1-6.
    return list(subjects[:PERIODS_PER_DAY])


def _approved_leave_dates(session: Session, student_id: int) -> set[date]:
    leaves = session.exec(
        select(LeaveRequest).where(
            LeaveRequest.student_id == student_id,
            LeaveRequest.status == LeaveStatus.approved,
        )
    ).all()
    dates: set[date] = set()
    for leave in leaves:
        cur = leave.from_date
        end = leave.to_date
        while cur <= end:
            dates.add(cur)
            cur += timedelta(days=1)
    return dates


def get_student_attendance_summary(session: Session, student: Student) -> dict:
    records = session.exec(
        select(Attendance).where(Attendance.student_id == student.id)
    ).all()
    subjects = get_student_subjects(session, student)
    leave_dates = _approved_leave_dates(session, student.id)

    # Build record lookup by (date, period)
    by_slot: dict[tuple[date, int], Attendance] = {
        (r.date, r.period): r for r in records
    }

    # All dates with any attendance record, plus leave dates that fall in relevant range? 
    # Use actual attendance records as source of class days; include approved leave dates that have no attendance.
    class_dates = {r.date for r in records}
    class_dates.update(leave_dates)

    # Determine periods held per date: if attendance exists, use those periods; else if approved leave day, count 6 periods.
    periods_held = 0
    present_periods = 0
    absent_periods = 0
    late_periods = 0

    subject_stats = []
    for idx, subject in enumerate(subjects):
        subject_stats.append(
            {
                "subject": subject,
                "period": idx + 1,
                "held": 0,
                "attended": 0,  # present + late
                "present": 0,
                "absent": 0,
                "late": 0,
            }
        )

    for d in sorted(class_dates):
        day_records = [r for r in records if r.date == d]
        if day_records:
            day_periods = sorted({r.period for r in day_records})
        elif d in leave_dates:
            day_periods = list(range(1, PERIODS_PER_DAY + 1))
        else:
            day_periods = []

        for period in day_periods:
            rec = by_slot.get((d, period))
            is_leave = d in leave_dates
            if is_leave:
                status = "leave"
            elif rec is None:
                # No record for period but day has other records - shouldn't happen normally; treat as absent? 
                status = "absent"
            else:
                status = rec.status.value if hasattr(rec.status, "value") else str(rec.status)

            periods_held += 1
            attended = status in ("present", "late")
            if status == "present":
                present_periods += 1
            elif status == "late":
                late_periods += 1
                present_periods += 1  # late counts as present for attended
            else:
                # absent or leave
                absent_periods += 1

            # subject mapping
            subj_idx = PERIOD_SUBJECT_MAP.get(period)
            if subj_idx is not None and subj_idx < len(subject_stats):
                ss = subject_stats[subj_idx]
                ss["held"] += 1
                if status == "present":
                    ss["present"] += 1
                    ss["attended"] += 1
                elif status == "late":
                    ss["late"] += 1
                    ss["attended"] += 1
                else:
                    ss["absent"] += 1

    overall_pct = attendance_percentage(present_periods, periods_held)
    below_75 = periods_held > 0 and overall_pct < 75
    needed = periods_to_reach_75(present_periods, periods_held)
    can_miss = periods_can_miss_and_stay_75(present_periods, periods_held)

    subject_rows = []
    for ss in subject_stats:
        pct = attendance_percentage(ss["attended"], ss["held"])
        subject_rows.append(
            {
                "subject_name": ss["subject"].name,
                "periods_held": ss["held"],
                "periods_attended": ss["attended"],
                "percentage": round(pct, 1),
                "percentage_raw": pct,
                "below_75": ss["held"] > 0 and pct < 75,
            }
        )

    return {
        "overall_percentage": round(overall_pct, 1),
        "overall_percentage_raw": overall_pct,
        "total_periods_held": periods_held,
        "total_present": present_periods - late_periods,
        "total_absent": absent_periods,
        "total_late": late_periods,
        "total_attended": present_periods,
        "below_75": below_75,
        "periods_to_reach_75": needed,
        "periods_can_miss": can_miss,
        "subjects": subject_rows,
        "leave_dates": leave_dates,
        "records": records,
    }


def get_attendance_calendar(session: Session, student: Student, year: int, month: int) -> dict:
    summary = get_student_attendance_summary(session, student)
    records = summary["records"]
    leave_dates = summary["leave_dates"]
    today = date.today()

    by_date: dict[date, list[Attendance]] = {}
    for r in records:
        by_date.setdefault(r.date, []).append(r)

    _, last_day = monthrange(year, month)
    days = []
    for day in range(1, last_day + 1):
        d = date(year, month, day)
        day_records = by_date.get(d, [])
        is_sunday = d.weekday() == 6
        is_leave = d in leave_dates

        if is_sunday:
            status = "no_class"
        elif not day_records and not is_leave:
            status = "no_class"
        elif d == today and not day_records and not is_leave:
            status = "no_class"
        elif is_leave and not day_records:
            # approved leave day with no attendance records: count as absent/all absent for calendar? 
            # spec: Approved leave displays "Leave". Count approved leave as absent. Calendar color: absent in all periods => red.
            status = "leave"
        else:
            periods = sorted({r.period for r in day_records})
            if not periods and is_leave:
                status = "leave"
            else:
                statuses = []
                for p in periods:
                    rec = next((r for r in day_records if r.period == p), None)
                    if is_leave:
                        statuses.append("leave")
                    elif rec is None:
                        statuses.append("absent")
                    else:
                        statuses.append(rec.status.value if hasattr(rec.status, "value") else str(rec.status))
                # if some periods missing but day has records, treat missing as? shouldn't occur; ignore
                absent_like = sum(1 for s in statuses if s in ("absent", "leave"))
                if absent_like == 0:
                    status = "present_all"
                elif absent_like == len(statuses):
                    status = "absent_all"
                else:
                    status = "partial"

        days.append({"date": d, "day": day, "status": status, "is_today": d == today, "is_future": d > today})

    # month navigation
    prev_month = month - 1 or 12
    prev_year = year - 1 if month == 1 else year
    next_month = month % 12 + 1
    next_year = year + 1 if month == 12 else year

    return {
        "year": year,
        "month": month,
        "days": days,
        "prev_year": prev_year,
        "prev_month": prev_month,
        "next_year": next_year,
        "next_month": next_month,
    }


def get_attendance_day_detail(session: Session, student: Student, d: date) -> dict:
    subjects = get_student_subjects(session, student)
    leave_dates = _approved_leave_dates(session, student.id)
    is_leave = d in leave_dates
    records = session.exec(
        select(Attendance).where(Attendance.student_id == student.id, Attendance.date == d)
    ).all()
    by_period = {r.period: r for r in records}

    periods = []
    for p in range(1, PERIODS_PER_DAY + 1):
        subj_idx = PERIOD_SUBJECT_MAP.get(p)
        subject_name = subjects[subj_idx].name if subj_idx is not None and subj_idx < len(subjects) else f"Period {p}"
        rec = by_period.get(p)
        if is_leave:
            status = "Leave"
        elif rec is None:
            # if no records at all for day and not leave, show Not marked; but if day has other records missing period is odd
            status = "Not marked" if not records else "Absent"
        else:
            v = rec.status.value if hasattr(rec.status, "value") else str(rec.status)
            status = v.capitalize()
        periods.append({"period": p, "subject_name": subject_name, "status": status})

    return {"date": d, "is_leave": is_leave, "periods": periods}
