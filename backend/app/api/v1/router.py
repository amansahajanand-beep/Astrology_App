from fastapi import APIRouter

from app.api.v1 import auth, birth_profiles, health, kundali, users

api_router = APIRouter()
for r in (health, auth, users, birth_profiles, kundali):
    api_router.include_router(r.router)
