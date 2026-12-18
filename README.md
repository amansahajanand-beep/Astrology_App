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

## Phase 3: astrology engine
`backend/app/services/astrology/`: `engine.py` (Swiss Ephemeris, sidereal Lahiri, whole-sign houses, mean Rahu/Ketu,
D1/D9/D10, nakshatra/pada, dignity, graha drishti), `dasha.py` (Vimshottari to pratyantardasha), `constants.py` (tables).
API: `GET /kundali/{profile_id}`, `GET /kundali/{profile_id}/dasha?level=1..3&current_only=`.
Results are stored in `kundli_charts` (with engine version + config) and `dasha_periods`, and reused.

## Phase 4: knowledge base
- Licensing gate: sources start `unverified`; ingestion needs `permitted`/`public_domain_verified` with basis + evidence ref.
- Pipeline: upload (.txt/.md/.pdf) -> extract -> topic-aware chunks -> keyword tags/topic (no AI) -> review workflow
  (pending/approved/rejected/disputed), versioning on edit (edit resets approval), conflicts keep both interpretations.
- Admin API under `/api/v1/admin/knowledge/*`. CLI (from backend/): `python scripts_cli.py make-admin EMAIL`, `seed-sources`.
- `source_reference` is human-entered only; nothing generates citations. Retrieval must use `approved_chunks_query()`.

## Phase 5: RAG
`backend/app/services/rag/`: `embeddings.py` (provider interface + Gemini REST; model/dim configurable, default
gemini-embedding-001 @ 768), `indexer.py` (embeds approved chunks once per version), `retrieval.py` (pgvector + full-text,
RRF fusion, topic boost, caches, retrieval logging, injection filter), `context.py` (attributed, sanitised context block),
`evaluation.py` (hit-rate/recall@k/MRR). Admin: `POST /admin/knowledge/{reindex,search,evaluate}`, `GET .../retrieval-logs`.
Postgres setup: install pgvector for PG18 (migration 0004 runs `CREATE EXTENSION vector`, adds HNSW + GIN indexes).

## Phase 6: Gemini integration
`backend/app/services/ai/`: `gemini.py` (SSE streaming client, usage incl. thinking tokens), `routing.py` (default/escalation
tiers from the `model_routes` table, transparent complexity heuristic), `chart_context.py` (intent -> only the relevant chart
facts), `prompts.py` (versioned base prompt in `prompt_templates`), `validation.py` (deterministic answer checks: invented
placements, guarantees, human claims, bad citations), `orchestrator.py` (full turn; validated BEFORE streaming; retry once,
escalating if available; failed turns are marked non-billable), `model_eval.py` + `eval/vedic_questions.json` (model comparison,
blind human rating sheet; run `python scripts_cli.py eval-models`). Admin: `/admin/ai/{routes,check-models,ask,usage,prompts}`.
Model IDs and prices are unverified config: run check-models and compare with Google's pricing page.

## Phase 7: AI personas
Tables `astrologers`, `astrologer_prompts` (versioned, rollback), `persona_settings` (retrieval topic boost, optional pinned tier).
Public: `GET /astrologers`, `GET /astrologers/{slug}` (never exposes prompts/settings; always `is_ai: true` + disclosure).
Admin: `/admin/astrologers` CRUD, prompt versions/activate, price changes audited. `python scripts_cli.py seed-personas` adds the five
launch personas. Persona text is rejected if it claims to be human or pressures payment. Frontend: `/astrologers` page.
Prices are integer paise per minute; avatars are monograms/illustrations, never human photos.

## Phase 8: consultations, wallet, billing
- Wallet + append-only ledger (`wallet_transactions`, idempotency key per entry, conditional UPDATE so the balance cannot go
  negative; Postgres trigger forbids UPDATE/DELETE). New users get a one-time free pool (`FREE_TRIAL_SECONDS`, default 60).
- Billing is server-side: clock starts at the first delivered AI reply, pauses while an AI turn is in flight, failed turns are
  never billed, whole seconds, cumulative `ceil(paid_s * rate / 60)` paise. Low-balance warning at 120 s left; auto-end at 0;
  idle end after 300 s; `python scripts_cli.py sweep` (run every ~15 s) settles disconnected users.
- API: `/consultations` (start, history, detail, `/messages` SSE, `/end`, `/rating`), `/wallet`, `/wallet/transactions`,
  WebSocket `/chat/ws/{id}` (auth in first frame; server `tick` events carry the authoritative remaining time),
  `/admin/wallet/adjust`.

## Phase 9: Razorpay
- `POST /payments/orders` (server-set amount, ₹50–₹10,000 default) -> Razorpay Checkout -> `POST /payments/verify`
  (HMAC of the STORED order id + payment id, then server-side fetch of status/amount). Webhook: `POST /payments/webhook/razorpay`
  (raw-body HMAC with the separate webhook secret, de-duplicated on `X-Razorpay-Event-Id`, returns 500 on failure so Razorpay retries).
  All three paths and reconciliation credit through one idempotent function (ledger key `rzp:pay:<payment_id>`).
- Refunds (admin): wallet is debited first, then Razorpay is called; a definite rejection reverses the debit; an unknown outcome
  is resolved by `reconcile`. Only unspent wallet balance can be refunded.
- `python scripts_cli.py reconcile` (daily): settles paid-but-uncredited orders, resolves stuck refunds, verifies every wallet
  balance equals its ledger sum. Dashboard setup: enable auto-capture; webhook events `payment.captured`, `order.paid`,
  `payment.failed`, `refund.processed`, `refund.failed`; webhook URL `https://<domain>/api/v1/payments/webhook/razorpay`.

## User frontend (Next.js 16)

Pages: `/` (landing / dashboard), `/register`, `/login`, `/profiles`, `/profiles/new`, `/kundali/[id]` (D1/D9/D10 chart, planets, Dasha),
`/astrologers` (start a consultation), `/chat/[id]` (WebSocket chat), `/consultations`, `/consultations/[id]` (history, summary, rating), `/wallet` (Razorpay Checkout).

- API client: `frontend/services/api.ts` (access token in memory, refresh token in localStorage, one automatic refresh-and-retry on 401).
- Chat: the server is authoritative for time and money. The browser countdown is cosmetic and is overwritten by every server `tick`.
- Config: `NEXT_PUBLIC_API_URL` (see `frontend/.env.local`). Run: `cd frontend && npm install && npm run dev`.
- Checked: `tsc`, `eslint`, `next build`, and a browser click-through (headless Chrome via Playwright) against the real backend on SQLite with a scripted fake Gemini and fake Razorpay: register, birth profile, Kundali, start chat, two replies, reload mid-chat, end, rating, history, recharge, route guard. Not yet run against real Postgres, Gemini or Razorpay.
- Open risk: SQLite ignores `FOR UPDATE`. With the 2 s ticker running, the free-seconds ledger drifted 6 s from the consultation counters in one run. With the ticker off they matched. Re-test on Postgres before trusting concurrent settlement.
- Birthplace is manual (city presets + latitude/longitude); no place-search/geocoding provider is connected yet.
- Auth: OTP verification screens are not built yet (OTP delivery is not wired on the backend either).

## Phase 10 - astrology services

All deterministic (Swiss Ephemeris + explicit rule tables); no AI is used and no classical citations are claimed.

| Feature | Where | Cost to user |
|---|---|---|
| Panchang (tithi, nakshatra, yoga, karana, vara, sunrise/sunset; end times found by bisection) | `services/astrology/panchang.py`, `GET /horoscope/panchang` (public) | free |
| Daily horoscope (Panchang + Moon/slow transits from the natal chart + running Dasha) | `services/horoscope/service.py`, `GET /horoscope/daily` | free |
| Transits / Sade Sati / sign-change dates | `services/astrology/transits.py`, `GET /kundali/{id}/transits` | free |
| Yogas and doshas (each result states its rule; stored in `yoga_results`/`dosha_results`) | `services/astrology/yogas.py`, `GET /kundali/{id}/yogas` | free |
| Ashtakoota marriage matching + Manglik indicator | `services/astrology/matching.py`, `POST /matching` | free |
| Saved reports: kundali, matching, 12-month transit | `POST /reports` (+ `/catalog`, list, get), table `reports` | wallet debit, once per idempotency key |

Validation done: Panchang tithi end times compared with published Drik values (Diwali 2024, Rama Navami 2024; recalled from memory, tolerance 15 min), sunrise/sunset for Pune, ingress times bracketed to +/-2 minutes, internal consistency of the matching tables (Yoni symmetric, enemy pairs 0, Gana 9/9/9, Nadi pattern).
NOT validated: the Vashya/Gana/Yoni scoring variants against reference software or a qualified astrologer; yoga/dosha rule definitions (variants exist, exceptions not applied).
Report prices (`REPORT_PRICE_*_PAISE`) are placeholders. There is no refund flow specific to reports (admin wallet adjustment exists). `transit_snapshots` from the original spec was not built: transits are cheap to recompute and every report stores its own inputs and versions.

## Phase 11 - admin console (`/admin`)

Staff roles and permissions live in one place: `backend/app/api/deps.py` (`ROLE_PERMISSIONS`). Roles: `user`, `support`, `reviewer`, `admin`.
Create the first admin with `python scripts_cli.py make-admin EMAIL`; admins assign other roles from the user page. The frontend menu only hides links; the server checks a permission on every endpoint.

| Area | Who | Notes |
|---|---|---|
| Dashboard (customers, consultations, consumed revenue, cash in, wallet liability, AI cost, popular personas) | admin | definitions shown on the page; staff accounts excluded from customer numbers |
| Users: search, view, disable (revokes sessions), change role, wallet adjustment | support reads; admin changes | reason required, audited; cannot edit yourself |
| Birth details | admin | every view is written to the audit log |
| Consultations: list, force-end (bills used time only), transcript | support, admin | opening a transcript is audited |
| Reported replies (users flag a reply on their consultation page) | support, admin | review queue with required note |
| AI personas: price, availability, languages, instruction versions | admin | price applies to new consultations only |
| Payments: list, refund, reconcile, ledger integrity | admin | existing Phase 9 endpoints |
| Knowledge: review queue, sources, licence, upload | reviewer reviews; admin licenses/uploads | uploads blocked until a source is licensed |
| AI costs: by model, by persona, per consultation, escalation and validation-failure rates, model routes | admin | route/price edits are audited |
| Audit log | admin | |

Verified: backend permission matrix and flows in `tests/test_admin_console.py`; a headless-Chrome click-through of all four roles against the harness (fake Gemini/Razorpay, SQLite).
Not built: persona creation UI (API exists), admin UI for promotions/referrals/consent records, refund UI for reports, rate limiting on admin endpoints, 2FA for staff accounts, per-chunk edit UI. `GET /admin/analytics/ai` aggregates reply tiers in Python (fine at MVP scale, move to SQL later).

## Phase 12 - hardening, deployment, monitoring, backups

**Security controls added** (all covered by `backend/tests/test_hardening.py`)
- Rate limits: global per-IP (600/min, webhooks and health exempt) plus tighter limits on register, login, refresh, OTP, password reset, export and account deletion. In-memory per process; shared across workers when Redis is reachable in production (`app/core/ratelimit.py`).
- Security headers, request IDs (also written to the access log), request-size caps (1 MB; 25 MB for knowledge uploads), `/docs` off in production, stricter CORS methods/headers, WebSocket Origin check.
- Production start-up refuses weak `JWT_SECRET`, non-https `CORS_ORIGINS`, or a `CHANGE_ME` database URL.
- Consent records (append-only, versioned), required at signup and recorded; user-facing **/account** page: consents, JSON data export, account deletion.
- Account deletion scrubs identity, birth data, charts, chat content, feedback and report contents; the wallet ledger, payments and billing figures are kept without identity. Blocked while a consultation is live or the wallet holds money. Needs legal review of retention periods.
- An automated sweep proves every non-public API route refuses anonymous callers.

**Scans run**: `bandit` (no medium/high findings; two false positives on constant SQL fragments are annotated), `pip-audit` (none known), `npm audit --omit=dev` (none). Re-run before every release.

**Deployment**: `docs/DEPLOYMENT.md` (step by step, LOCAL vs VPS labelled), `deploy/` (nginx, gunicorn, systemd units incl. billing sweeper and daily reconciliation, encrypted nightly backup and a restore test). **None of it has been run on a server.**

**Monitoring**: `/api/v1/health`, `/health/db`, and `/health/billing` (503 if a live consultation has gone unsettled for 90 s, i.e. the sweeper died). Point an uptime monitor at all three.

**Load test**: `scripts/loadtest.py` (staging only). A smoke run on a laptop with SQLite: 10 users, 0 errors, steady-state p95 about 320 ms; 40 users produced "database is locked" 500s, which is SQLite's single writer, not evidence about PostgreSQL. **No real capacity number exists yet**; run it against a Postgres staging box that matches the VPS, and include the AI path (needs a Gemini key and a budget).

**Not done / open**
- Everything flagged in earlier phases: never run on PostgreSQL/pgvector/Redis, no Gemini or Razorpay calls, no licensed knowledge content, no OTP provider.
- No CSP on the web app, no staff 2FA, no WAF, no off-box log shipping, single-server (no failover).
- Penetration testing by a qualified third party, and legal/tax review, are still required before taking real money.
