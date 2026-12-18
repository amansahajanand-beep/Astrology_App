# Deployment guide: Ubuntu VPS, single domain

Every command block is labelled **[LOCAL]** (your computer) or **[VPS]** (the server, over SSH).
Nothing here has been run on a real server yet: treat the first deployment as a rehearsal on a staging VPS.
Replace `YOUR_DOMAIN` everywhere. I do not know your domain, VPS provider, or credentials.

Layout on the server: `/srv/vedic/{backend,frontend,deploy,backups}`, service user `vedic`.
One domain: nginx sends `/api/*` (including the chat WebSocket) to FastAPI on 127.0.0.1:8000 and everything else to Next.js on 127.0.0.1:3000.

## 0. What you need first
- A VPS (Ubuntu 22.04/24.04, 2 vCPU / 4 GB RAM minimum for the app + Postgres + Redis) and a domain whose `A` record points to it.
- Decisions that gate going live (not code): Swiss Ephemeris commercial licence, legal review (consumer law, wallet/RBI rules, GST, privacy), licensed knowledge sources, Gemini and Razorpay **live** keys, an OTP/SMS/email provider.

## 1. Base server  [VPS, as root]
```bash
apt update && apt -y upgrade
apt -y install nginx postgresql postgresql-contrib redis-server python3-venv python3-dev build-essential \
               certbot python3-certbot-nginx ufw gnupg awscli curl git
# Node 22+ for Next.js (use NodeSource or nvm; check `node -v`)
adduser --system --group --home /srv/vedic vedic
ufw allow OpenSSH && ufw allow 'Nginx Full' && ufw --force enable
```
pgvector: `apt -y install postgresql-16-pgvector` (match your PG major version). **Not yet tested against this app.**

## 2. Database  [VPS]
```bash
sudo -u postgres psql <<'SQL'
CREATE ROLE vedic_app LOGIN PASSWORD 'PUT_A_LONG_RANDOM_PASSWORD_HERE';
CREATE DATABASE vedic_platform OWNER vedic_app;
\c vedic_platform
CREATE EXTENSION IF NOT EXISTS vector;
SQL
```
Redis: set `requirepass` in `/etc/redis/redis.conf`, keep `bind 127.0.0.1`, then `systemctl restart redis-server`.

## 2b. Using Supabase instead of self-hosted PostgreSQL  [LOCAL or VPS]
Supabase gives you PostgreSQL with pgvector, so you can skip section 2 and the local database setup.
1. Create a project (pick the region closest to your VPS). Database, Extensions: enable **vector**.
2. Dashboard, **Connect**, copy the **Session pooler** string (port 5432). Put it in `backend/.env` as
   `DATABASE_URL=postgresql+psycopg://postgres.<ref>:<password>@aws-0-<region>.pooler.supabase.com:5432/postgres?sslmode=require`
   (URL-encode special characters in the password). Do not paste the password anywhere except that file.
3. `alembic upgrade head` as usual. Migration `0012` turns on **row level security** for every table.
   This matters: Supabase publishes the `public` schema over its REST API to anyone holding the project's public anon key,
   and a table without RLS is open to them. The app connects as the database owner, which bypasses RLS, so it is unaffected.
   After any later migration that adds tables, run `python scripts_cli.py enable-rls` (prints any table still unprotected; exit code 1 if so).
4. Also in the dashboard: Settings, API: **do not use or ship the service_role key anywhere in this app**; it is not needed.
   Turn on backups (Pro plan has daily backups and point-in-time recovery; the free plan does not, so keep running `deploy/backup/backup.sh` against the pooler/direct URL).
5. Connection limits: each gunicorn worker keeps up to `DB_POOL_SIZE + DB_MAX_OVERFLOW` (default 10) connections. 4 workers + sweeper can reach ~50; check your plan's limit and lower the two settings if needed.
6. The free plan pauses inactive projects: not acceptable for a billing system. Use a paid plan for anything with real users.
Unverified: I have not run this app against Supabase yet.

## 3. Code and environment  [VPS, as root]
```bash
# copy the repo to /srv/vedic (git clone of your private repo, or rsync from [LOCAL])
chown -R vedic:vedic /srv/vedic
sudo -u vedic bash -c '
  cd /srv/vedic/backend && python3 -m venv .venv &&
  .venv/bin/pip install -r requirements.txt -r requirements-prod.txt'
cp /srv/vedic/deploy/env.production.example /srv/vedic/backend/.env
chmod 600 /srv/vedic/backend/.env && chown vedic:vedic /srv/vedic/backend/.env
nano /srv/vedic/backend/.env      # fill every CHANGE_ME / empty value
```
The app **refuses to start** when `APP_ENV=production` and `JWT_SECRET` is weak, `CORS_ORIGINS` is not https, or `DATABASE_URL` still says `CHANGE_ME`.

## 4. Migrate and seed  [VPS, as vedic]
```bash
cd /srv/vedic/backend
.venv/bin/alembic upgrade head
.venv/bin/python scripts_cli.py seed-sources
.venv/bin/python scripts_cli.py seed-personas
.venv/bin/python scripts_cli.py make-admin YOU@YOUR_DOMAIN   # after registering through the site
.venv/bin/python scripts_cli.py check-models                  # verifies the Gemini model IDs/prices you configured
```
**The migrations have never run on PostgreSQL.** Do this on staging first and read any error. Watch the ledger trigger and the pgvector columns.

## 4b. First-run verification on PostgreSQL  [VPS, as vedic]  (do this on STAGING before launch)
None of this has ever run on Postgres; the whole test suite used SQLite. Run these in order and keep the output.
```bash
cd /srv/vedic/backend
# 1. migrations apply cleanly, and downgrade/upgrade round-trips on the last one
.venv/bin/alembic upgrade head && .venv/bin/alembic current
.venv/bin/alembic downgrade -1 && .venv/bin/alembic upgrade head

# 2. extension, vector index and full-text index exist
psql "$DATABASE_URL_PSQL" -c "\dx vector" -c "\d knowledge_embeddings" -c "\di *tsv*"

# 3. the wallet ledger is append-only at the database level (both must fail with an error)
psql "$DATABASE_URL_PSQL" -c "update wallet_transactions set note='x'"
psql "$DATABASE_URL_PSQL" -c "delete from wallet_transactions"

# 4. the existing DB-gated test now runs instead of skipping
.venv/bin/pytest -q tests/test_health_db.py
```
(`DATABASE_URL_PSQL` is the same URL as `DATABASE_URL` without the `+psycopg` part.)

Then, with the API running and a Gemini key set, in this order:
1. Register two users in the browser, start a consultation, let the 60 free seconds run out, and watch Admin, Payments, "Ledger integrity" stay OK.
2. **Billing race:** run one consultation with the sweeper running and chat quickly; afterwards the free seconds on the consultation (Admin, Consultations) must equal the sum of `free_trial_use` rows in the wallet ledger. On SQLite these once drifted by 6 s, and a mismatch on Postgres is a launch blocker.
3. Upload a licensed sample document (Admin, Knowledge), approve a chunk, and confirm a chat answer cites it (retrieval log shows `vec_rank` and `kw_rank`).
4. `python scripts_cli.py reconcile` exits 0.
5. `python ../scripts/loadtest.py --base https://YOUR_STAGING/api/v1 --users 50 --duration 60` with the staging API started with `RATE_LIMIT_ENABLED=false`.
Send me any error output and I will fix it.

## 5. Frontend build  [VPS, as vedic]
```bash
cd /srv/vedic/frontend
npm ci
NEXT_PUBLIC_API_URL=https://YOUR_DOMAIN/api/v1 npm run build   # the URL is baked in at build time
```

## 6. Services  [VPS, as root]
```bash
cp /srv/vedic/deploy/systemd/* /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now vedic-api vedic-web vedic-sweeper vedic-reconcile.timer
systemctl status vedic-api vedic-web vedic-sweeper --no-pager
```
`vedic-sweeper` is **required for billing safety**: it ends and bills consultations whose browser vanished. Monitor `/api/v1/health/billing` (503 if it stops).

## 7. nginx and HTTPS  [VPS, as root]
```bash
sed 's/YOUR_DOMAIN/yourreal.domain/g' /srv/vedic/deploy/nginx/vedic.conf > /etc/nginx/sites-available/vedic
ln -s /etc/nginx/sites-available/vedic /etc/nginx/sites-enabled/vedic && rm -f /etc/nginx/sites-enabled/default
# The 443 block needs the certificate first: temporarily comment out the 443 server block, then:
certbot --nginx -d yourreal.domain --agree-tos -m YOUR_EMAIL --redirect
nginx -t && systemctl reload nginx
certbot renew --dry-run     # renewal is automatic via the certbot timer
```

## 8. Razorpay and Gemini  [dashboards]
- Razorpay, Webhooks: URL `https://YOUR_DOMAIN/api/v1/payments/webhook/razorpay`, its **own secret** (`RAZORPAY_WEBHOOK_SECRET`), events `payment.captured`, `order.paid`, `payment.failed`, `refund.processed`, `refund.failed`. Enable **auto-capture**. Test with **test keys** first.
- After editing `.env`: `systemctl restart vedic-api vedic-sweeper`.

## 9. Backups  [VPS]
Create `/srv/vedic/backup.env` (chmod 600, owner `vedic`) containing:
```text
PGHOST=127.0.0.1
PGDATABASE=vedic_platform
PGUSER=vedic_app
PGPASSWORD=...
BACKUP_PASSPHRASE=...        # also keep it in your password manager: without it backups are unreadable
KEEP_DAYS=14
# S3_URI=s3://your-space/backups
# S3_ENDPOINT=https://blr1.digitaloceanspaces.com     (needs `aws configure` for the vedic user)
```
Then:
```bash
chmod 600 /srv/vedic/backup.env && chown vedic:vedic /srv/vedic/backup.env
systemctl enable --now vedic-backup.timer
systemctl start vedic-backup.service
ls -lh /srv/vedic/backups
```
**A backup that has not been restored is not a backup.** Run a restore test monthly and once before launch:
```bash
sudo -u vedic bash -c 'set -a; . /srv/vedic/backup.env; set +a; /srv/vedic/deploy/backup/restore-test.sh /srv/vedic/backups/vedic-STAMP.dump.gpg'
```
Keep copies **off the server** (Spaces/S3 in another region). Backups contain personal data: they are encrypted, and erased users remain in old backups until those expire (say so in your privacy policy).
Also enable provider snapshots, and consider WAL archiving / point-in-time recovery once real money flows.

## 10. Monitoring  [external + VPS]
Use a free uptime service (UptimeRobot, Better Stack, ...) with email/SMS alerts:

| URL | Healthy | Meaning when it fails |
|---|---|---|
| `https://YOUR_DOMAIN/api/v1/health` | 200 | process down |
| `https://YOUR_DOMAIN/api/v1/health/db` | 200 | database unreachable |
| `https://YOUR_DOMAIN/api/v1/health/billing` | 200 | sweeper stopped: consultations are not being settled |
| `https://YOUR_DOMAIN/` | 200 | frontend down |

Logs: `journalctl -u vedic-api -f` (JSON lines with `request_id` when `LOG_JSON=true`) and `/var/log/nginx/vedic.access.log`.
Daily: `journalctl -u vedic-reconcile` shows the reconciliation result; a non-zero exit means a ledger or payment mismatch to investigate the same day.
Also watch: disk space, Postgres connections, Gemini spend (Admin, AI costs, plus Google billing alerts), and the Razorpay dashboard.

## 11. Updating  [VPS]
```bash
cd /srv/vedic && git pull        # or rsync from [LOCAL]
sudo -u vedic bash -c 'cd backend && .venv/bin/pip install -r requirements.txt -r requirements-prod.txt && .venv/bin/alembic upgrade head'
sudo -u vedic bash -c 'cd frontend && npm ci && NEXT_PUBLIC_API_URL=https://YOUR_DOMAIN/api/v1 npm run build'
systemctl restart vedic-api vedic-sweeper vedic-web
```
Take a backup before every migration. Chat sockets drop on restart; the client reconnects and billing continues server-side.

## Known gaps (do not ignore)
- **Nothing here has been run on a server.** Expect small fixes on the first real deploy.
- No Content-Security-Policy on the web app (needs a nonce-based policy tested with Razorpay Checkout).
- Rate limits are per IP. Behind a shared NAT (offices, mobile carriers) many users share one IP. Tune `RATE_LIMIT_*` after real traffic.
- Redis is used only for shared rate limits and is untested; without it each worker limits separately.
- No automatic failover: one VPS, one Postgres. Plan for downtime during provider incidents.
- Staff accounts have no 2FA.
- Logs and backups are not shipped off-box unless you set that up.
