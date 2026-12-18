from fastapi import APIRouter

from app.api.v1 import admin_ai, admin_knowledge, admin_personas, admin_rag, astrologers, auth, birth_profiles, health, kundali, users

api_router = APIRouter()
for r in (health, auth, users, birth_profiles, kundali, admin_knowledge, admin_rag, admin_ai, astrologers, admin_personas):
    api_router.include_router(r.router)
