"""Focused tests for roll allocation, placement, and approval services."""

from datetime import date, datetime, timezone
import unittest

from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine, select

import app.models  # Register all tables in SQLModel.metadata.
from app.models.academics import Batch, Department, MentorGroup, Section, Student
from app.models.registration import Quota, Registration, RegistrationStatus
from app.models.users import Role, User
from app.services.approval import approve_registration
from app.services.placement import pick_mentor_group
from app.services.roll_number import next_roll_number


class ServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        SQLModel.metadata.create_all(self.engine)
        self.session = Session(self.engine)
        self.now = datetime.now(timezone.utc)

    def tearDown(self) -> None:
        self.session.close()
        self.engine.dispose()

    def make_department_and_staff(self):
        department = Department(code="CSE", name="Computer Science", intake=120)
        self.session.add(department)
        self.session.flush()
        hod = User(
            username="hod.cse@college.edu",
            full_name="CSE HOD",
            email="hod.cse@college.edu",
            password_hash="unused-test-hash",
            role=Role.hod,
            department_id=department.id,
            created_at=self.now,
        )
        mentor = User(
            username="mentor.cse@college.edu",
            full_name="CSE Mentor",
            email="mentor.cse@college.edu",
            password_hash="unused-test-hash",
            role=Role.mentor,
            department_id=department.id,
            created_at=self.now,
        )
        self.session.add(hod)
        self.session.add(mentor)
        self.session.flush()
        department.hod_user_id = hod.id
        self.session.add(department)
        self.session.flush()
        return department, hod, mentor

    def make_registration(self, department: Department, number: int) -> Registration:
        registration = Registration(
            reference_no=f"REG-2026-{number:05d}",
            full_name=f"Test Student {number}",
            dob=date(2007, 7, 18),
            gender="Other",
            phone=f"9876543{number:03d}",
            email=f"student{number}@college.edu",
            parent_name="Test Parent",
            department_id=department.id,
            quota=Quota.convener,
            entrance_rank=1000 + number,
            tenth_percent=90.0,
            inter_percent=91.0,
            status=RegistrationStatus.pending,
            submitted_at=self.now,
        )
        self.session.add(registration)
        self.session.flush()
        return registration

    def test_roll_serials_increase_001_002_003(self) -> None:
        department = Department(code="CSE", name="Computer Science")
        self.session.add(department)
        self.session.flush()

        numbers = [
            next_roll_number(self.session, department, 2026)
            for _ in range(3)
        ]
        self.session.commit()

        self.assertEqual(numbers, ["26CSE001", "26CSE002", "26CSE003"])

    def test_full_mentor_group_is_skipped(self) -> None:
        department, _, mentor = self.make_department_and_staff()
        batch = Batch(department_id=department.id, start_year=2026, end_year=2030)
        self.session.add(batch)
        self.session.flush()
        section = Section(
            batch_id=batch.id,
            name="A",
            current_year=1,
            current_semester=1,
            capacity=60,
        )
        self.session.add(section)
        self.session.flush()
        full_group = MentorGroup(
            section_id=section.id,
            name="CSE-A Group 1",
            mentor_user_id=mentor.id,
            capacity=30,
        )
        open_group = MentorGroup(
            section_id=section.id,
            name="CSE-A Group 2",
            mentor_user_id=mentor.id,
            capacity=30,
        )
        self.session.add(full_group)
        self.session.add(open_group)
        self.session.flush()

        for number in range(1, 31):
            user = User(
                username=f"student{number:02d}",
                full_name=f"Student {number}",
                email=f"student{number:02d}@college.edu",
                password_hash="unused-test-hash",
                role=Role.student,
                department_id=department.id,
                created_at=self.now,
            )
            self.session.add(user)
            self.session.flush()
            self.session.add(
                Student(
                    user_id=user.id,
                    roll_number=f"26CSE{number:03d}",
                    full_name=user.full_name,
                    department_id=department.id,
                    batch_id=batch.id,
                    section_id=section.id,
                    mentor_group_id=full_group.id,
                    admission_year=2026,
                    created_at=self.now,
                )
            )
        self.session.flush()

        selected = pick_mentor_group(self.session, section)
        self.assertIsNotNone(selected)
        self.assertEqual(selected.id, open_group.id)
        self.assertNotEqual(selected.id, full_group.id)

    def test_approving_two_registrations_increments_roll_number(self) -> None:
        department, hod, _ = self.make_department_and_staff()
        first = self.make_registration(department, 1)
        second = self.make_registration(department, 2)

        first_result = approve_registration(self.session, first, hod)
        second_result = approve_registration(self.session, second, hod)

        self.assertEqual(first_result["roll_number"], "26CSE001")
        self.assertEqual(second_result["roll_number"], "26CSE002")
        self.assertEqual(len(first_result["temporary_password"]), 8)
        self.assertEqual(len(second_result["temporary_password"]), 8)
        self.assertTrue(first_result["user"].must_change_password)
        self.assertEqual(first.status, RegistrationStatus.approved)
        self.assertEqual(second.status, RegistrationStatus.approved)

    def test_second_approval_call_fails(self) -> None:
        department, hod, _ = self.make_department_and_staff()
        registration = self.make_registration(department, 1)

        approve_registration(self.session, registration, hod)

        with self.assertRaises(ValueError):
            approve_registration(self.session, registration, hod)


if __name__ == "__main__":
    unittest.main()
