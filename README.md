# Vedic AI Platform
AI-persona Vedic astrology consultations. Phase 1: foundation.

## Run locally (Windows / PowerShell)
Backend:
    cd backend
    python -m venv .venv; .venv\Scripts\pip install -r requirements.txt
    copy .env.example .env      # then set DATABASE_URL
    .venv\Scripts\alembic upgrade head
    .venv\Scripts\uvicorn app.main:app --reload --port 8000
    .venv\Scripts\pytest
Frontend:
    cd frontend; npm install; npm run dev    # http://localhost:3000

## Layout
- backend/app/core: config, database
- backend/app/api/v1: versioned routes
- backend/migrations: Alembic
- frontend/services/api.ts: API client

## Phase 2: auth and birth profiles
Endpoints (see http://localhost:8000/docs): `/auth/{register,login,refresh,logout}`,
`/auth/otp/{send,verify}`, `/auth/password-reset/{request,confirm}`, `/users/me`, `/birth-profiles` CRUD.
Tests run on in-memory SQLite (`pytest`); Postgres is needed for `alembic upgrade head`.
OTP delivery logs the code in `APP_ENV=development`; production returns 503 until an email/SMS provider is wired.
