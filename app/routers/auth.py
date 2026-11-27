"""Login, password-change, and logout routes."""

from pathlib import Path

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlmodel import Session, select

from app.config import settings
from app.database import get_session
from app.deps import get_current_user
from app.models.users import Role, User
from app.security import create_access_token, hash_password, verify_password


router = APIRouter()
templates = Jinja2Templates(
    directory=str(Path(__file__).resolve().parent.parent / "templates")
)
ROLE_DASHBOARDS = {
    Role.management: "/management",
    Role.hod: "/hod",
    Role.mentor: "/mentor",
    Role.trainer: "/trainer",
    Role.student: "/student",
}


def _role_value(role: Role | str) -> str:
    return role.value if isinstance(role, Role) else str(role)


def _set_access_cookie(response: RedirectResponse, user: User) -> None:
    response.set_cookie(
        key="access_token",
        value=create_access_token(user.id, _role_value(user.role)),
        httponly=True,
        samesite="lax",
        max_age=settings.ACCESS_TOKEN_MINUTES * 60,
        path="/",
    )


@router.get("/login", name="login")
def login_page(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="login.html",
        context={"page_title": "Sign in", "app_name": settings.APP_NAME},
    )


@router.post("/login", name="login_submit")
def login_submit(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
    session: Session = Depends(get_session),
):
    user = session.exec(
        select(User).where((User.username == username) | (User.email == username))
    ).first()

    if user is None or not user.is_active or not verify_password(
        password, user.password_hash
    ):
        return templates.TemplateResponse(
            request=request,
            name="login.html",
            context={
                "page_title": "Sign in",
                "app_name": settings.APP_NAME,
                "error": "Wrong username or password",
                "username": username,
            },
            status_code=400,
        )

    destination = (
        "/change-password"
        if user.must_change_password
        else ROLE_DASHBOARDS.get(user.role, "/login")
    )
    response = RedirectResponse(destination, status_code=303)
    _set_access_cookie(response, user)
    return response


@router.get("/change-password", name="change_password_page")
def change_password_page(
    request: Request,
    user: User = Depends(get_current_user),
):
    return templates.TemplateResponse(
        request=request,
        name="change_password.html",
        context={
            "page_title": "Change password",
            "app_name": settings.APP_NAME,
            "user": user,
        },
    )


@router.post("/change-password", name="change_password_submit")
def change_password_submit(
    request: Request,
    new_password: str = Form(...),
    confirm_password: str = Form(...),
    session: Session = Depends(get_session),
    user: User = Depends(get_current_user),
):
    error = None
    if len(new_password) < 8:
        error = "Password must be at least 8 characters long."
    elif new_password != confirm_password:
        error = "The passwords do not match."

    if error:
        return templates.TemplateResponse(
            request=request,
            name="change_password.html",
            context={
                "page_title": "Change password",
                "app_name": settings.APP_NAME,
                "user": user,
                "error": error,
            },
            status_code=400,
        )

    user.password_hash = hash_password(new_password)
    user.must_change_password = False
    session.add(user)
    session.commit()

    response = RedirectResponse(
        ROLE_DASHBOARDS.get(user.role, "/login"),
        status_code=303,
    )
    _set_access_cookie(response, user)
    return response


@router.get("/logout", name="logout")
def logout() -> RedirectResponse:
    response = RedirectResponse("/login", status_code=303)
    response.delete_cookie("access_token", path="/")
    return response