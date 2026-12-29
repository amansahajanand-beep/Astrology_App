import uuid

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import APIKeyHeader, HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import decode_access_token
from app.models import User

bearer = HTTPBearer(auto_error=False)
# Mobile apps identify the install with two fixed headers instead of tokens (see POST /auth/device).
device_id_header = APIKeyHeader(name="X-Device-Id", auto_error=False, scheme_name="DeviceId")
device_secret_header = APIKeyHeader(name="X-Device-Secret", auto_error=False, scheme_name="DeviceSecret")


def get_current_user(
    creds: HTTPAuthorizationCredentials | None = Depends(bearer),
    device_id: str | None = Depends(device_id_header),
    device_secret: str | None = Depends(device_secret_header),
    db: Session = Depends(get_db),
) -> User:
    err = HTTPException(status.HTTP_401_UNAUTHORIZED, "Not authenticated",
                        headers={"WWW-Authenticate": "Bearer"})
    if not creds:
        from app.services.auth.service import user_from_device
        user = user_from_device(db, device_id, device_secret)
        if user:
            return user
        import logging
        did = device_id or ""
        logging.getLogger("auth").warning(
            "401: no Bearer; X-Device-Id %s; X-Device-Secret %s",
            f"{did[:6]}...{did[-4:]}" if did else "MISSING", "sent (does not match)" if device_secret and did else
            ("sent but no id" if device_secret else "MISSING"))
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
