from fastapi import APIRouter

from app.api.v1 import auth, birth_profiles, health, users

api_router = APIRouter()
for r in (health, auth, users, birth_profiles):
    api_router.include_router(r.router)
