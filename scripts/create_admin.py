"""Create the temporary management account used during initial development."""

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from sqlmodel import Session, select

from app.database import create_db_and_tables, engine
from app.models.users import Role, User
from app.security import hash_password


ADMIN_EMAIL = "management@college.edu"
ADMIN_PASSWORD = "Admin@123"


def main() -> None:
    create_db_and_tables()
    with Session(engine) as session:
        existing_user = session.exec(
            select(User).where(User.username == ADMIN_EMAIL)
        ).first()
        if existing_user:
            print(f"Management user already exists: {ADMIN_EMAIL}")
            return

        session.add(
            User(
                username=ADMIN_EMAIL,
                full_name="College Management",
                email=ADMIN_EMAIL,
                password_hash=hash_password(ADMIN_PASSWORD),
                role=Role.management,
                is_active=True,
                must_change_password=False,
            )
        )
        session.commit()

    print(f"Created management user: {ADMIN_EMAIL} / {ADMIN_PASSWORD}")


if __name__ == "__main__":
    main()