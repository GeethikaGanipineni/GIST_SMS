"""Common dependencies for authenticated and role-restricted routes."""

from collections.abc import Callable
from typing import Any

from fastapi import Depends, HTTPException, Request
from sqlmodel import Session

from app.database import get_session
from app.models.users import Role, User
from app.security import decode_access_token


def get_current_user(
    request: Request,
    session: Session = Depends(get_session),
) -> User:
    """Load the active account from its access-token cookie or redirect to login."""
    token = request.cookies.get("access_token")
    if token:
        try:
            payload = decode_access_token(token)
            user_id = int(payload["sub"])
            user = session.get(User, user_id)
            if user is not None and user.is_active:
                return user
        except Exception:
            # Invalid, expired, malformed, or otherwise unverifiable token.
            pass

    raise HTTPException(status_code=303, headers={"Location": "/login"})


def require_role(*roles: Role | str) -> Callable[..., Any]:
    """Return a dependency that allows only users with one of the given roles."""
    allowed_roles = {
        role.value if isinstance(role, Role) else str(role)
        for role in roles
    }

    def role_dependency(user: User = Depends(get_current_user)) -> User:
        current_role = user.role.value if isinstance(user.role, Role) else str(user.role)
        if current_role not in allowed_roles:
            raise HTTPException(
                status_code=403,
                detail="You do not have permission to view this page.",
            )
        return user

    return role_dependency