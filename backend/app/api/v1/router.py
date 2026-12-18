from fastapi import APIRouter

from app.api.v1 import admin_ai, admin_wallet, chat_ws, consultations, wallet, admin_knowledge, admin_personas, admin_rag, astrologers, auth, birth_profiles, health, kundali, users

api_router = APIRouter()
for r in (health, auth, users, birth_profiles, kundali, admin_knowledge, admin_rag, admin_ai, astrologers, admin_personas, wallet, consultations, chat_ws, admin_wallet):
    api_router.include_router(r.router)
