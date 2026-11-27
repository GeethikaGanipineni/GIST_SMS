"""Acceptance tests for deterministic demo data and role dashboards."""

from pathlib import Path
import unittest
import warnings

warnings.filterwarnings("ignore", message="Using `httpx` with `starlette.testclient`")

from fastapi import FastAPI, HTTPException, Request
from fastapi.exception_handlers import http_exception_handler
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, create_engine, func, select
from starlette.testclient import TestClient

from app.database import get_session
from app.models.academics import Department, MentorGroup, RollCounter, Student
from app.models.later import Notice
from app.models.registration import Registration, RegistrationStatus
from app.models.users import Role, User
from app.routers.auth import router as auth_router
from app.routers.hod import router as hod_router
from app.routers.management import router as management_router
from app.routers.mentor import router as mentor_router
from app.routers.student import router as student_router
from app.routers.trainer import router as trainer_router
from scripts.seed import seed_database


APP_DIR = Path(__file__).resolve().parent.parent / "app"
LOGINS = (
    ("management@college.edu", "Admin@123", "/management"),
    ("hod.cse@college.edu", "Hod@123", "/hod"),
    ("mentor.cse.2026a@college.edu", "Mentor@123", "/mentor"),
    ("trainer1@college.edu", "Trainer@123", "/trainer"),
    ("23CSE001", "Student@123", "/student"),
)


def _new_engine():
    return create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )


def _signature(engine) -> tuple:
    """A compact, order-independent fingerprint of demo users and students."""
    with Session(engine) as session:
        users = tuple(
            sorted(
                (u.username, u.role.value, u.department_id)
                for u in session.exec(select(User)).all()
            )
        )
        students = tuple(
            sorted(
                (s.roll_number, s.full_name, s.section_id, s.mentor_group_id)
                for s in session.exec(select(Student)).all()
            )
        )
    return users, students


class DemoDataAndDashboardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.engine = _new_engine()
        seed_result = seed_database(cls.engine)
        cls.counts, cls.demo_roll = seed_result[0], seed_result[1]
        cls.attendance_summary = seed_result[2] if len(seed_result) > 2 else {}

        cls.app = FastAPI()
        cls.app.mount(
            "/static", StaticFiles(directory=str(APP_DIR / "static")), name="static"
        )
        cls.app.include_router(auth_router)
        cls.app.include_router(hod_router)
        cls.app.include_router(management_router)
        cls.app.include_router(mentor_router)
        cls.app.include_router(trainer_router)
        cls.app.include_router(student_router)

        def override_session():
            with Session(cls.engine) as session:
                yield session

        cls.app.dependency_overrides[get_session] = override_session
        templates = Jinja2Templates(directory=str(APP_DIR / "templates"))

        @cls.app.exception_handler(HTTPException)
        async def render_forbidden(request: Request, exc: HTTPException):
            if exc.status_code == 403:
                return templates.TemplateResponse(
                    request=request,
                    name="forbidden.html",
                    context={"page_title": "Access denied", "app_name": "Test SMS"},
                    status_code=403,
                )
            return await http_exception_handler(request, exc)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.engine.dispose()

    def setUp(self) -> None:
        self.client = TestClient(self.app)

    def tearDown(self) -> None:
        self.client.close()

    def _login(self, username: str, password: str):
        return self.client.post(
            "/login",
            data={"username": username, "password": password},
            follow_redirects=False,
        )

    def test_seed_is_deterministic_and_counts_match_requirements(self) -> None:
        second_engine = _new_engine()
        try:
            second_result = seed_database(second_engine)
            second_counts, second_roll = second_result[0], second_result[1]
            self.assertEqual(second_counts, self.counts)
            self.assertEqual(second_roll, self.demo_roll)
            if len(second_result) > 2:
                self.assertEqual(second_result[2], self.attendance_summary)
            self.assertEqual(_signature(second_engine), _signature(self.engine))
        finally:
            second_engine.dispose()

        self.assertEqual(self.counts["department"], 5)
        self.assertEqual(self.counts["batch"], 20)
        self.assertEqual(self.counts["section"], 40)
        self.assertEqual(self.counts["mentorgroup"], 40)
        self.assertTrue(480 <= self.counts["student"] <= 520)
        self.assertEqual(self.counts["registration"], 40)
        self.assertEqual(self.counts["notice"], 3)
        self.assertEqual(self.counts["subject"], 120)

        with Session(self.engine) as session:
            for role in Role:
                count = session.exec(
                    select(func.count(User.id)).where(User.role == role)
                ).one()
                self.assertGreaterEqual(count, 1, f"no demo user for {role.value}")

    def test_roll_numbers_use_the_real_counter_and_mentor_groups_fit(self) -> None:
        with Session(self.engine) as session:
            self.assertEqual(
                self.demo_roll,
                session.exec(
                    select(Student.roll_number)
                    .where(Student.full_name == "Ravi Kumar")
                    .order_by(Student.id)
                ).first(),
            )
            largest_group = session.exec(
                select(func.count(Student.id))
                .group_by(Student.mentor_group_id)
                .order_by(func.count(Student.id).desc())
            ).first()
            self.assertLessEqual(largest_group, 30)

            # Every department/year counter equals the students actually
            # seeded for that batch, so the next approval gets the next serial.
            department = session.exec(
                select(Department).where(Department.code == "CSE")
            ).one()
            for year in (2023, 2024, 2025, 2026):
                counter = session.exec(
                    select(RollCounter).where(
                        RollCounter.department_id == department.id,
                        RollCounter.admission_year == year,
                    )
                ).one()
                student_count = session.exec(
                    select(func.count(Student.id)).where(
                        Student.department_id == department.id,
                        Student.admission_year == year,
                    )
                ).one()
                self.assertEqual(counter.last_serial, student_count)

    def test_every_demo_login_reaches_its_own_dashboard(self) -> None:
        expectations = {
            "/management": ["Management dashboard", "Students per department", "Open Admin"],
            "/hod": ["CSE dashboard", "Mentor groups", "Pending registrations"],
            "/mentor": ["My mentor group", "Mark attendance"],
            "/trainer": ["Teaching assignments", "Enter marks", "Day 3"],
            "/student": ["Welcome, Ravi", "My details", "My mentor", "Latest notice", "Attendance"],
        }
        for username, password, dashboard in LOGINS:
            with self.subTest(username=username):
                login = self._login(username, password)
                self.assertEqual(login.status_code, 303)
                self.assertEqual(login.headers["location"], dashboard)
                page = self.client.get(dashboard)
                self.assertEqual(page.status_code, 200)
                for needle in expectations[dashboard]:
                    self.assertIn(needle, page.text)
            self.client.cookies.clear()

    def test_other_role_dashboards_show_the_friendly_not_allowed_page(self) -> None:
        self._login("23CSE001", "Student@123")
        for path in ("/hod", "/management", "/mentor", "/trainer"):
            with self.subTest(path=path):
                response = self.client.get(path, follow_redirects=False)
                self.assertEqual(response.status_code, 403)
                self.assertIn("Not allowed", response.text)

    def test_each_hod_sees_only_their_own_department(self) -> None:
        cse = self._login("hod.cse@college.edu", "Hod@123")
        self.assertEqual(cse.status_code, 303)
        cse_page = self.client.get("/hod")
        self.assertIn("CSE dashboard", cse_page.text)
        self.assertNotIn("ECE dashboard", cse_page.text)
        self.client.cookies.clear()

        self._login("hod.ece@college.edu", "Hod@123")
        ece_page = self.client.get("/hod")
        self.assertIn("ECE dashboard", ece_page.text)
        self.assertNotIn("CSE dashboard", ece_page.text)

        with Session(self.engine) as session:
            registration_departments = session.exec(
                select(Registration.department_id).where(
                    Registration.status == RegistrationStatus.pending
                )
            ).all()
            self.assertTrue(registration_departments)

    def test_student_dashboard_shows_real_mentor_and_notice(self) -> None:
        self._login("23CSE001", "Student@123")
        page = self.client.get("/student")
        with Session(self.engine) as session:
            student = session.exec(
                select(Student).where(Student.roll_number == "23CSE001")
            ).one()
            mentor = session.get(User, session.get(MentorGroup, student.mentor_group_id).mentor_user_id)
            notice = session.exec(
                select(Notice).order_by(Notice.created_at.desc())
            ).first()
        self.assertIn(student.roll_number, page.text)
        self.assertIn(mentor.email, page.text)
        self.assertIn(notice.title, page.text)
        self.assertIn("Attendance", page.text)
        self.assertNotIn("Starts on Day 2", page.text)


if __name__ == "__main__":
    unittest.main()
