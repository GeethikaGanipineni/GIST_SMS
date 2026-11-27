"""FastAPI application entry point."""

from contextlib import asynccontextmanager
from pathlib import Path
from typing import AsyncIterator

from fastapi import FastAPI, Request
from fastapi.exception_handlers import http_exception_handler
from fastapi.exceptions import HTTPException
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app.admin import setup_admin
from app.config import settings
from app.database import create_db_and_tables
from app.routers.auth import router as auth_router
from app.routers.hod import router as hod_router
from app.routers.management import router as management_router
from app.routers.mentor import router as mentor_router
from app.routers.register import router as register_router
from app.routers.student import router as student_router
from app.routers.trainer import router as trainer_router


APP_DIR = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=str(APP_DIR / "templates"))


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    create_db_and_tables()
    yield


app = FastAPI(title=settings.APP_NAME, lifespan=lifespan)
app.mount(
    "/static/uploads",
    StaticFiles(directory=str(settings.UPLOADS_DIR)),
    name="uploads",
)
app.mount("/static", StaticFiles(directory=str(APP_DIR / "static")), name="static")
app.include_router(auth_router)
app.include_router(register_router)
app.include_router(hod_router)
app.include_router(management_router)
app.include_router(mentor_router)
app.include_router(trainer_router)
app.include_router(student_router)


@app.get("/admin", include_in_schema=False)
def admin_redirect() -> RedirectResponse:
    """Send /admin to the SQLAdmin mount at /admin/."""
    return RedirectResponse(url="/admin/", status_code=307)


setup_admin(app)


@app.exception_handler(HTTPException)
async def render_forbidden_page(request: Request, exc: HTTPException):
    if exc.status_code == 403:
        return templates.TemplateResponse(
            request=request,
            name="forbidden.html",
            context={
                "page_title": "Access denied",
                "app_name": settings.APP_NAME,
            },
            status_code=403,
        )
    return await http_exception_handler(request, exc)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/", include_in_schema=False)
def home() -> RedirectResponse:
    return RedirectResponse(url="/login", status_code=303)