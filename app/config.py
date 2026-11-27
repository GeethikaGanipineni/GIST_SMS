"""Application settings loaded from the environment and an optional .env file."""

from dataclasses import dataclass
import os
from pathlib import Path

from dotenv import load_dotenv


# Find the project-level .env regardless of the directory used to start uvicorn.
PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")

# Vercel's filesystem is read-only except /tmp, so writable data lives there.
ON_VERCEL = bool(os.getenv("VERCEL"))


def _database_url() -> str:
    url = os.getenv("DATABASE_URL", f"sqlite:///{PROJECT_ROOT / 'sms.db'}")
    if ON_VERCEL and url.startswith("sqlite"):
        # Copy the bundled demo database to /tmp on cold start. Changes last
        # only for the life of that serverless instance.
        import shutil

        target = Path("/tmp/sms.db")
        bundled = PROJECT_ROOT / "sms.db"
        if not target.exists() and bundled.exists():
            shutil.copyfile(bundled, target)
        url = f"sqlite:///{target}"
    return url


def _uploads_dir() -> Path:
    if ON_VERCEL:
        return Path("/tmp/uploads")
    return PROJECT_ROOT / "app" / "static" / "uploads"


def _required_secret_key() -> str:
    secret_key = os.getenv("SECRET_KEY", "")
    if len(secret_key) < 32:
        raise ValueError(
            "Invalid SECRET_KEY: set SECRET_KEY in your .env file to a value "
            "at least 32 characters long."
        )
    return secret_key


@dataclass(frozen=True)
class Settings:
    """Values used throughout the application."""

    APP_NAME: str
    DATABASE_URL: str
    SECRET_KEY: str
    ACCESS_TOKEN_MINUTES: int
    ADMISSION_YEAR: int
    UPLOADS_DIR: Path


def _integer_setting(name: str, default: int) -> int:
    value = os.getenv(name)
    try:
        return int(value) if value is not None else default
    except ValueError as exc:
        raise ValueError(f"Invalid {name}: expected a whole number, got {value!r}.") from exc


settings = Settings(
    APP_NAME=os.getenv("APP_NAME", "Student Management System"),
    DATABASE_URL=_database_url(),
    SECRET_KEY=_required_secret_key(),
    ACCESS_TOKEN_MINUTES=_integer_setting("ACCESS_TOKEN_MINUTES", 30),
    ADMISSION_YEAR=_integer_setting("ADMISSION_YEAR", 2026),
    UPLOADS_DIR=_uploads_dir(),
)
settings.UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
