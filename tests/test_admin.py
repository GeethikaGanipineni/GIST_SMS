"""Acceptance tests for the SQLAdmin management screens."""

from datetime import date
from pathlib import Path
import unittest
import warnings

warnings.filterwarnings("ignore", message="Using `httpx` with `starlette.testclient`")
warnings.filterwarnings("ignore", message="Setting per-request cookies")

from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from sqlmodel import SQLModel, Session, create_engine, select
from starlette.testclient import TestClient

import app.models  # Register all tables in SQLModel.metadata.
from app.admin import ADMIN_VIEWS, setup_admin
from app.database import get_session
from app.models.academics import Batch, Department, Section, Student
from app.models.registration import Quota, Registration, RegistrationStatus
from app.models.users import Role, User
from app.routers.management import router as management_router
from app.security import create_access_token, hash_password


MANAGEMENT_EMAIL = "management@college.edu"
MANAGEMENT_PASSWORD = "Admin@123"
HOD_EMAIL = "hod.cse@college.edu"
HOD_PASSWORD = "HOD@123"


class AdminTests(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        SQLModel.metadata.create_all(self.engine)
        self.session_maker = sessionmaker(
            bind=self.engine,
            class_=Session,
            autoflush=False,
            autocommit=False,
        )
        self._seed()

        self.app = FastAPI()
        setup_admin(
            self.app,
            admin_engine=self.engine,
            session_maker=self.session_maker,
        )
        self.client = TestClient(self.app)

    def tearDown(self) -> None:
        self.client.close()
        self.engine.dispose()

    def _seed(self) -> None:
        with self.session_maker() as session:
            department = Department(code="CSE", name="Computer Science")
            session.add(department)
            session.flush()

            batch = Batch(
                department_id=department.id,
                start_year=2026,
                end_year=2030,
            )
            session.add(batch)
            session.flush()

            section = Section(
                batch_id=batch.id,
                name="A",
                current_year=1,
                current_semester=1,
            )
            session.add(section)
            session.flush()

            management = User(
                username=MANAGEMENT_EMAIL,
                email=MANAGEMENT_EMAIL,
                full_name="College Management",
                password_hash=hash_password(MANAGEMENT_PASSWORD),
                role=Role.management,
                is_active=True,
            )
            hod = User(
                username=HOD_EMAIL,
                email=HOD_EMAIL,
                full_name="CSE HOD",
                password_hash=hash_password(HOD_PASSWORD),
                role=Role.hod,
                is_active=True,
                department_id=department.id,
            )
            session.add(management)
            session.add(hod)
            session.flush()

            student_user = User(
                username="26CSE001",
                email="student@college.edu",
                full_name="Aarav Student",
                password_hash=hash_password("Student@123"),
                role=Role.student,
                is_active=True,
                department_id=department.id,
            )
            session.add(student_user)
            session.flush()
            session.add(
                Student(
                    user_id=student_user.id,
                    roll_number="26CSE001",
                    full_name="Aarav Student",
                    department_id=department.id,
                    batch_id=batch.id,
                    section_id=section.id,
                    admission_year=2026,
                )
            )

            session.add(
                Registration(
                    reference_no="REG-2026-00001",
                    full_name="Applicant One",
                    dob=date(2007, 7, 18),
                    gender="Other",
                    phone="9876543210",
                    email="applicant@college.edu",
                    parent_name="Parent One",
                    department_id=department.id,
                    quota=Quota.convener,
                    tenth_percent=90.0,
                    inter_percent=91.0,
                    status=RegistrationStatus.pending,
                )
            )
            session.commit()

            with self.session_maker() as lookup:
                self.management_id = lookup.get(User, management.id).id
                self.hod_id = lookup.get(User, hod.id).id

    def _admin_login(self, username: str, password: str):
        return self.client.post(
            "/admin/login",
            data={"username": username, "password": password},
            follow_redirects=False,
        )

    def test_admin_login_only_allows_management_and_shows_all_groups(self) -> None:
        redirect = self.client.get("/admin", follow_redirects=False)
        self.assertEqual(redirect.status_code, 307)
        self.assertTrue(redirect.headers["location"].endswith("/admin/"))

        login_page = self.client.get("/admin/login")
        self.assertEqual(login_page.status_code, 200)
        self.assertIn("Username", login_page.text)
        self.assertIn("Password", login_page.text)

        hod_attempt = self._admin_login(HOD_EMAIL, HOD_PASSWORD)
        self.assertEqual(hod_attempt.status_code, 400)
        self.assertIn("Invalid credentials", hod_attempt.text)

        success = self._admin_login(MANAGEMENT_EMAIL, MANAGEMENT_PASSWORD)
        self.assertEqual(success.status_code, 302)
        self.assertIn("admin_session", success.cookies)

        index = self.client.get("/admin/", follow_redirects=False)
        self.assertEqual(index.status_code, 200)
        for group in (
            "People",
            "Academics",
            "Admissions",
            "Exams and attendance",
        ):
            self.assertIn(group, index.text)

    def test_search_finds_students_users_and_registrations(self) -> None:
        self._admin_login(MANAGEMENT_EMAIL, MANAGEMENT_PASSWORD)

        by_roll = self.client.get(
            "/admin/student/list", params={"search": "26CSE001"}
        )
        self.assertEqual(by_roll.status_code, 200)
        self.assertIn("26CSE001", by_roll.text)

        by_name = self.client.get(
            "/admin/student/list", params={"search": "Aarav Student"}
        )
        self.assertIn("26CSE001", by_name.text)

        by_role = self.client.get(
            "/admin/user/list", params={"search": "management"}
        )
        self.assertIn(MANAGEMENT_EMAIL, by_role.text)

        by_reference = self.client.get(
            "/admin/registration/list", params={"search": "REG-2026-00001"}
        )
        self.assertIn("REG-2026-00001", by_reference.text)

        by_status = self.client.get(
            "/admin/registration/list", params={"search": "pending"}
        )
        self.assertIn("REG-2026-00001", by_status.text)

    def test_every_resource_is_available_without_password_fields(self) -> None:
        self._admin_login(MANAGEMENT_EMAIL, MANAGEMENT_PASSWORD)
        self.assertEqual(len(ADMIN_VIEWS), 16)

        for view in ADMIN_VIEWS:
            with self.subTest(resource=view.identity):
                response = self.client.get(f"/admin/{view.identity}/list")
                self.assertEqual(response.status_code, 200)
                self.assertNotIn("password_hash", response.text)

        user_pages = (
            f"/admin/user/details/{self.management_id}",
            f"/admin/user/edit/{self.management_id}",
            "/admin/user/create",
        )
        for path in user_pages:
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                self.assertNotIn("password_hash", response.text)

    def test_creating_a_user_without_a_password_field_still_works(self) -> None:
        self._admin_login(MANAGEMENT_EMAIL, MANAGEMENT_PASSWORD)
        response = self.client.post(
            "/admin/user/create",
            data={
                "username": "new.user",
                "full_name": "New User",
                "email": "new.user@college.edu",
                "role": Role.student.value,
                "is_active": "y",
                "must_change_password": "",
            },
            follow_redirects=False,
        )
        self.assertEqual(response.status_code, 302)

        with self.session_maker() as session:
            created = session.exec(
                select(User).where(User.username == "new.user")
            ).first()
        self.assertIsNotNone(created)
        self.assertTrue(created.password_hash)
        self.assertTrue(created.must_change_password)

    def test_admin_link_only_appears_for_management(self) -> None:
        app = FastAPI()
        static_dir = Path(__file__).resolve().parent.parent / "app" / "static"
        app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")
        app.include_router(management_router)
        templates = Jinja2Templates(
            directory=str(Path(__file__).resolve().parent.parent / "app" / "templates")
        )

        def override_session():
            with self.session_maker() as session:
                yield session

        app.dependency_overrides[get_session] = override_session

        @app.get("/render-base/{role_value}")
        def render_base(role_value: str, request: Request):
            return templates.TemplateResponse(
                request=request,
                name="base.html",
                context={
                    "page_title": "Role check",
                    "app_name": "Test SMS",
                    "user": {"full_name": "Test", "role": Role(role_value)},
                    "menu_links": [],
                },
            )

        client = TestClient(app)
        management_page = client.get("/render-base/management")
        self.assertEqual(management_page.status_code, 200)
        self.assertIn('href="/admin"', management_page.text)

        hod_page = client.get("/render-base/hod")
        self.assertEqual(hod_page.status_code, 200)
        self.assertNotIn('href="/admin"', hod_page.text)

        client.cookies.set(
            "access_token",
            create_access_token(self.management_id, Role.management.value),
        )
        management_dashboard = client.get("/management")
        self.assertEqual(management_dashboard.status_code, 200)
        self.assertIn('href="/admin"', management_dashboard.text)

        client.cookies.set(
            "access_token",
            create_access_token(self.hod_id, Role.hod.value),
        )
        hod_dashboard = client.get("/management")
        self.assertEqual(hod_dashboard.status_code, 403)
        client.close()


if __name__ == "__main__":
    unittest.main()
