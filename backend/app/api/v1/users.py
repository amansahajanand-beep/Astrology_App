from fastapi import APIRouter, Depends

from app.api.deps import get_current_user
from app.models import User
from app.schemas.auth import UserOut

router = APIRouter(prefix="/users", tags=["users"])


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)):
    return UserOut(
        id=user.id, email=user.email, phone=user.phone, full_name=user.full_name, role=user.role,
        email_verified=user.email_verified_at is not None,
        phone_verified=user.phone_verified_at is not None,
        referral_code=user.referral_code, created_at=user.created_at)
