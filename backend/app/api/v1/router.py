from fastapi import APIRouter

from app.api.v1 import admin_knowledge, auth, birth_profiles, health, kundali, users

api_router = APIRouter()
for r in (health, auth, users, birth_profiles, kundali, admin_knowledge):
    api_router.include_router(r.router)
