from fastapi import APIRouter

from app.api.v1 import privacy, admin_console, horoscope, matching, reports, admin_ai, admin_payments, payments, admin_wallet, chat_ws, consultations, wallet, admin_knowledge, admin_personas, admin_rag, astrologers, auth, birth_profiles, health, kundali, users

api_router = APIRouter()
for r in (health, auth, users, privacy, birth_profiles, kundali, admin_knowledge, admin_rag, admin_ai, astrologers, admin_personas, wallet, consultations, chat_ws, admin_wallet, payments, admin_payments, horoscope, matching, reports, admin_console):
    api_router.include_router(r.router)
