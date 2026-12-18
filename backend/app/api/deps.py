import uuid

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import decode_access_token
from app.models import User

bearer = HTTPBearer(auto_error=False)


def get_current_user(
    creds: HTTPAuthorizationCredentials | None = Depends(bearer), db: Session = Depends(get_db)
) -> User:
    err = HTTPException(status.HTTP_401_UNAUTHORIZED, "Not authenticated",
                        headers={"WWW-Authenticate": "Bearer"})
    if not creds:
        raise err
    try:
        user_id = uuid.UUID(decode_access_token(creds.credentials)["sub"])
    except (jwt.PyJWTError, ValueError, KeyError):
        raise err
    user = db.get(User, user_id)
    if not user or not user.is_active:
        raise err
    return user


def require_admin(user: User = Depends(get_current_user)) -> User:
    if user.role != "admin":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Admin access required")
    return user


# Role -> permissions. "admin" holds everything. Roles are deliberately few; add permissions here, never ad-hoc role checks.
ROLE_PERMISSIONS: dict[str, frozenset[str]] = {
    "user": frozenset(),
    "support": frozenset({"users.read", "consultations.read", "consultations.transcript", "consultations.end",
                          "flags.review", "payments.read"}),
    "reviewer": frozenset({"knowledge.read", "knowledge.review"}),
    "admin": frozenset({"*"}),
}
STAFF_ROLES = ("support", "reviewer", "admin")


def has_permission(user: User, perm: str) -> bool:
    perms = ROLE_PERMISSIONS.get(user.role, frozenset())
    return "*" in perms or perm in perms


def require_permission(perm: str):
    """Dependency factory: the caller's role must grant `perm` (admin always does)."""
    def dep(user: User = Depends(get_current_user)) -> User:
        if not has_permission(user, perm):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "You do not have permission for this action")
        return user
    return dep


def require_staff(user: User = Depends(get_current_user)) -> User:
    if user.role not in STAFF_ROLES:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Staff access required")
    return user
